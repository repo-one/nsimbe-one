"""Self-billed supplier invoice from an approved timesheet (approved hours only).

The invoice is built here and created through the AP engine (`create_invoice_draft`), so it then
flows through invoice submission, approval and payment like any supplier invoice. One line: the
approved hours at the assignment rate to account 5200 and the assignment project (bar B-J1 has a
single 5200 line). Disputed hours never appear on it.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ar.common import (
    as_date,
    audit,
    err,
    invalid_status,
    require_user,
    segregation,
)
from app.engines.contractors.timesheets import calculate_approved_payable
from app.models import Contractor, ContractorAssignment, Project, SupplierInvoice, Timesheet

SELF_BILL_ACCOUNT = "5200"


def _default_number(timesheet: Timesheet, invoice_date: date) -> str | None:
    """SB-UK-YYYY-NNNN with the timesheet's year and digits, or None (the AP engine numbers it)
    when the timesheet year is not the invoice year (the series is year-scoped)."""
    parts = timesheet.timesheet_number.split("-")  # TS-UK-YYYY-NNNN
    if len(parts) != 4 or parts[2] != str(invoice_date.year):
        return None
    return f"SB-{parts[1]}-{parts[2]}-{parts[3]}"


def create_self_bill(
    session: Session,
    user_id: int,
    timesheet_id: int,
    invoice_date: date | str,
    number: str | None = None,
):
    """Create the draft self-billed invoice for an approved or partially approved timesheet.

    One per timesheet; the creator must not be the timesheet approver (403
    `segregation_of_duties`). Returns the supplier invoice (draft).
    """
    require_user(session, user_id)
    invoice_date = as_date(invoice_date, "invoice_date")
    timesheet = session.get(Timesheet, timesheet_id)
    if timesheet is None:
        raise err("not_found", "Timesheet not found.", 404)
    if timesheet.status not in ("approved", "partially_approved"):
        raise invalid_status("timesheet", timesheet.status, "approved or partially approved")
    if user_id == timesheet.approved_by_user_id:
        raise segregation("The self-bill preparer must be a different user from the approver.")
    if session.scalars(
        select(SupplierInvoice.id).where(SupplierInvoice.timesheet_id == timesheet.id)
    ).first():
        raise err("self_bill_exists", f"{timesheet.timesheet_number} already has a self-bill.", 409)
    try:
        from app.engines.ap.invoices import create_invoice_draft
    except ImportError as error:  # pragma: no cover - AP engine is part of Day 3
        raise err("ap_engine_unavailable", "The AP engine is not available.", 501) from error
    assignment = session.get(ContractorAssignment, timesheet.assignment_id)
    contractor = session.get(Contractor, assignment.contractor_id)
    project = session.get(Project, assignment.project_id)
    payable = calculate_approved_payable(timesheet)
    data = {
        "company_id": timesheet.company_id,
        "invoice_type": "self_billed",
        "counterparty_code": contractor.code,
        "timesheet_id": timesheet.id,
        "supplier_invoice_number": number or _default_number(timesheet, invoice_date),
        "invoice_date": invoice_date,
        "description": f"Self-bill for approved timesheet {timesheet.timesheet_number}",
        "lines": [
            {
                "description": (
                    f"{assignment.description}: {payable.hours_approved_centi / 100:.2f} approved "
                    f"hours, timesheet {timesheet.timesheet_number}"
                ),
                "account_code": SELF_BILL_ACCOUNT,
                "project_code": project.code,
                "quantity_centi": payable.hours_approved_centi,
                "unit_price_minor": assignment.hourly_rate_minor,
            }
        ],
    }
    invoice = create_invoice_draft(session, user_id, data)
    audit(
        session,
        user_id,
        timesheet.company_id,
        "timesheet",
        timesheet.id,
        "self_billed",
        number=timesheet.timesheet_number,
        self_bill=invoice.supplier_invoice_number,
        supplier_invoice_id=invoice.id,
        amount_minor=invoice.total_minor,
    )
    return invoice
