"""Suppliers, customers, contractors and assignments: listing, detail, create, update."""

from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines import ap as ap_engine
from app.engines import ar as ar_engine
from app.engines import contractors as contractor_engine
from app.engines.ap.invoices import calculate_invoice_balance
from app.engines.ar.balances import calculate_outstanding_balance
from app.models import (
    Contractor,
    ContractorAssignment,
    Customer,
    CustomerInvoice,
    Project,
    Supplier,
    SupplierInvoice,
    User,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import parties as schemas
from app.schemas.documents import DimensionRef
from app.services.documents import (
    Users,
    changes,
    clean_search,
    holds,
    like,
    load_row,
    paginate,
    require_any,
    require_unchanged,
    run,
)
from app.services.errors import ApiError
from app.services.settings import get_demo_date

# --- shared -------------------------------------------------------------------------------


def _active_filter(model: Any, status: str | None):
    if status == "active":
        return model.is_active.is_(True)
    if status == "inactive":
        return model.is_active.is_(False)
    return None


def _master_fields(access: AccessContext, row: Any, manage: str) -> dict[str, Any]:
    return {
        "id": row.id,
        "company_id": row.company_id,
        "code": row.code,
        "name": row.name,
        "currency_code": row.currency_code,
        "payment_terms_days": row.payment_terms_days,
        "is_active": row.is_active,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "allowed_actions": ["edit"] if holds(access, row.company_id, manage) else [],
    }


def _balances(rows: list[tuple[str, int, int, int]]) -> list[schemas.CurrencyBalance]:
    """(currency, open, functional open, retention held) rows summed per currency."""
    totals: dict[str, list[int]] = {}
    for currency, open_minor, functional, retention in rows:
        entry = totals.setdefault(currency, [0, 0, 0])
        entry[0] += open_minor
        entry[1] += functional
        entry[2] += retention
    return [
        schemas.CurrencyBalance(
            currency_code=code,
            open_minor=values[0],
            open_functional_minor=values[1],
            retention_held_minor=values[2],
        )
        for code, values in sorted(totals.items())
    ]


def _payable_documents(
    db: Session, column: Any, party_id: int
) -> tuple[list[schemas.OpenDocument], list[schemas.CurrencyBalance]]:
    documents, rows = [], []
    for invoice in db.scalars(
        select(SupplierInvoice)
        .where(column == party_id, SupplierInvoice.status == "approved")
        .order_by(SupplierInvoice.due_date, SupplierInvoice.id)
    ):
        balance = calculate_invoice_balance(db, invoice.id)
        if balance["open_minor"] <= 0:
            continue
        documents.append(
            schemas.OpenDocument(
                type="supplier_invoice",
                id=invoice.id,
                number=invoice.supplier_invoice_number,
                document_date=invoice.invoice_date,
                due_date=invoice.due_date,
                currency_code=invoice.currency_code,
                open_minor=balance["open_minor"],
                status=balance["payment_status"],
            )
        )
        rows.append(
            (invoice.currency_code, balance["open_minor"], balance["open_carrying_minor"], 0)
        )
    return documents, _balances(rows)


# --- suppliers ----------------------------------------------------------------------------


def _supplier_summary(access: AccessContext, row: Supplier) -> dict[str, Any]:
    return {
        **_master_fields(access, row, codes.AP_SUPPLIERS_MANAGE),
        "country_code": row.country_code,
        "supplier_type": row.supplier_type,
    }


def list_suppliers(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.SupplierPage:
    require_any(access, company_id, codes.AP_READ)
    search = clean_search(search)
    stmt = select(Supplier).where(Supplier.company_id == company_id)
    if (flag := _active_filter(Supplier, status)) is not None:
        stmt = stmt.where(flag)
    if search:
        stmt = stmt.where(or_(like(Supplier.code, search), like(Supplier.name, search)))
    rows, total = paginate(db, stmt, [Supplier.name, Supplier.id], limit, offset)
    return schemas.SupplierPage(
        items=[schemas.SupplierSummary(**_supplier_summary(access, r)) for r in rows], total=total
    )


def get_supplier(db: Session, access: AccessContext, supplier_id: int) -> schemas.Supplier:
    row = load_row(db, access, Supplier, supplier_id, codes.AP_READ)
    documents, balances = _payable_documents(db, SupplierInvoice.supplier_id, row.id)
    return schemas.Supplier(
        **_supplier_summary(access, row), open_documents=documents, balances=balances
    )


def create_supplier(
    db: Session, access: AccessContext, body: schemas.SupplierCreate
) -> schemas.Supplier:
    require_any(access, body.company_id, codes.AP_SUPPLIERS_MANAGE)
    row = run(db, lambda: ap_engine.create_supplier(db, access.user.id, body.model_dump()))
    return get_supplier(db, access, row.id)


def update_supplier(
    db: Session, access: AccessContext, supplier_id: int, body: schemas.SupplierUpdate
) -> schemas.Supplier:
    row = load_row(db, access, Supplier, supplier_id, codes.AP_SUPPLIERS_MANAGE)
    require_unchanged(body, row, "company_id", "code")
    data = changes(body)
    data.pop("company_id", None)
    data.pop("code", None)
    run(db, lambda: ap_engine.update_supplier(db, access.user.id, row.id, data))
    return get_supplier(db, access, supplier_id)


# --- customers ----------------------------------------------------------------------------


def _customer_summary(access: AccessContext, row: Customer) -> dict[str, Any]:
    return {
        **_master_fields(access, row, codes.AR_CUSTOMERS_MANAGE),
        "country_code": row.country_code,
        "credit_limit_minor": row.credit_limit_minor,
    }


def list_customers(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.CustomerPage:
    require_any(access, company_id, codes.AR_READ)
    search = clean_search(search)
    stmt = select(Customer).where(Customer.company_id == company_id)
    if (flag := _active_filter(Customer, status)) is not None:
        stmt = stmt.where(flag)
    if search:
        stmt = stmt.where(or_(like(Customer.code, search), like(Customer.name, search)))
    rows, total = paginate(db, stmt, [Customer.name, Customer.id], limit, offset)
    return schemas.CustomerPage(
        items=[schemas.CustomerSummary(**_customer_summary(access, r)) for r in rows], total=total
    )


def get_customer(db: Session, access: AccessContext, customer_id: int) -> schemas.Customer:
    row = load_row(db, access, Customer, customer_id, codes.AR_READ)
    documents, rows = [], []
    for invoice in db.scalars(
        select(CustomerInvoice)
        .where(CustomerInvoice.customer_id == row.id, CustomerInvoice.status == "approved")
        .order_by(CustomerInvoice.due_date, CustomerInvoice.id)
    ):
        balance = calculate_outstanding_balance(db, invoice.id)
        if balance.outstanding_minor > 0:
            documents.append(
                schemas.OpenDocument(
                    type="customer_invoice",
                    id=invoice.id,
                    number=invoice.invoice_number,
                    document_date=invoice.invoice_date,
                    due_date=invoice.due_date,
                    currency_code=invoice.currency_code,
                    open_minor=balance.outstanding_minor,
                    status="open",
                )
            )
        rows.append(
            (
                invoice.currency_code,
                balance.outstanding_minor,
                balance.outstanding_carrying_minor,
                balance.retention_held_minor,
            )
        )
    return schemas.Customer(
        **_customer_summary(access, row), open_documents=documents, balances=_balances(rows)
    )


def create_customer(
    db: Session, access: AccessContext, body: schemas.CustomerCreate
) -> schemas.Customer:
    require_any(access, body.company_id, codes.AR_CUSTOMERS_MANAGE)
    row = run(db, lambda: ar_engine.create_customer(db, access.user.id, body.model_dump()))
    return get_customer(db, access, row.id)


def update_customer(
    db: Session, access: AccessContext, customer_id: int, body: schemas.CustomerUpdate
) -> schemas.Customer:
    row = load_row(db, access, Customer, customer_id, codes.AR_CUSTOMERS_MANAGE)
    require_unchanged(body, row, "company_id", "code")
    data = changes(body, nullable=("credit_limit_minor",))
    data.pop("company_id", None)
    data.pop("code", None)
    run(db, lambda: ar_engine.update_customer(db, access.user.id, row.id, data))
    return get_customer(db, access, customer_id)


def customer_statement(
    db: Session,
    access: AccessContext,
    customer_id: int,
    date_from: date | None,
    date_to: date | None,
) -> Any:
    from app.schemas import receivables

    row = load_row(db, access, Customer, customer_id, codes.AR_READ)
    end = date_to or get_demo_date(db)
    start = date_from or date(end.year, 1, 1)
    result = run(db, lambda: ar_engine.generate_customer_statement(db, row.id, start, end))
    return receivables.CustomerStatement(
        customer_id=result.customer_id,
        customer_code=result.customer_code,
        customer_name=result.customer_name,
        currency_code=result.currency_code,
        date_from=result.date_from,
        date_to=result.date_to,
        opening_balance_minor=result.opening_balance_minor,
        entries=[receivables.StatementEntry(**vars(entry)) for entry in result.entries],
        closing_balance_minor=result.closing_balance_minor,
        retention_held_minor=result.retention_held_minor,
    )


# --- contractors and assignments ----------------------------------------------------------


def _contractor_summary(access: AccessContext, row: Contractor) -> dict[str, Any]:
    return {
        **_master_fields(access, row, codes.CONTRACTORS_MANAGE),
        "contact_name": row.contact_name,
        "engagement_type": row.engagement_type,
    }


def _assignment(
    db: Session, access: AccessContext, users: Users, row: ContractorAssignment
) -> schemas.AssignmentSummary:
    contractor = db.get(Contractor, row.contractor_id)
    project = db.get(Project, row.project_id)
    return schemas.AssignmentSummary(
        id=row.id,
        company_id=row.company_id,
        assignment_number=row.assignment_number,
        contractor=DimensionRef(id=contractor.id, code=contractor.code, name=contractor.name),
        project=DimensionRef(id=project.id, code=project.code, name=project.name),
        description=row.description,
        start_date=row.start_date,
        end_date=row.end_date,
        hourly_rate_minor=row.hourly_rate_minor,
        currency_code=row.currency_code,
        approver=users.need(row.approver_user_id),
        status=row.status,
        allowed_actions=["edit"] if holds(access, row.company_id, codes.CONTRACTORS_MANAGE) else [],
    )


def list_contractors(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.ContractorPage:
    require_any(access, company_id, codes.CONTRACTORS_READ)
    search = clean_search(search)
    stmt = select(Contractor).where(Contractor.company_id == company_id)
    if (flag := _active_filter(Contractor, status)) is not None:
        stmt = stmt.where(flag)
    if search:
        stmt = stmt.where(or_(like(Contractor.code, search), like(Contractor.name, search)))
    rows, total = paginate(db, stmt, [Contractor.name, Contractor.id], limit, offset)
    return schemas.ContractorPage(
        items=[schemas.ContractorSummary(**_contractor_summary(access, r)) for r in rows],
        total=total,
    )


def get_contractor(db: Session, access: AccessContext, contractor_id: int) -> schemas.Contractor:
    row = load_row(db, access, Contractor, contractor_id, codes.CONTRACTORS_READ)
    users = Users(db)
    assignments = [
        _assignment(db, access, users, a)
        for a in db.scalars(
            select(ContractorAssignment)
            .where(ContractorAssignment.contractor_id == row.id)
            .order_by(ContractorAssignment.assignment_number)
        )
    ]
    documents, balances = _payable_documents(db, SupplierInvoice.contractor_id, row.id)
    return schemas.Contractor(
        **_contractor_summary(access, row),
        assignments=assignments,
        open_documents=documents,
        balances=balances,
    )


def create_contractor(
    db: Session, access: AccessContext, body: schemas.ContractorCreate
) -> schemas.Contractor:
    require_any(access, body.company_id, codes.CONTRACTORS_MANAGE)
    row = run(
        db, lambda: contractor_engine.create_contractor(db, access.user.id, body.model_dump())
    )
    return get_contractor(db, access, row.id)


def update_contractor(
    db: Session, access: AccessContext, contractor_id: int, body: schemas.ContractorUpdate
) -> schemas.Contractor:
    row = load_row(db, access, Contractor, contractor_id, codes.CONTRACTORS_MANAGE)
    require_unchanged(body, row, "company_id", "code")
    data = changes(body, nullable=("contact_name",))
    data.pop("company_id", None)
    data.pop("code", None)
    run(db, lambda: contractor_engine.update_contractor(db, access.user.id, row.id, data))
    return get_contractor(db, access, contractor_id)


def _approver_id(db: Session, user_id: int | None, username: str | None) -> int | None:
    if user_id is not None and username is not None:
        raise ApiError(
            422, "invalid_approver", "Give the approver as user id or username, not both."
        )
    if username is not None:
        found = db.scalar(select(User.id).where(User.username == username.strip().lower()))
        if found is None:
            raise ApiError(422, "unknown_approver", f"User {username!r} does not exist.")
        return found
    return user_id


def list_assignments(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    contractor_id: int | None,
    limit: int,
    offset: int,
) -> schemas.AssignmentPage:
    require_any(access, company_id, codes.CONTRACTORS_READ)
    search = clean_search(search)
    stmt = select(ContractorAssignment).where(ContractorAssignment.company_id == company_id)
    if status is not None:
        stmt = stmt.where(ContractorAssignment.status == status)
    if contractor_id is not None:
        stmt = stmt.where(ContractorAssignment.contractor_id == contractor_id)
    if search:
        stmt = stmt.where(
            or_(
                like(ContractorAssignment.assignment_number, search),
                ContractorAssignment.contractor_id.in_(
                    select(Contractor.id).where(
                        or_(like(Contractor.code, search), like(Contractor.name, search))
                    )
                ),
            )
        )
    rows, total = paginate(
        db,
        stmt,
        [ContractorAssignment.start_date.desc(), ContractorAssignment.id.desc()],
        limit,
        offset,
    )
    users = Users(db)
    return schemas.AssignmentPage(
        items=[_assignment(db, access, users, r) for r in rows], total=total
    )


def get_assignment(
    db: Session, access: AccessContext, assignment_id: int
) -> schemas.AssignmentSummary:
    row = load_row(db, access, ContractorAssignment, assignment_id, codes.CONTRACTORS_READ)
    return _assignment(db, access, Users(db), row)


def create_assignment(
    db: Session, access: AccessContext, body: schemas.AssignmentCreate
) -> schemas.AssignmentSummary:
    require_any(access, body.company_id, codes.CONTRACTORS_MANAGE)
    data = body.model_dump(exclude={"approver_username"})
    data["approver_user_id"] = _approver_id(db, body.approver_user_id, body.approver_username)
    if data["currency_code"] is None:
        data.pop("currency_code")
    if data["assignment_number"] is None:
        data.pop("assignment_number")
    row = run(db, lambda: contractor_engine.create_assignment(db, access.user.id, data))
    return get_assignment(db, access, row.id)


def update_assignment(
    db: Session, access: AccessContext, assignment_id: int, body: schemas.AssignmentUpdate
) -> schemas.AssignmentSummary:
    row = load_row(db, access, ContractorAssignment, assignment_id, codes.CONTRACTORS_MANAGE)
    data = changes(body)
    username = data.pop("approver_username", None)
    approver = _approver_id(db, data.get("approver_user_id"), username)
    if approver is not None:
        data["approver_user_id"] = approver
    run(db, lambda: contractor_engine.update_assignment(db, access.user.id, row.id, data))
    return get_assignment(db, access, assignment_id)
