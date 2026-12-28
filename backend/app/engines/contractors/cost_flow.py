"""Timesheet cost flow (Day 7 AC7, bar scenario B): one read-only view that follows a contractor
timesheet from hours to the ledger, the project's actual cost and the bank.

    timesheet -> self-bill -> B-J1 -> Day 6 project actual-cost line(s) -> payment -> B-J2

Nothing here posts, creates or changes a row: every step is read from the Day 3/4/6 records that
already exist (the self-bill and its journal, the payment batch and its journal, the Day 6
`calculate_project_actuals` lines, Day 4's `resolve_bank_refs`). A step that has not happened yet
(no self-bill, not paid) is None and is listed in `reconciliation.missing`.

Reconciliation (all in minor units of the assignment currency, which is the company's currency on
Day 3): approved hours x rate = self-bill total = the B-J1 5200 line = the project actual cost from
this timesheet = the amount paid. Disputed hours have no journal line, ledger entry, accrual,
payable or payment; the disputed value is shown as a contingent liability, disclosed and not
provided (IAS 37.86; no provision under IAS 37.14), with the dispute reason.
"""

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.engines.contractors.timesheets import calculate_approved_payable
from app.engines.errors import DocumentError
from app.models import (
    ChartOfAccount,
    Contractor,
    ContractorAssignment,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    PaymentBatch,
    PaymentBatchLine,
    Project,
    SupplierInvoice,
    SupplierPayment,
    Timesheet,
)

SELF_BILL_ACCOUNT = "5200"
PAYABLE_ACCOUNT = "2100"
ACCRUAL_ACCOUNT = "2150"
SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$"}


def _hours(centi: int) -> str:
    return f"{centi // 100}.{centi % 100:02d}"


def _money(minor: int, currency: str) -> str:
    symbol = SYMBOLS.get(currency, f"{currency} ")
    return f"{symbol}{minor // 100:,}.{minor % 100:02d}"


def _status_text(timesheet: Timesheet) -> str:
    text = timesheet.status.replace("_", " ")
    disputed = timesheet.hours_disputed_centi or 0
    return f"{text}; {_hours(disputed)} h disputed" if disputed else text


def _journal_view(session: Session, journal: JournalHeader) -> dict[str, Any]:
    from app.engines.banking.matching import resolve_bank_refs

    accounts = {a.id: a.code for a in session.scalars(select(ChartOfAccount))}
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    rows = list(
        session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal.id)
            .order_by(JournalLine.line_number)
        )
    )
    entry_by_line = dict(
        session.execute(
            select(LedgerEntry.journal_line_id, LedgerEntry.id).where(
                LedgerEntry.journal_id == journal.id
            )
        ).all()
    )
    refs = resolve_bank_refs(session, list(entry_by_line.values()))
    lines = []
    for row in rows:
        entry_id = entry_by_line.get(row.id)
        bank_ref = row.bank_ref or (refs.get(entry_id) if entry_id else None)
        lines.append(
            {
                "line": row.line_number,
                "account": accounts[row.account_id],
                "side": row.side,
                "currency_code": row.currency_code,
                "transaction_amount_minor": row.transaction_amount_minor,
                "exchange_rate": row.exchange_rate,
                "functional_amount_minor": row.functional_amount_minor,
                "project": projects.get(row.project_id),
                "counterparty_type": row.counterparty_type,
                "counterparty_code": row.counterparty_code,
                "bank_ref": bank_ref,
            }
        )
    return {
        "journal_id": journal.id,
        "journal_number": journal.journal_number,
        "source": journal.source,
        "source_reference": journal.source_reference,
        "gl_date": journal.gl_date,
        "status": journal.status,
        "description": journal.description,
        "total_debit_minor": journal.total_debit_minor,
        "total_credit_minor": journal.total_credit_minor,
        "lines": lines,
    }


def _sum(view: dict[str, Any] | None, account: str, side: str) -> int:
    if view is None:
        return 0
    return sum(
        line["functional_amount_minor"]
        for line in view["lines"]
        if line["account"] == account and line["side"] == side
    )


def timesheet_cost_flow(session: Session, timesheet_id: int, as_at: date | None = None) -> dict:
    """The cost-flow view of one timesheet (see the module docstring). Read-only.

    `as_at` is the Day 6 project-actuals date; default the latest GL date of the timesheet's
    journals (so every journal of this flow is included)."""
    from app.engines.projects.actuals import calculate_project_actuals

    timesheet = session.get(Timesheet, timesheet_id)
    if timesheet is None:
        raise DocumentError("not_found", "Timesheet not found.", 404)
    assignment = session.get(ContractorAssignment, timesheet.assignment_id)
    contractor = session.get(Contractor, assignment.contractor_id)
    project = session.get(Project, assignment.project_id)
    payable = calculate_approved_payable(timesheet)
    currency = payable.currency_code

    invoice = session.scalars(
        select(SupplierInvoice).where(SupplierInvoice.timesheet_id == timesheet.id)
    ).first()
    b_j1_header = (
        session.get(JournalHeader, invoice.journal_id) if invoice and invoice.journal_id else None
    )
    b_j1 = _journal_view(session, b_j1_header) if b_j1_header else None

    payment = None
    payment_journal = None
    if invoice is not None:
        payment = session.scalars(
            select(SupplierPayment)
            .join(PaymentBatchLine, PaymentBatchLine.supplier_payment_id == SupplierPayment.id)
            .where(PaymentBatchLine.supplier_invoice_id == invoice.id)
            .order_by(SupplierPayment.id)
        ).first()
    if payment is not None and payment.journal_id:
        payment_journal = session.get(JournalHeader, payment.journal_id)
    b_j2 = _journal_view(session, payment_journal) if payment_journal else None
    batch = session.get(PaymentBatch, payment.payment_batch_id) if payment else None

    journal_dates = [h.gl_date for h in (b_j1_header, payment_journal) if h is not None]
    actuals_as_at = as_at or (max(journal_dates) if journal_dates else timesheet.submitted_date)
    actual_lines: list[dict[str, Any]] = []
    if b_j1_header is not None:
        result = calculate_project_actuals(session, project.id, actuals_as_at)
        actual_lines = [
            {**line, "project_code": project.code}
            for line in result["lines"]
            if line["journal_id"] == b_j1_header.id
        ]
    actual_from_timesheet = sum(line["amount_minor"] for line in actual_lines)

    # Journals that reference this timesheet / self-bill (links and the numbers in the headers).
    linked_ids = {h.id for h in (b_j1_header, payment_journal) if h is not None}
    numbers = [timesheet.timesheet_number] + ([invoice.supplier_invoice_number] if invoice else [])
    conditions = [JournalHeader.source_reference.in_(numbers)]
    conditions += [JournalHeader.description.like(f"%{n}%") for n in numbers]
    referencing = (
        set(session.scalars(select(JournalHeader.id).where(or_(*conditions)))) | linked_ids
    )

    # The reconciliation: five figures that must be equal.
    five = {
        "approved_hours_x_rate_minor": payable.approved_payable_minor,
        "self_bill_total_minor": invoice.total_minor if invoice else None,
        "journal_5200_line_minor": _sum(b_j1, SELF_BILL_ACCOUNT, "Dr") if b_j1 else None,
        "project_actual_from_timesheet_minor": actual_from_timesheet if b_j1 else None,
        "amount_paid_minor": payment.amount_minor if payment else None,
    }
    present = {k: v for k, v in five.items() if v is not None}
    missing = [k for k, v in five.items() if v is None]
    reconciled = len(set(present.values())) == 1 and not missing

    # Disputed hours: nothing may exist for them in the books.
    disputed_minor = payable.disputed_value_minor
    approved_minor = payable.approved_payable_minor
    posted_5200 = _sum(b_j1, SELF_BILL_ACCOUNT, "Dr")
    posted_2100_cr = _sum(b_j1, PAYABLE_ACCOUNT, "Cr")
    paid_2100_dr = _sum(b_j2, PAYABLE_ACCOUNT, "Dr")
    accrual_id = session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == ACCRUAL_ACCOUNT)
    ).first()
    accrual_entries = 0
    if accrual_id is not None:
        accrual_entries = session.scalar(
            select(func.count())
            .select_from(LedgerEntry)
            .where(
                LedgerEntry.company_id == timesheet.company_id,
                LedgerEntry.account_id == accrual_id,
                or_(
                    LedgerEntry.counterparty_code == contractor.code,
                    LedgerEntry.project_id == project.id,
                ),
            )
        )
    contingent = None
    if disputed_minor > 0 or (timesheet.hours_disputed_centi or 0) > 0:
        contingent = {
            "hours_disputed": _hours(timesheet.hours_disputed_centi or 0),
            "amount_minor": disputed_minor,
            "currency_code": currency,
            "dispute_reason": timesheet.dispute_reason,
            "recognition": "disclosed_not_provided",
            "standard": "IAS 37.86",
            "statement": (
                f"Contingent liability of {_money(disputed_minor, currency)} (IAS 37.86): "
                "disclosed, not provided. The obligation is judged not probable, so there is no "
                "provision (IAS 37.14), no accrual and no payment for the disputed hours. "
                f"Reason: {timesheet.dispute_reason}"
            ),
        }

    outstanding = None
    if b_j1 is not None:
        outstanding = posted_2100_cr - paid_2100_dr

    return {
        "timesheet": {
            "id": timesheet.id,
            "number": timesheet.timesheet_number,
            "status": timesheet.status,
            "status_text": _status_text(timesheet),
            "period_start": timesheet.period_start,
            "period_end": timesheet.period_end,
            "submitted_date": timesheet.submitted_date,
            "approved_by_user_id": timesheet.approved_by_user_id,
            "approved_at": timesheet.approved_at,
            "dispute_reason": timesheet.dispute_reason,
            "assignment_number": assignment.assignment_number,
            "contractor_code": contractor.code,
            "contractor_name": contractor.name,
            "project_code": project.code,
            "hourly_rate_minor": payable.hourly_rate_minor,
            "currency_code": currency,
        },
        "hours": {
            "submitted_centi": payable.hours_submitted_centi,
            "approved_centi": payable.hours_approved_centi,
            "disputed_centi": payable.hours_disputed_centi,
            "submitted": _hours(payable.hours_submitted_centi),
            "approved": _hours(payable.hours_approved_centi),
            "disputed": _hours(payable.hours_disputed_centi),
        },
        "values": {
            "submitted_value_not_posted_minor": payable.submitted_value_minor,
            "approved_hours_payable_minor": payable.approved_payable_minor,
            "disputed_value_not_posted_minor": payable.disputed_value_minor,
        },
        "self_bill": (
            {
                "id": invoice.id,
                "number": invoice.supplier_invoice_number,
                "status": invoice.status,
                "invoice_date": invoice.invoice_date,
                "total_minor": invoice.total_minor,
                "journal_id": invoice.journal_id,
            }
            if invoice
            else None
        ),
        "b_j1": b_j1,
        "project_actual": {
            "project_code": project.code,
            "as_at": actuals_as_at,
            "category": actual_lines[0]["category"] if actual_lines else None,
            "lines": actual_lines,
            "from_this_timesheet_minor": actual_from_timesheet,
        },
        "payment": (
            {
                "id": payment.id,
                "number": payment.payment_number,
                "amount_minor": payment.amount_minor,
                "currency_code": payment.currency_code,
                "payment_date": batch.payment_date if batch else None,
                "batch_number": batch.batch_number if batch else None,
                "batch_status": batch.status if batch else None,
                "journal_id": payment.journal_id,
            }
            if payment
            else None
        ),
        "b_j2": b_j2,
        "reconciliation": {
            **five,
            "reconciled": reconciled,
            "missing": missing,
            "difference_minor": (max(present.values()) - min(present.values())) if present else 0,
        },
        "disputed": {
            "contingent_liability": contingent,
            "posted_5200_minor": posted_5200,
            "posted_5200_over_approved_minor": posted_5200 - approved_minor if b_j1 else 0,
            "payable_2100_over_approved_minor": posted_2100_cr - approved_minor if b_j1 else 0,
            "paid_over_approved_minor": (payment.amount_minor - approved_minor) if payment else 0,
            "accrual_2150_entries": accrual_entries,
            "has_no_books_effect": (
                (posted_5200 - approved_minor if b_j1 else 0) == 0
                and (posted_2100_cr - approved_minor if b_j1 else 0) == 0
                and ((payment.amount_minor - approved_minor) if payment else 0) == 0
                and accrual_entries == 0
            ),
        },
        "journals_referencing": {
            "count": len(referencing),
            "journal_ids": sorted(referencing),
        },
        "figures": {
            "hours_submitted": _hours(payable.hours_submitted_centi),
            "hours_approved": _hours(payable.hours_approved_centi),
            "hours_disputed": _hours(payable.hours_disputed_centi),
            "submitted_value_not_posted_minor": payable.submitted_value_minor,
            "approved_hours_payable_minor": payable.approved_payable_minor,
            "disputed_value_not_posted_minor": payable.disputed_value_minor,
            "project_cost_from_timesheet_minor": actual_from_timesheet,
            "amount_paid_minor": payment.amount_minor if payment else 0,
            "contractor_balance_after_payment_minor": outstanding,
            "timesheet_status": _status_text(timesheet),
        },
    }
