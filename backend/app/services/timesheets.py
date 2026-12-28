"""Timesheets: record, approve (with disputed hours), reject, self-bill."""

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines import contractors as engine
from app.engines.contractors.cost_flow import timesheet_cost_flow
from app.engines.contractors.timesheets import calculate_approved_payable
from app.models import (
    Contractor,
    ContractorAssignment,
    Project,
    SupplierInvoice,
    Timesheet,
    TimesheetLine,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import contractors as schemas
from app.schemas import payables
from app.schemas.documents import DimensionRef, centi_text
from app.services import payables as payables_service
from app.services.documents import (
    Users,
    clean_search,
    journal_link,
    like,
    load_row,
    paginate,
    require_any,
    run,
)

SELF_BILLABLE = ("approved", "partially_approved")


def _self_bill(db: Session, timesheet_id: int) -> SupplierInvoice | None:
    return db.scalars(
        select(SupplierInvoice).where(SupplierInvoice.timesheet_id == timesheet_id)
    ).first()


def allowed_actions(
    access: AccessContext, row: Timesheet, assignment: ContractorAssignment, has_self_bill: bool
) -> list[str]:
    held = access.permissions_for(row.company_id)
    me = access.user.id
    actions: list[str] = []
    if (
        row.status == "submitted"
        and codes.TIMESHEETS_APPROVE in held
        and assignment.approver_user_id == me
        and row.recorded_by_user_id != me
    ):
        actions += ["approve", "reject"]
    if (
        row.status in SELF_BILLABLE
        and codes.AP_INVOICES_PREPARE in held
        and row.approved_by_user_id != me
        and not has_self_bill
    ):
        actions.append("self_bill")
    return actions


def _summary_fields(
    db: Session, access: AccessContext, users: Users, row: Timesheet
) -> dict[str, Any]:
    assignment = db.get(ContractorAssignment, row.assignment_id)
    contractor = db.get(Contractor, assignment.contractor_id)
    project = db.get(Project, assignment.project_id)
    payable = calculate_approved_payable(row)
    return {
        "id": row.id,
        "company_id": row.company_id,
        "timesheet_number": row.timesheet_number,
        "assignment": schemas.TimesheetAssignment(
            id=assignment.id,
            assignment_number=assignment.assignment_number,
            contractor=DimensionRef(id=contractor.id, code=contractor.code, name=contractor.name),
            project=DimensionRef(id=project.id, code=project.code, name=project.name),
            hourly_rate_minor=assignment.hourly_rate_minor,
            currency_code=assignment.currency_code,
            approver=users.need(assignment.approver_user_id),
        ),
        "period_start": row.period_start,
        "period_end": row.period_end,
        "submitted_date": row.submitted_date,
        "hours_submitted": centi_text(row.hours_submitted_centi),
        "hours_submitted_centi": row.hours_submitted_centi,
        "hours_approved": centi_text(row.hours_approved_centi),
        "hours_approved_centi": row.hours_approved_centi,
        "hours_disputed": centi_text(row.hours_disputed_centi),
        "hours_disputed_centi": row.hours_disputed_centi,
        "status": row.status,
        "currency_code": assignment.currency_code,
        "submitted_value_minor": payable.submitted_value_minor,
        "approved_payable_minor": payable.approved_payable_minor,
        "disputed_value_minor": payable.disputed_value_minor,
        "allowed_actions": allowed_actions(
            access, row, assignment, _self_bill(db, row.id) is not None
        ),
    }


def _detail(db: Session, access: AccessContext, row: Timesheet) -> schemas.Timesheet:
    users = Users(db)
    lines = [
        schemas.TimesheetLine(
            id=line.id,
            week_start=line.week_start,
            hours=centi_text(line.hours_centi),
            hours_centi=line.hours_centi,
            hours_approved=centi_text(line.hours_approved_centi),
            hours_approved_centi=line.hours_approved_centi,
            hours_disputed=None
            if line.hours_approved_centi is None
            else centi_text(line.hours_centi - line.hours_approved_centi),
            hours_disputed_centi=None
            if line.hours_approved_centi is None
            else line.hours_centi - line.hours_approved_centi,
        )
        for line in db.scalars(
            select(TimesheetLine)
            .where(TimesheetLine.timesheet_id == row.id)
            .order_by(TimesheetLine.week_start)
        )
    ]
    bill = _self_bill(db, row.id)
    return schemas.Timesheet(
        **_summary_fields(db, access, users, row),
        dispute_reason=row.dispute_reason,
        lines=lines,
        recorded_by=users.need(row.recorded_by_user_id),
        recorded_at=row.recorded_at,
        approved_by=users.ref(row.approved_by_user_id),
        approved_at=row.approved_at,
        self_bill=schemas.SelfBillRef(
            id=bill.id, number=bill.supplier_invoice_number, status=bill.status
        )
        if bill
        else None,
        journal=journal_link(db, bill.journal_id) if bill else None,
    )


def list_timesheets(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    assignment_id: int | None,
    limit: int,
    offset: int,
) -> schemas.TimesheetPage:
    require_any(access, company_id, codes.CONTRACTORS_READ)
    search = clean_search(search)
    stmt = select(Timesheet).where(Timesheet.company_id == company_id)
    if status is not None:
        stmt = stmt.where(Timesheet.status == status)
    if assignment_id is not None:
        stmt = stmt.where(Timesheet.assignment_id == assignment_id)
    if search:
        matching = (
            select(ContractorAssignment.id)
            .join(Contractor, Contractor.id == ContractorAssignment.contractor_id)
            .where(
                or_(
                    like(ContractorAssignment.assignment_number, search),
                    like(Contractor.code, search),
                    like(Contractor.name, search),
                )
            )
        )
        stmt = stmt.where(
            or_(like(Timesheet.timesheet_number, search), Timesheet.assignment_id.in_(matching))
        )
    rows, total = paginate(
        db, stmt, [Timesheet.submitted_date.desc(), Timesheet.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.TimesheetPage(
        items=[schemas.TimesheetSummary(**_summary_fields(db, access, users, row)) for row in rows],
        total=total,
    )


def get_timesheet(db: Session, access: AccessContext, timesheet_id: int) -> schemas.Timesheet:
    return _detail(
        db, access, load_row(db, access, Timesheet, timesheet_id, codes.CONTRACTORS_READ)
    )


def record_timesheet(
    db: Session, access: AccessContext, body: schemas.TimesheetCreate
) -> schemas.Timesheet:
    require_any(access, body.company_id, codes.TIMESHEETS_RECORD)
    data = body.model_dump(exclude={"lines"}, exclude_none=True)
    data["lines"] = [line.model_dump(exclude_none=True) for line in body.lines]
    row = run(db, lambda: engine.record_timesheet(db, access.user.id, data))
    return _detail(db, access, row)


def approve_timesheet(
    db: Session, access: AccessContext, timesheet_id: int, body: schemas.TimesheetApprove
) -> schemas.Timesheet:
    row = load_row(db, access, Timesheet, timesheet_id, codes.TIMESHEETS_APPROVE)
    lines = [line.model_dump(exclude_none=True) for line in body.lines]
    run(
        db,
        lambda: engine.approve_timesheet(db, access.user.id, row.id, lines, body.dispute_reason),
    )
    return _detail(db, access, row)


def reject_timesheet(
    db: Session, access: AccessContext, timesheet_id: int, reason: str
) -> schemas.Timesheet:
    row = load_row(db, access, Timesheet, timesheet_id, codes.TIMESHEETS_APPROVE)
    run(db, lambda: engine.reject_timesheet(db, access.user.id, row.id, reason))
    return _detail(db, access, row)


def self_bill(
    db: Session, access: AccessContext, timesheet_id: int, body: schemas.SelfBillBody
) -> payables.SupplierInvoice:
    row = load_row(db, access, Timesheet, timesheet_id, codes.AP_INVOICES_PREPARE)
    invoice = run(
        db,
        lambda: engine.create_self_bill(db, access.user.id, row.id, body.invoice_date, body.number),
    )
    return payables_service.invoice_detail(db, access, invoice)


COST_FLOW_NOTE = (
    "Read-only view of records that already exist: nothing here posts. Disputed hours have no "
    "journal line, ledger entry, accrual, payable or payment; their value is a contingent "
    "liability, disclosed and not provided."
)


def _link(kind: str, row_id: int, number: str | None) -> schemas.CostFlowLink:
    return schemas.CostFlowLink(type=kind, id=row_id, number=number)


def cost_flow(db: Session, access: AccessContext, timesheet_id: int) -> schemas.CostFlow:
    """Hours -> self-bill -> journal -> project actual cost -> payment -> journal, every step
    linked, with the reconciliation and the scenario-B figures (read-only; needs
    `contractors.read`)."""
    row = load_row(db, access, Timesheet, timesheet_id, codes.CONTRACTORS_READ)
    data = run(db, lambda: timesheet_cost_flow(db, row.id))
    assignment = db.get(ContractorAssignment, row.assignment_id)
    project = db.get(Project, assignment.project_id)
    figures = dict(data["figures"])
    # The bar names this figure for the LCT project; it is the project cost of THIS timesheet.
    figures["project_lct_subcontractor_cost_minor"] = figures.pop(
        "project_cost_from_timesheet_minor"
    )
    bill, b_j1, payment, b_j2 = data["self_bill"], data["b_j1"], data["payment"], data["b_j2"]
    links = schemas.CostFlowLinks(
        timesheet=_link("timesheet", row.id, row.timesheet_number),
        self_bill=_link("supplier_invoice", bill["id"], bill["number"]) if bill else None,
        b_j1=_link("journal", b_j1["journal_id"], b_j1["journal_number"]) if b_j1 else None,
        project_actual_costs=_link("project", project.id, project.code),
        payment=_link("supplier_payment", payment["id"], payment["number"]) if payment else None,
        b_j2=_link("journal", b_j2["journal_id"], b_j2["journal_number"]) if b_j2 else None,
    )
    return schemas.CostFlow(
        **{**data, "figures": figures},
        links=links,
        allowed_actions=allowed_actions(access, row, assignment, bill is not None),
        note=COST_FLOW_NOTE,
    )
