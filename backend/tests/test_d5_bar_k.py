"""Day 5 P3: the settlement side of the bar at ENGINE level, read from the frozen YAML at run time.

- K-J1 and K-J2 of the EUR 2m contract: the AR invoice flow (CUS-NL-NOORD, EUR, project CBE, account
  4000) and a part receipt of the contract's `inputs.receipt` into bank account BA-UK-EUR-01
  (GL 1020). Journals line by line (account, side, currency, amount, rate, functional amount,
  dimensions, order), realised FX, the open EUR debtor and its carrying amount.
- BF-J1 (scenario H `expected.journals`): the Bayern invoice through the AP invoice flow; its
  carrying amount is scenario E's E3 `gbp_carrying_minor`.
- Scenario A re-run through the Day 3 path after the Day 5 changes: A-J1 and A-J2, realised FX.
- A posted revaluation fixture on INV-UK-1201 at a test-inserted rate (not a bar rate): a full
  receipt clears the revalued carrying amount and realised FX is measured against it.

Nothing here copies a bar figure, identifier, date or rate: all of it is read from the YAML. The
revaluation fixture (a posted revaluation written directly) does not depend on the P2 engine.
Rates used by the bar come from the Day 3 world (CONVENTIONS section 4, parsed at run time).
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import ap_world
import bank_world
import gl_world
import pytest
from ap_world import add_bank_account, post_revaluation_fixture, scenario
from sqlalchemy import select

from app.engines import ap as ap_engine
from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    calculate_outstanding_balance,
    create_customer,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
)
from app.models import (
    BankAccount,
    ChartOfAccount,
    ExchangeRate,
    JournalHeader,
    LedgerEntry,
    PaymentBatch,
    Project,
    SupplierInvoice,
    SupplierPayment,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

PREPARER, APPROVER = "emma.whitfield", "james.holloway"
RECORDER, RECEIPT_APPROVER = "emma.whitfield", "richard.ashworth"
BAR_SLUG = "day5-eur-2m-contract"


def _contract() -> dict:
    return scenario(BAR_SLUG)


def _journal(spec: dict, journal_id: str) -> dict:
    (found,) = [j for j in spec["expected"]["journals"] if j["id"] == journal_id]
    return found


def _half_up(amount: int, rate: str) -> int:
    return int((Decimal(amount) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _eur_bank(ap):
    """The contract's bank account (code from the YAML) on its GL account, EUR."""
    receipt = _contract()["inputs"]["receipt"]
    return add_bank_account(
        ap.session,
        ap.mcuk,
        code=receipt["bank_account"],
        currency="EUR",
        gl_code=receipt["account"],
    )


def _k_invoice(ap):
    """K-J1 through the AR invoice flow: emma.whitfield prepares, james.holloway approves."""
    inputs = _contract()["inputs"]
    customer, m1 = inputs["customer"], inputs["m1_invoice"]
    create_customer(
        ap.session,
        ap.u(PREPARER),
        {
            "company_id": ap.mcuk,
            "code": customer["code"],
            "name": customer["name"],
            "country_code": "NL",
            "currency_code": "EUR",
            "payment_terms_days": 30,
        },
    )
    invoice = create_customer_invoice_draft(
        ap.session,
        ap.u(PREPARER),
        {
            "company_id": ap.mcuk,
            "customer_code": customer["code"],
            "invoice_date": m1["gl_date"],
            "project_code": inputs["project"]["code"],
            "contract_reference": inputs["project"]["contract"],
            "description": _journal(_contract(), "K-J1")["description"],
            "number": m1["id"],
            "lines": [
                {
                    "description": _journal(_contract(), "K-J1")["description"],
                    "project_code": inputs["project"]["code"],
                    "amount_minor": m1["eur_minor"],
                }
            ],
        },
    )
    submit_customer_invoice(ap.session, ap.u(PREPARER), invoice.id)
    approve_customer_invoice(ap.session, ap.u(APPROVER), invoice.id)
    ap.session.commit()
    return invoice


def _receipt(ap, invoice, bank, *, amount, on, number=None):
    inputs = _contract()["inputs"]
    receipt = create_receipt_draft(
        ap.session,
        ap.u(RECORDER),
        {
            "company_id": ap.mcuk,
            "customer_code": inputs["customer"]["code"],
            "receipt_date": on,
            "amount_minor": amount,
            "currency_code": "EUR",
            "bank_account_id": bank.id,
            "payer_reference": "NOORDZEE M1",
            "allocations": [{"invoice_id": invoice.id, "amount_minor": amount}],
        },
    )
    submit_receipt(ap.session, ap.u(RECORDER), receipt.id)
    approve_receipt(ap.session, ap.u(RECEIPT_APPROVER), receipt.id)
    ap.session.commit()
    return receipt


def _k_receipt(ap, invoice, bank):
    receipt = _contract()["inputs"]["receipt"]
    return _receipt(ap, invoice, bank, amount=receipt["eur_minor"], on=receipt["date"])


def _lines(ap, journal_id):
    return ap_world.journal_lines(ap, journal_id)


def _account_codes(ap) -> dict[int, str]:
    return dict(ap.session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())


def _assert_lines_match(ap, journal, expected: dict, *, references: dict[int, str] | None = None):
    """Header and every line of the posted journal against the YAML (dimensions included)."""
    session = ap.session
    assert journal.status == "posted" == expected["status"].lower()
    assert journal.gl_date == date.fromisoformat(expected["gl_date"])
    assert journal.total_debit_minor == expected["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == expected["totals"]["cr_functional_minor"]
    lines = _lines(ap, journal.id)
    assert [x.line_number for x in lines] == [x["line"] for x in expected["lines"]]
    codes = _account_codes(ap)
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    bank_by_gl = {
        b.gl_account_id: b.code for b in session.scalars(select(BankAccount))
    }  # bank_account dimension: the bank account owning the line's GL account
    for actual, bar in zip(lines, expected["lines"], strict=True):
        label = f"{expected['id']} line {bar['line']}"
        dims = bar["dimensions"]
        assert codes[actual.account_id] == bar["account"], label
        assert actual.side == bar["side"], label
        assert actual.currency_code == bar["txn_currency"], label
        assert actual.transaction_amount_minor == bar["txn_amount_minor"], label
        assert actual.exchange_rate == bar["rate"], label
        assert actual.functional_amount_minor == bar["functional_amount_minor"], label
        assert projects.get(actual.project_id) == dims.get("project"), label
        kind = next((k for k in ("customer", "supplier") if k in dims), None)
        assert actual.counterparty_type == kind, label
        assert actual.counterparty_code == (dims[kind] if kind else None), label
        if "invoice" in dims:
            assert actual.reference == dims["invoice"], label
        if "bank_account" in dims:
            assert bank_by_gl[actual.account_id] == dims["bank_account"], label


# --- K-J1 / K-J2 -----------------------------------------------------------------------------


def test_k_j1_milestone_invoice_matches_the_bar_line_by_line(ap):
    spec = _contract()
    invoice = _k_invoice(ap)
    m1 = spec["inputs"]["m1_invoice"]
    journal = ap.session.get(JournalHeader, invoice.journal_id)
    assert journal.source == "ar_invoice" and journal.source_reference == m1["id"]
    assert invoice.invoice_number == m1["id"] and invoice.currency_code == "EUR"
    assert invoice.exchange_rate == m1["rate"]  # looked up for the GL date, not typed
    _assert_lines_match(ap, journal, _journal(spec, "K-J1"))
    assert (
        invoice.functional_amount_due_minor == spec["expected"]["figures"]["m1_invoiced_gbp_minor"]
    )
    assert invoice.amount_due_minor == spec["expected"]["figures"]["m1_invoiced_eur_minor"]


def test_k_j2_part_receipt_into_the_eur_bank_account_matches_the_bar(ap):
    spec = _contract()
    figures = spec["expected"]["figures"]
    invoice = _k_invoice(ap)
    bank = _eur_bank(ap)
    receipt = _k_receipt(ap, invoice, bank)

    assert receipt.status == "approved"
    assert receipt.bank_account_id == bank.id
    assert receipt.bank_account_code == spec["inputs"]["receipt"]["account"]
    assert receipt.receipt_rate == _journal(spec, "K-J2")["lines"][0]["rate"]
    journal = ap.session.get(JournalHeader, receipt.journal_id)
    assert journal.source == "ar_receipt"
    assert journal.prepared_by_user_id == ap.u(RECORDER)
    assert journal.approved_by_user_id == ap.u(RECEIPT_APPROVER)
    # Order is bank, 1100, 7100, exactly as the YAML; bank account on the 1020 line via the GL.
    _assert_lines_match(ap, journal, _journal(spec, "K-J2"))

    assert receipt.realised_fx_minor == figures["realised_fx_minor"]
    assert receipt.functional_amount_minor == figures["receipt_gbp_at_0_8710_minor"]
    assert receipt.carrying_amount_minor == figures["debtor_cleared_at_carrying_rate_minor"]

    balance = calculate_outstanding_balance(ap.session, invoice.id)
    assert balance.outstanding_minor == figures["open_debtor_at_31_oct_eur_minor"]
    assert (
        balance.outstanding_carrying_minor
        == (figures["open_debtor_carrying_before_revaluation_minor"])
    )
    assert balance.carrying_amount_minor == balance.outstanding_carrying_minor
    assert balance.last_revaluation is None and balance.revaluation_adjustment_minor == 0
    assert balance.carrying_rate == invoice.exchange_rate  # no revaluation: the document rate
    # The ledger agrees: 1100 for the customer holds the carrying amount, 1020 the receipt.
    customer = spec["inputs"]["customer"]["code"]
    debtor = sum(
        (e.debit_minor - e.credit_minor)
        for e in ap.session.scalars(
            select(LedgerEntry).where(LedgerEntry.counterparty_code == customer)
        )
    )
    assert debtor == figures["open_debtor_carrying_before_revaluation_minor"]


# --- BF-J1 (scenario H) and E3 -----------------------------------------------------------------


def _bayern(ap):
    h = scenario("H")
    spec = _journal(h, "BF-J1")
    expense, payable = spec["lines"]
    supplier_code = payable["dimensions"]["supplier"]
    ap_engine.create_supplier(
        ap.session,
        ap.u("sophie.hartley"),
        {
            "company_id": ap.mcuk,
            "code": supplier_code,
            "name": "Bayern Fertigteile GmbH",
            "country_code": "DE",
            "currency_code": expense["txn_currency"],
            "payment_terms_days": 30,
            "supplier_type": "materials",
        },
    )
    invoice = ap_engine.create_invoice_draft(
        ap.session,
        ap.u("sophie.hartley"),
        {
            "company_id": ap.mcuk,
            "invoice_type": "standard",
            "counterparty_code": supplier_code,
            "supplier_invoice_number": payable["dimensions"]["invoice"],
            "invoice_date": spec["gl_date"],
            "lines": [
                {
                    "account_code": expense["account"],
                    "description": "Precast units",
                    "project_code": expense["dimensions"]["project"],
                    "amount_minor": expense["txn_amount_minor"],
                }
            ],
        },
    )
    ap_engine.submit_invoice(ap.session, ap.u("sophie.hartley"), invoice.id)
    ap_engine.approve_invoice(ap.session, ap.u(APPROVER), invoice.id)
    ap.session.commit()
    return invoice, spec


def test_bf_j1_bayern_invoice_matches_scenario_h_and_carries_e3(ap):
    invoice, spec = _bayern(ap)
    journal = ap.session.get(JournalHeader, invoice.journal_id)
    assert invoice.currency_code == spec["lines"][0]["txn_currency"]
    ap_world.assert_journal_matches_bar(ap, journal, spec)
    assert invoice.supplier_invoice_number == spec["lines"][1]["dimensions"]["invoice"]

    (e3,) = [
        item
        for item in scenario("E")["inputs"]["open_foreign_currency_monetary_balances"]
        if item["item"] == "E3"
    ]
    balance = ap_engine.calculate_invoice_balance(ap.session, invoice.id)
    assert balance["open_minor"] == e3["eur_balance_minor"]
    assert balance["carrying_amount_minor"] == e3["gbp_carrying_minor"]
    assert balance["open_carrying_minor"] == e3["gbp_carrying_minor"]
    assert e3["gbp_carrying_side"] == "Cr"  # a liability: carried as a credit
    assert balance["last_revaluation"] is None and balance["revaluation_adjustment_minor"] == 0
    assert balance["carrying_rate"] == invoice.exchange_rate


# --- scenario A re-run through the Day 3 path --------------------------------------------------


def test_scenario_a_is_unchanged_by_the_day_5_settlement_changes(ap):
    a = scenario("A")
    figures = a["expected"]["figures"]
    a_j2 = bank_world.post_scenario_a_payment(ap)
    payment = ap.session.scalars(
        select(SupplierPayment).where(
            SupplierPayment.payment_number == a["inputs"]["payment"]["id"]
        )
    ).one()
    invoice = ap.session.scalars(
        select(SupplierInvoice).where(
            SupplierInvoice.supplier_invoice_number == a["inputs"]["supplier_invoice"]["id"]
        )
    ).one()
    a_j1 = ap.session.get(JournalHeader, invoice.journal_id)
    ap_world.assert_journal_matches_bar(ap, a_j1, _journal(a, "A-J1"))
    ap_world.assert_journal_matches_bar(ap, a_j2, _journal(a, "A-J2"))
    assert [x.line_number for x in _lines(ap, a_j2.id)] == [1, 2, 3]  # 2100, 7100, bank
    assert payment.realised_fx_minor == figures["realised_fx_minor"]
    assert payment.functional_paid_minor == figures["gbp_paid_at_0_8700_minor"]
    assert invoice.functional_total_minor == figures["invoice_gbp_at_0_8650_minor"]
    assert payment.carrying_amount_minor == figures["invoice_gbp_at_0_8650_minor"]
    # The default bank account is the company's GBP operating account on 1010: path unchanged.
    batch = ap.session.get(PaymentBatch, payment.payment_batch_id)
    bank = ap.session.get(BankAccount, batch.bank_account_id)
    assert batch.bank_account_code == a["inputs"]["payment"]["from_account"]
    assert bank.currency_code == "GBP" and bank.code.startswith("BA-UK-GBP")
    assert ap_engine.calculate_invoice_balance(ap.session, invoice.id)["open_minor"] == 0
    assert figures["supplier_balance_after_payment_minor"] == 0


# --- a revaluation between part receipt and full receipt (fixture, non-bar rates) -------------


def _insert_rate(ap, on: date, rate: str) -> None:
    ap.session.add(
        ExchangeRate(
            from_currency="EUR", to_currency="GBP", rate_date=on, rate=rate, source="manual"
        )
    )
    ap.session.flush()


def test_a_full_receipt_after_a_revaluation_clears_the_revalued_carrying_amount(ap):
    spec = _contract()
    figures = spec["expected"]["figures"]
    customer = spec["inputs"]["customer"]["code"]
    invoice = _k_invoice(ap)
    bank = _eur_bank(ap)
    _k_receipt(ap, invoice, bank)
    # Test rates (NOT bar rates): a later closing rate for a posted revaluation fixture, and the
    # receipt-date rate of the full receipt.
    closing_on, receipt_on = date(2026, 11, 5), date(2026, 11, 6)
    closing, receipt_rate = "0.8800", "0.8900"
    _insert_rate(ap, closing_on, closing)
    _insert_rate(ap, receipt_on, receipt_rate)
    open_eur = figures["open_debtor_at_31_oct_eur_minor"]
    carrying_before = figures["open_debtor_carrying_before_revaluation_minor"]
    revalued = _half_up(open_eur, closing)
    revaluation = post_revaluation_fixture(
        ap.session,
        company_id=ap.mcuk,
        preparer=ap.u("harriet.lowe"),
        approver=ap.u(RECEIPT_APPROVER),
        revaluation_date=closing_on,
        number="FXR-UK-2026-11-01",
        items=[
            {
                "item_kind": "debtor",
                "account_code": "1100",
                "currency": "EUR",
                "closing_rate": closing,
                "transaction_balance_minor": open_eur,
                "carrying_minor": carrying_before,
                "counterparty_type": "customer",
                "counterparty_code": customer,
                "reference": invoice.invoice_number,
                "customer_invoice_id": invoice.id,
            }
        ],
    )
    ap.session.commit()
    assert revaluation.status == "posted"

    balance = calculate_outstanding_balance(ap.session, invoice.id)
    assert balance.outstanding_minor == open_eur  # the EUR balance is untouched
    assert balance.outstanding_carrying_minor == revalued  # carrying = revalued amount
    assert balance.revaluation_adjustment_minor == revalued - carrying_before
    assert balance.carrying_rate == closing  # the latest posted revaluation's closing rate
    assert balance.last_revaluation.revaluation_number == revaluation.revaluation_number
    assert balance.last_revaluation.closing_rate == closing
    assert balance.last_revaluation.adjustment_minor == revalued - carrying_before

    full = _receipt(ap, invoice, bank, amount=open_eur, on=receipt_on.isoformat())
    received = _half_up(open_eur, receipt_rate)
    assert full.functional_amount_minor == received
    assert full.carrying_amount_minor == revalued  # clears the revalued carrying amount
    assert full.realised_fx_minor == received - revalued  # measured against it
    lines = _lines(ap, full.journal_id)
    assert [(x.side, x.account_id) for x in lines][-1][0] == "Cr"  # 7100 gain
    cleared = [x for x in lines if _account_codes(ap)[x.account_id] == "1100"]
    assert [(x.exchange_rate, x.functional_amount_minor) for x in cleared] == [(closing, revalued)]
    header = ap.session.get(JournalHeader, full.journal_id)
    assert header.total_debit_minor == header.total_credit_minor
    final = calculate_outstanding_balance(ap.session, invoice.id)
    assert (final.outstanding_minor, final.outstanding_carrying_minor) == (0, 0)
    debtor = sum(
        (e.debit_minor - e.credit_minor)
        for e in ap.session.scalars(
            select(LedgerEntry).where(LedgerEntry.counterparty_code == customer)
        )
    )
    assert debtor == 0  # the ledger agrees: nothing left on 1100


@pytest.mark.parametrize("part", [10_000_000, 1])
def test_a_part_receipt_after_a_revaluation_clears_at_the_closing_rate(ap, part):
    spec = _contract()
    figures = spec["expected"]["figures"]
    customer = spec["inputs"]["customer"]["code"]
    invoice = _k_invoice(ap)
    bank = _eur_bank(ap)
    _k_receipt(ap, invoice, bank)
    closing_on, receipt_on = date(2026, 11, 5), date(2026, 11, 6)
    _insert_rate(ap, closing_on, "0.8800")
    _insert_rate(ap, receipt_on, "0.8900")
    open_eur = figures["open_debtor_at_31_oct_eur_minor"]
    post_revaluation_fixture(
        ap.session,
        company_id=ap.mcuk,
        preparer=ap.u("harriet.lowe"),
        approver=ap.u(RECEIPT_APPROVER),
        revaluation_date=closing_on,
        number="FXR-UK-2026-11-01",
        items=[
            {
                "item_kind": "debtor",
                "account_code": "1100",
                "currency": "EUR",
                "closing_rate": "0.8800",
                "transaction_balance_minor": open_eur,
                "carrying_minor": figures["open_debtor_carrying_before_revaluation_minor"],
                "counterparty_type": "customer",
                "counterparty_code": customer,
                "reference": invoice.invoice_number,
                "customer_invoice_id": invoice.id,
            }
        ],
    )
    ap.session.commit()
    receipt = _receipt(ap, invoice, bank, amount=part, on=receipt_on.isoformat())
    assert receipt.carrying_amount_minor == _half_up(part, "0.8800")
    assert receipt.realised_fx_minor == _half_up(part, "0.8900") - _half_up(part, "0.8800")
    balance = calculate_outstanding_balance(ap.session, invoice.id)
    assert balance.outstanding_minor == open_eur - part
    assert balance.outstanding_carrying_minor == _half_up(open_eur, "0.8800") - _half_up(
        part, "0.8800"
    )
