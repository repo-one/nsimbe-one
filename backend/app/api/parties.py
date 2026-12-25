"""Suppliers, customers, contractors and contractor assignments (Day 3 master data)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalDate, OptionalId, RowId, Search
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import parties as schemas
from app.schemas import receivables
from app.services import parties as service

router = APIRouter()
Active = Annotated[Literal["active", "inactive"] | None, Query()]
Db = Depends(get_db)
Access = Depends(current_access)


@router.get(
    "/suppliers",
    response_model=schemas.SupplierPage,
    tags=["suppliers"],
    summary="List suppliers",
    description="Suppliers of one company (needs `ap.read` there), by name. `search` matches code "
    "or name; `status` is active or inactive.",
    responses=PROTECTED,
)
def list_suppliers(
    company_id: CompanyId,
    status: Active = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_suppliers(db, access, company_id, status, search, limit, offset)


@router.get(
    "/suppliers/{supplier_id}",
    response_model=schemas.Supplier,
    tags=["suppliers"],
    summary="Get a supplier",
    description="One supplier with its open documents and open balance per currency.",
    responses=PROTECTED,
)
def get_supplier(supplier_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_supplier(db, access, supplier_id)


@router.post(
    "/suppliers",
    response_model=schemas.Supplier,
    status_code=201,
    tags=["suppliers"],
    summary="Create a supplier",
    description="Needs `ap.suppliers.manage` in the company. Codes are unique group-wide "
    "(409 `duplicate_code`); names are unique per company (409 `duplicate_name`).",
    responses=WRITE,
)
def create_supplier(body: schemas.SupplierCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_supplier(db, access, body)


@router.put(
    "/suppliers/{supplier_id}",
    response_model=schemas.Supplier,
    tags=["suppliers"],
    summary="Update a supplier",
    description="Partial update of name, country, currency, terms, type or the active flag. The "
    "code and company are fixed; the currency is fixed once documents exist.",
    responses=WRITE,
)
def update_supplier(
    supplier_id: RowId,
    body: schemas.SupplierUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_supplier(db, access, supplier_id, body)


@router.get(
    "/customers",
    response_model=schemas.CustomerPage,
    tags=["customers"],
    summary="List customers",
    description="Customers of one company (needs `ar.read` there), by name.",
    responses=PROTECTED,
)
def list_customers(
    company_id: CompanyId,
    status: Active = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_customers(db, access, company_id, status, search, limit, offset)


@router.get(
    "/customers/{customer_id}",
    response_model=schemas.Customer,
    tags=["customers"],
    summary="Get a customer",
    description="One customer with open invoices, outstanding and retention held per currency.",
    responses=PROTECTED,
)
def get_customer(customer_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_customer(db, access, customer_id)


@router.post(
    "/customers",
    response_model=schemas.Customer,
    status_code=201,
    tags=["customers"],
    summary="Create a customer",
    description="Needs `ar.customers.manage` in the company.",
    responses=WRITE,
)
def create_customer(body: schemas.CustomerCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_customer(db, access, body)


@router.put(
    "/customers/{customer_id}",
    response_model=schemas.Customer,
    tags=["customers"],
    summary="Update a customer",
    description="Partial update; the code and company are fixed.",
    responses=WRITE,
)
def update_customer(
    customer_id: RowId,
    body: schemas.CustomerUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_customer(db, access, customer_id, body)


@router.get(
    "/customers/{customer_id}/statement",
    response_model=receivables.CustomerStatement,
    tags=["customers"],
    summary="Customer statement",
    description="Opening balance, approved invoices (debit: amount due) and receipts (credit) in "
    "the date range with a running balance, closing balance and retention held (not part of the "
    "balance). Default range: 1 January of the demo year to the demo date.",
    responses=PROTECTED,
)
def customer_statement(
    customer_id: RowId,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.customer_statement(db, access, customer_id, date_from, date_to)


@router.get(
    "/contractors",
    response_model=schemas.ContractorPage,
    tags=["contractors"],
    summary="List contractors",
    description="Contractors of one company (needs `contractors.read` there), by name.",
    responses=PROTECTED,
)
def list_contractors(
    company_id: CompanyId,
    status: Active = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_contractors(db, access, company_id, status, search, limit, offset)


@router.get(
    "/contractors/{contractor_id}",
    response_model=schemas.Contractor,
    tags=["contractors"],
    summary="Get a contractor",
    description="One contractor with assignments, open self-bills and open balance.",
    responses=PROTECTED,
)
def get_contractor(contractor_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_contractor(db, access, contractor_id)


@router.post(
    "/contractors",
    response_model=schemas.Contractor,
    status_code=201,
    tags=["contractors"],
    summary="Create a contractor",
    description="Needs `contractors.manage` in the company.",
    responses=WRITE,
)
def create_contractor(
    body: schemas.ContractorCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_contractor(db, access, body)


@router.put(
    "/contractors/{contractor_id}",
    response_model=schemas.Contractor,
    tags=["contractors"],
    summary="Update a contractor",
    description="Partial update; the code and company are fixed.",
    responses=WRITE,
)
def update_contractor(
    contractor_id: RowId,
    body: schemas.ContractorUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_contractor(db, access, contractor_id, body)


@router.get(
    "/contractor-assignments",
    response_model=schemas.AssignmentPage,
    tags=["contractors"],
    summary="List contractor assignments",
    description="Assignments of one company (needs `contractors.read` there), newest start first.",
    responses=PROTECTED,
)
def list_assignments(
    company_id: CompanyId,
    status: Annotated[Literal["active", "ended"] | None, Query()] = None,
    search: Search = None,
    contractor_id: OptionalId = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_assignments(
        db, access, company_id, status, search, contractor_id, limit, offset
    )


@router.get(
    "/contractor-assignments/{assignment_id}",
    response_model=schemas.AssignmentSummary,
    tags=["contractors"],
    summary="Get a contractor assignment",
    description="One assignment with its project, rate and named approver.",
    responses=PROTECTED,
)
def get_assignment(assignment_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_assignment(db, access, assignment_id)


@router.post(
    "/contractor-assignments",
    response_model=schemas.AssignmentSummary,
    status_code=201,
    tags=["contractors"],
    summary="Create a contractor assignment",
    description="Needs `contractors.manage`. The named approver (user id or username) must hold "
    "`timesheets.approve` in the company.",
    responses=WRITE,
)
def create_assignment(
    body: schemas.AssignmentCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_assignment(db, access, body)


@router.put(
    "/contractor-assignments/{assignment_id}",
    response_model=schemas.AssignmentSummary,
    tags=["contractors"],
    summary="Update a contractor assignment",
    description="Partial update; dates and rate are fixed once timesheets exist.",
    responses=WRITE,
)
def update_assignment(
    assignment_id: RowId,
    body: schemas.AssignmentUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_assignment(db, access, assignment_id, body)
