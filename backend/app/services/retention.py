"""Retention schedules, disclosure and releases on certificates (Day 6).

The retention engine (`app.engines.projects.retention`) owns every rule; this module checks the
caller's permission in the contract's company, runs it under the transaction contract and maps the
result to `schemas/projects.py`. Reading retention needs `projects.finance.read`,
`projects.retention.prepare` or `contracts.read`; preparing needs `projects.retention.prepare`;
approving or rejecting needs `projects.finance.approve` (never the preparer).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects import retention as engine
from app.models import (
    Contract,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    JournalHeader,
    Project,
    ProjectRetention,
    ReceiptAllocation,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import projects as schemas
from app.services.documents import Users, journal_link, load_row, require_any, run
from app.services.errors import not_found
from app.services.project_finance import (
    audit_fields,
    check_decision,
    decision_actions,
    functional_currency,
)
from app.services.settings import get_demo_date

READ_CODES = (
    codes.PROJECTS_FINANCE_READ,
    codes.PROJECTS_RETENTION_PREPARE,
    codes.CONTRACTS_READ,
)
LATEST = date(2100, 12, 31)
RECEIPT_STATUS = {
    "awaiting_receipt": "not_received",
    "part_received": "part_received",
    "received": "received",
}


def _customer_ref(db: Session, customer_id: int) -> schemas.CustomerRef:
    customer = db.get(Customer, customer_id)
    return schemas.CustomerRef(id=customer.id, code=customer.code, name=customer.name)


def _receipts(db: Session, invoice: CustomerInvoice | None, as_at: date):
    """Approved receipts allocated to the release invoice, the allocated amount and the status."""
    if invoice is None:
        return "not_received", []
    rows = db.execute(
        select(CustomerReceipt, ReceiptAllocation.amount_minor)
        .join(ReceiptAllocation, ReceiptAllocation.customer_receipt_id == CustomerReceipt.id)
        .where(
            ReceiptAllocation.customer_invoice_id == invoice.id,
            CustomerReceipt.status == "approved",
            CustomerReceipt.receipt_date <= as_at,
        )
        .order_by(CustomerReceipt.receipt_date, CustomerReceipt.id)
    ).all()
    received = sum(amount for _receipt, amount in rows)
    if received >= invoice.amount_due_minor:
        status = "received"
    elif received > 0:
        status = "part_received"
    else:
        status = "not_received"
    receipts = [
        schemas.RetentionReceipt(
            id=receipt.id,
            receipt_number=receipt.receipt_number,
            status=receipt.status,
            amount_minor=amount,
            journal=journal_link(db, receipt.journal_id),
        )
        for receipt, amount in rows
    ]
    return status, receipts


def _release_row(db: Session, row: ProjectRetention, as_at: date) -> schemas.RetentionReleaseRow:
    invoice = db.get(CustomerInvoice, row.customer_invoice_id) if row.customer_invoice_id else None
    status, _receipts_list = _receipts(db, invoice, as_at)
    return schemas.RetentionReleaseRow(
        id=row.id,
        certificate_type=row.certificate_type,
        certificate_number=row.certificate_number,
        certificate_date=row.certificate_date,
        release_minor=row.release_minor,
        release_invoice_number=row.release_invoice_number,
        customer_invoice=schemas.LinkedReleaseInvoice(
            id=invoice.id, invoice_number=invoice.invoice_number
        )
        if invoice
        else None,
        journal=journal_link(db, invoice.journal_id) if invoice else None,
        receipt_status=status,
        status=row.status,
    )


def _schedule(
    db: Session, access: AccessContext, contract: Contract, sched: engine.RetentionSchedule
) -> schemas.RetentionSchedule:
    live = {r.certificate_type: r for r in sched.releases}
    tranches = []
    for t in sched.tranches:
        release_id = t.release_id
        if release_id is None and t.certificate_type in live:
            release_id = live[t.certificate_type].id
        tranches.append(
            schemas.RetentionTranche(
                tranche=t.sequence,
                certificate_type=t.certificate_type,
                expected_date=t.expected_date,
                amount_minor=t.amount_minor,
                status=t.status,
                release_id=release_id,
                expected_date_note=t.expected_date_note,
                due_after_one_year=t.due_after_more_than_one_year,
            )
        )
    can_prepare = (
        codes.PROJECTS_RETENTION_PREPARE in access.permissions_for(contract.company_id)
        and contract.status == "active"
        and sched.held_minor > 0
        and len(live) < 2
    )
    return schemas.RetentionSchedule(
        contract_id=contract.id,
        contract_number=contract.contract_number,
        company_id=contract.company_id,
        project_id=contract.project_id,
        project_code=sched.project_code,
        customer=_customer_ref(db, contract.customer_id),
        as_at=sched.as_at,
        currency_code=sched.currency_code,
        held_minor=sched.held_minor,
        retention_rate=sched.retention_rate,
        release_1_share=sched.release_1_share,
        defects_period_months=sched.defects_period_months,
        expected_completion_on=sched.expected_completion_on,
        tranches=tranches,
        due_after_one_year_minor=sched.due_after_more_than_one_year_minor,
        due_after_one_year_cutoff=sched.one_year_after_as_at,
        due_within_one_year_minor=sched.due_within_one_year_minor,
        held_entries=[
            schemas.RetentionHeldEntry(
                journal=schemas.JournalLink(id=e.journal_id, journal_number=e.journal_number),
                gl_date=e.gl_date,
                amount_minor=e.signed_minor,
                reference=e.reference,
                line_number=e.line_number,
                journal_source=e.journal_source,
            )
            for e in sched.entries
        ],
        releases=[_release_row(db, r, sched.as_at) for r in sched.releases],
        allowed_actions=["prepare_release"] if can_prepare else [],
    )


def contract_schedule(
    db: Session, access: AccessContext, contract_id: int, as_at: date | None
) -> schemas.RetentionSchedule:
    contract = load_row(db, access, Contract, contract_id, *READ_CODES)
    sched = run(db, lambda: engine.retention_schedule(db, contract.id, as_at or get_demo_date(db)))
    return _schedule(db, access, contract, sched)


def company_schedule(
    db: Session,
    access: AccessContext,
    company_id: int,
    as_at: date | None,
    limit: int,
    offset: int,
) -> schemas.CompanyRetention:
    require_any(access, company_id, *READ_CODES)
    data = run(
        db,
        lambda: engine.retention_schedule_for_company(db, company_id, as_at or get_demo_date(db)),
    )
    rows = []
    for sched in data.schedules:
        contract = db.get(Contract, sched.contract_id)
        unreleased = [
            t.expected_date
            for t in sched.tranches
            if t.status == "expected" and t.expected_date is not None and t.amount_minor > 0
        ]
        rows.append(
            schemas.RetentionSummaryRow(
                contract_id=contract.id,
                contract_number=contract.contract_number,
                project_id=contract.project_id,
                project_code=sched.project_code,
                customer=_customer_ref(db, contract.customer_id),
                currency_code=sched.currency_code,
                held_minor=sched.held_minor,
                due_after_one_year_minor=sched.due_after_more_than_one_year_minor,
                next_expected_date=min(unreleased) if unreleased and sched.held_minor else None,
                ambiguous=sched.ambiguous,
                ambiguity_reason=sched.ambiguity_reason,
            )
        )
    return schemas.CompanyRetention(
        company_id=data.company_id,
        as_at=data.as_at,
        currency_code=data.functional_currency,
        items=rows[offset : offset + limit],
        total=len(rows),
        held_minor=data.held_total_minor,
        due_after_one_year_minor=data.due_after_more_than_one_year_minor,
        due_within_one_year_minor=data.due_within_one_year_minor,
    )


# --- releases --------------------------------------------------------------------------------


def _company(db: Session, row: ProjectRetention) -> int:
    return db.get(Project, row.project_id).company_id


def release_detail(
    db: Session, access: AccessContext, row: ProjectRetention
) -> schemas.RetentionRelease:
    contract = db.get(Contract, row.contract_id)
    project = db.get(Project, row.project_id)
    invoice = db.get(CustomerInvoice, row.customer_invoice_id) if row.customer_invoice_id else None
    status, receipts = _receipts(db, invoice, LATEST)
    journal = db.get(JournalHeader, invoice.journal_id) if invoice and invoice.journal_id else None
    return schemas.RetentionRelease(
        id=row.id,
        contract_id=contract.id,
        contract_number=contract.contract_number,
        company_id=project.company_id,
        project_id=project.id,
        project_code=project.code,
        customer=_customer_ref(db, row.customer_id),
        currency_code=functional_currency(db, project.company_id),
        certificate_type=row.certificate_type,
        certificate_number=row.certificate_number,
        certificate_date=row.certificate_date,
        held_before_minor=row.held_before_minor,
        release_minor=row.release_minor,
        held_after_minor=row.held_before_minor - row.release_minor,
        release_invoice_number=row.release_invoice_number,
        customer_invoice=schemas.ReleaseInvoiceRef(
            id=invoice.id, invoice_number=invoice.invoice_number, status=invoice.status
        )
        if invoice
        else None,
        journal=schemas.JournalLink(id=journal.id, journal_number=journal.journal_number)
        if journal
        else None,
        receipt_status=status,
        receipts=receipts,
        status=row.status,
        allowed_actions=decision_actions(access, row, project.company_id),
        **audit_fields(Users(db), row),
    )


def get_release(db: Session, access: AccessContext, release_id: int) -> schemas.RetentionRelease:
    row = db.get(ProjectRetention, release_id)
    if row is None:
        raise not_found()
    require_any(access, _company(db, row), *READ_CODES)
    return release_detail(db, access, row)


def create_release(
    db: Session, access: AccessContext, contract_id: int, body: schemas.RetentionReleaseInput
) -> schemas.RetentionRelease:
    contract = load_row(db, access, Contract, contract_id, codes.PROJECTS_RETENTION_PREPARE)
    data = {**body.model_dump(mode="json"), "contract_id": contract.id}
    row = run(db, lambda: engine.prepare_retention_release(db, access.user.id, data))
    return release_detail(db, access, row)


def decide_release(
    db: Session,
    access: AccessContext,
    release_id: int,
    action: str,
    reason: str | None = None,
) -> schemas.RetentionRelease:
    row = db.get(ProjectRetention, release_id)
    if row is None:
        raise not_found()
    check_decision(access, row, _company(db, row))
    if action == "approve":
        run(db, lambda: engine.approve_retention_release(db, access.user.id, row.id))
    else:
        run(db, lambda: engine.reject_retention_release(db, access.user.id, row.id, reason or ""))
    return release_detail(db, access, row)
