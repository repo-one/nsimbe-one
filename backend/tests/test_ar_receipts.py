"""Day 3 P3: receipts, allocation, partial and foreign-currency settlement, SoD and audit."""

from datetime import date

import ar_world
import pytest
from ar_world import ledger_balance
from gl_world import set_period_status
from sqlalchemy import func, select

from app.engines.ar import (
    allocate_receipt,
    approve_customer_invoice,
    approve_receipt,
    calculate_outstanding_balance,
    calculate_realised_fx,
    create_customer_invoice_draft,
    create_receipt_draft,
    reject_receipt,
    submit_customer_invoice,
    submit_receipt,
    update_receipt_draft,
)
from app.engines.errors import DocumentError
from app.models import AuditLog, ChartOfAccount, Customer, JournalHeader, LedgerEntry

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

PREPARER, APPROVER = "emma.whitfield", "james.holloway"
RECORDER, RECEIPT_APPROVER = "emma.whitfield", "richard.ashworth"


def _error(call) -> DocumentError:
    with pytest.raises(DocumentError) as info:
        call()
    return info.value


def _invoice(aw, amount=100_000, customer="CUS-UK-TEST", date_="2026-10-12", approve=True, **more):
    invoice = create_customer_invoice_draft(
        aw.session,
        aw.uid(PREPARER),
        {
            "company_id": aw.mcuk,
            "customer_code": customer,
            "invoice_date": date_,
            "lines": [{"description": "Works", "project_code": "TIU", "amount_minor": amount}],
            **more,
        },
    )
    if approve:
        submit_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id)
        approve_customer_invoice(aw.session, aw.uid(APPROVER), invoice.id)
    aw.session.commit()
    return invoice


def _receipt_data(aw, allocations, amount, customer="CUS-UK-TEST", currency="GBP", on="2026-10-20"):
    return {
        "company_id": aw.mcuk,
        "customer_code": customer,
        "receipt_date": on,
        "amount_minor": amount,
        "currency_code": currency,
        "payer_reference": "PAYER REF 1",
        "allocations": [{"invoice_id": i.id, "amount_minor": a} for i, a in allocations],
    }


def _record_and_approve(aw, allocations, amount, **kw):
    receipt = create_receipt_draft(
        aw.session, aw.uid(RECORDER), _receipt_data(aw, allocations, amount, **kw)
    )
    submit_receipt(aw.session, aw.uid(RECORDER), receipt.id)
    approve_receipt(aw.session, aw.uid(RECEIPT_APPROVER), receipt.id)
    aw.session.commit()
    return receipt


def test_partial_receipt_on_a_gbp_invoice_leaves_the_rest_outstanding(aw):
    invoice = _invoice(aw)
    receipt = _record_and_approve(aw, [(invoice, 40_000)], 40_000)
    balance = calculate_outstanding_balance(aw.session, invoice.id)
    assert (balance.received_minor, balance.outstanding_minor) == (40_000, 60_000)
    assert balance.outstanding_carrying_minor == 60_000
    lines = ar_world.journal_lines(aw.session, receipt.journal_id)
    assert [(ln.side, ln.functional_amount_minor) for ln in lines] == [
        ("Dr", 40_000),
        ("Cr", 40_000),
    ]
    assert ledger_balance(aw.session, aw.mcuk, "1100", counterparty="CUS-UK-TEST") == 60_000
    second = _record_and_approve(aw, [(invoice, 60_000)], 60_000, on="2026-10-21")
    assert second.receipt_number == "RCT-UK-0002"
    assert calculate_outstanding_balance(aw.session, invoice.id).outstanding_minor == 0
    assert ledger_balance(aw.session, aw.mcuk, "1100", counterparty="CUS-UK-TEST") == 0
    assert ledger_balance(aw.session, aw.mcuk, "1010") == 100_000


def test_one_receipt_can_clear_several_invoices(aw):
    first, second = _invoice(aw, 10_000), _invoice(aw, 25_000, date_="2026-10-13")
    receipt = _record_and_approve(aw, [(first, 10_000), (second, 20_000)], 30_000)
    lines = ar_world.journal_lines(aw.session, receipt.journal_id)
    assert [(ln.side, ln.reference) for ln in lines] == [
        ("Dr", receipt.receipt_number),
        ("Cr", first.invoice_number),
        ("Cr", second.invoice_number),
    ]
    assert calculate_outstanding_balance(aw.session, second.id).outstanding_minor == 5_000


def test_allocation_must_total_the_receipt_and_fit_the_invoice(aw):
    invoice = _invoice(aw)
    session, user = aw.session, aw.uid(RECORDER)
    short = _receipt_data(aw, [(invoice, 30_000)], 40_000)
    error = _error(lambda: create_receipt_draft(session, user, short))
    assert error.code == "allocation_mismatch" and error.extra["unallocated_minor"] == 10_000
    over = _receipt_data(aw, [(invoice, 100_001)], 100_001)
    assert _error(lambda: create_receipt_draft(session, user, over)).code == "over_allocated"
    none = _receipt_data(aw, [], 10)
    assert _error(lambda: create_receipt_draft(session, user, none)).code == "allocation_required"
    twice = _receipt_data(aw, [(invoice, 10), (invoice, 10)], 20)
    assert _error(lambda: create_receipt_draft(session, user, twice)).code == "duplicate_allocation"
    wrong_currency = _receipt_data(aw, [(invoice, 10)], 10, currency="EUR")
    assert _error(lambda: create_receipt_draft(session, user, wrong_currency)).code == (
        "currency_mismatch"
    )
    early = _receipt_data(aw, [(invoice, 10)], 10, on="2026-10-11")
    assert _error(lambda: create_receipt_draft(session, user, early)).code == (
        "receipt_before_invoice"
    )
    draft_invoice = _invoice(aw, approve=False)
    unapproved = _receipt_data(aw, [(draft_invoice, 10)], 10)
    assert _error(lambda: create_receipt_draft(session, user, unapproved)).code == (
        "invoice_not_approved"
    )
    assert ledger_balance(session, aw.mcuk, "1010") == 0


def test_invoice_of_another_customer_is_refused(aw):
    other = _invoice(aw)
    data = _receipt_data(aw, [(other, 10)], 10, customer="CUS-UK-THAMES")
    assert _error(lambda: create_receipt_draft(aw.session, aw.uid(RECORDER), data)).code == (
        "unknown_invoice"
    )


def test_approver_must_differ_from_recorder_and_status_rules(aw):
    invoice = _invoice(aw)
    session = aw.session
    receipt = create_receipt_draft(
        session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 10_000)], 10_000)
    )
    assert _error(lambda: approve_receipt(session, aw.uid(RECEIPT_APPROVER), receipt.id)).code == (
        "invalid_status"
    )
    submit_receipt(session, aw.uid(RECORDER), receipt.id)
    error = _error(lambda: approve_receipt(session, aw.uid(RECORDER), receipt.id))
    assert error.code == "segregation_of_duties" and error.http_status == 403
    assert receipt.status == "pending_approval" and receipt.journal_id is None
    reject_receipt(session, aw.uid(RECEIPT_APPROVER), receipt.id, "Wrong payer")
    assert receipt.status == "rejected"
    assert calculate_outstanding_balance(session, invoice.id).received_minor == 0


def test_update_replaces_allocations_while_draft(aw):
    invoice = _invoice(aw)
    receipt = create_receipt_draft(
        aw.session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 10_000)], 10_000)
    )
    update_receipt_draft(
        aw.session, aw.uid(RECORDER), receipt.id, _receipt_data(aw, [(invoice, 20_000)], 20_000)
    )
    assert receipt.amount_minor == 20_000
    submit_receipt(aw.session, aw.uid(RECORDER), receipt.id)
    error = _error(
        lambda: update_receipt_draft(
            aw.session, aw.uid(RECORDER), receipt.id, _receipt_data(aw, [(invoice, 5)], 5)
        )
    )
    assert error.code == "invalid_status"


def test_two_drafts_cannot_both_be_approved_for_the_same_balance(aw):
    invoice = _invoice(aw)
    session = aw.session
    first = create_receipt_draft(
        session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 100_000)], 100_000)
    )
    second = create_receipt_draft(
        session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 100_000)], 100_000)
    )
    submit_receipt(session, aw.uid(RECORDER), first.id)
    approve_receipt(session, aw.uid(RECEIPT_APPROVER), first.id)
    error = _error(lambda: submit_receipt(session, aw.uid(RECORDER), second.id))
    assert error.code == "over_allocated"
    assert second.status == "draft"


def test_closed_period_refuses_submit_and_approve(aw):
    invoice = _invoice(aw)
    session = aw.session
    receipt = create_receipt_draft(
        session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 10_000)], 10_000)
    )
    set_period_status(aw.world, "MCUK", "Oct 2026", "closed")
    assert _error(lambda: submit_receipt(session, aw.uid(RECORDER), receipt.id)).code == (
        "period_not_open"
    )
    set_period_status(aw.world, "MCUK", "Oct 2026", "open")
    submit_receipt(session, aw.uid(RECORDER), receipt.id)
    set_period_status(aw.world, "MCUK", "Oct 2026", "closed")
    error = _error(lambda: approve_receipt(session, aw.uid(RECEIPT_APPROVER), receipt.id))
    assert error.code == "period_not_open" and error.http_status == 409
    assert receipt.status == "pending_approval" and receipt.journal_id is None


def test_foreign_currency_receipt_books_a_realised_fx_gain(aw):
    ar_world.add_eur_customer(aw)
    invoice = _invoice(aw, 1_000_000, customer="CUS-DE-EURO", date_="2026-10-05")
    assert invoice.functional_amount_due_minor == 865_000
    receipt = _record_and_approve(
        aw, [(invoice, 1_000_000)], 1_000_000, customer="CUS-DE-EURO", currency="EUR"
    )
    assert receipt.receipt_rate == "0.8800" and receipt.functional_amount_minor == 880_000
    assert receipt.carrying_amount_minor == 865_000 and receipt.realised_fx_minor == 15_000
    lines = ar_world.journal_lines(aw.session, receipt.journal_id)
    shape = [
        (ln.side, ln.currency_code, ln.transaction_amount_minor, ln.exchange_rate)
        + (ln.functional_amount_minor,)
        for ln in lines
    ]
    assert shape == [
        ("Dr", "GBP", 880_000, "1.0000", 880_000),
        ("Cr", "EUR", 1_000_000, "0.8650", 865_000),
        ("Cr", "GBP", 15_000, "1.0000", 15_000),
    ]
    assert lines[1].counterparty_code == "CUS-DE-EURO" and lines[1].reference == (
        invoice.invoice_number
    )
    assert ledger_balance(aw.session, aw.mcuk, "7100") == -15_000  # credit = gain
    assert ledger_balance(aw.session, aw.mcuk, "1100", counterparty="CUS-DE-EURO") == 0
    assert calculate_outstanding_balance(aw.session, invoice.id).outstanding_minor == 0


def test_foreign_currency_receipt_books_a_realised_fx_loss(aw):
    ar_world.add_eur_customer(aw)
    invoice = _invoice(aw, 1_000_000, customer="CUS-DE-EURO", date_="2026-10-05")
    receipt = _record_and_approve(
        aw,
        [(invoice, 1_000_000)],
        1_000_000,
        customer="CUS-DE-EURO",
        currency="EUR",
        on="2026-10-22",
    )
    assert receipt.realised_fx_minor == -15_000
    lines = ar_world.journal_lines(aw.session, receipt.journal_id)
    assert (lines[-1].side, lines[-1].functional_amount_minor) == ("Dr", 15_000)
    assert ledger_balance(aw.session, aw.mcuk, "7100") == 15_000


def test_foreign_currency_invoice_can_be_part_settled_from_day_5(aw):
    """Day 3 refused this (`partial_foreign_settlement`); Day 5 (AC3, K-J2) allows it: the part
    clears HALF_UP(amount x carrying rate) and the rest stays carried."""
    ar_world.add_eur_customer(aw)
    invoice = _invoice(aw, 1_000_000, customer="CUS-DE-EURO", date_="2026-10-05")
    receipt = _record_and_approve(
        aw, [(invoice, 400_000)], 400_000, customer="CUS-DE-EURO", currency="EUR"
    )
    assert receipt.carrying_amount_minor == 346_000  # 400000 x 0.8650
    assert receipt.functional_amount_minor == 352_000  # 400000 x 0.8800 (20 Oct)
    assert receipt.realised_fx_minor == 6_000
    balance = calculate_outstanding_balance(aw.session, invoice.id)
    assert (balance.outstanding_minor, balance.outstanding_carrying_minor) == (600_000, 519_000)
    assert ledger_balance(aw.session, aw.mcuk, "1100", counterparty="CUS-DE-EURO") == 519_000


def test_foreign_receipt_without_a_rate_for_the_date_is_refused(aw):
    ar_world.add_eur_customer(aw)
    invoice = _invoice(aw, 1_000_000, customer="CUS-DE-EURO", date_="2026-10-05")
    data = _receipt_data(
        aw,
        [(invoice, 1_000_000)],
        1_000_000,
        customer="CUS-DE-EURO",
        currency="EUR",
        on="2026-10-21",
    )
    assert _error(lambda: create_receipt_draft(aw.session, aw.uid(RECORDER), data)).code == (
        "rate_not_found"
    )


def test_allocate_receipt_is_a_pure_calculation(aw):
    invoice = _invoice(aw)
    customer = aw.session.scalars(select(Customer).where(Customer.code == "CUS-UK-TEST")).one()
    result = allocate_receipt(
        aw.session,
        company_id=aw.mcuk,
        customer_id=customer.id,
        currency_code="GBP",
        receipt_date=date(2026, 10, 20),
        amount_minor=25_000,
        allocations=[{"invoice_id": invoice.id, "amount_minor": 25_000}],
    )
    assert (result.functional_amount_minor, result.carrying_amount_minor) == (25_000, 25_000)
    assert (
        result.realised_fx_minor == 0 and result.lines[0].invoice_number == invoice.invoice_number
    )
    assert calculate_realised_fx(865_000, 880_000) == 15_000
    assert calculate_realised_fx(865_000, 850_000) == -15_000


def test_receipt_audit_rows(aw):
    invoice = _invoice(aw)
    receipt = _record_and_approve(aw, [(invoice, 10_000)], 10_000)
    rejected = create_receipt_draft(
        aw.session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 5_000)], 5_000)
    )
    submit_receipt(aw.session, aw.uid(RECORDER), rejected.id)
    reject_receipt(aw.session, aw.uid(RECEIPT_APPROVER), rejected.id, "Duplicate of earlier")
    actions = [
        (row.entity_id, row.action)
        for row in aw.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "customer_receipt").order_by(AuditLog.id)
        )
    ]
    assert actions == [
        (str(receipt.id), "customer_receipt.created"),
        (str(receipt.id), "customer_receipt.submitted"),
        (str(receipt.id), "customer_receipt.approved"),
        (str(rejected.id), "customer_receipt.created"),
        (str(rejected.id), "customer_receipt.submitted"),
        (str(rejected.id), "customer_receipt.rejected"),
    ]


def _residue_invoice(aw):
    """EUR, three lines of 101 at 0.8650 and 5% retention: the ledger adds a rounding residue."""
    ar_world.add_eur_customer(aw)
    lines = [
        {"description": f"L{n}", "project_code": "TIU", "amount_minor": 101} for n in (1, 2, 3)
    ]
    return _invoice(
        aw,
        customer="CUS-DE-EURO",
        date_="2026-10-05",
        lines=lines,
        retention_rate="5",
        project_code="TIU",
    )


def _assert_ledger_equals_subledger(aw, invoice, outstanding_carrying, retention):
    session = aw.session
    balance = calculate_outstanding_balance(session, invoice.id)
    assert balance.outstanding_carrying_minor == outstanding_carrying
    assert balance.functional_retention_held_minor == retention
    assert ledger_balance(session, aw.mcuk, "1100", counterparty="CUS-DE-EURO") == (
        outstanding_carrying
    )
    assert ledger_balance(session, aw.mcuk, "1110", counterparty="CUS-DE-EURO") == retention


def test_multi_line_foreign_invoice_carrying_comes_from_the_posted_journal(aw):
    invoice = _residue_invoice(aw)
    assert (invoice.gross_minor, invoice.retention_minor, invoice.amount_due_minor) == (
        303,
        15,
        288,
    )
    # a plain conversion gives 249; the posted journal's residue line makes 1100 hold 248
    assert invoice.functional_amount_due_minor == 248 != 249
    _assert_ledger_equals_subledger(aw, invoice, 248, invoice.functional_retention_minor)
    assert invoice.functional_retention_minor == 13  # 15 x 0.8650 = 12.975


def test_receipt_clears_the_carrying_amount_exactly_with_an_adjustment_line(aw):
    invoice = _residue_invoice(aw)
    retention = invoice.functional_retention_minor
    receipt = _record_and_approve(aw, [(invoice, 288)], 288, customer="CUS-DE-EURO", currency="EUR")
    assert receipt.functional_amount_minor == 253 and receipt.carrying_amount_minor == 248
    assert receipt.realised_fx_minor == 5  # received 253 - carrying 248
    lines = ar_world.journal_lines(aw.session, receipt.journal_id)
    shape = [
        (
            ln.side,
            ln.currency_code,
            ln.transaction_amount_minor,
            ln.functional_amount_minor,
            ln.description,
        )
        for ln in lines
    ]
    assert shape[:3] == [
        ("Dr", "GBP", 253, 253, None),
        ("Cr", "EUR", 288, 249, None),
        ("Dr", "EUR", 0, 1, "Carrying amount adjustment"),
    ]
    assert shape[3][:4] == ("Cr", "GBP", 5, 5)
    assert lines[2].exchange_rate == "0.8650" and lines[2].transaction_amount_minor == 0
    assert lines[2].counterparty_code == "CUS-DE-EURO"
    assert lines[2].reference == invoice.invoice_number
    journal = aw.session.get(JournalHeader, receipt.journal_id)
    assert journal.total_debit_minor == journal.total_credit_minor
    _assert_ledger_equals_subledger(aw, invoice, 0, retention)
    assert ledger_balance(aw.session, aw.mcuk, "7100") == -5
    eur = aw.session.scalars(
        select(func.coalesce(func.sum(LedgerEntry.transaction_amount_minor), 0))
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            ChartOfAccount.code == "1100",
            LedgerEntry.counterparty_code == "CUS-DE-EURO",
            LedgerEntry.transaction_currency_code == "EUR",
            LedgerEntry.debit_minor > 0,
        )
    ).one()
    credit_eur = aw.session.scalars(
        select(func.coalesce(func.sum(LedgerEntry.transaction_amount_minor), 0))
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            ChartOfAccount.code == "1100",
            LedgerEntry.counterparty_code == "CUS-DE-EURO",
            LedgerEntry.transaction_currency_code == "EUR",
            LedgerEntry.credit_minor > 0,
        )
    ).one()
    assert eur - credit_eur == 0  # nothing left in any transaction currency either


def test_no_adjustment_line_when_the_carrying_amount_is_amount_times_rate(aw):
    ar_world.add_eur_customer(aw)
    invoice = _invoice(aw, 1_000_000, customer="CUS-DE-EURO", date_="2026-10-05")
    receipt = _record_and_approve(
        aw, [(invoice, 1_000_000)], 1_000_000, customer="CUS-DE-EURO", currency="EUR"
    )
    lines = ar_world.journal_lines(aw.session, receipt.journal_id)
    assert all(ln.description != "Carrying amount adjustment" for ln in lines)
    assert len(lines) == 3


def test_only_the_recorder_can_update_a_draft_receipt(aw):
    invoice = _invoice(aw)
    receipt = create_receipt_draft(
        aw.session, aw.uid(RECORDER), _receipt_data(aw, [(invoice, 10_000)], 10_000)
    )
    error = _error(
        lambda: update_receipt_draft(
            aw.session, aw.uid("sophie.hartley"), receipt.id, _receipt_data(aw, [(invoice, 5)], 5)
        )
    )
    assert error.code == "forbidden" and error.http_status == 403
    assert receipt.amount_minor == 10_000
