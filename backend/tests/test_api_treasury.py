"""Day 5 API: customer contracts, FX transactions, intercompany, the cash position, the liquidity
forecast, the settlement bank accounts and the Day 5 approvals.

Permissions per company (404 inaccessible, 403 `forbidden`, 403 `segregation_of_duties`),
validation, status rules and audit rows for every endpoint. The bar figures are asserted in
test_api_d5_bar.py.
Databases are copies of the Day 5 ledger world built through the API (`d5_ledger_env`: scenario E's
ledger posted, contract CT-UK-2026-007 registered and M1 linked, no revaluation).
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import E, K, api, call
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d5_ledger_env = api_factories.d5_ledger_env

AS_AT = E["inputs"]["revaluation_date"]


def code_of(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else detail


def expect(ctx, user, method, path, status, code=None, body=None, **params):
    response = call(ctx, user, method, path, body, **params)
    assert response.status_code == status, f"{user} {method} {path}: {response.text}"
    if code is not None:
        assert code_of(response) == code, response.text
    return response


def listing(ctx, user, path, **params) -> dict:
    """GET with query parameters (`api()` has its own `status` argument, so filters go here)."""
    response = call(ctx, user, "GET", path, **params)
    assert response.status_code == 200, response.text
    return response.json()


def new_ctx(env) -> dict:
    ctx = api_factories.d4_context(env)
    ctx["mieg"] = env.company_ids["MIEG"]
    return ctx


def bank_ids(ctx, company_id: int | None = None) -> dict[str, int]:
    """Bank account id by code (settlement choices need only the AP or AR permission)."""
    company = company_id or ctx["company"]
    user = "sophie.hartley" if company == ctx["company"] else "harriet.lowe"
    if company != ctx["company"]:
        items = api(
            ctx,
            "harriet.lowe",
            "GET",
            "/intercompany-transactions/counterparty-accounts",
            company_id=company,
        )["items"]
    else:
        items = api(
            ctx, user, "GET", "/settlement-bank-accounts", company_id=company, kind="ap_payment"
        )["items"]
    return {b["code"]: b["id"] for b in items}


# =============================================================================================
# contracts
# =============================================================================================


def functional_contract_body(ctx, **change) -> dict:
    """A GBP contract with Thames Water (functional currency: the signing rate is 1.0000)."""
    customers = api(ctx, "emma.whitfield", "GET", "/customers", company_id=ctx["company"])["items"]
    projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=ctx["company"])
    body = {
        "company_id": ctx["company"],
        "contract_number": "CT-UK-2026-008",
        "customer_id": next(c["id"] for c in customers if c["code"] == "CUS-UK-THAMES"),
        "project_id": next(p["id"] for p in projects if p["code"] == "TIU"),
        "title": "Treatment works upgrade",
        "currency_code": "GBP",
        "contract_value_minor": 5000000,
        "signed_on": "2026-10-01",
        "milestones": [
            {
                "code": "M1",
                "description": "Design",
                "share_percent": "40.00",
                "amount_minor": 2000000,
            },
            {"code": "M2", "description": "Build", "share_percent": "60", "amount_minor": 3000000},
        ],
    }
    return {**body, **change}


def test_contracts_are_listed_and_read_with_their_milestones(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    page = api(ctx, "emma.whitfield", "GET", "/contracts", company_id=ctx["company"])
    assert page["total"] == 1
    (summary,) = page["items"]
    assert "milestones" not in summary
    assert (summary["milestones_count"], summary["milestones_linked_count"]) == (3, 1)
    detail = api(ctx, "emma.whitfield", "GET", f"/contracts/{summary['id']}")
    assert detail["allowed_actions"] == []  # read-only role: no link action
    manager = api(ctx, "hannah.doyle", "GET", f"/contracts/{summary['id']}")
    assert manager["allowed_actions"] == ["link_invoice"]  # two milestones are still unlinked
    assert (
        api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"], limit=1)["total"]
        == 1
    )
    for user, status in (
        ("sophie.hartley", 403),
        ("julia.neumann", 404),
        ("samuel.fenwick", 200),
        ("richard.ashworth", 200),
        ("michael.brennan", 200),
    ):
        assert call(ctx, user, "GET", "/contracts", company_id=ctx["company"]).status_code == status
        got = call(ctx, user, "GET", f"/contracts/{summary['id']}")
        assert got.status_code == status, user
    expect(ctx, "emma.whitfield", "GET", "/contracts/99999", 404, "not_found")


def test_a_functional_currency_contract_has_signing_rate_1_and_no_fx(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "hannah.doyle", "POST", "/contracts", functional_contract_body(ctx), 201)
    assert created["signing_rate"] == "1.0000" and created["status"] == "active"
    assert [m["share_percent"] for m in created["milestones"]] == ["40.00", "60.00"]
    assert created["milestones_count"] == 2 and created["milestones_linked_count"] == 0
    assert created["created_by"]["id"] == d5_ledger_env.user_ids["hannah.doyle"]
    summary = api(
        ctx, "richard.ashworth", "GET", f"/contracts/{created['id']}/fx-summary", as_at=AS_AT
    )
    figures = {k: v for k, v in summary.items() if k.endswith("_minor")}
    assert summary["closing_rate"] == "1.0000" and summary["functional_currency"] == "GBP"
    assert figures["realised_fx_minor"] == 0 and figures["unrealised_fx_on_debtor_minor"] == 0
    assert figures["fx_movement_on_unbilled_exposure_since_signing_not_posted_minor"] == 0
    with d5_ledger_env.session() as db:
        actions = [a for a in db.scalars(select(AuditLog.action)) if a.startswith("contract.")]
    assert actions.count("contract.created") == 2 and "contract.milestone_linked" in actions


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"contract_number": "CT-UK-2026-007"}, 409, "duplicate_contract_number"),
        ({"contract_number": "CT-EU-2026-001"}, 422, "contract_number_company_mismatch"),
        ({"contract_number": "CONTRACT-1"}, 422, "invalid_contract_number"),
        ({"project_id": None}, 422, "unknown_project"),
        ({"project_id": 99999}, 422, "unknown_project"),
        ({"customer_id": 99999}, 422, "unknown_customer"),
        ({"currency_code": "XXX"}, 422, "unknown_currency"),
        ({"currency_code": "EUR", "signed_on": "2026-10-01"}, 422, "rate_not_found"),
        ({"contract_value_minor": 6000000}, 422, "milestone_amounts_invalid"),
        (
            {
                "milestones": [
                    {
                        "code": "M1",
                        "description": "all",
                        "share_percent": "90",
                        "amount_minor": 5000000,
                    }
                ]
            },
            422,
            "milestone_shares_invalid",
        ),
        (
            {
                "milestones": [
                    {
                        "code": "M1",
                        "description": "a",
                        "share_percent": "50",
                        "amount_minor": 2500000,
                    },
                    {
                        "code": "M1",
                        "description": "b",
                        "share_percent": "50",
                        "amount_minor": 2500000,
                    },
                ]
            },
            422,
            "milestone_code_duplicate",
        ),
    ],
)
def test_contract_registration_rules(d5_ledger_env, change, status, code):
    ctx = new_ctx(d5_ledger_env)
    expect(
        ctx,
        "hannah.doyle",
        "POST",
        "/contracts",
        status,
        code,
        functional_contract_body(ctx, **change),
    )
    assert api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"])["total"] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"milestones": []},
        {"contract_value_minor": 0},
        {"contract_value_minor": "5000000"},
        {"contract_value_minor": 1.5},
        {"signed_on": "2026-10-01T00:00:00"},
        {"title": ""},
        {"title": "x" * 201},
        {"company_id": 0},
        {"customer_id": "x"},
        {"extra": 1},
        {
            "milestones": [
                {"code": "M1", "description": "d", "share_percent": "40.123", "amount_minor": 5}
            ]
        },
        {
            "milestones": [
                {"code": "M1", "description": "d", "share_percent": 40, "amount_minor": 5}
            ]
        },
        {
            "milestones": [
                {"code": "M1", "description": "d", "share_percent": "40", "amount_minor": -5}
            ]
        },
    ],
)
def test_contract_registration_refuses_malformed_input(d5_ledger_env, change):
    ctx = new_ctx(d5_ledger_env)
    response = call(
        ctx, "hannah.doyle", "POST", "/contracts", functional_contract_body(ctx, **change)
    )
    assert response.status_code == 422
    assert api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"])["total"] == 1


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("samuel.fenwick", 403),
        ("michael.brennan", 403),
        ("julia.neumann", 404),
    ],
)
def test_only_contract_managers_register_contracts(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    expect(
        ctx,
        user,
        "POST",
        "/contracts",
        status,
        "not_found" if status == 404 else "forbidden",
        functional_contract_body(ctx),
    )
    assert api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"])["total"] == 1


def invoice_for(
    ctx, amount: int, *, approve=True, customer="CUS-UK-THAMES", date="2026-10-09"
) -> dict:
    body = {
        "company_id": ctx["company"],
        "customer_code": customer,
        "invoice_date": date,
        "retention_rate": "0",
        "project_code": "TIU",
        "lines": [{"description": "milestone", "project_code": "TIU", "amount_minor": amount}],
    }
    invoice = api(ctx, "emma.whitfield", "POST", "/customer-invoices", body, 201)
    if approve:
        api(ctx, "emma.whitfield", "POST", f"/customer-invoices/{invoice['id']}/submit")
        invoice = api(ctx, "james.holloway", "POST", f"/customer-invoices/{invoice['id']}/approve")
    return invoice


def test_linking_an_invoice_to_a_milestone_follows_the_rules(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    halves = [
        {"code": "M1", "description": "Design", "share_percent": "50", "amount_minor": 2500000},
        {"code": "M2", "description": "Build", "share_percent": "50", "amount_minor": 2500000},
    ]
    contract = api(
        ctx,
        "hannah.doyle",
        "POST",
        "/contracts",
        functional_contract_body(ctx, milestones=halves),
        201,
    )
    m1, m2 = contract["milestones"]
    link = f"/contracts/{contract['id']}/milestones/{{}}/link-invoice"
    right, wrong_amount = (
        invoice_for(ctx, m1["amount_minor"]),
        invoice_for(ctx, m1["amount_minor"] + 1),
    )
    draft = invoice_for(ctx, m1["amount_minor"], approve=False)
    other_customer = invoice_for(ctx, m1["amount_minor"], customer="CUS-UK-HARBR")
    body = {"customer_invoice_id": right["id"]}
    expect(
        ctx,
        "hannah.doyle",
        "POST",
        link.format(m1["id"]),
        422,
        "amount_mismatch",
        {"customer_invoice_id": wrong_amount["id"]},
    )
    expect(
        ctx,
        "hannah.doyle",
        "POST",
        link.format(m1["id"]),
        422,
        "invoice_not_approved",
        {"customer_invoice_id": draft["id"]},
    )
    expect(
        ctx,
        "hannah.doyle",
        "POST",
        link.format(m1["id"]),
        422,
        "customer_mismatch",
        {"customer_invoice_id": other_customer["id"]},
    )
    expect(
        ctx,
        "hannah.doyle",
        "POST",
        link.format(m1["id"]),
        422,
        "unknown_invoice",
        {"customer_invoice_id": 99999},
    )
    expect(ctx, "hannah.doyle", "POST", link.format(99999), 404, "not_found", body)
    # the right invoice links; a milestone is linked once and an invoice to one milestone only
    linked = api(ctx, "hannah.doyle", "POST", link.format(m1["id"]), body)
    assert linked["milestones_linked_count"] == 1
    assert linked["milestones"][0]["customer_invoice"]["invoice_number"] == right["invoice_number"]
    assert linked["milestones"][0]["linked_by"]["id"] == d5_ledger_env.user_ids["hannah.doyle"]
    expect(
        ctx, "hannah.doyle", "POST", link.format(m1["id"]), 409, "milestone_already_linked", body
    )
    expect(ctx, "hannah.doyle", "POST", link.format(m2["id"]), 409, "invoice_already_linked", body)
    # a milestone of another contract is not found on this one
    other = api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"])["items"][-1]
    assert other["id"] != contract["id"]
    for user, status in (("emma.whitfield", 403), ("samuel.fenwick", 403), ("julia.neumann", 404)):
        assert call(ctx, user, "POST", link.format(m2["id"]), body).status_code == status, user
    for junk in (
        {},
        {"customer_invoice_id": 0},
        {"customer_invoice_id": "1"},
        {"x": 1},
        {"customer_invoice_id": 10**30},
    ):
        assert call(ctx, "hannah.doyle", "POST", link.format(m2["id"]), junk).status_code == 422
    # M2's link is still open for a manager; the contract stays active
    assert api(ctx, "hannah.doyle", "GET", f"/contracts/{contract['id']}")["allowed_actions"] == [
        "link_invoice"
    ]


def test_contract_fx_summary_is_gated_on_contracts_read_and_needs_a_rate_for_the_date(
    d5_ledger_env,
):
    ctx = new_ctx(d5_ledger_env)
    contract_id = api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"])["items"][
        0
    ]["id"]
    path = f"/contracts/{contract_id}/fx-summary"
    for user, status in (
        ("hannah.doyle", 200),
        ("emma.whitfield", 200),
        ("richard.ashworth", 200),
        ("samuel.fenwick", 200),
        ("sophie.hartley", 403),
        ("julia.neumann", 404),
    ):
        assert call(ctx, user, "GET", path, as_at=AS_AT).status_code == status, user
    expect(ctx, "richard.ashworth", "GET", path, 422, "rate_not_found", as_at="2026-11-02")
    for params in ({}, {"as_at": "x"}, {"as_at": "2026-13-01"}, {"as_at": "1900-01-01"}):
        assert call(ctx, "richard.ashworth", "GET", path, **params).status_code == 422
    expect(
        ctx, "richard.ashworth", "GET", "/contracts/99999/fx-summary", 404, "not_found", as_at=AS_AT
    )
    # before the invoice date nothing is invoiced yet
    early = api(ctx, "richard.ashworth", "GET", path, as_at=K["inputs"]["m1_invoice"]["gl_date"])
    assert early["contract_id"] == contract_id


# =============================================================================================
# FX transactions
# =============================================================================================


def tx_body(ctx, **change) -> dict:
    """Sell GBP from the operating account, buy EUR into the EUR account."""
    banks = bank_ids(ctx)
    body = {
        "company_id": ctx["company"],
        "trade_date": AS_AT,
        "sell_bank_account_id": banks["BA-UK-GBP-01"],
        "sell_amount_minor": 100000,
        "buy_bank_account_id": banks["BA-UK-EUR-01"],
        "buy_amount_minor": 114000,
        "reference": "Test conversion",
    }
    return {**body, **change}


def test_an_fx_transaction_is_prepared_then_approved_by_someone_else(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "harriet.lowe", "POST", "/fx-transactions", tx_body(ctx), 201)
    assert created["status"] == "pending_approval" and created["journal"] is None
    assert created["transaction_number"] == "FXT-UK-2026-0001"
    assert (
        created["sell_bank_account"]["code"] == "BA-UK-GBP-01" and created["buy_currency"] == "EUR"
    )
    assert (created["sell_rate"], created["buy_rate"]) == ("1.0000", E["inputs"]["closing_rate"])
    assert created["allowed_actions"] == [] and created["posted_at"] is None
    # the planned journal: Dr buy bank, Cr sell bank, and the realised FX to 7100 when there is one
    lines = created["journal_lines"]
    assert [(line["account_code"], line["side"]) for line in lines[:2]] == [
        ("1020", "Dr"),
        ("1010", "Cr"),
    ]
    assert created["total_debit_minor"] == created["total_credit_minor"] > 0
    assert created["realised_fx_direction"] in ("gain", "loss", "none")
    if created["realised_fx_minor"]:
        assert (
            lines[2]["account_code"] == "7100"
            and lines[2]["rate" if False else "exchange_rate"] == "1.0000"
        )
    approver = api(ctx, "richard.ashworth", "GET", f"/fx-transactions/{created['id']}")
    assert approver["allowed_actions"] == ["approve", "reject"]
    # the preparer is refused as segregation of duties; the FM may prepare but not approve
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        f"/fx-transactions/{created['id']}/approve",
        403,
        "segregation_of_duties",
    )
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        f"/fx-transactions/{created['id']}/reject",
        403,
        "segregation_of_duties",
        {"reason": "withdrawn"},
    )
    expect(
        ctx, "james.holloway", "POST", f"/fx-transactions/{created['id']}/approve", 403, "forbidden"
    )
    queue = api(ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"])
    (item,) = [i for i in queue["items"] if i["type"] == "fx_transaction"]
    assert (item["id"], item["number"], item["currency_code"], item["amount_minor"]) == (
        created["id"],
        created["transaction_number"],
        "GBP",
        100000,
    )
    assert item["counterparty"] == "GBP to EUR" and item["action"] == "approve"
    harriet_queue = api(ctx, "harriet.lowe", "GET", "/approvals", company_id=ctx["company"])
    assert not [i for i in harriet_queue["items"] if i["type"] == "fx_transaction"]

    posted = api(ctx, "richard.ashworth", "POST", f"/fx-transactions/{created['id']}/approve")
    assert posted["status"] == "posted" and posted["posted_at"] and posted["allowed_actions"] == []
    assert posted["journal"]["journal_number"].startswith("FX-UK-2026-10-")
    assert posted["approved_by"]["id"] == d5_ledger_env.user_ids["richard.ashworth"]
    assert posted["journal_lines"] == created["journal_lines"]  # posted as planned
    journal = api(ctx, "richard.ashworth", "GET", f"/journals/{posted['journal']['id']}")
    assert journal["source"] == "fx_conversion" and journal["status"] == "posted"
    assert journal["total_debit_minor"] == posted["total_debit_minor"]
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-transactions/{created['id']}/approve",
        409,
        "invalid_status",
    )
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-transactions/{created['id']}/reject",
        409,
        "invalid_status",
        {"reason": "too late now"},
    )
    # the realised-FX register traces its 7100 line to the transaction (when there is one)
    register = api(
        ctx,
        "richard.ashworth",
        "GET",
        "/fx-realised",
        company_id=ctx["company"],
        date_from="2026-10-01",
        date_to=AS_AT,
    )
    rows = [r for r in register["rows"] if r["settlement_kind"] == "fx_transaction"]
    assert [r["settlement_number"] for r in rows] == (
        [created["transaction_number"]] if created["realised_fx_minor"] else []
    )
    assert register["agrees"]
    with d5_ledger_env.session() as db:
        actions = set(
            db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "fx_transaction"))
        )
    assert actions == {
        "fx_transaction.prepared",
        "fx_transaction.approved",
        "fx_transaction.posted",
    }


def test_a_same_currency_transfer_has_equal_amounts_and_no_realised_fx(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    banks = bank_ids(ctx)
    body = tx_body(ctx, buy_bank_account_id=banks["BA-UK-GBP-02"], buy_amount_minor=100000)
    created = api(ctx, "harriet.lowe", "POST", "/fx-transactions", body, 201)
    assert created["realised_fx_minor"] == 0 and created["realised_fx_direction"] == "none"
    assert [line["account_code"] for line in created["journal_lines"]] == ["1011", "1010"]
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-transactions",
        422,
        "transfer_amounts_differ",
        {**body, "buy_amount_minor": 99999},
    )


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"sell_amount_minor": 10**12}, 422, "insufficient_funds"),
        ({"trade_date": "2026-11-02"}, 422, "rate_not_found"),
        ({"trade_date": "2027-02-01"}, 409, "period_not_open"),
        ({"sell_bank_account_id": 99999}, 422, "unknown_bank_account"),
        ({"buy_bank_account_id": 99999}, 422, "unknown_bank_account"),
        ({"company_id": 99999}, 404, "not_found"),
    ],
)
def test_fx_transaction_rules_are_in_the_engine(d5_ledger_env, change, status, code):
    ctx = new_ctx(d5_ledger_env)
    expect(ctx, "harriet.lowe", "POST", "/fx-transactions", status, code, tx_body(ctx, **change))
    assert (
        api(ctx, "harriet.lowe", "GET", "/fx-transactions", company_id=ctx["company"])["total"] == 0
    )


def test_the_sell_and_buy_accounts_must_differ_and_belong_to_the_company(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    banks = bank_ids(ctx)
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-transactions",
        422,
        "same_bank_account",
        tx_body(ctx, buy_bank_account_id=banks["BA-UK-GBP-01"]),
    )
    foreign = bank_ids(ctx, ctx["mieg"])["BA-EU-EUR-01"]
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-transactions",
        422,
        "unknown_bank_account",
        tx_body(ctx, buy_bank_account_id=foreign),
    )


@pytest.mark.parametrize(
    "change",
    [
        {"sell_amount_minor": 0},
        {"sell_amount_minor": "100"},
        {"buy_amount_minor": -1},
        {"buy_amount_minor": 1.5},
        {"trade_date": "02/11/2026"},
        {"reference": "x" * 51},
        {"company_id": "x"},
        {"surplus": 1},
    ],
)
def test_fx_transactions_refuse_malformed_input(d5_ledger_env, change):
    ctx = new_ctx(d5_ledger_env)
    assert (
        call(ctx, "harriet.lowe", "POST", "/fx-transactions", tx_body(ctx, **change)).status_code
        == 422
    )
    assert (
        api(ctx, "harriet.lowe", "GET", "/fx-transactions", company_id=ctx["company"])["total"] == 0
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("samuel.fenwick", 403),
        ("alison.crowther", 403),
        ("julia.neumann", 404),
    ],
)
def test_only_treasury_preparers_prepare_fx_transactions(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    expect(
        ctx,
        user,
        "POST",
        "/fx-transactions",
        status,
        "not_found" if status == 404 else "forbidden",
        tx_body(ctx),
    )
    assert (
        api(ctx, "harriet.lowe", "GET", "/fx-transactions", company_id=ctx["company"])["total"] == 0
    )


def test_the_finance_manager_prepares_and_the_controller_rejects_with_a_reason(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "james.holloway", "POST", "/fx-transactions", tx_body(ctx), 201)
    path = f"/fx-transactions/{created['id']}"
    for reason in ("", "abcd", None, 7, "x" * 501):
        assert (
            call(ctx, "richard.ashworth", "POST", f"{path}/reject", {"reason": reason}).status_code
            == 422
        )
    expect(
        ctx, "richard.ashworth", "POST", f"{path}/reject", 422, "invalid_reason", {"reason": "four"}
    )
    rejected = api(
        ctx, "richard.ashworth", "POST", f"{path}/reject", {"reason": "Wrong amount entered."}
    )
    assert rejected["status"] == "rejected" and rejected["journal"] is None
    assert rejected["rejection_reason"] == "Wrong amount entered." and rejected["rejected_at"]
    assert rejected["rejected_by"]["id"] == d5_ledger_env.user_ids["richard.ashworth"]
    assert rejected["allowed_actions"] == []
    only = listing(
        ctx, "richard.ashworth", "/fx-transactions", company_id=ctx["company"], status="rejected"
    )
    assert [t["id"] for t in only["items"]] == [created["id"]]
    assert (
        listing(
            ctx, "richard.ashworth", "/fx-transactions", company_id=ctx["company"], status="posted"
        )["total"]
        == 0
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("richard.ashworth", 200),
        ("james.holloway", 200),
        ("samuel.fenwick", 200),
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("julia.neumann", 404),
    ],
)
def test_reading_fx_transactions_needs_fx_read(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "harriet.lowe", "POST", "/fx-transactions", tx_body(ctx), 201)
    assert (
        call(ctx, user, "GET", "/fx-transactions", company_id=ctx["company"]).status_code == status
    )
    assert call(ctx, user, "GET", f"/fx-transactions/{created['id']}").status_code == status
    if status != 200:  # whoever may not read it may not decide it either
        for step in ("approve", "reject"):
            got = call(
                ctx,
                user,
                "POST",
                f"/fx-transactions/{created['id']}/{step}",
                {"reason": "no thanks"},
            )
            assert got.status_code == status, (user, step)


def test_unknown_fx_transactions_and_bad_parameters_are_clean_errors(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    expect(ctx, "richard.ashworth", "GET", "/fx-transactions/99999", 404, "not_found")
    expect(ctx, "richard.ashworth", "POST", "/fx-transactions/99999/approve", 404, "not_found")
    for params in (
        {},
        {"company_id": 0},
        {"company_id": 1, "status": "x"},
        {"company_id": 1, "limit": 201},
    ):
        assert call(ctx, "richard.ashworth", "GET", "/fx-transactions", **params).status_code == 422


# =============================================================================================
# intercompany
# =============================================================================================


def ic_body(ctx, **change) -> dict:
    """MCUK lends GBP 1,000.00 to MIEG: from the GBP operating account to MIEG's GBP account."""
    body = {
        "from_company_id": ctx["company"],
        "to_company_id": ctx["mieg"],
        "transaction_date": "2026-10-30",
        "currency_code": "GBP",
        "amount_minor": 100000,
        "from_bank_account_id": bank_ids(ctx)["BA-UK-GBP-01"],
        "to_bank_account_id": bank_ids(ctx, ctx["mieg"])["BA-EU-GBP-01"],
        "description": "Working capital funding",
    }
    return {**body, **change}


def test_counterparty_accounts_are_the_active_bank_accounts_of_the_other_company(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    items = api(
        ctx,
        "harriet.lowe",
        "GET",
        "/intercompany-transactions/counterparty-accounts",
        company_id=ctx["mieg"],
    )["items"]
    assert [b["code"] for b in items] == sorted(b["code"] for b in items)
    assert {b["code"] for b in items} >= {"BA-EU-EUR-01", "BA-EU-GBP-01"}
    assert all(set(b) == {"id", "code", "name", "currency_code"} for b in items)
    # a lender of one company sees the accounts of the other (it need not be accessible)
    assert api(
        ctx,
        "stefan.kruger",
        "GET",
        "/intercompany-transactions/counterparty-accounts",
        company_id=ctx["company"],
    )["items"]
    for user in ("emma.whitfield", "sophie.hartley", "samuel.fenwick", "james.holloway"):
        expect(
            ctx,
            user,
            "GET",
            "/intercompany-transactions/counterparty-accounts",
            403,
            "forbidden",
            company_id=ctx["mieg"],
        )
    expect(
        ctx,
        "harriet.lowe",
        "GET",
        "/intercompany-transactions/counterparty-accounts",
        404,
        "not_found",
        company_id=99999,
    )
    assert (
        call(
            ctx, "harriet.lowe", "GET", "/intercompany-transactions/counterparty-accounts"
        ).status_code
        == 422
    )


def test_an_intercompany_transfer_posts_both_journals_on_approval_in_both_companies(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "harriet.lowe", "POST", "/intercompany-transactions", ic_body(ctx), 201)
    assert created["status"] == "pending_approval" and created["ic_number"] == "IC-2026-0001"
    assert created["agreement"] is None and created["posted_at"] is None
    lender, borrower = created["from_side"], created["to_side"]
    assert (lender["company"]["code"], borrower["company"]["code"]) == ("MCUK", "MIEG")
    assert lender["bank_account"]["code"] == "BA-UK-GBP-01" and lender["journal"] is None
    assert (lender["functional_currency"], borrower["functional_currency"]) == ("GBP", "EUR")
    assert lender["rate"] == "1.0000" and borrower["rate"] != "1.0000"
    assert lender["functional_amount_minor"] == created["amount_minor"]
    first, second = created["journals"]
    assert [line["account_code"] for line in first["lines"]] == ["1300", "1010"]
    assert [line["account_code"] for line in second["lines"]] == ["1010", "2300"]
    assert (
        first["total_debit_minor"]
        == first["total_credit_minor"]
        == lender["functional_amount_minor"]
    )
    assert (
        second["total_debit_minor"]
        == second["total_credit_minor"]
        == borrower["functional_amount_minor"]
    )
    assert all(line["reference"] == f"{created['ic_number']} MIEG" for line in first["lines"])
    path = f"/intercompany-transactions/{created['id']}"

    # visible to both companies, with the actions of the caller: nobody but both-company
    # approvers may decide
    by_borrower = api(ctx, "stefan.kruger", "GET", path)
    assert by_borrower["allowed_actions"] == []
    page = listing(ctx, "stefan.kruger", "/intercompany-transactions", company_id=ctx["mieg"])
    assert [r["id"] for r in page["items"]] == [created["id"]]
    page = listing(ctx, "harriet.lowe", "/intercompany-transactions", company_id=ctx["company"])
    assert [r["id"] for r in page["items"]] == [created["id"]]
    for user, actions in (
        ("nicholas.ashdown", ["approve", "reject"]),
        ("alison.crowther", []),
        ("matthias.richter", []),
        ("richard.ashworth", []),
        ("harriet.lowe", []),
    ):
        assert api(ctx, user, "GET", path)["allowed_actions"] == actions, user
    expect(ctx, "harriet.lowe", "POST", f"{path}/approve", 403, "segregation_of_duties")
    for user in ("alison.crowther", "matthias.richter", "richard.ashworth", "stefan.kruger"):
        expect(ctx, user, "POST", f"{path}/approve", 403, "forbidden")  # not in BOTH companies
    expect(ctx, "emma.whitfield", "POST", f"{path}/approve", 403, "forbidden")
    for user in ("nicholas.ashdown",):
        queue = api(ctx, user, "GET", "/approvals", company_id=ctx["company"])
        assert [i["type"] for i in queue["items"] if i["type"] == "intercompany_transaction"] == [
            "intercompany_transaction"
        ]
        queue = api(ctx, user, "GET", "/approvals", company_id=ctx["mieg"])
        (item,) = [i for i in queue["items"] if i["type"] == "intercompany_transaction"]
        assert (item["number"], item["counterparty"], item["currency_code"]) == (
            created["ic_number"],
            "MCUK to MIEG",
            "GBP",
        )
    for user in ("alison.crowther", "richard.ashworth", "harriet.lowe"):
        queue = api(ctx, user, "GET", "/approvals", company_id=ctx["company"])
        assert not [i for i in queue["items"] if i["type"] == "intercompany_transaction"], user

    posted = api(ctx, "nicholas.ashdown", "POST", f"{path}/approve")
    assert posted["status"] == "posted" and posted["posted_at"] and posted["allowed_actions"] == []
    assert posted["from_side"]["journal"]["journal_number"].startswith("IC-UK-2026-10-")
    assert posted["to_side"]["journal"]["journal_number"].startswith("IC-EU-2026-10-")
    assert posted["agreement"] == {
        "receivable_1300_minor": 100000,
        "payable_2300_minor": 100000,
        "difference_minor": 0,
        "agrees": True,
    }
    assert posted["journals"][0]["lines"] == first["lines"]  # posted as planned
    lender_journal = api(
        ctx, "richard.ashworth", "GET", f"/journals/{posted['from_side']['journal']['id']}"
    )
    assert lender_journal["source"] == "intercompany" and lender_journal["status"] == "posted"
    ledger_1300 = api(
        ctx, "richard.ashworth", "GET", "/ledger", company_id=ctx["company"], account_code="1300"
    )
    assert ledger_1300["closing_balance_minor"] == 100000
    ledger_2300 = api(
        ctx, "matthias.richter", "GET", "/ledger", company_id=ctx["mieg"], account_code="2300"
    )
    assert ledger_2300["closing_balance_minor"] == -posted["to_side"]["functional_amount_minor"]
    expect(ctx, "nicholas.ashdown", "POST", f"{path}/approve", 409, "invalid_status")
    with d5_ledger_env.session() as db:
        rows = list(
            db.scalars(select(AuditLog).where(AuditLog.entity_type == "intercompany_transaction"))
        )
    assert {r.action for r in rows} == {
        "intercompany_transaction.prepared",
        "intercompany_transaction.approved",
        "intercompany_transaction.posted",
    }
    assert {r.company_id for r in rows} == {
        ctx["company"],
        ctx["mieg"],
    }  # audited in both companies


def test_an_intercompany_record_can_be_rejected_by_a_both_company_approver(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "richard.ashworth", "POST", "/intercompany-transactions", ic_body(ctx), 201)
    path = f"/intercompany-transactions/{created['id']}"
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"{path}/reject",
        403,
        "segregation_of_duties",
        {"reason": "my own"},
    )
    expect(
        ctx, "alison.crowther", "POST", f"{path}/reject", 403, "forbidden", {"reason": "not hers"}
    )
    for reason in ("", "abcd", None, "x" * 501):
        assert (
            call(ctx, "nicholas.ashdown", "POST", f"{path}/reject", {"reason": reason}).status_code
            == 422
        )
    rejected = api(
        ctx, "nicholas.ashdown", "POST", f"{path}/reject", {"reason": "Funding not needed."}
    )
    assert (
        rejected["status"] == "rejected" and rejected["rejection_reason"] == "Funding not needed."
    )
    assert rejected["from_side"]["journal"] is None and rejected["agreement"] is None
    assert rejected["rejected_by"]["id"] == d5_ledger_env.user_ids["nicholas.ashdown"]
    expect(ctx, "nicholas.ashdown", "POST", f"{path}/approve", 409, "invalid_status")
    only = listing(
        ctx,
        "nicholas.ashdown",
        "/intercompany-transactions",
        company_id=ctx["company"],
        status="rejected",
    )
    assert [r["id"] for r in only["items"]] == [created["id"]]


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"to_company_id": 1}, 422, "same_company"),
        ({"to_company_id": 99999}, 404, "not_found"),
        ({"currency_code": "EUR"}, 422, "bank_currency_mismatch"),
        ({"currency_code": "XXX"}, 422, "unknown_currency"),
        ({"transaction_date": "2027-02-01"}, 409, "period_not_open"),
        ({"from_bank_account_id": 99999}, 422, "bank_account_company_mismatch"),
        ({"to_bank_account_id": 99999}, 422, "bank_account_company_mismatch"),
    ],
)
def test_intercompany_rules_are_in_the_engine(d5_ledger_env, change, status, code):
    ctx = new_ctx(d5_ledger_env)
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/intercompany-transactions",
        status,
        code,
        ic_body(ctx, **change),
    )
    assert (
        listing(ctx, "harriet.lowe", "/intercompany-transactions", company_id=ctx["company"])[
            "total"
        ]
        == 0
    )


def test_the_banks_must_belong_to_the_companies_named(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    mieg_bank = bank_ids(ctx, ctx["mieg"])["BA-EU-GBP-01"]
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/intercompany-transactions",
        422,
        "bank_account_company_mismatch",
        ic_body(ctx, from_bank_account_id=mieg_bank),
    )


@pytest.mark.parametrize(
    "change",
    [
        {"amount_minor": 0},
        {"amount_minor": "100"},
        {"amount_minor": 1.5},
        {"description": ""},
        {"description": "x" * 201},
        {"transaction_date": "2026-10-30T10:00"},
        {"currency_code": "gbp"},
        {"from_company_id": 0},
        {"surplus": True},
    ],
)
def test_intercompany_refuses_malformed_input(d5_ledger_env, change):
    ctx = new_ctx(d5_ledger_env)
    assert (
        call(
            ctx, "harriet.lowe", "POST", "/intercompany-transactions", ic_body(ctx, **change)
        ).status_code
        == 422
    )
    assert (
        listing(ctx, "harriet.lowe", "/intercompany-transactions", company_id=ctx["company"])[
            "total"
        ]
        == 0
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("emma.whitfield", 403),
        ("samuel.fenwick", 403),
        ("james.holloway", 403),
        ("alison.crowther", 403),
        ("stefan.kruger", 404),
        ("julia.neumann", 404),
    ],
)
def test_only_lender_side_preparers_prepare_intercompany_records(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    expect(
        ctx,
        user,
        "POST",
        "/intercompany-transactions",
        status,
        "not_found" if status == 404 else "forbidden",
        ic_body(ctx),
    )
    assert (
        listing(ctx, "harriet.lowe", "/intercompany-transactions", company_id=ctx["company"])[
            "total"
        ]
        == 0
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("richard.ashworth", 200),
        ("stefan.kruger", 200),
        ("samuel.fenwick", 200),
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("julia.neumann", 200),
    ],
)
def test_reading_intercompany_needs_fx_read_in_either_company(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "harriet.lowe", "POST", "/intercompany-transactions", ic_body(ctx), 201)
    # julia.neumann is an FM in MIEG: the borrower side may be read from the borrower's company
    got = call(ctx, user, "GET", f"/intercompany-transactions/{created['id']}")
    assert got.status_code == status, (user, got.text)
    own = ctx["company"] if user != "julia.neumann" and user != "stefan.kruger" else ctx["mieg"]
    assert (
        call(ctx, user, "GET", "/intercompany-transactions", company_id=own).status_code == status
    )
    other = ctx["mieg"] if own == ctx["company"] else ctx["company"]
    unrelated = call(ctx, user, "GET", "/intercompany-transactions", company_id=other)
    assert unrelated.status_code in (200, 403, 404)
    expect(ctx, "richard.ashworth", "GET", "/intercompany-transactions/99999", 404, "not_found")
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        "/intercompany-transactions/99999/approve",
        404,
        "not_found",
    )


def test_an_intercompany_record_of_two_other_companies_is_not_found(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "harriet.lowe", "POST", "/intercompany-transactions", ic_body(ctx), 201)
    # MPME's treasury analyst holds fx.read only in MPME: both companies of the record are not hers
    for method, suffix, body in (
        ("GET", "", None),
        ("POST", "/approve", None),
        ("POST", "/reject", {"reason": "not mine"}),
    ):
        got = call(
            ctx,
            "mariam.alhashimi",
            method,
            f"/intercompany-transactions/{created['id']}{suffix}",
            body,
        )
        assert got.status_code == 404 and code_of(got) == "not_found", suffix


# =============================================================================================
# cash position and liquidity
# =============================================================================================


def test_the_cash_position_of_a_company_lists_each_bank_account(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    position = api(
        ctx,
        "harriet.lowe",
        "GET",
        "/treasury/cash-position",
        company_id=ctx["company"],
        as_at=AS_AT,
    )
    assert position["scope"] == "company" and position["as_at"] == AS_AT
    assert position["group_currency"] == "GBP" and position["group_total_minor"] is None
    (mcuk,) = position["companies"]
    assert mcuk["company"]["code"] == "MCUK" and mcuk["rate_to_group"] is None
    accounts = {a["bank_account"]["code"]: a for a in mcuk["accounts"]}
    e1 = next(
        i for i in E["inputs"]["open_foreign_currency_monetary_balances"] if i["item"] == "E1"
    )
    eur = accounts[e1["counterparty"]]
    assert (
        eur["balance_minor"] == e1["eur_balance_minor"]
        and eur["carrying_minor"] == e1["gbp_carrying_minor"]
    )
    assert eur["bank_account"]["gl_account_code"] == e1["account"]
    assert eur["bank_account"]["currency_code"] == "EUR"
    assert mcuk["total_functional_minor"] == sum(a["carrying_minor"] for a in mcuk["accounts"])
    assert mcuk["total_group_minor"] == mcuk["total_functional_minor"]  # GBP is the group currency
    gbp = accounts["BA-UK-GBP-01"]
    assert gbp["latest_statement_closing_minor"] is None  # no statement imported in this world
    assert gbp["last_reconciled_period_end"] is None and gbp["latest_statement_date"] is None


def test_the_group_cash_position_lists_only_companies_where_the_caller_holds_fx_read(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    group = api(ctx, "harriet.lowe", "GET", "/treasury/cash-position", as_at=AS_AT)
    assert group["scope"] == "group"
    assert [c["company"]["code"] for c in group["companies"]] == ["MCUK", "MIEG", "MPME"]
    assert group["missing_rates"] == []
    assert group["group_total_minor"] == sum(c["total_group_minor"] for c in group["companies"])
    mieg = next(c for c in group["companies"] if c["company"]["code"] == "MIEG")
    assert mieg["functional_currency"] == "EUR" and mieg["total_functional_minor"] == 0
    # one company's user sees one company; a user with no fx.read sees an empty group
    assert [
        c["company"]["code"]
        for c in api(ctx, "richard.ashworth", "GET", "/treasury/cash-position", as_at=AS_AT)[
            "companies"
        ]
    ] == ["MCUK"]
    nobody = api(ctx, "emma.whitfield", "GET", "/treasury/cash-position", as_at=AS_AT)
    assert nobody["companies"] == [] and nobody["group_total_minor"] is None
    expect(
        ctx,
        "emma.whitfield",
        "GET",
        "/treasury/cash-position",
        403,
        "forbidden",
        company_id=ctx["company"],
        as_at=AS_AT,
    )
    expect(
        ctx,
        "julia.neumann",
        "GET",
        "/treasury/cash-position",
        404,
        "not_found",
        company_id=ctx["company"],
        as_at=AS_AT,
    )
    for params in (
        {},
        {"as_at": "x"},
        {"as_at": AS_AT, "company_id": 0},
        {"as_at": AS_AT, "company_id": "a"},
    ):
        assert (
            call(ctx, "harriet.lowe", "GET", "/treasury/cash-position", **params).status_code == 422
        )


def test_the_group_total_is_withheld_and_the_missing_pair_named_when_a_rate_is_missing(
    d5_ledger_env,
):
    ctx = new_ctx(d5_ledger_env)
    created = api(ctx, "harriet.lowe", "POST", "/intercompany-transactions", ic_body(ctx), 201)
    api(ctx, "nicholas.ashdown", "POST", f"/intercompany-transactions/{created['id']}/approve")
    group = api(ctx, "harriet.lowe", "GET", "/treasury/cash-position", as_at="2026-11-02")
    assert group["missing_rates"] == ["EURGBP on 2026-11-02"] and group["group_total_minor"] is None
    mieg = next(c for c in group["companies"] if c["company"]["code"] == "MIEG")
    assert mieg["rate_to_group"] is None and mieg["total_group_minor"] is None
    assert mieg["total_functional_minor"] > 0  # its own currency is always shown
    # on a date with a rate the group total exists
    dated = api(ctx, "harriet.lowe", "GET", "/treasury/cash-position", as_at=AS_AT)
    assert dated["missing_rates"] == [] and dated["group_total_minor"] is not None


def test_the_liquidity_forecast_buckets_open_receivables_and_payables(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    forecast = api(
        ctx,
        "james.holloway",
        "GET",
        "/treasury/liquidity-forecast",
        company_id=ctx["company"],
        as_at=AS_AT,
    )
    assert forecast["weeks"] == 13 and forecast["as_at"] == AS_AT and forecast["assumptions"]
    assert forecast["functional_currency"] == "GBP"
    by_currency = {c["currency_code"]: c for c in forecast["currencies"]}
    assert forecast["currencies"][0]["currency_code"] == "GBP"  # the functional currency first
    eur = by_currency["EUR"]
    e1, e2, e3 = (
        next(
            i for i in E["inputs"]["open_foreign_currency_monetary_balances"] if i["item"] == label
        )
        for label in ("E1", "E2", "E3")
    )
    assert eur["opening_cash_minor"] == e1["eur_balance_minor"]
    assert [b["key"] for b in eur["buckets"]][:3] == ["overdue", "week_1", "week_2"]
    assert len(eur["buckets"]) == 14 and eur["buckets"][0]["start_date"] is None
    assert sum(b["receipts_minor"] for b in eur["buckets"]) == e2["eur_balance_minor"]
    assert sum(b["payments_minor"] for b in eur["buckets"]) == e3["eur_balance_minor"]
    running = eur["opening_cash_minor"]
    for bucket in eur["buckets"]:
        assert bucket["opening_minor"] == running
        running += bucket["receipts_minor"] - bucket["payments_minor"]
        assert bucket["closing_minor"] == running
    assert eur["closing_minor"] == running
    short = api(
        ctx,
        "james.holloway",
        "GET",
        "/treasury/liquidity-forecast",
        company_id=ctx["company"],
        as_at=AS_AT,
        weeks=2,
    )
    assert len(short["currencies"][0]["buckets"]) == 3 and short["weeks"] == 2


@pytest.mark.parametrize("weeks", [0, 27, -1, "x", 1.5])
def test_liquidity_weeks_are_bounded(d5_ledger_env, weeks):
    ctx = new_ctx(d5_ledger_env)
    got = call(
        ctx,
        "james.holloway",
        "GET",
        "/treasury/liquidity-forecast",
        company_id=ctx["company"],
        as_at=AS_AT,
        weeks=weeks,
    )
    assert got.status_code == 422


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("richard.ashworth", 200),
        ("samuel.fenwick", 200),
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("julia.neumann", 404),
    ],
)
def test_liquidity_needs_fx_read_in_the_company(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    got = call(
        ctx, user, "GET", "/treasury/liquidity-forecast", company_id=ctx["company"], as_at=AS_AT
    )
    assert got.status_code == status
    for params in ({"as_at": AS_AT}, {"company_id": ctx["company"]}):
        assert call(ctx, user, "GET", "/treasury/liquidity-forecast", **params).status_code == 422


# =============================================================================================
# settlement bank accounts
# =============================================================================================


def settlement(ctx, user, kind, *currencies, company=None):
    params = {"company_id": company or ctx["company"], "kind": kind}
    if currencies:
        params["currency"] = list(currencies)
    return call(ctx, user, "GET", "/settlement-bank-accounts", **params)


def test_settlement_choices_follow_the_kind_the_currency_and_the_default(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    everything = settlement(ctx, "sophie.hartley", "ap_payment").json()["items"]
    assert [b["code"] for b in everything] == sorted(b["code"] for b in everything)
    assert {b["code"] for b in everything} == {
        "BA-UK-GBP-01",
        "BA-UK-GBP-02",
        "BA-UK-GBP-03",
        "BA-UK-EUR-01",
        "BA-UK-USD-01",
    }
    assert [b["code"] for b in everything if b["is_default"]] == ["BA-UK-GBP-01"]
    assert next(b for b in everything if b["code"] == "BA-UK-EUR-01")["gl_account_code"] == "1020"
    eur = settlement(ctx, "emma.whitfield", "ar_receipt", "EUR").json()["items"]
    assert {b["currency_code"] for b in eur} == {"GBP", "EUR"}  # the functional currency and EUR
    union = settlement(ctx, "emma.whitfield", "ar_receipt", "EUR", "USD").json()["items"]
    assert {b["currency_code"] for b in union} == {"GBP", "EUR", "USD"}
    functional_only = settlement(ctx, "emma.whitfield", "ar_receipt", "GBP").json()["items"]
    assert {b["currency_code"] for b in functional_only} == {"GBP"}
    mieg = settlement(ctx, "anna.becker", "ap_payment", company=ctx["mieg"]).json()["items"]
    assert [b["code"] for b in mieg if b["is_default"]] == ["BA-EU-EUR-01"]


def test_settlement_choices_hold_a_deactivated_account_back(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    from app.models import BankAccount

    with d5_ledger_env.session() as db:
        row = db.scalars(select(BankAccount).where(BankAccount.code == "BA-UK-USD-01")).one()
        row.is_active = False
        db.commit()
    codes = {b["code"] for b in settlement(ctx, "sophie.hartley", "ap_payment").json()["items"]}
    assert "BA-UK-USD-01" not in codes and "BA-UK-EUR-01" in codes


@pytest.mark.parametrize(
    ("user", "kind", "status"),
    [
        ("sophie.hartley", "ap_payment", 200),
        ("emma.whitfield", "ar_receipt", 200),
        ("emma.whitfield", "ap_payment", 403),  # an AR officer may not prepare payment batches
        ("sophie.hartley", "ar_receipt", 403),  # an AP officer may not record receipts
        ("samuel.fenwick", "ap_payment", 403),
        ("richard.ashworth", "ap_payment", 403),  # the controller approves; she does not prepare
        ("richard.ashworth", "ar_receipt", 403),
        ("julia.neumann", "ap_payment", 404),
        ("anna.becker", "ap_payment", 404),
    ],
)
def test_settlement_choices_need_the_ap_or_ar_permission_in_the_company(
    d5_ledger_env, user, kind, status
):
    ctx = new_ctx(d5_ledger_env)
    got = settlement(ctx, user, kind)
    assert got.status_code == status, got.text
    if status != 200:
        assert code_of(got) == ("not_found" if status == 404 else "forbidden")


def test_settlement_choices_validate_their_parameters(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    for params in (
        {},
        {"company_id": ctx["company"]},
        {"kind": "ap_payment"},
        {"company_id": ctx["company"], "kind": "refund"},
        {"company_id": ctx["company"], "kind": "ap_payment", "currency": "eur"},
        {"company_id": ctx["company"], "kind": "ap_payment", "currency": "EURO"},
        {"company_id": 0, "kind": "ap_payment"},
    ):
        assert (
            call(ctx, "sophie.hartley", "GET", "/settlement-bank-accounts", **params).status_code
            == 422
        )
    many = {"company_id": ctx["company"], "kind": "ap_payment", "currency": ["EUR"] * 11}
    assert (
        call(ctx, "sophie.hartley", "GET", "/settlement-bank-accounts", **many).status_code == 422
    )


def test_bar_walk_helper_modules_are_in_step_with_the_tests():
    # the bar's bank account choice comes from the YAML, not from this file
    assert bar_journeys.K["inputs"]["receipt"]["bank_account"] == "BA-UK-EUR-01"
