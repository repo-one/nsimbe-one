"""Customer contracts, milestones and the contract FX summary (Day 5).

The treasury engine (`app.engines.treasury.contracts`) owns every rule; this module checks the
caller's permission in the contract's company and maps the result to `schemas/treasury.py`.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.engines.treasury import contracts as engine
from app.models import Contract, ContractMilestone, Customer, CustomerInvoice, Project
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import fx as fx_schemas
from app.schemas import treasury as schemas
from app.services.documents import Users, holds, load_row, require_any, run
from app.services.errors import not_found


class _Lookup:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = Users(db)

    def customer(self, customer_id: int) -> fx_schemas.CodeRef:
        row = self.db.get(Customer, customer_id)
        return fx_schemas.CodeRef(id=row.id, code=row.code, name=row.name)

    def project(self, project_id: int | None) -> fx_schemas.CodeRef | None:
        if project_id is None:
            return None
        row = self.db.get(Project, project_id)
        return fx_schemas.CodeRef(id=row.id, code=row.code, name=row.name)


def _summary(db: Session, lookup: _Lookup, row: Contract) -> dict:
    milestones = engine.list_milestones(db, row.id)
    return {
        "id": row.id,
        "company_id": row.company_id,
        "contract_number": row.contract_number,
        "customer": lookup.customer(row.customer_id),
        "project": lookup.project(row.project_id),
        "title": row.title,
        "currency_code": row.currency_code,
        "contract_value_minor": row.contract_value_minor,
        "signed_on": row.signed_on,
        "signing_rate": row.signing_rate,
        "status": row.status,
        "billing_basis": row.billing_basis,
        "retention_rate": row.retention_rate,
        "retention_release_1_share": row.retention_release_1_share,
        "defects_period_months": row.defects_period_months,
        "expected_completion_on": row.expected_completion_on,
        "milestones_count": len(milestones),
        "milestones_linked_count": sum(1 for m in milestones if m.customer_invoice_id),
        "created_by": lookup.users.need(row.created_by_user_id),
        "created_at": row.created_at,
    }


def _milestone(db: Session, lookup: _Lookup, row: ContractMilestone) -> schemas.ContractMilestone:
    invoice = db.get(CustomerInvoice, row.customer_invoice_id) if row.customer_invoice_id else None
    return schemas.ContractMilestone(
        id=row.id,
        code=row.code,
        description=row.description,
        share_percent=row.share_percent,
        amount_minor=row.amount_minor,
        planned_on=row.planned_on,
        customer_invoice=schemas.LinkedInvoice(
            id=invoice.id,
            invoice_number=invoice.invoice_number,
            gross_minor=invoice.gross_minor,
            status=invoice.status,
        )
        if invoice
        else None,
        linked_by=lookup.users.ref(row.linked_by_user_id),
        linked_at=row.linked_at,
    )


def _detail(db: Session, access: AccessContext, row: Contract) -> schemas.Contract:
    lookup = _Lookup(db)
    milestones = engine.list_milestones(db, row.id)
    can_link = holds(access, row.company_id, codes.CONTRACTS_MANAGE) and any(
        m.customer_invoice_id is None for m in milestones
    )
    return schemas.Contract(
        **_summary(db, lookup, row),
        milestones=[_milestone(db, lookup, m) for m in milestones],
        allowed_actions=["link_invoice"] if can_link else [],
    )


def list_contracts(
    db: Session, access: AccessContext, company_id: int, limit: int, offset: int
) -> schemas.ContractPage:
    require_any(access, company_id, codes.CONTRACTS_READ)
    rows, total = engine.list_contracts(db, [company_id], limit=limit, offset=offset)
    lookup = _Lookup(db)
    return schemas.ContractPage(
        items=[schemas.ContractSummary(**_summary(db, lookup, r.contract)) for r in rows],
        total=total,
    )


def get_contract(db: Session, access: AccessContext, contract_id: int) -> schemas.Contract:
    return _detail(db, access, load_row(db, access, Contract, contract_id, codes.CONTRACTS_READ))


def create_contract(
    db: Session, access: AccessContext, body: schemas.ContractInput
) -> schemas.Contract:
    require_any(access, body.company_id, codes.CONTRACTS_MANAGE)
    data = body.model_dump(mode="json")
    row = run(db, lambda: engine.create_contract(db, access.user.id, data))
    return _detail(db, access, row)


def link_invoice(
    db: Session,
    access: AccessContext,
    contract_id: int,
    milestone_id: int,
    body: schemas.LinkInvoiceInput,
) -> schemas.Contract:
    row = load_row(db, access, Contract, contract_id, codes.CONTRACTS_MANAGE)
    run(
        db,
        lambda: engine.link_milestone_invoice(
            db, access.user.id, row.id, milestone_id, body.customer_invoice_id
        ),
    )
    return _detail(db, access, row)


def fx_summary(
    db: Session, access: AccessContext, contract_id: int, as_at: date
) -> schemas.ContractFxSummary:
    row = db.get(Contract, contract_id)
    if row is None:
        raise not_found()
    require_any(access, row.company_id, codes.CONTRACTS_READ)
    summary = run(db, lambda: engine.contract_fx_summary(db, row.id, as_at))
    return schemas.ContractFxSummary(
        contract_id=summary.contract_id,
        contract_number=summary.contract_number,
        as_at=summary.as_at,
        currency_code=summary.currency_code,
        functional_currency=summary.functional_currency,
        signing_rate=summary.signing_rate,
        closing_rate=summary.closing_rate,
        **summary.figures(),
    )
