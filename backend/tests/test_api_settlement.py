"""Day 5 API: the bank account of payment batches and receipts, and the carrying amount of AP and AR
documents.

Payment batches and receipts choose a bank account (`bank_account_id`; a Day 3 GL code is still
accepted for batches); responses carry the bank account's own code, its GL code, name and
currency. Invoices carry their carrying amount, revaluation adjustment, carrying rate and last
posted revaluation. Figures from the bar are read from the YAML.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import E, H, api, call, dimension, journals_of
from sqlalchemy import select

from app.models import BankAccount

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d5_proposed_template = api_factories.d5_proposed_template
d5_ledger_env = api_factories.d5_ledger_env
d5_proposed_env = api_factories.d5_proposed_env

PAY_DATE = E["inputs"]["revaluation_date"]
BAYERN = dimension(journals_of(H)["BF-J1"], "supplier")
E_ITEMS = {i["item"]: i for i in E["inputs"]["open_foreign_currency_monetary_balances"]}


def code_of(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else detail


def new_ctx(env) -> dict:
    return api_factories.d4_context(env)


def banks(ctx) -> dict[str, dict]:
    items = api(
        ctx,
        "sophie.hartley",
        "GET",
        "/settlement-bank-accounts",
        company_id=ctx["company"],
        kind="ap_payment",
    )["items"]
    return {b["code"]: b for b in items}


def bayern_invoice_id(ctx) -> int:
    page = api(
        ctx,
        "sophie.hartley",
        "GET",
        "/supplier-invoices",
        company_id=ctx["company"],
        counterparty_code=BAYERN,
    )
    return page["items"][0]["id"]


def batch_body(ctx, invoice_ids, party=BAYERN, **change) -> dict:
    body = {
        "company_id": ctx["company"],
        "payment_date": PAY_DATE,
        "payments": [{"counterparty_code": party, "invoice_ids": invoice_ids}],
    }
    return {**body, **change}


def gbp_invoice(ctx, number: str, amount: int = 100000) -> int:
    """An approved GBP invoice of Kestrel Scaffolding."""
    invoice = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        {
            "company_id": ctx["company"],
            "counterparty_code": "SUP-UK-KESTR",
            "supplier_invoice_number": number,
            "invoice_date": "2026-10-05",
            "lines": [
                {
                    "description": "supply",
                    "account_code": "5100",
                    "project_code": "LCT",
                    "amount_minor": amount,
                }
            ],
        },
        201,
    )
    api(ctx, "sophie.hartley", "POST", f"/supplier-invoices/{invoice['id']}/submit")
    api(ctx, "james.holloway", "POST", f"/supplier-invoices/{invoice['id']}/approve")
    return invoice["id"]


# --- payment batches: the bank account --------------------------------------------------------


def test_a_batch_without_a_bank_account_uses_the_default_and_shows_its_fields(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    invoice_id = gbp_invoice(ctx, "SET-1")
    body = batch_body(ctx, [invoice_id], party="SUP-UK-KESTR")
    batch = api(ctx, "sophie.hartley", "POST", "/payment-batches", body, 201)
    default = banks(ctx)["BA-UK-GBP-01"]
    assert default["is_default"]
    assert batch["bank_account_id"] == default["id"]
    assert batch["bank_account_code"] == "BA-UK-GBP-01"  # the bank account, not the GL code
    assert batch["bank_gl_account_code"] == "1010"
    assert batch["bank_account_name"] == default["name"] and batch["bank_account_currency"] == "GBP"
    listed = api(ctx, "sophie.hartley", "GET", "/payment-batches", company_id=ctx["company"])
    row = next(b for b in listed["items"] if b["id"] == batch["id"])
    for key in (
        "bank_account_id",
        "bank_account_code",
        "bank_gl_account_code",
        "bank_account_name",
        "bank_account_currency",
    ):
        assert row[key] == batch[key]
    detail = api(ctx, "sophie.hartley", "GET", f"/payment-batches/{batch['id']}")
    assert detail["bank_account_code"] == "BA-UK-GBP-01"


def test_a_day_3_gl_code_still_names_the_account_and_the_id_wins(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    choices = banks(ctx)
    first = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/payment-batches",
        batch_body(
            ctx, [gbp_invoice(ctx, "SET-2")], party="SUP-UK-KESTR", bank_account_code="1010"
        ),
        201,
    )
    assert first["bank_account_code"] == "BA-UK-GBP-01"
    payroll = choices["BA-UK-GBP-02"]
    second = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/payment-batches",
        batch_body(
            ctx,
            [gbp_invoice(ctx, "SET-3")],
            party="SUP-UK-KESTR",
            bank_account_id=payroll["id"],
            bank_account_code=payroll["gl_account_code"],
        ),
        201,
    )
    assert (second["bank_account_code"], second["bank_gl_account_code"]) == ("BA-UK-GBP-02", "1011")
    # naming both, they must agree
    response = call(
        ctx,
        "sophie.hartley",
        "POST",
        "/payment-batches",
        batch_body(
            ctx,
            [gbp_invoice(ctx, "SET-4")],
            party="SUP-UK-KESTR",
            bank_account_id=payroll["id"],
            bank_account_code="1010",
        ),
    )
    assert response.status_code == 422 and code_of(response) == "unknown_bank_account"


def test_a_batch_may_not_pay_from_an_unusable_bank_account(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    choices = banks(ctx)
    batches_before = api(
        ctx, "sophie.hartley", "GET", "/payment-batches", company_id=ctx["company"]
    )["total"]
    invoice_id = gbp_invoice(ctx, "SET-5")
    body = batch_body(ctx, [invoice_id], party="SUP-UK-KESTR")
    other_company = api(
        ctx,
        "harriet.lowe",
        "GET",
        "/intercompany-transactions/counterparty-accounts",
        company_id=d5_ledger_env.company_ids["MIEG"],
    )["items"]
    cases = [
        (choices["BA-UK-USD-01"]["id"], "bank_currency_mismatch"),  # a GBP batch from USD
        (choices["BA-UK-EUR-01"]["id"], "bank_currency_mismatch"),
        (99999, "unknown_bank_account"),
        (other_company[0]["id"], "unknown_bank_account"),  # another company's account
    ]
    for bank_id, code in cases:
        response = call(
            ctx, "sophie.hartley", "POST", "/payment-batches", {**body, "bank_account_id": bank_id}
        )
        assert response.status_code == 422 and code_of(response) == code, (bank_id, response.text)
    with d5_ledger_env.session() as db:
        row = db.scalars(select(BankAccount).where(BankAccount.code == "BA-UK-GBP-03")).one()
        row.is_active = False
        db.commit()
    response = call(
        ctx,
        "sophie.hartley",
        "POST",
        "/payment-batches",
        {**body, "bank_account_id": choices["BA-UK-GBP-03"]["id"]},
    )
    assert response.status_code == 422 and code_of(response) == "unknown_bank_account"
    for junk in (0, -1, "1", 1.5, True, [1], {"a": 1}, 10**30):
        assert (
            call(
                ctx, "sophie.hartley", "POST", "/payment-batches", {**body, "bank_account_id": junk}
            ).status_code
            == 422
        )
    assert (
        call(
            ctx, "sophie.hartley", "POST", "/payment-batches", {**body, "bank_account_code": "10X0"}
        ).status_code
        == 422
    )
    listed = api(ctx, "sophie.hartley", "GET", "/payment-batches", company_id=ctx["company"])
    assert listed["total"] == batches_before  # none of the refusals created a batch


def test_a_euro_payment_from_the_euro_account_posts_a_euro_bank_line_at_the_carrying_amount(
    d5_ledger_env,
):
    ctx = new_ctx(d5_ledger_env)
    invoice_id = bayern_invoice_id(ctx)
    eur_bank = banks(ctx)["BA-UK-EUR-01"]
    proposal = api(
        ctx,
        "sophie.hartley",
        "GET",
        "/payment-batches/proposal",
        company_id=ctx["company"],
        payment_date=PAY_DATE,
        due_by="2026-12-31",
    )
    (document,) = proposal["payments"][0]["invoices"]
    assert document["carrying_rate"] == document["exchange_rate"]  # no revaluation yet
    batch = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/payment-batches",
        batch_body(ctx, [invoice_id], bank_account_id=eur_bank["id"]),
        201,
    )
    assert (batch["bank_account_code"], batch["bank_account_currency"]) == ("BA-UK-EUR-01", "EUR")
    assert batch["bank_gl_account_code"] == "1020"
    assert batch["payments"][0]["documents"][0]["carrying_rate"] == document["exchange_rate"]
    api(ctx, "sophie.hartley", "POST", f"/payment-batches/{batch['id']}/submit")
    api(ctx, "richard.ashworth", "POST", f"/payment-batches/{batch['id']}/approve")
    released = api(ctx, "harriet.lowe", "POST", f"/payment-batches/{batch['id']}/release")
    payment = released["payments"][0]
    journal = api(ctx, "richard.ashworth", "GET", f"/journals/{payment['journal']['id']}")
    bank_line = next(line for line in journal["lines"] if line["account"]["code"] == "1020")
    assert bank_line["side"] == "Cr" and bank_line["currency_code"] == "EUR"
    assert (
        bank_line["transaction_amount_minor"] == payment["amount_minor"]
    )  # EUR out of the EUR account
    assert bank_line["exchange_rate"] == payment["payment_rate"]
    assert payment["carrying_amount_minor"] == E_ITEMS["E3"]["gbp_carrying_minor"]
    invoice = api(ctx, "sophie.hartley", "GET", f"/supplier-invoices/{invoice_id}")
    assert invoice["payment_status"] == "paid"
    assert (
        invoice["balance"]["carrying_amount_minor"] == 0 and invoice["balance"]["open_minor"] == 0
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [("emma.whitfield", 403), ("richard.ashworth", 403), ("anna.becker", 404)],
)
def test_choosing_a_bank_account_still_needs_the_payment_prepare_permission(
    d5_ledger_env, user, status
):
    ctx = new_ctx(d5_ledger_env)
    eur_bank = banks(ctx)["BA-UK-EUR-01"]
    body = batch_body(ctx, [bayern_invoice_id(ctx)], bank_account_id=eur_bank["id"])
    response = call(ctx, user, "POST", "/payment-batches", body)
    assert response.status_code == status
    assert code_of(response) == ("not_found" if status == 404 else "forbidden")


# --- carrying amounts of AP documents ---------------------------------------------------------


def test_a_supplier_invoice_shows_its_carrying_amount_and_revaluation(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    invoice_id = bayern_invoice_id(ctx)
    balance = api(ctx, "sophie.hartley", "GET", f"/supplier-invoices/{invoice_id}")["balance"]
    e3 = E_ITEMS["E3"]
    assert balance["carrying_amount_minor"] == e3["gbp_carrying_minor"]
    assert balance["open_carrying_minor"] == e3["gbp_carrying_minor"]
    assert balance["revaluation_adjustment_minor"] == 0 and balance["last_revaluation"] is None
    assert (
        balance["carrying_rate"] == e3["invoice_date_rate"]
    )  # the document rate while none posted
    # E-J1 is proposed, not posted: it has not touched the ledger, so nothing changes
    after_proposal = api(ctx, "sophie.hartley", "GET", f"/supplier-invoices/{invoice_id}")[
        "balance"
    ]
    assert after_proposal == balance
    rid = api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])["items"][
        0
    ]["id"]
    api(ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/approve")
    posted = api(ctx, "sophie.hartley", "GET", f"/supplier-invoices/{invoice_id}")["balance"]
    figures = E["expected"]["figures"]
    assert posted["carrying_amount_minor"] == figures["e3_revalued_minor"]
    assert (
        posted["revaluation_adjustment_minor"] == figures["e3_unrealised_fx_minor"]
    )  # Cr growth: negative
    assert posted["carrying_rate"] == E["inputs"]["closing_rate"]
    last = posted["last_revaluation"]
    assert (last["revaluation_id"], last["closing_rate"]) == (rid, E["inputs"]["closing_rate"])
    assert last["revaluation_number"].startswith("FXR-UK-2026-10-")
    assert last["revaluation_date"] == E["inputs"]["revaluation_date"]
    assert last["adjustment_minor"] == figures["e3_unrealised_fx_minor"]
    # the proposal and the payment now clear the revalued carrying amount at the closing rate
    proposal = api(
        ctx,
        "sophie.hartley",
        "GET",
        "/payment-batches/proposal",
        company_id=ctx["company"],
        payment_date=PAY_DATE,
        due_by="2026-12-31",
    )
    (payment,) = proposal["payments"]
    assert payment["invoices"][0]["carrying_rate"] == E["inputs"]["closing_rate"]
    assert payment["carrying_minor"] == figures["e3_revalued_minor"]
    # realised FX is measured against that carrying amount: the exact-half rounding leaves nothing
    assert (
        payment["realised_fx_minor"] == payment["carrying_minor"] - payment["functional_paid_minor"]
    )
    batch = api(
        ctx, "sophie.hartley", "POST", "/payment-batches", batch_body(ctx, [invoice_id]), 201
    )
    api(ctx, "sophie.hartley", "POST", f"/payment-batches/{batch['id']}/submit")
    api(ctx, "richard.ashworth", "POST", f"/payment-batches/{batch['id']}/approve")
    released = api(ctx, "harriet.lowe", "POST", f"/payment-batches/{batch['id']}/release")
    assert released["payments"][0]["carrying_amount_minor"] == figures["e3_revalued_minor"]
    assert released["payments"][0]["realised_fx_minor"] == 0
    assert released["total_realised_fx_minor"] == 0


def test_a_functional_currency_invoice_carries_its_own_rate_and_no_revaluation(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    invoice_id = gbp_invoice(ctx, "SET-6", 250000)
    balance = api(ctx, "sophie.hartley", "GET", f"/supplier-invoices/{invoice_id}")["balance"]
    assert balance["carrying_amount_minor"] == balance["open_carrying_minor"] == 250000
    assert balance["carrying_rate"] == "1.0000" and balance["last_revaluation"] is None
    assert balance["revaluation_adjustment_minor"] == 0
    draft = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        {
            "company_id": ctx["company"],
            "counterparty_code": "SUP-UK-KESTR",
            "supplier_invoice_number": "SET-DRAFT",
            "invoice_date": "2026-10-05",
            "lines": [
                {
                    "description": "s",
                    "account_code": "5100",
                    "project_code": "LCT",
                    "amount_minor": 1000,
                }
            ],
        },
        201,
    )
    assert (
        draft["balance"]["carrying_amount_minor"] == 1000
        and draft["balance"]["last_revaluation"] is None
    )


# --- receipts: the bank account and the carrying amount of the invoice -----------------------


def kj_invoice(ctx) -> dict:
    page = api(
        ctx,
        "emma.whitfield",
        "GET",
        "/customer-invoices",
        company_id=ctx["company"],
        customer_code=bar_journeys.K["inputs"]["customer"]["code"],
    )
    return page["items"][0]


def receipt_body(ctx, invoice, amount, **change) -> dict:
    body = {
        "company_id": ctx["company"],
        "customer_code": bar_journeys.K["inputs"]["customer"]["code"],
        "receipt_date": PAY_DATE,
        "amount_minor": amount,
        "currency_code": "EUR",
        "payer_reference": "SET RECEIPT",
        "allocations": [{"invoice_id": invoice["id"], "amount_minor": amount}],
    }
    return {**body, **change}


def test_a_receipt_names_its_bank_account_and_defaults_to_the_operating_account(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    invoice = kj_invoice(ctx)
    eur_bank = banks(ctx)["BA-UK-EUR-01"]
    default = api(
        ctx, "emma.whitfield", "POST", "/customer-receipts", receipt_body(ctx, invoice, 100000), 201
    )
    assert (default["bank_account_code"], default["bank_gl_account_code"]) == (
        "BA-UK-GBP-01",
        "1010",
    )
    assert default["bank_account_currency"] == "GBP"  # EUR received into the GBP account: converted
    chosen = api(
        ctx,
        "emma.whitfield",
        "POST",
        "/customer-receipts",
        receipt_body(ctx, invoice, 100000, bank_account_id=eur_bank["id"]),
        201,
    )
    assert chosen["bank_account_id"] == eur_bank["id"]
    assert (chosen["bank_account_code"], chosen["bank_gl_account_code"]) == ("BA-UK-EUR-01", "1020")
    assert (
        chosen["bank_account_name"] == eur_bank["name"] and chosen["bank_account_currency"] == "EUR"
    )
    # editing a draft keeps the chosen account unless another is named
    kept = api(
        ctx,
        "emma.whitfield",
        "PUT",
        f"/customer-receipts/{chosen['id']}",
        receipt_body(ctx, invoice, 110000),
    )
    assert kept["bank_account_code"] == "BA-UK-EUR-01" and kept["amount_minor"] == 110000
    moved = api(
        ctx,
        "emma.whitfield",
        "PUT",
        f"/customer-receipts/{chosen['id']}",
        receipt_body(ctx, invoice, 110000, bank_account_id=banks(ctx)["BA-UK-GBP-02"]["id"]),
    )
    assert moved["bank_account_code"] == "BA-UK-GBP-02" and moved["bank_gl_account_code"] == "1011"
    listed = api(ctx, "emma.whitfield", "GET", "/customer-receipts", company_id=ctx["company"])
    assert {r["id"] for r in listed["items"]} >= {default["id"], chosen["id"]}


def test_a_receipt_may_not_use_an_unusable_bank_account(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    invoice = kj_invoice(ctx)
    choices = banks(ctx)
    receipts_before = api(
        ctx, "emma.whitfield", "GET", "/customer-receipts", company_id=ctx["company"]
    )["total"]
    mieg = api(
        ctx,
        "harriet.lowe",
        "GET",
        "/intercompany-transactions/counterparty-accounts",
        company_id=d5_ledger_env.company_ids["MIEG"],
    )["items"]
    for bank_id, code in (
        (choices["BA-UK-USD-01"]["id"], "bank_currency_mismatch"),
        (99999, "unknown_bank_account"),
        (mieg[0]["id"], "unknown_bank_account"),
    ):
        response = call(
            ctx,
            "emma.whitfield",
            "POST",
            "/customer-receipts",
            receipt_body(ctx, invoice, 100000, bank_account_id=bank_id),
        )
        assert response.status_code == 422 and code_of(response) == code, response.text
    for junk in (0, "1", 1.5, True, 10**30):
        assert (
            call(
                ctx,
                "emma.whitfield",
                "POST",
                "/customer-receipts",
                receipt_body(ctx, invoice, 100000, bank_account_id=junk),
            ).status_code
            == 422
        )
    assert (
        api(ctx, "emma.whitfield", "GET", "/customer-receipts", company_id=ctx["company"])["total"]
        == receipts_before
    )  # no refusal left a receipt behind


def test_a_receipt_after_the_revaluation_clears_the_revalued_carrying_amount(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    invoice = kj_invoice(ctx)
    figures = E["expected"]["figures"]
    rid = api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])["items"][
        0
    ]["id"]
    api(ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/approve")
    after = api(ctx, "emma.whitfield", "GET", f"/customer-invoices/{invoice['id']}")
    assert after["carrying_amount_minor"] == figures["e2_revalued_minor"]
    assert after["revaluation_adjustment_minor"] == figures["e2_unrealised_fx_minor"]
    assert after["carrying_rate"] == E["inputs"]["closing_rate"]
    assert after["last_revaluation"]["revaluation_id"] == rid
    assert after["outstanding_functional_minor"] == figures["e2_revalued_minor"]
    eur_bank = banks(ctx)["BA-UK-EUR-01"]
    receipt = api(
        ctx,
        "emma.whitfield",
        "POST",
        "/customer-receipts",
        receipt_body(ctx, after, after["outstanding_minor"], bank_account_id=eur_bank["id"]),
        201,
    )
    api(ctx, "emma.whitfield", "POST", f"/customer-receipts/{receipt['id']}/submit")
    done = api(ctx, "richard.ashworth", "POST", f"/customer-receipts/{receipt['id']}/approve")
    # the remaining EUR is received at the closing rate: the carrying amount is cleared exactly and
    # the realised FX is measured against it, not against the original invoice amount
    assert done["carrying_amount_minor"] == figures["e2_revalued_minor"]
    assert done["receipt_rate"] == E["inputs"]["closing_rate"]
    assert done["functional_amount_minor"] == figures["e2_revalued_minor"]
    assert done["realised_fx_minor"] == 0 and done["realised_fx_direction"] == "none"
    final = api(ctx, "emma.whitfield", "GET", f"/customer-invoices/{invoice['id']}")
    assert final["outstanding_minor"] == 0 and final["carrying_amount_minor"] == 0


def test_a_functional_currency_customer_invoice_carries_its_own_rate(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    created = api(
        ctx,
        "emma.whitfield",
        "POST",
        "/customer-invoices",
        {
            "company_id": ctx["company"],
            "customer_code": "CUS-UK-THAMES",
            "invoice_date": "2026-10-09",
            "retention_rate": "0",
            "project_code": "TIU",
            "lines": [{"description": "m", "project_code": "TIU", "amount_minor": 800000}],
        },
        201,
    )
    assert created["carrying_amount_minor"] == 0  # a draft has no balance yet
    api(ctx, "emma.whitfield", "POST", f"/customer-invoices/{created['id']}/submit")
    approved = api(ctx, "james.holloway", "POST", f"/customer-invoices/{created['id']}/approve")
    assert approved["carrying_amount_minor"] == approved["outstanding_functional_minor"] == 800000
    assert approved["carrying_rate"] == "1.0000" and approved["last_revaluation"] is None
    assert approved["revaluation_adjustment_minor"] == 0
