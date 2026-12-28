"""Day 5 P3: settlement with a chosen bank account and the carrying amount (AC3, AC4).

AP payment batches and AR receipts: bank account choice and its refusals, a foreign-currency bank
line, AR part settlement of a foreign invoice, the carrying amount with posted revaluations (a
proposed revaluation is ignored), the carrying rate, full settlement clearing the remainder
exactly, stale carrying amounts, AP credit notes. Posted revaluations are written directly
(`ap_world.post_revaluation_fixture`): the revaluation engine (P2) is not needed here.

Rates: the Day 3 world holds the bar's synthetic EURGBP rates; tests that need other dates insert
their own (marked manual). Bar journeys are in `test_d5_bar_k.py`.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import ap_world
import gl_world
import pytest
from ap_world import (
    add_bank_account,
    approved_invoice,
    full_batch,
    journal_lines,
    ledger_balance,
    post_revaluation_fixture,
)
from sqlalchemy import select
from test_ap_workflow import _approve_credit_note, _credit_note

from app.engines import ap as ap_engine
from app.engines.ar import (
    allocate_receipt,
    approve_customer_invoice,
    approve_receipt,
    calculate_debtor_ageing,
    calculate_outstanding_balance,
    create_customer,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
    update_receipt_draft,
)
from app.engines.errors import DocumentError
from app.models import (
    BankAccount,
    ChartOfAccount,
    Customer,
    ExchangeRate,
    JournalHeader,
    PaymentBatch,
    SupplierPayment,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

EMMA, JAMES, RICHARD = "emma.whitfield", "james.holloway", "richard.ashworth"
HARRIET, SOPHIE = "harriet.lowe", "sophie.hartley"
SUPPLIER = "SUP-DE-RHEIN"
CUSTOMER = "CUS-DE-EURO"


def refused(code: str, status: int | None = None):
    class _Check:
        def __enter__(self):
            return self

        def __exit__(self, kind, error, _tb):
            assert kind is DocumentError, f"expected DocumentError {code}, got {kind}"
            assert error.code == code, (error.code, error.message)
            if status is not None:
                assert error.http_status == status
            self.error = error
            return True

    return _Check()


def half_up(amount: int, rate: str) -> int:
    return int((Decimal(amount) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def insert_rate(ap, on: date, rate: str, source: str = "manual") -> None:
    ap.session.add(
        ExchangeRate(from_currency="EUR", to_currency="GBP", rate_date=on, rate=rate, source=source)
    )
    ap.session.flush()


def codes(ap) -> dict[int, str]:
    return dict(ap.session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())


def shape(ap, journal_id):
    names = codes(ap)
    return [
        (
            names[x.account_id],
            x.side,
            x.currency_code,
            x.transaction_amount_minor,
            x.exchange_rate,
            x.functional_amount_minor,
        )
        for x in journal_lines(ap, journal_id)
    ]


def a_payment() -> dict:
    """Scenario A's payment figures, read from the YAML (the default AP invoice is A's)."""
    a = ap_world.scenario("A")
    j1 = next(j for j in a["expected"]["journals"] if j["id"] == "A-J1")
    figures = a["expected"]["figures"]
    return {
        "eur": a["inputs"]["payment"]["eur_amount_minor"],
        "invoice_rate": j1["lines"][1]["rate"],
        "invoice_gbp": figures["invoice_gbp_at_0_8650_minor"],
        "bank_rate": a["inputs"]["payment"]["bank_conversion_rate"],
        "paid": figures["gbp_paid_at_0_8700_minor"],
        "fx": figures["realised_fx_minor"],  # negative: a loss
    }


def revalued(invoice) -> int:
    """The invoice's EUR amount at the test closing rate 0.8800 (a test rate, not a bar rate)."""
    return half_up(invoice.total_minor, "0.8800")


def bank_by_code(ap, code: str) -> BankAccount:
    return ap.session.scalars(select(BankAccount).where(BankAccount.code == code)).one()


# --- AR helpers --------------------------------------------------------------------------------


def eur_customer(ap, code: str = CUSTOMER):
    return create_customer(
        ap.session,
        ap.u(EMMA),
        {
            "company_id": ap.mcuk,
            "code": code,
            "name": f"Euro customer {code}",
            "country_code": "DE",
            "currency_code": "EUR",
            "payment_terms_days": 30,
        },
    )


def ar_invoice(ap, amount: int, *, customer: str = CUSTOMER, on: str = "2026-10-05"):
    invoice = create_customer_invoice_draft(
        ap.session,
        ap.u(EMMA),
        {
            "company_id": ap.mcuk,
            "customer_code": customer,
            "invoice_date": on,
            "lines": [{"description": "Works", "project_code": "TIU", "amount_minor": amount}],
        },
    )
    submit_customer_invoice(ap.session, ap.u(EMMA), invoice.id)
    approve_customer_invoice(ap.session, ap.u(JAMES), invoice.id)
    ap.session.commit()
    return invoice


def receipt_data(
    ap, invoice, amount, *, on="2026-10-26", currency="EUR", customer=CUSTOMER, **more
):
    return {
        "company_id": ap.mcuk,
        "customer_code": customer,
        "receipt_date": on,
        "amount_minor": amount,
        "currency_code": currency,
        "payer_reference": "PAYER 1",
        "allocations": [{"invoice_id": invoice.id, "amount_minor": amount}],
        **more,
    }


def record(ap, invoice, amount, *, approve=True, **kw):
    receipt = create_receipt_draft(ap.session, ap.u(EMMA), receipt_data(ap, invoice, amount, **kw))
    submit_receipt(ap.session, ap.u(EMMA), receipt.id)
    if approve:
        approve_receipt(ap.session, ap.u(RICHARD), receipt.id)
    ap.session.commit()
    return receipt


def revalue_invoice(ap, invoice, *, closing: str, on: date, balance: int, carrying: int, **kw):
    return post_revaluation_fixture(
        ap.session,
        company_id=ap.mcuk,
        preparer=ap.u(HARRIET),
        approver=ap.u(RICHARD),
        revaluation_date=on,
        number=kw.pop("number", "FXR-UK-2026-10-01"),
        items=[
            {
                "item_kind": "debtor",
                "account_code": "1100",
                "currency": "EUR",
                "closing_rate": closing,
                "transaction_balance_minor": balance,
                "carrying_minor": carrying,
                "counterparty_type": "customer",
                "counterparty_code": CUSTOMER,
                "reference": invoice.invoice_number,
                "customer_invoice_id": invoice.id,
            }
        ],
        **kw,
    )


# --- AR: bank account choice (AC3) --------------------------------------------------------------


def test_a_receipt_without_a_bank_account_uses_the_default_operating_account(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    receipt = record(ap, invoice, 1_000_000)
    default = bank_by_code(ap, "BA-UK-GBP-01")
    assert receipt.bank_account_id == default.id and receipt.bank_account_code == "1010"
    lines = shape(ap, receipt.journal_id)
    assert lines[0][:3] == ("1010", "Dr", "GBP")  # functional-currency bank: rate 1.0000 line
    assert lines[0][4] == "1.0000" and lines[0][3] == receipt.functional_amount_minor


def test_a_functional_bank_account_may_be_named_by_id_or_by_gl_code(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    default = bank_by_code(ap, "BA-UK-GBP-01")
    by_id = create_receipt_draft(
        ap.session,
        ap.u(EMMA),
        receipt_data(ap, invoice, 100_000, bank_account_id=default.id),
    )
    by_code = create_receipt_draft(
        ap.session, ap.u(EMMA), receipt_data(ap, invoice, 100_000, bank_account_code="1010")
    )
    assert by_id.bank_account_id == by_code.bank_account_id == default.id
    with refused("unknown_bank_account"):  # an id and a GL code that disagree
        create_receipt_draft(
            ap.session,
            ap.u(EMMA),
            receipt_data(
                ap, invoice, 100_000, bank_account_id=default.id, bank_account_code="1020"
            ),
        )


def test_the_receipt_bank_account_refusals(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    inactive = add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-EUR-07", currency="EUR", gl_code="1021", active=False
    )
    other_company = bank_by_code(ap, "BA-EU-GBP-01")
    for bad in (999_999, other_company.id, inactive.id, True, "x"):
        with refused("unknown_bank_account", 422):
            create_receipt_draft(
                ap.session, ap.u(EMMA), receipt_data(ap, invoice, 100_000, bank_account_id=bad)
            )
    with refused("unknown_bank_account"):  # GL code with no active bank account of the company
        create_receipt_draft(
            ap.session, ap.u(EMMA), receipt_data(ap, invoice, 100_000, bank_account_code="1020")
        )
    usd = add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-USD-01", currency="USD", gl_code="1040", purpose="deposit"
    )
    with refused("bank_currency_mismatch", 422) as ctx:  # EUR receipt, USD bank account
        create_receipt_draft(
            ap.session, ap.u(EMMA), receipt_data(ap, invoice, 100_000, bank_account_id=usd.id)
        )
    assert ctx.error.extra == {"bank_currency": "USD", "document_currency": "EUR"}
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    gbp_customer = ar_invoice(ap, 5_000, customer="CUS-UK-TEST", on="2026-10-12")
    with refused("bank_currency_mismatch"):  # a GBP receipt into a EUR account
        create_receipt_draft(
            ap.session,
            ap.u(EMMA),
            receipt_data(
                ap,
                gbp_customer,
                5_000,
                currency="GBP",
                customer="CUS-UK-TEST",
                on="2026-10-20",
                bank_account_id=eur.id,
            ),
        )


def test_a_draft_keeps_its_bank_account_unless_another_is_named(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    receipt = create_receipt_draft(
        ap.session, ap.u(EMMA), receipt_data(ap, invoice, 100_000, bank_account_id=eur.id)
    )
    update_receipt_draft(ap.session, ap.u(EMMA), receipt.id, receipt_data(ap, invoice, 200_000))
    assert receipt.bank_account_id == eur.id and receipt.bank_account_code == "1020"
    default = bank_by_code(ap, "BA-UK-GBP-01")
    update_receipt_draft(
        ap.session,
        ap.u(EMMA),
        receipt.id,
        receipt_data(ap, invoice, 200_000, bank_account_id=default.id),
    )
    assert receipt.bank_account_id == default.id and receipt.bank_account_code == "1010"


def test_a_foreign_bank_line_is_in_the_bank_currency_at_the_receipt_rate(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)  # 865,000 at 0.8650
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    receipt = record(ap, invoice, 400_001, bank_account_id=eur.id)  # 10-26 @ 0.8700
    carrying = half_up(400_001, "0.8650")
    received = half_up(400_001, "0.8700")
    assert (receipt.carrying_amount_minor, receipt.functional_amount_minor) == (carrying, received)
    assert receipt.realised_fx_minor == received - carrying
    assert shape(ap, receipt.journal_id) == [
        ("1020", "Dr", "EUR", 400_001, "0.8700", received),
        ("1100", "Cr", "EUR", 400_001, "0.8650", carrying),
        ("7100", "Cr", "GBP", received - carrying, "1.0000", received - carrying),
    ]
    header = ap.session.get(JournalHeader, receipt.journal_id)
    assert header.total_debit_minor == header.total_credit_minor == received
    assert ledger_balance(ap, "1020") == received


def test_a_bank_account_deactivated_after_submission_blocks_the_approval(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    receipt = record(ap, invoice, 100_000, approve=False, bank_account_id=eur.id)
    eur.is_active = False
    ap.session.flush()
    with refused("unknown_bank_account"):
        approve_receipt(ap.session, ap.u(RICHARD), receipt.id)
    assert receipt.status == "pending_approval"


# --- AR: part settlement of a foreign invoice and the carrying amount (AC4) --------------------


def test_part_receipts_clear_half_up_at_the_carrying_rate_and_the_last_clears_the_rest(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 100_001)  # 100001 x 0.8650 = 86,500.865 -> 86,501
    assert invoice.functional_amount_due_minor == 86_501
    cleared = []
    for amount in (33_333, 33_333):
        receipt = record(ap, invoice, amount)
        assert receipt.carrying_amount_minor == half_up(amount, "0.8650") == 28_833
        cleared.append(receipt.carrying_amount_minor)
    balance = calculate_outstanding_balance(ap.session, invoice.id)
    assert (balance.outstanding_minor, balance.outstanding_carrying_minor) == (33_335, 28_835)
    last = record(ap, invoice, 33_335)  # the remainder is cleared exactly, not re-derived
    assert last.carrying_amount_minor == 86_501 - sum(cleared) == 28_835
    final = calculate_outstanding_balance(ap.session, invoice.id)
    assert (final.outstanding_minor, final.outstanding_carrying_minor) == (0, 0)
    assert ledger_balance(ap, "1100", counterparty=CUSTOMER) == 0
    assert ledger_balance(ap, "1100", counterparty=CUSTOMER, currency="EUR") == 0


def test_over_allocating_a_foreign_invoice_is_still_refused(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 100_000)
    with refused("over_allocated", 422):
        create_receipt_draft(ap.session, ap.u(EMMA), receipt_data(ap, invoice, 100_001))


def test_allocate_receipt_is_pure_and_reports_the_carrying_rate(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    customer = ap.session.scalars(select(Customer).where(Customer.code == CUSTOMER)).one()
    result = allocate_receipt(
        ap.session,
        company_id=ap.mcuk,
        customer_id=customer.id,
        currency_code="EUR",
        receipt_date=date(2026, 10, 26),
        amount_minor=250_000,
        allocations=[{"invoice_id": invoice.id, "amount_minor": 250_000}],
    )
    (line,) = result.lines
    assert (line.carrying_rate, line.invoice_rate) == ("0.8650", "0.8650")
    assert (result.carrying_amount_minor, result.functional_amount_minor) == (216_250, 217_500)
    assert result.realised_fx_minor == 1_250


def test_a_proposed_revaluation_does_not_change_the_carrying_amount(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    revalue_invoice(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=1_000_000, carrying=865_000,
        post=False,
    )  # fmt: skip
    ap.session.commit()
    balance = calculate_outstanding_balance(ap.session, invoice.id)
    assert balance.outstanding_carrying_minor == 865_000 and balance.last_revaluation is None
    assert balance.carrying_rate == invoice.exchange_rate
    receipt = record(ap, invoice, 400_000)
    assert receipt.carrying_amount_minor == half_up(400_000, "0.8650")


def test_a_posted_revaluation_moves_the_carrying_amount_rate_and_ageing(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    revalue_invoice(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=1_000_000, carrying=865_000
    )
    ap.session.commit()
    balance = calculate_outstanding_balance(ap.session, invoice.id)
    assert balance.outstanding_carrying_minor == 880_000 == balance.carrying_amount_minor
    assert balance.revaluation_adjustment_minor == 15_000
    assert balance.carrying_rate == "0.8800"
    assert balance.last_revaluation.revaluation_number == "FXR-UK-2026-10-01"
    assert balance.last_revaluation.revaluation_date == date(2026, 10, 31)
    assert balance.last_revaluation.adjustment_minor == 15_000
    # As at a date before the revaluation: the document's own carrying amount.
    early = calculate_outstanding_balance(ap.session, invoice.id, date(2026, 10, 30))
    assert early.outstanding_carrying_minor == 865_000 and early.last_revaluation is None
    # The ledger and the ageing agree with the carrying amount.
    assert ledger_balance(ap, "1100", counterparty=CUSTOMER) == 880_000
    ageing = calculate_debtor_ageing(ap.session, ap.mcuk, date(2026, 10, 31))
    assert ageing.outstanding_functional_minor == 880_000
    # Two revaluations: the rate and last revaluation are the latest posted one.
    revalue_invoice(
        ap, invoice, closing="0.8600", on=date(2026, 11, 30), balance=1_000_000, carrying=880_000,
        number="FXR-UK-2026-11-01",
    )  # fmt: skip
    again = calculate_outstanding_balance(ap.session, invoice.id)
    assert again.outstanding_carrying_minor == 860_000 and again.carrying_rate == "0.8600"
    assert again.revaluation_adjustment_minor == 15_000 - 20_000
    assert again.last_revaluation.revaluation_number == "FXR-UK-2026-11-01"


def test_a_receipt_prepared_before_a_revaluation_is_stale_at_approval(ap):
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    receipt = record(ap, invoice, 400_000, approve=False)
    revalue_invoice(
        ap, invoice, closing="0.8800", on=date(2026, 10, 25), balance=1_000_000, carrying=865_000
    )
    with refused("allocation_stale", 409):
        approve_receipt(ap.session, ap.u(RICHARD), receipt.id)


# --- AP: bank account choice (AC3) ---------------------------------------------------------------


PAY = date(2026, 10, 26)  # EUR rate 0.8700 in the Day 3 world


def pay_one(ap, invoice, *, bank=None, on=PAY, release=True):
    batch = full_batch(
        ap,
        on,
        [{"counterparty_code": invoice.counterparty_code, "invoice_ids": [invoice.id]}],
        bank=bank,
    )
    if release:
        ap_engine.release_payment_batch(ap.session, ap.u(HARRIET), batch.id)
    return batch


def test_a_batch_without_a_bank_account_uses_the_default_operating_account(ap):
    invoice = approved_invoice(ap)
    batch = pay_one(ap, invoice)
    default = bank_by_code(ap, "BA-UK-GBP-01")
    assert batch.bank_account_id == default.id and batch.bank_account_code == "1010"
    assert batch.currency_code == "GBP"
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    a = a_payment()
    assert shape(ap, payment.journal_id)[-1][:5] == ("1010", "Cr", "GBP", a["paid"], "1.0000")


def test_a_foreign_bank_pays_in_the_payment_currency_at_the_payment_date_rate(ap):
    invoice = approved_invoice(ap)
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    batch = pay_one(ap, invoice, bank=eur.id)
    assert (batch.bank_account_id, batch.bank_account_code, batch.currency_code) == (
        eur.id,
        "1020",
        "EUR",
    )
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    a = a_payment()
    assert shape(ap, payment.journal_id) == [
        ("2100", "Dr", "EUR", a["eur"], a["invoice_rate"], a["invoice_gbp"]),
        ("7100", "Dr", "GBP", -a["fx"], "1.0000", -a["fx"]),
        ("1020", "Cr", "EUR", a["eur"], a["bank_rate"], a["paid"]),
    ]
    assert payment.realised_fx_minor == a["fx"] and payment.functional_paid_minor == a["paid"]
    assert ledger_balance(ap, "1020", currency="EUR") == -a["eur"]
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER) == 0


def test_the_batch_bank_account_refusals(ap):
    invoice = approved_invoice(ap)
    one = {"counterparty_code": SUPPLIER, "invoice_ids": [invoice.id]}

    def create(bank):
        return ap_engine.create_payment_batch(ap.session, ap.u(SOPHIE), ap.mcuk, PAY, bank, [one])

    inactive = add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-EUR-07", currency="EUR", gl_code="1021", active=False
    )
    other_company = bank_by_code(ap, "BA-EU-GBP-01")
    for bad in (999_999, other_company.id, inactive.id, "1020"):
        with refused("unknown_bank_account", 422):
            create(bad)
    usd = add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-USD-01", currency="USD", gl_code="1040", purpose="deposit"
    )
    with refused("bank_currency_mismatch", 422) as ctx:  # a EUR payment from a USD account
        create(usd.id)
    assert ctx.error.extra == {"bank_currency": "USD", "document_currency": "EUR"}
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    gbp_invoice = approved_invoice(
        ap, counterparty_code="SUP-UK-TEST", supplier_invoice_number="UK-1", invoice_date=PAY
    )
    with refused("bank_currency_mismatch"):  # a GBP payment from a EUR account
        ap_engine.create_payment_batch(
            ap.session,
            ap.u(SOPHIE),
            ap.mcuk,
            PAY,
            eur.id,
            [{"counterparty_code": "SUP-UK-TEST", "invoice_ids": [gbp_invoice.id]}],
        )
    assert ap.session.scalars(select(PaymentBatch)).all() == []  # nothing was created


def test_the_proposal_names_and_checks_the_bank_account(ap):
    approved_invoice(ap)
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    proposal = ap_engine.prepare_payment_batch(ap.session, ap.mcuk, PAY, date(2026, 12, 31))
    assert proposal["bank_account_code"] == "1010" and proposal["bank_account_currency"] == "GBP"
    proposal = ap_engine.prepare_payment_batch(ap.session, ap.mcuk, PAY, date(2026, 12, 31), eur.id)
    assert (proposal["bank_account_id"], proposal["bank_account_code"]) == (eur.id, "1020")
    assert proposal["total_realised_fx_minor"] == a_payment()["fx"]  # the bank changes nothing
    usd = add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-USD-01", currency="USD", gl_code="1040", purpose="deposit"
    )
    with refused("bank_currency_mismatch"):
        ap_engine.prepare_payment_batch(ap.session, ap.mcuk, PAY, date(2026, 12, 31), usd.id)


def test_a_bank_account_deactivated_after_creation_blocks_the_release(ap):
    invoice = approved_invoice(ap)
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    batch = pay_one(ap, invoice, bank=eur.id, release=False)
    eur.is_active = False
    ap.session.flush()
    with refused("unknown_bank_account"):
        ap_engine.release_payment_batch(ap.session, ap.u(HARRIET), batch.id)
    assert batch.status == "approved"


# --- AP: the carrying amount with revaluations (AC4) --------------------------------------------


def revalue_creditor(
    ap, invoice, *, closing, on, balance, carrying, number="FXR-UK-2026-10-01", **kw
):
    return post_revaluation_fixture(
        ap.session,
        company_id=ap.mcuk,
        preparer=ap.u(HARRIET),
        approver=ap.u(RICHARD),
        revaluation_date=on,
        number=number,
        items=[
            {
                "item_kind": "creditor",
                "account_code": "2100",
                "currency": "EUR",
                "closing_rate": closing,
                "transaction_balance_minor": -balance,
                "carrying_minor": -carrying,
                "counterparty_type": "supplier",
                "counterparty_code": invoice.counterparty_code,
                "reference": invoice.supplier_invoice_number,
                "supplier_invoice_id": invoice.id,
            }
        ],
        **kw,
    )


def test_a_proposed_revaluation_does_not_change_an_ap_carrying_amount(ap):
    invoice = approved_invoice(ap)  # 12,500,000 EUR at 0.8650 = 10,812,500
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=invoice.total_minor,
        carrying=invoice.functional_total_minor, post=False,
    )  # fmt: skip
    ap.session.commit()
    plain = ap_engine.calculate_invoice_balance(ap.session, invoice.id)
    assert plain["carrying_amount_minor"] == invoice.functional_total_minor
    assert plain["last_revaluation"] is None
    assert plain["carrying_rate"] == invoice.exchange_rate


def test_an_ap_invoice_carrying_grows_with_a_credit_revaluation(ap):
    invoice = approved_invoice(ap)
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=invoice.total_minor,
        carrying=invoice.functional_total_minor, number="FXR-UK-2026-10-02",
    )  # fmt: skip
    ap.session.commit()
    balance = ap_engine.calculate_invoice_balance(ap.session, invoice.id)
    assert balance["carrying_amount_minor"] == balance["open_carrying_minor"] == revalued(invoice)
    adjustment = invoice.functional_total_minor - revalued(invoice)  # a credit: the liability grew
    assert adjustment < 0 and balance["revaluation_adjustment_minor"] == adjustment
    assert balance["carrying_rate"] == "0.8800"
    assert balance["last_revaluation"]["revaluation_number"] == "FXR-UK-2026-10-02"
    assert balance["last_revaluation"]["closing_rate"] == "0.8800"
    assert balance["last_revaluation"]["adjustment_minor"] == adjustment
    assert balance["open_minor"] == invoice.total_minor  # the EUR amount is untouched
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER) == -revalued(invoice)


def test_a_payment_after_a_revaluation_clears_the_revalued_carrying_amount(ap):
    invoice = approved_invoice(ap)
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=invoice.total_minor,
        carrying=invoice.functional_total_minor,
    )  # fmt: skip
    ap.session.commit()
    insert_rate(ap, date(2026, 11, 6), "0.8900")
    eur = add_bank_account(ap.session, ap.mcuk, code="BA-UK-EUR-01", currency="EUR", gl_code="1020")
    batch = pay_one(ap, invoice, bank=eur.id, on=date(2026, 11, 6))
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    paid = half_up(invoice.total_minor, "0.8900")
    carrying = revalued(invoice)
    assert payment.carrying_amount_minor == carrying
    assert payment.realised_fx_minor == carrying - paid  # measured against the carrying amount
    assert shape(ap, payment.journal_id) == [
        ("2100", "Dr", "EUR", invoice.total_minor, "0.8800", carrying),  # the carrying rate
        ("7100", "Dr", "GBP", paid - carrying, "1.0000", paid - carrying),
        ("1020", "Cr", "EUR", invoice.total_minor, "0.8900", paid),
    ]
    assert batch.status == "released"
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER) == 0
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER, currency="EUR") == 0
    after = ap_engine.calculate_invoice_balance(ap.session, invoice.id)
    assert after["open_minor"] == 0 and after["carrying_amount_minor"] == 0


def test_a_revaluation_after_batch_creation_makes_the_batch_stale(ap):
    invoice = approved_invoice(ap)
    draft = pay_one(ap, invoice, release=False)  # created, submitted, approved
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 25), balance=invoice.total_minor,
        carrying=invoice.functional_total_minor,
    )  # fmt: skip
    ap.session.commit()
    with refused("carrying_stale", 409):
        ap_engine.release_payment_batch(ap.session, ap.u(HARRIET), draft.id)
    assert draft.status == "approved"
    assert ap.session.scalars(select(SupplierPayment.journal_id)).one() is None
    ap_engine.cancel_payment_batch(ap.session, ap.u(SOPHIE), draft.id)
    fresh = pay_one(ap, invoice)
    assert fresh.status == "released"
    (live,) = ap.session.scalars(
        select(SupplierPayment).where(SupplierPayment.payment_batch_id == fresh.id)
    ).all()
    assert live.carrying_amount_minor == revalued(invoice)


def test_a_revaluation_before_approval_makes_a_submitted_batch_stale(ap):
    invoice = approved_invoice(ap)
    batch = ap_engine.create_payment_batch(
        ap.session,
        ap.u(SOPHIE),
        ap.mcuk,
        PAY,
        None,
        [{"counterparty_code": SUPPLIER, "invoice_ids": [invoice.id]}],
    )
    ap_engine.submit_payment_batch(ap.session, ap.u(SOPHIE), batch.id)
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 25), balance=invoice.total_minor,
        carrying=invoice.functional_total_minor,
    )  # fmt: skip
    with refused("carrying_stale", 409):
        ap_engine.approve_payment_batch(ap.session, ap.u(RICHARD), batch.id)


def test_credit_notes_are_paid_with_the_invoice_at_their_carrying_amounts(ap):
    invoice = approved_invoice(ap, lines=[
        {"account_code": "5100", "description": "Steel", "project_code": "LCT",
         "amount_minor": 1_000_000}
    ])  # fmt: skip
    note = _credit_note(ap, invoice, 100_000, on=date(2026, 10, 15))  # 86,600 at 0.8660
    _approve_credit_note(ap, note)
    assert (invoice.functional_total_minor, note.functional_amount_minor) == (865_000, 86_600)
    # The net item (EUR 900,000, carrying 778,400 Cr) is revalued at 0.8800 -> 792,000 Cr; the
    # revaluation line is linked to the invoice (the open document).
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 25), balance=900_000, carrying=778_400
    )
    ap.session.commit()
    balance = ap_engine.calculate_invoice_balance(ap.session, invoice.id)
    assert balance["open_minor"] == 900_000 and balance["open_carrying_minor"] == 792_000
    assert balance["revaluation_adjustment_minor"] == -13_600
    assert (
        ap_engine.calculate_credit_note_carrying(ap.session, note.id)["carrying_amount_minor"]
        == 86_600
    )
    batch = full_batch(
        ap,
        PAY,
        [
            {
                "counterparty_code": SUPPLIER,
                "invoice_ids": [invoice.id],
                "credit_note_ids": [note.id],
            }
        ],
    )
    ap_engine.release_payment_batch(ap.session, ap.u(HARRIET), batch.id)
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    paid = half_up(900_000, "0.8700")
    assert payment.carrying_amount_minor == 792_000
    assert payment.realised_fx_minor == 792_000 - paid
    lines = shape(ap, payment.journal_id)
    # invoice gross EUR 1,000,000 at its carrying rate with a transaction-0 adjustment, the credit
    # note at its own rate, then 7100 and the bank line.
    assert lines[0] == ("2100", "Dr", "EUR", 1_000_000, "0.8800", 880_000)
    assert lines[1] == ("2100", "Cr", "EUR", 0, "0.8800", 1_400)
    assert lines[2] == ("2100", "Cr", "EUR", 100_000, "0.8660", 86_600)
    assert lines[-1][0] == "1010" and lines[-1][5] == paid
    header = ap.session.get(JournalHeader, payment.journal_id)
    assert header.total_debit_minor == header.total_credit_minor
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER) == 0


def test_a_credit_note_linked_revaluation_adds_to_the_note_carrying_amount(ap):
    invoice = approved_invoice(ap)
    note = _credit_note(ap, invoice, 100_000, on=date(2026, 10, 15))  # 86,600 at 0.8660
    _approve_credit_note(ap, note)
    plain = ap_engine.calculate_credit_note_carrying(ap.session, note.id)
    assert plain["carrying_amount_minor"] == 86_600 and plain["last_revaluation"] is None
    post_revaluation_fixture(
        ap.session,
        company_id=ap.mcuk,
        preparer=ap.u(HARRIET),
        approver=ap.u(RICHARD),
        revaluation_date=date(2026, 10, 25),
        items=[
            {
                "item_kind": "creditor",
                "account_code": "2100",
                "currency": "EUR",
                "closing_rate": "0.8800",
                "transaction_balance_minor": 100_000,  # a debit item on 2100
                "carrying_minor": 86_600,
                "counterparty_type": "supplier",
                "counterparty_code": SUPPLIER,
                "reference": invoice.supplier_invoice_number,
                "supplier_credit_note_id": note.id,
            }
        ],
    )
    ap.session.commit()
    info = ap_engine.calculate_credit_note_carrying(ap.session, note.id)
    assert info["carrying_amount_minor"] == 88_000  # 100000 x 0.8800
    assert info["revaluation_adjustment_minor"] == 1_400 and info["carrying_rate"] == "0.8800"
    assert info["last_revaluation"]["adjustment_minor"] == 1_400
    gross = ap_engine.calculate_invoice_balance(ap.session, invoice.id)
    assert gross["open_carrying_minor"] == invoice.functional_total_minor - 88_000
    batch = full_batch(
        ap,
        PAY,
        [
            {
                "counterparty_code": SUPPLIER,
                "invoice_ids": [invoice.id],
                "credit_note_ids": [note.id],
            }
        ],
    )
    ap_engine.release_payment_batch(ap.session, ap.u(HARRIET), batch.id)
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    assert payment.carrying_amount_minor == invoice.functional_total_minor - 88_000
    assert (
        ap_engine.calculate_credit_note_carrying(ap.session, note.id)["carrying_amount_minor"] == 0
    )


@pytest.mark.parametrize("bank_code", [None, "1010"])
def test_day_3_callers_naming_the_gl_code_or_nothing_still_work(ap, bank_code):
    invoice = approved_invoice(ap)
    batch = pay_one(ap, invoice, bank=bank_code)
    assert batch.bank_account_code == "1010" and batch.status == "released"


# --- round 2: credit notes on several invoices, and the carrying amount as at the GL date ------


def _two_invoice_batch(ap, notes: dict[str, int]):
    """Invoices INV-A and INV-B of one supplier; `notes` maps an invoice name to a credit note
    amount (EUR minor). Returns (invoices, notes, batch created and submitted, not approved)."""
    invoices = {
        name: approved_invoice(ap, supplier_invoice_number=name) for name in ("INV-A", "INV-B")
    }
    credit = {}
    for name, amount in notes.items():
        credit[name] = _credit_note(ap, invoices[name], amount, number=f"CN-{name[-1]}")
        _approve_credit_note(ap, credit[name])
    batch = ap_engine.create_payment_batch(
        ap.session,
        ap.u(SOPHIE),
        ap.mcuk,
        PAY,
        None,
        [
            {
                "counterparty_code": SUPPLIER,
                "invoice_ids": [i.id for i in invoices.values()],
                "credit_note_ids": [n.id for n in credit.values()],
            }
        ],
    )
    ap_engine.submit_payment_batch(ap.session, ap.u(SOPHIE), batch.id)
    return invoices, credit, batch


@pytest.mark.parametrize("notes", [{"INV-A": 100_000}, {"INV-A": 100_000, "INV-B": 200_000}])
def test_a_payment_of_two_invoices_with_credit_notes_is_not_stale_without_a_revaluation(ap, notes):
    """Regression: each invoice is checked against ITS OWN credit notes only."""
    invoices, credit, batch = _two_invoice_batch(ap, notes)
    ap_engine.approve_payment_batch(ap.session, ap.u(RICHARD), batch.id)
    ap_engine.release_payment_batch(ap.session, ap.u(HARRIET), batch.id)
    assert batch.status == "released"
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER) == 0
    assert ledger_balance(ap, "2100", counterparty=SUPPLIER, currency="EUR") == 0


def test_a_revaluation_still_makes_a_two_invoice_batch_with_notes_stale(ap):
    invoices, credit, batch = _two_invoice_batch(ap, {"INV-A": 100_000, "INV-B": 200_000})
    a = invoices["INV-A"]
    note = credit["INV-A"]
    revalue_creditor(
        ap,
        a,
        closing="0.8800",
        on=date(2026, 10, 25),
        balance=a.total_minor - note.amount_minor,
        carrying=a.functional_total_minor - note.functional_amount_minor,
    )
    ap.session.commit()
    with refused("carrying_stale", 409):
        ap_engine.approve_payment_batch(ap.session, ap.u(RICHARD), batch.id)
    assert batch.status == "pending_approval"


def test_a_receipt_clears_the_carrying_amount_as_at_its_own_date(ap):
    """A revaluation dated after the receipt (same period, already posted) is ignored by it."""
    eur_customer(ap)
    invoice = ar_invoice(ap, 1_000_000)
    revalue_invoice(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=1_000_000,
        carrying=invoice.functional_amount_due_minor,
    )  # fmt: skip
    ap.session.commit()
    before = calculate_outstanding_balance(
        ap.session, invoice.id, carrying_as_at=date(2026, 10, 26)
    )
    assert before.last_revaluation is None and before.carrying_rate == invoice.exchange_rate
    receipt = record(ap, invoice, 400_000, on="2026-10-26")
    assert receipt.carrying_amount_minor == half_up(400_000, invoice.exchange_rate)  # not 0.8800
    (cleared,) = [x for x in shape(ap, receipt.journal_id) if x[0] == "1100"]
    assert cleared[4] == invoice.exchange_rate
    # Afterwards the open amount carries the revaluation (it was posted on the whole balance).
    after = calculate_outstanding_balance(ap.session, invoice.id)
    assert after.outstanding_carrying_minor == (
        invoice.functional_amount_due_minor
        - receipt.carrying_amount_minor
        + (half_up(1_000_000, "0.8800") - invoice.functional_amount_due_minor)
    )


def test_a_payment_clears_the_carrying_amount_as_at_its_own_date(ap):
    invoice = approved_invoice(ap)
    revalue_creditor(
        ap, invoice, closing="0.8800", on=date(2026, 10, 31), balance=invoice.total_minor,
        carrying=invoice.functional_total_minor,
    )  # fmt: skip
    ap.session.commit()
    early = ap_engine.calculate_invoice_balance(ap.session, invoice.id, date(2026, 10, 26))
    assert early["carrying_amount_minor"] == invoice.functional_total_minor
    assert early["last_revaluation"] is None
    batch = pay_one(ap, invoice, on=PAY)  # 10-26, before the revaluation date
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    assert batch.status == "released"
    assert payment.carrying_amount_minor == invoice.functional_total_minor
    first = shape(ap, payment.journal_id)[0]
    assert first[0] == "2100" and first[4] == invoice.exchange_rate
