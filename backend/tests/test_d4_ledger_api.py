"""Day 4 ledger (P0) through the journals API: opening-balance permissions, sources, bank_ref.

The permission codes `gl.opening_balances.prepare` / `.approve` are added to the seed by P3; here
they are granted in the test database (to roles, as the plan will) to prove the API checks them.
"""

from datetime import date

import api_factories
import pytest
from sqlalchemy import select, text

from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import ExchangeRate, Permission, Role, RolePermission

API = "/api/v1"
PREPARE = "gl.opening_balances.prepare"
APPROVE = "gl.opening_balances.approve"

gl_template = api_factories.gl_template
gl_env = api_factories.gl_env


def grant(env, role_code: str, *codes: str) -> None:
    """Create the permission rows if needed and give them to a role (test database only)."""
    with env.session() as db:
        role_id = db.scalar(select(Role.id).where(Role.code == role_code))
        for code in codes:
            permission = db.scalar(select(Permission).where(Permission.code == code))
            if permission is None:
                permission = Permission(code=code, module="general_ledger", description=code)
                db.add(permission)
                db.flush()
            db.add(RolePermission(role_id=role_id, permission_id=permission.id))
        db.commit()


def add_rate(env, rate="0.8600", on=date(2026, 9, 30)) -> None:
    with env.session() as db:
        db.add(ExchangeRate(from_currency="EUR", to_currency="GBP", rate_date=on, rate=rate))
        db.commit()


def opening_body(env, **extra):
    return {
        "company_id": env.company_ids["MCUK"],
        "source": "opening_balance",
        "journal_type": "standard",
        "gl_date": "2026-09-30",
        "description": "Opening balances (take-on)",
        "reference": "OPENING-2026-09-30",
        "lines": [
            {"account_code": "1010", "side": "Dr", "amount_minor": 125000000},
            {
                "account_code": "1020",
                "side": "Dr",
                "amount_minor": 25000000,
                "currency_code": "EUR",
            },
            {"account_code": "3000", "side": "Cr", "amount_minor": 125000000 + 21500000},
        ],
        **extra,
    }


def code_of(response) -> str:
    return response.json()["detail"]["code"]


@pytest.fixture
def ob_env(gl_env):
    """FC prepares opening balances, GROUP_FD approves them (the plan's grants)."""
    grant(gl_env, "FC", PREPARE)
    grant(gl_env, "GROUP_FD", APPROVE)
    add_rate(gl_env)
    return gl_env


def test_opening_balance_is_prepared_approved_and_posted_with_its_own_permissions(ob_env):
    fc, group_fd = ob_env.client("richard.ashworth"), ob_env.client("group.fd")
    created = fc.post(f"{API}/journals", json=opening_body(ob_env))
    assert created.status_code == 201, created.text
    journal = created.json()
    assert journal["source"] == "opening_balance" and journal["status"] == "draft"
    assert journal["allowed_actions"] == ["edit", "submit"]
    eur = journal["lines"][1]
    assert (eur["currency_code"], eur["exchange_rate"], eur["functional_amount_minor"]) == (
        "EUR",
        "0.8600",
        21500000,
    )
    assert journal["total_debit_minor"] == journal["total_credit_minor"] == 146500000

    submitted = fc.post(f"{API}/journals/{journal['id']}/submit")
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["journal_number"] == "OB-UK-2026-09-0001"
    assert submitted.json()["allowed_actions"] == []  # richard cannot approve it

    approved = group_fd.post(f"{API}/journals/{journal['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["allowed_actions"] == ["post"]
    posted = group_fd.post(f"{API}/journals/{journal['id']}/post")
    assert posted.status_code == 200, posted.text
    assert posted.json()["status"] == "posted"
    assert posted.json()["allowed_actions"] == []  # no reversal of a take-on

    balance = fc.get(
        f"{API}/trial-balance",
        params={"company_id": ob_env.company_ids["MCUK"], "as_at": "2026-09-30"},
    ).json()
    assert balance["is_balanced"]
    assert balance["total_debit_minor"] == balance["total_credit_minor"] == 146500000


def test_manual_journal_permissions_do_not_open_the_opening_balance(ob_env):
    # Project accountant and FM hold gl.journals.prepare (and FM post) but not the OB permissions.
    for username in ("hannah.doyle", "james.holloway"):
        client = ob_env.client(username)
        response = client.post(f"{API}/journals", json=opening_body(ob_env))
        assert response.status_code == 403 and code_of(response) == "forbidden"
    # FC prepares it; second.fc holds gl.journals.approve but not gl.opening_balances.approve.
    fc, other_fc = ob_env.client("richard.ashworth"), ob_env.client("second.fc")
    journal = fc.post(f"{API}/journals", json=opening_body(ob_env)).json()
    fc.post(f"{API}/journals/{journal['id']}/submit")
    for action in ("approve", "reject"):
        response = other_fc.post(
            f"{API}/journals/{journal['id']}/{action}", json={"reason": "not mine"}
        )
        assert response.status_code == 403 and code_of(response) == "forbidden"
    assert other_fc.get(f"{API}/journals/{journal['id']}").json()["allowed_actions"] == []
    assert fc.get(f"{API}/journals/{journal['id']}").json()["status"] == "pending_approval"


def test_opening_balance_permissions_alone_are_enough_without_manual_journal_permissions(ob_env):
    # The auditor holds no gl.journals.prepare; granting only the OB permission is enough to
    # prepare a take-on (and not to prepare a manual journal).
    grant(ob_env, "AUDITOR", PREPARE)
    auditor = ob_env.client("the.auditor")
    assert auditor.post(f"{API}/journals", json=opening_body(ob_env)).status_code == 201
    manual = {**opening_body(ob_env), "source": "manual"}
    manual.pop("reference")
    manual["lines"] = [
        {"account_code": "5100", "side": "Dr", "amount_minor": 10, "project_code": "BTH"},
        {"account_code": "2160", "side": "Cr", "amount_minor": 10},
    ]
    response = auditor.post(f"{API}/journals", json=manual)
    assert response.status_code == 403 and code_of(response) == "forbidden"


def test_the_approver_of_an_opening_balance_cannot_be_its_preparer(ob_env):
    grant(ob_env, "FC", APPROVE)  # richard now holds both: only segregation of duties stops him
    fc = ob_env.client("richard.ashworth")
    journal = fc.post(f"{API}/journals", json=opening_body(ob_env)).json()
    fc.post(f"{API}/journals/{journal['id']}/submit")
    response = fc.post(f"{API}/journals/{journal['id']}/approve")
    assert response.status_code == 403 and code_of(response) == "segregation_of_duties"
    assert fc.get(f"{API}/journals/{journal['id']}").json()["allowed_actions"] == []


def test_one_live_opening_balance_per_company_is_a_409(ob_env):
    fc = ob_env.client("richard.ashworth")
    assert fc.post(f"{API}/journals", json=opening_body(ob_env)).status_code == 201
    second = fc.post(f"{API}/journals", json=opening_body(ob_env))
    assert second.status_code == 409 and code_of(second) == "opening_balance_exists"


@pytest.mark.parametrize(
    ("change", "code", "status"),
    [
        ({"gl_date": "2026-10-31"}, "opening_balance_date_invalid", 422),
        ({"gl_date": "2026-09-29"}, "opening_balance_date_invalid", 422),
    ],
)
def test_opening_balance_date_rule_over_the_api(ob_env, change, code, status):
    fc = ob_env.client("richard.ashworth")
    response = fc.post(f"{API}/journals", json=opening_body(ob_env, **change))
    assert response.status_code == status and code_of(response) == code


def test_opening_balance_refuses_income_accounts_and_missing_rates(ob_env):
    fc = ob_env.client("richard.ashworth")
    body = opening_body(ob_env)
    body["lines"][2]["account_code"] = "4000"
    response = fc.post(f"{API}/journals", json=body)
    assert response.status_code == 422 and code_of(response) == "opening_balance_account_type"

    with ob_env.session() as db:
        # Rates are insert-only from Day 5: the reset path drops the delete trigger and puts it back
        db.execute(text("DROP TRIGGER trg_exchange_rates_no_delete"))
        db.query(ExchangeRate).delete()
        db.execute(
            text(
                "CREATE TRIGGER trg_exchange_rates_no_delete BEFORE DELETE ON exchange_rates "
                "BEGIN SELECT RAISE(ABORT, 'exchange rates are insert-only: delete refused'); END"
            )
        )
        db.commit()
    response = fc.post(f"{API}/journals", json=opening_body(ob_env))
    assert response.status_code == 422 and code_of(response) == "rate_not_found"
    # A rate given on the line does not replace the missing table rate.
    body = opening_body(ob_env)
    body["lines"][1]["exchange_rate"] = "0.8650"
    response = fc.post(f"{API}/journals", json=body)
    assert response.status_code == 422 and code_of(response) == "rate_not_found"


def test_a_supplied_opening_balance_rate_must_equal_the_table_rate(ob_env):
    fc = ob_env.client("richard.ashworth")
    body = opening_body(ob_env)
    body["lines"][1]["exchange_rate"] = "0.8650"  # table says 0.8600
    response = fc.post(f"{API}/journals", json=body)
    assert response.status_code == 422 and code_of(response) == "exchange_rate_mismatch"
    body["lines"][1]["exchange_rate"] = "0.86"  # equal value, any spelling
    created = fc.post(f"{API}/journals", json=body)
    assert created.status_code == 201, created.text
    eur = created.json()["lines"][1]
    assert (eur["exchange_rate"], eur["functional_amount_minor"]) == ("0.8600", 21500000)


def test_manual_journals_refuse_foreign_currency_and_rates_over_the_api(ob_env):
    fc = ob_env.client("richard.ashworth")
    manual = {
        "company_id": ob_env.company_ids["MCUK"],
        "journal_type": "accrual",
        "gl_date": "2026-11-10",
        "description": "Manual",
        "lines": [
            {"account_code": "5100", "side": "Dr", "amount_minor": 10, "project_code": "BTH"},
            {"account_code": "2160", "side": "Cr", "amount_minor": 10},
        ],
    }
    assert "source" not in manual  # the default is manual
    created = fc.post(f"{API}/journals", json=manual)
    assert created.status_code == 201 and created.json()["source"] == "manual"
    with_rate = {
        **manual,
        "lines": [{**manual["lines"][0], "exchange_rate": "1.0000"}, manual["lines"][1]],
    }
    response = fc.post(f"{API}/journals", json=with_rate)
    assert response.status_code == 422 and code_of(response) == "exchange_rate_not_supported"
    in_eur = {
        **manual,
        "lines": [{**manual["lines"][0], "currency_code": "EUR"}, manual["lines"][1]],
    }
    response = fc.post(f"{API}/journals", json=in_eur)
    assert response.status_code == 422 and code_of(response) == "foreign_currency_not_supported"
    # An unknown source or a malformed rate never reaches the engine.
    assert fc.post(f"{API}/journals", json={**manual, "source": "bank_charges"}).status_code == 422
    bad_rate = opening_body(ob_env)
    bad_rate["lines"][1]["exchange_rate"] = "0.86001"
    assert fc.post(f"{API}/journals", json=bad_rate).status_code == 422


def _post_bank_journal(env, source="bank_charges"):
    with env.session() as db:
        journal = post_subledger_journal(
            db,
            company_id=env.company_ids["MCUK"],
            source=source,
            source_reference="ADJ-1",
            gl_date=date(2026, 10, 31),
            description="Bank charges",
            lines=[
                SubledgerLine("6500", "Dr", "GBP", 2500, "1.0000", bank_ref="BT-1006"),
                SubledgerLine("1010", "Cr", "GBP", 2500, "1.0000", bank_ref="BT-1006"),
            ],
            prepared_by_user_id=env.user_ids["james.holloway"],
            approved_by_user_id=env.user_ids["richard.ashworth"],
            posted_by_user_id=env.user_ids["richard.ashworth"],
        )
        db.commit()
        return journal.id


def test_bank_journals_show_their_source_and_bank_ref_and_cannot_be_reversed(gl_env):
    journal_id = _post_bank_journal(gl_env)
    fc = gl_env.client("richard.ashworth")
    company = gl_env.company_ids["MCUK"]

    detail = fc.get(f"{API}/journals/{journal_id}").json()
    assert detail["source"] == "bank_charges"
    assert detail["journal_number"] == "BK-UK-2026-10-0001"
    assert [line["bank_ref"] for line in detail["lines"]] == ["BT-1006", "BT-1006"]
    assert detail["allowed_actions"] == []
    listed = fc.get(f"{API}/journals", params={"company_id": company}).json()
    assert [(j["id"], j["source"]) for j in listed] == [(journal_id, "bank_charges")]

    ledger = fc.get(f"{API}/ledger", params={"company_id": company, "account_code": "1010"}).json()
    assert [entry["bank_ref"] for entry in ledger["entries"]] == ["BT-1006"]

    response = fc.post(
        f"{API}/journals/{journal_id}/reverse", json={"gl_date": "2026-11-02", "reason": "Wrong"}
    )
    assert response.status_code == 409 and code_of(response) == "subledger_journal"


def test_an_opening_balance_cannot_be_reversed_over_the_api(ob_env):
    fc, group_fd = ob_env.client("richard.ashworth"), ob_env.client("group.fd")
    journal = fc.post(f"{API}/journals", json=opening_body(ob_env)).json()
    fc.post(f"{API}/journals/{journal['id']}/submit")
    group_fd.post(f"{API}/journals/{journal['id']}/approve")
    group_fd.post(f"{API}/journals/{journal['id']}/post")
    response = fc.post(
        f"{API}/journals/{journal['id']}/reverse", json={"gl_date": "2026-11-02", "reason": "Oops"}
    )
    assert response.status_code == 409 and code_of(response) == "subledger_journal"


def test_manual_journal_lines_and_ledger_rows_have_a_null_bank_ref(gl_env):
    fc, second = gl_env.client("richard.ashworth"), gl_env.client("second.fc")
    body = {
        "company_id": gl_env.company_ids["MCUK"],
        "journal_type": "accrual",
        "gl_date": "2026-11-10",
        "description": "Manual",
        "lines": [
            {"account_code": "5100", "side": "Dr", "amount_minor": 10, "project_code": "BTH"},
            {"account_code": "2160", "side": "Cr", "amount_minor": 10},
        ],
    }
    journal = fc.post(f"{API}/journals", json=body).json()
    assert [line["bank_ref"] for line in journal["lines"]] == [None, None]
    fc.post(f"{API}/journals/{journal['id']}/submit")
    second.post(f"{API}/journals/{journal['id']}/approve")
    second.post(f"{API}/journals/{journal['id']}/post")
    ledger = fc.get(
        f"{API}/ledger",
        params={"company_id": gl_env.company_ids["MCUK"], "account_code": "2160"},
    ).json()
    assert [entry["bank_ref"] for entry in ledger["entries"]] == [None]
