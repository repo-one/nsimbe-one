"""Day 4 API: bank accounts, CSV mappings and bank statements (preview, import, list, detail).

Runs on copies of the seeded database with the ledger side of scenario D posted (built through the
API once per test process, see `api_factories`). Statement files for the bar account are built from
the frozen YAML; the extra statements here use a new bank account and small hand-written files.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import api, call

d4_ledger_template = api_factories.d4_ledger_template
d4_ledger_env = api_factories.d4_ledger_env
d4_context = api_factories.d4_context
make_user = api_factories.make_user

BAR_ACCOUNT = "BA-UK-GBP-01"


def account_body(ctx, **overrides) -> dict:
    body = {
        "company_id": ctx["company"],
        "code": "BA-UK-GBP-04",
        "name": "Test deposit account",
        "bank_name": "Synthetic Bank plc (demo)",
        "masked_account_number": "SYN-****0042",
        "currency_code": "GBP",
        "purpose": "deposit",
        "gl_account_code": "1030",
        "is_active": True,
        "opened_on": "2026-01-05",
    }
    body.update(overrides)
    return body


def mapping_body(**overrides) -> dict:
    body = {
        "name": "Semicolon debit and credit, no header",
        "has_header": False,
        "delimiter": ";",
        "date_format": "DD/MM/YYYY",
        "col_bank_txn_id": "1",
        "col_date": "2",
        "col_reference": "3",
        "col_amount": None,
        "col_debit": "4",
        "col_credit": "5",
    }
    body.update(overrides)
    return body


def small_statement(ctx, account, mapping, **overrides) -> dict:
    body = {
        "bank_account_id": account["id"],
        "mapping_id": mapping["id"],
        "statement_reference": "TEST-OCT-2026",
        "period_start": "2026-10-01",
        "period_end": "2026-10-31",
        "opening_balance": "100.00",
        "closing_balance": "115.50",
        "file_name": "test.csv",
        "csv_text": "T1;01/10/2026;PAYMENT ONE;10.00;\nT2;02/10/2026;RECEIPT;;25.50\n",
    }
    body.update(overrides)
    return body


@pytest.fixture
def ctx(d4_ledger_env):
    context = d4_context(d4_ledger_env)
    for name, roles in {
        "an.auditor": [("AUDITOR", None)],
        "an.employee": [("EMPLOYEE", "MCUK")],
        "mieg.treasurer": [("TREASURY_ANALYST", "MIEG")],
    }.items():
        make_user(d4_ledger_env, name, roles)
    return context


@pytest.fixture
def new_account(ctx):
    """A second MCUK bank account with a debit/credit mapping (created by the FC)."""
    account = api(ctx, "richard.ashworth", "POST", "/bank-accounts", account_body(ctx), 201)
    mapping = api(
        ctx,
        "richard.ashworth",
        "POST",
        f"/bank-accounts/{account['id']}/mappings",
        mapping_body(),
        201,
    )
    return account, mapping


# --- bank accounts ---------------------------------------------------------------------------


def test_the_list_shows_the_five_uk_accounts_with_balance_and_the_callers_actions(ctx):
    page = api(ctx, "richard.ashworth", "GET", "/bank-accounts", company_id=ctx["company"])
    assert page["total"] == 5
    codes = [a["code"] for a in page["items"]]
    assert codes == sorted(codes) and BAR_ACCOUNT in codes
    bar = next(a for a in page["items"] if a["code"] == BAR_ACCOUNT)
    assert bar["gl_account"]["code"] == "1010" and bar["currency_code"] == "GBP"
    assert bar["purpose"] == "operating" and bar["bank_name"].endswith("(demo)")
    assert bar["masked_account_number"].startswith("SYN-****")
    assert bar["last_reconciled_period_end"] is None and bar["is_active"] is True
    ledger = bar_journeys.api(ctx, "richard.ashworth", "GET", "/ledger", account_code="1010",
                              company_id=ctx["company"])  # fmt: skip
    assert bar["ledger_balance_minor"] == ledger["closing_balance_minor"] != 0
    idle = next(a for a in page["items"] if a["code"] == "BA-UK-GBP-02")
    assert idle["ledger_balance_minor"] == 0
    assert bar["allowed_actions"] == ["edit", "manage_mappings"]
    for user, expected in (
        ("harriet.lowe", ["edit", "manage_mappings"]),
        ("james.holloway", []),
        ("an.auditor", []),
    ):
        items = api(ctx, user, "GET", "/bank-accounts", company_id=ctx["company"])["items"]
        assert all(a["allowed_actions"] == expected for a in items), user


def test_the_list_pages_and_filters_by_company(ctx):
    page = api(
        ctx,
        "richard.ashworth",
        "GET",
        "/bank-accounts",
        company_id=ctx["company"],
        limit=2,
        offset=1,
    )
    assert page["total"] == 5 and len(page["items"]) == 2
    eur = ctx["env"].company_ids["MIEG"]
    mieg = api(ctx, "an.auditor", "GET", "/bank-accounts", company_id=eur)
    assert mieg["total"] == 5 and all(a["company_id"] == eur for a in mieg["items"])
    assert {a["code"][:6] for a in mieg["items"]} == {"BA-EU-"}


def test_the_detail_has_rules_mappings_statements_and_reconciliations(ctx):
    bar = bar_journeys.D["inputs"]["account"]["bank_account"]
    item = next(
        a
        for a in api(ctx, "harriet.lowe", "GET", "/bank-accounts", company_id=ctx["company"])[
            "items"
        ]
        if a["code"] == bar
    )
    detail = api(ctx, "harriet.lowe", "GET", f"/bank-accounts/{item['id']}")
    assert detail["rules"] == {
        "date_tolerance_days": 3,
        "fee_keywords": "FEE,CHARGE",
        "fee_account": detail["rules"]["fee_account"],
        "suspense_account": detail["rules"]["suspense_account"],
    }
    assert detail["rules"]["fee_account"]["code"] == "6500"
    assert detail["rules"]["suspense_account"]["code"] == "2900"
    (mapping,) = detail["mappings"]
    assert mapping["name"] == bar_journeys.MAPPING_NAME and mapping["has_header"] is True
    assert mapping["delimiter"] == "," and mapping["date_format"] == "YYYY-MM-DD"
    assert mapping["col_amount"] == "Amount" and mapping["col_debit"] is None
    assert detail["statements"] == [] and detail["reconciliations"] == []
    assert detail["allowed_actions"] == ["edit", "manage_mappings"]


def test_a_bank_account_is_created_with_default_rules_and_audited(ctx):
    created = api(ctx, "richard.ashworth", "POST", "/bank-accounts", account_body(ctx), 201)
    assert created["code"] == "BA-UK-GBP-04" and created["gl_account"]["code"] == "1030"
    assert created["rules"]["date_tolerance_days"] == 3 and created["mappings"] == []
    assert created["is_active"] is True and created["opened_on"] == "2026-01-05"
    assert created["ledger_balance_minor"] == 0
    listed = api(ctx, "richard.ashworth", "GET", "/bank-accounts", company_id=ctx["company"])
    assert listed["total"] == 6
    assert api(ctx, "harriet.lowe", "GET", f"/bank-accounts/{created['id']}")["id"] == created["id"]


@pytest.mark.parametrize(
    ("overrides", "status", "code"),
    [
        ({"code": BAR_ACCOUNT}, 409, "duplicate_code"),
        ({"gl_account_code": "1010"}, 409, "duplicate_gl_account"),
        ({"code": "BA-EU-GBP-04"}, 422, "invalid_bank_account_code"),
        ({"code": "BA-UK-EUR-04"}, 422, "invalid_bank_account_code"),
        ({"masked_account_number": "12345678"}, 422, "invalid_masked_number"),
        ({"gl_account_code": "5100"}, 422, "invalid_gl_account"),
        ({"gl_account_code": "9999"}, 422, "invalid_gl_account"),
        ({"currency_code": "XXX", "code": "BA-UK-XXX-04"}, 422, "unknown_currency"),
    ],
)
def test_a_bank_account_is_refused_with_the_engine_code(ctx, overrides, status, code):
    response = call(
        ctx, "richard.ashworth", "POST", "/bank-accounts", account_body(ctx, **overrides)
    )
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


def test_bank_accounts_are_managed_by_the_fc_and_treasury_only(ctx):
    mieg = ctx["env"].company_ids["MIEG"]
    for user in ("james.holloway", "sophie.hartley", "an.auditor", "an.employee"):
        response = call(ctx, user, "POST", "/bank-accounts", account_body(ctx))
        assert response.status_code == 403, user
        assert response.json()["detail"]["code"] == "forbidden"
    # treasury of MIEG holds the permission in MIEG only: MCUK is another company
    response = call(ctx, "mieg.treasurer", "POST", "/bank-accounts", account_body(ctx))
    assert response.status_code == 404
    ok_in_mieg = account_body(
        ctx, company_id=mieg, code="BA-EU-EUR-04", currency_code="EUR", gl_account_code="1030"
    )
    assert call(ctx, "mieg.treasurer", "POST", "/bank-accounts", ok_in_mieg).status_code == 201


def test_a_bank_account_is_updated_but_code_company_and_currency_are_fixed(ctx, new_account):
    account, _ = new_account
    changed = api(
        ctx, "harriet.lowe", "PUT", f"/bank-accounts/{account['id']}",
        account_body(ctx, code="BA-UK-GBP-09", name="Renamed", purpose="payroll", is_active=False,
                     opened_on=None, gl_account_code="1031"),
    )  # fmt: skip
    assert changed["code"] == "BA-UK-GBP-04" and changed["name"] == "Renamed"
    assert changed["purpose"] == "payroll" and changed["is_active"] is False
    assert changed["opened_on"] is None and changed["gl_account"]["code"] == "1031"
    for overrides in ({"company_id": ctx["env"].company_ids["MIEG"]}, {"currency_code": "EUR"}):
        response = call(
            ctx,
            "harriet.lowe",
            "PUT",
            f"/bank-accounts/{account['id']}",
            account_body(ctx, **overrides),
        )
        assert response.status_code in (404, 422), response.text
    assert (
        call(
            ctx, "james.holloway", "PUT", f"/bank-accounts/{account['id']}", account_body(ctx)
        ).status_code
        == 403
    )
    assert (
        call(ctx, "harriet.lowe", "PUT", "/bank-accounts/999999", account_body(ctx)).status_code
        == 404
    )


def test_the_gl_account_is_locked_once_a_statement_exists_and_unique_per_company(ctx, new_account):
    account, mapping = new_account
    body = small_statement(ctx, account, mapping)
    api(ctx, "harriet.lowe", "POST", "/bank-statements", body, 201)
    locked = call(
        ctx, "richard.ashworth", "PUT", f"/bank-accounts/{account['id']}",
        account_body(ctx, gl_account_code="1031"),
    )  # fmt: skip
    assert locked.status_code == 409 and locked.json()["detail"]["code"] == "gl_account_locked"


# --- CSV mappings ----------------------------------------------------------------------------


def test_mappings_are_listed_created_and_updated(ctx, new_account):
    account, mapping = new_account
    assert mapping["col_debit"] == "4" and mapping["col_credit"] == "5"
    assert mapping["col_amount"] is None and mapping["has_header"] is False
    page = api(ctx, "james.holloway", "GET", f"/bank-accounts/{account['id']}/mappings")
    assert page["total"] == 1 and page["items"][0]["id"] == mapping["id"]
    changed = api(
        ctx, "richard.ashworth", "PUT", f"/statement-mappings/{mapping['id']}",
        mapping_body(name="Renamed mapping", delimiter=",", date_format="YYYY-MM-DD"),
    )  # fmt: skip
    assert changed["id"] == mapping["id"] and changed["name"] == "Renamed mapping"
    assert changed["delimiter"] == "," and changed["date_format"] == "YYYY-MM-DD"
    header = mapping_body(
        name="Signed amount with header", has_header=True, col_bank_txn_id="Id", col_date="Date",
        col_reference="Narrative", col_amount="Amount", col_debit=None, col_credit=None,
    )  # fmt: skip
    created = api(
        ctx, "harriet.lowe", "POST", f"/bank-accounts/{account['id']}/mappings", header, 201
    )
    assert created["col_amount"] == "Amount" and created["bank_account_id"] == account["id"]


@pytest.mark.parametrize(
    ("overrides", "status", "code"),
    [
        ({"name": "Semicolon debit and credit, no header"}, 409, "duplicate_name"),
        ({"col_amount": "6"}, 422, "invalid_mapping"),  # amount and debit/credit together
        ({"col_debit": None}, 422, "invalid_mapping"),  # half a debit/credit pair
        ({"col_credit": "4"}, 422, "invalid_mapping"),  # a column used twice
        ({"col_date": "Date"}, 422, "invalid_mapping"),  # a name without a header row
        ({"col_date": "0"}, 422, "invalid_mapping"),
    ],
)
def test_a_mapping_is_refused_with_the_engine_code(ctx, new_account, overrides, status, code):
    account, _ = new_account
    response = call(
        ctx,
        "richard.ashworth",
        "POST",
        f"/bank-accounts/{account['id']}/mappings",
        mapping_body(**overrides),
    )
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


def test_a_mapping_needs_the_manage_permission_in_its_company(ctx, new_account):
    account, mapping = new_account
    for user in ("james.holloway", "an.auditor"):
        assert call(ctx, user, "POST", f"/bank-accounts/{account['id']}/mappings",
                    mapping_body(name="x")).status_code == 403  # fmt: skip
        assert (
            call(
                ctx, user, "PUT", f"/statement-mappings/{mapping['id']}", mapping_body()
            ).status_code
            == 403
        )
    assert (
        call(
            ctx, "mieg.treasurer", "PUT", f"/statement-mappings/{mapping['id']}", mapping_body()
        ).status_code
        == 404
    )
    assert (
        call(
            ctx, "richard.ashworth", "PUT", "/statement-mappings/999999", mapping_body()
        ).status_code
        == 404
    )
    assert (
        call(ctx, "mieg.treasurer", "GET", f"/bank-accounts/{account['id']}/mappings").status_code
        == 404
    )


# --- statements: preview and import ----------------------------------------------------------


def test_a_small_statement_with_debit_and_credit_columns_previews_and_imports(ctx, new_account):
    account, mapping = new_account
    body = small_statement(ctx, account, mapping)
    preview = api(ctx, "harriet.lowe", "POST", "/bank-statements/preview", body)
    assert (
        preview["row_count"] == 2
        and preview["error_count"] == 0
        and preview["duplicate_count"] == 0
    )
    assert [(r["bank_txn_id"], r["txn_date"], r["amount_minor"]) for r in preview["rows"]] == [
        ("T1", "2026-10-01", -1000),
        ("T2", "2026-10-02", 2550),
    ]
    check = preview["balance_check"]
    assert check["opening_balance_minor"] == 10000 and check["closing_balance_minor"] == 11550
    assert check["rows_net_minor"] == 1550 and check["computed_closing_minor"] == 11550
    assert check["agrees"] is True and preview["already_imported"] is False
    statement = api(ctx, "harriet.lowe", "POST", "/bank-statements", body, 201)
    assert (
        statement["bank_account"]["code"] == "BA-UK-GBP-04" and statement["currency_code"] == "GBP"
    )
    assert statement["rows_imported"] == 2 and statement["duplicates_excluded"] == 0
    assert [r["status"] for r in statement["rows"]] == ["unmatched", "unmatched"]
    assert [r["match_rule"] for r in statement["rows"]] == [None, None]
    assert statement["allowed_actions"] == ["start_reconciliation"]
    fetched = api(ctx, "richard.ashworth", "GET", f"/bank-statements/{statement['id']}")
    assert fetched["rows"] == statement["rows"]
    assert fetched["allowed_actions"] == []  # richard cannot prepare a reconciliation


def test_statements_are_listed_newest_first_and_filtered_by_account(ctx, new_account):
    account, mapping = new_account
    api(
        ctx, "harriet.lowe", "POST", "/bank-statements", small_statement(ctx, account, mapping), 201
    )
    second = small_statement(
        ctx, account, mapping, statement_reference="TEST-NOV-2026", period_start="2026-11-01",
        period_end="2026-11-30", opening_balance="115.50", closing_balance="115.51",
        csv_text="T9;03/11/2026;INTEREST;;0.01\n",
    )  # fmt: skip
    api(ctx, "harriet.lowe", "POST", "/bank-statements", second, 201)
    page = api(ctx, "james.holloway", "GET", "/bank-statements", company_id=ctx["company"],
               bank_account_id=account["id"])  # fmt: skip
    assert page["total"] == 2
    assert [s["statement_reference"] for s in page["items"]] == ["TEST-NOV-2026", "TEST-OCT-2026"]
    assert all(s["reconciliation"] is None for s in page["items"])
    everything = api(ctx, "james.holloway", "GET", "/bank-statements", company_id=ctx["company"])
    assert everything["total"] == 2
    paged = api(
        ctx,
        "james.holloway",
        "GET",
        "/bank-statements",
        company_id=ctx["company"],
        limit=1,
        offset=1,
    )
    assert paged["total"] == 2 and [s["statement_reference"] for s in paged["items"]] == [
        "TEST-OCT-2026"
    ]


def test_row_errors_are_listed_in_the_preview_and_block_the_import(ctx, new_account):
    account, mapping = new_account
    bad = small_statement(
        ctx, account, mapping,
        csv_text=(
            "T1;31/02/2026;BAD DATE;10.00;\n"
            "T2;02/10/2026;TOO MANY DP;;1.234\n"
            "T3;01/09/2026;EARLY;5.00;\n"
        ),
        closing_balance="100.00",
    )  # fmt: skip
    preview = api(ctx, "harriet.lowe", "POST", "/bank-statements/preview", bad)
    assert preview["row_count"] == 3 and preview["error_count"] == 3
    assert all(row["errors"] for row in preview["rows"])
    assert preview["rows"][0]["txn_date"] is None and preview["rows"][1]["amount_minor"] is None
    assert preview["balance_check"]["agrees"] is False
    refused = call(ctx, "harriet.lowe", "POST", "/bank-statements", bad)
    assert refused.status_code == 422
    detail = refused.json()["detail"]
    assert detail["code"] == "statement_has_errors" and len(detail["errors"]) == 3
    listed = api(ctx, "harriet.lowe", "GET", "/bank-statements", company_id=ctx["company"])
    assert listed["total"] == 0  # nothing was saved


def test_an_unbalanced_file_the_same_file_twice_and_an_overlap_are_refused(ctx, new_account):
    account, mapping = new_account
    unbalanced = small_statement(ctx, account, mapping, closing_balance="999.00")
    refused = call(ctx, "harriet.lowe", "POST", "/bank-statements", unbalanced)
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "statement_unbalanced"
    assert refused.json()["detail"]["balance"]["difference_minor"] == 99900 - 11550
    good = small_statement(ctx, account, mapping)
    api(ctx, "harriet.lowe", "POST", "/bank-statements", good, 201)
    again = call(ctx, "harriet.lowe", "POST", "/bank-statements", good)
    assert (
        again.status_code == 409 and again.json()["detail"]["code"] == "statement_already_imported"
    )
    assert (
        api(ctx, "harriet.lowe", "POST", "/bank-statements/preview", good)["already_imported"]
        is True
    )
    overlap = small_statement(
        ctx, account, mapping, statement_reference="OVERLAP", period_start="2026-10-15",
        period_end="2026-11-15", opening_balance="115.50", closing_balance="116.50",
        csv_text="T7;20/10/2026;REFUND;;1.00\n",
    )  # fmt: skip
    refused = call(ctx, "harriet.lowe", "POST", "/bank-statements", overlap)
    assert (
        refused.status_code == 409
        and refused.json()["detail"]["code"] == "statement_period_overlap"
    )


def test_a_repeated_transaction_id_across_statements_is_a_duplicate(ctx, new_account):
    account, mapping = new_account
    api(
        ctx, "harriet.lowe", "POST", "/bank-statements", small_statement(ctx, account, mapping), 201
    )
    later = small_statement(
        ctx, account, mapping, statement_reference="NOV", period_start="2026-11-01",
        period_end="2026-11-30", opening_balance="115.50", closing_balance="125.50",
        csv_text="T9;03/11/2026;NEW ONE;;10.00\nT1;04/11/2026;REPEAT OF T1;10.00;\n",
    )  # fmt: skip
    preview = api(ctx, "harriet.lowe", "POST", "/bank-statements/preview", later)
    assert preview["duplicate_count"] == 1 and preview["error_count"] == 0
    repeat = preview["rows"][1]
    assert repeat["is_duplicate"] is True and repeat["duplicate_of_row_number"] is None
    assert (
        preview["balance_check"]["rows_counted"] == 1 and preview["balance_check"]["agrees"] is True
    )
    statement = api(ctx, "harriet.lowe", "POST", "/bank-statements", later, 201)
    assert statement["duplicates_excluded"] == 1
    assert [r["status"] for r in statement["rows"]] == ["unmatched", "duplicate"]
    assert statement["rows"][1]["duplicate_of_id"] is not None


@pytest.mark.parametrize(
    ("overrides", "status", "code"),
    [
        ({"csv_text": ""}, 422, "no_rows"),
        ({"mapping_id": 1}, 422, "mapping_wrong_account"),  # the seeded mapping of another account
        ({"period_end": "2026-09-30"}, 422, "invalid_period"),
        ({"opening_balance": "1.234"}, 422, "invalid_amount"),
        ({"closing_balance": "abc"}, 422, "invalid_amount"),
    ],
)
def test_file_level_problems_are_refused(ctx, new_account, overrides, status, code):
    account, mapping = new_account
    body = small_statement(ctx, account, mapping, **overrides)
    for path in ("/bank-statements/preview", "/bank-statements"):
        response = call(ctx, "harriet.lowe", "POST", path, body)
        assert response.status_code == status, (path, response.text)
        if code:
            assert response.json()["detail"]["code"] == code


def test_a_missing_header_column_too_many_rows_and_a_huge_file_are_refused(ctx):
    bar = bar_journeys.D["inputs"]["account"]["bank_account"]
    bar_journeys.find_bank_account(ctx)
    assert ctx["bank_account"]["code"] == bar
    body = bar_journeys.statement_body(ctx, csv_text="Wrong,Header,Row,Here\n1,2026-10-01,x,1.00\n")
    response = call(ctx, "harriet.lowe", "POST", "/bank-statements/preview", body)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "missing_column"
    header = "Transaction ID,Date,Reference,Amount\n"
    many = header + "".join(f"R{n},2026-10-01,x,0.01\n" for n in range(5001))
    response = call(ctx, "harriet.lowe", "POST", "/bank-statements/preview",
                    bar_journeys.statement_body(ctx, csv_text=many))  # fmt: skip
    assert response.status_code == 422 and response.json()["detail"]["code"] == "too_many_rows"
    huge = header + ("A" * 1_100_000)
    response = call(ctx, "harriet.lowe", "POST", "/bank-statements/preview",
                    bar_journeys.statement_body(ctx, csv_text=huge))  # fmt: skip
    assert response.status_code == 413 and response.json()["detail"]["code"] == "file_too_large"


def test_an_inactive_bank_account_cannot_take_a_statement(ctx, new_account):
    account, mapping = new_account
    api(ctx, "richard.ashworth", "PUT", f"/bank-accounts/{account['id']}",
        account_body(ctx, is_active=False))  # fmt: skip
    response = call(
        ctx, "harriet.lowe", "POST", "/bank-statements", small_statement(ctx, account, mapping)
    )
    assert (
        response.status_code == 409 and response.json()["detail"]["code"] == "bank_account_inactive"
    )


def test_import_and_preview_need_the_import_permission_in_the_accounts_company(ctx, new_account):
    account, mapping = new_account
    body = small_statement(ctx, account, mapping)
    for user in ("richard.ashworth", "sophie.hartley", "an.auditor", "an.employee"):
        for path in ("/bank-statements/preview", "/bank-statements"):
            response = call(ctx, user, "POST", path, body)
            assert response.status_code == 403, (user, path)
            assert response.json()["detail"]["code"] == "forbidden"
    for path in ("/bank-statements/preview", "/bank-statements"):
        assert call(ctx, "mieg.treasurer", "POST", path, body).status_code == 404
    unknown = small_statement(ctx, account, mapping, bank_account_id=999999)
    assert call(ctx, "harriet.lowe", "POST", "/bank-statements", unknown).status_code == 404
    assert (
        api(ctx, "harriet.lowe", "GET", "/bank-statements", company_id=ctx["company"])["total"] == 0
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"bank_account_id": "1"},
        {"bank_account_id": 0},
        {"mapping_id": None},
        {"statement_reference": ""},
        {"period_start": "2026/10/01"},
        {"period_start": "2026-10-01T00:00:00"},
        {"opening_balance": 100.0},
        {"opening_balance": 100},
        {"closing_balance": ""},
        {"file_name": ""},
        {"csv_text": None},
        {"csv_text": 5},
        {"surplus": "field"},
    ],
)
def test_malformed_statement_bodies_are_422_for_preview_and_import(ctx, new_account, overrides):
    account, mapping = new_account
    body = small_statement(ctx, account, mapping, **overrides)
    for path in ("/bank-statements/preview", "/bank-statements"):
        response = call(ctx, "harriet.lowe", "POST", path, body)
        assert response.status_code == 422, (path, response.text)


def test_a_missing_field_is_422_and_unknown_ids_are_404(ctx):
    response = call(ctx, "harriet.lowe", "POST", "/bank-statements/preview", {"bank_account_id": 1})
    assert response.status_code == 422
    for path in ("/bank-accounts/999999", "/bank-statements/999999"):
        assert call(ctx, "harriet.lowe", "GET", path).status_code == 404
