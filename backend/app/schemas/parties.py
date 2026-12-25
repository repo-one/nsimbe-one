"""Suppliers, customers, contractors and contractor assignments (Day 3 master data)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt

from app.schemas.documents import (
    AMOUNT,
    CURRENCY,
    DAY,
    ID,
    T100,
    T200,
    Body,
    DimensionRef,
    UserRef,
)
from app.schemas.gl import MAX_AMOUNT_MINOR

SupplierType = Literal["materials", "subcontractor", "plant", "services", "utilities", "other"]
EngagementType = Literal["limited_company", "umbrella", "sole_trader"]
AssignmentStatus = Literal["active", "ended"]
MasterAction = Literal["edit"]
OpenDocumentType = Literal["supplier_invoice", "customer_invoice"]

TERMS = Annotated[StrictInt, Field(ge=0, le=180)]
COUNTRY = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
SUPPLIER_CODE = Annotated[str, Field(pattern=r"^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$")]
CUSTOMER_CODE = Annotated[str, Field(pattern=r"^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$")]
CONTRACTOR_CODE = Annotated[str, Field(pattern=r"^CON-[A-Z]{2}-[A-Z0-9]{2,12}$")]
ASSIGNMENT_NUMBER = Annotated[str, Field(pattern=r"^ASG-[A-Z]{2}-[0-9]{4}-[0-9]{1,8}$")]


class OpenDocument(BaseModel):
    type: OpenDocumentType
    id: int
    number: str
    document_date: date
    due_date: date | None
    currency_code: str
    open_minor: int
    status: str


class CurrencyBalance(BaseModel):
    """Open balance in one currency: transaction amount and its functional carrying amount."""

    currency_code: str
    open_minor: int
    open_functional_minor: int
    retention_held_minor: int = 0


class _MasterBase(BaseModel):
    id: int
    company_id: int
    code: str
    name: str
    currency_code: str
    payment_terms_days: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    allowed_actions: list[MasterAction]


class SupplierSummary(_MasterBase):
    country_code: str
    supplier_type: SupplierType


class Supplier(SupplierSummary):
    open_documents: list[OpenDocument]
    balances: list[CurrencyBalance]


class CustomerSummary(_MasterBase):
    country_code: str
    credit_limit_minor: int | None


class Customer(CustomerSummary):
    open_documents: list[OpenDocument]
    balances: list[CurrencyBalance]


class ContractorSummary(_MasterBase):
    contact_name: str | None
    engagement_type: EngagementType


class AssignmentSummary(BaseModel):
    id: int
    company_id: int
    assignment_number: str
    contractor: DimensionRef
    project: DimensionRef
    description: str
    start_date: date
    end_date: date
    hourly_rate_minor: int
    currency_code: str
    approver: UserRef
    status: AssignmentStatus
    allowed_actions: list[MasterAction]


class Contractor(ContractorSummary):
    assignments: list[AssignmentSummary]
    open_documents: list[OpenDocument]
    balances: list[CurrencyBalance]


class SupplierPage(BaseModel):
    items: list[SupplierSummary]
    total: int


class CustomerPage(BaseModel):
    items: list[CustomerSummary]
    total: int


class ContractorPage(BaseModel):
    items: list[ContractorSummary]
    total: int


class AssignmentPage(BaseModel):
    items: list[AssignmentSummary]
    total: int


class SupplierCreate(Body):
    company_id: ID
    code: SUPPLIER_CODE
    name: Annotated[T200, Field(min_length=1)]
    country_code: COUNTRY
    currency_code: CURRENCY
    payment_terms_days: TERMS
    supplier_type: SupplierType = "other"
    is_active: bool = True


class SupplierUpdate(Body):
    """Partial update: send the fields to change. `code` and `company_id` are fixed."""

    company_id: ID | None = None
    code: SUPPLIER_CODE | None = None
    name: Annotated[T200, Field(min_length=1)] | None = None
    country_code: COUNTRY | None = None
    currency_code: CURRENCY | None = None
    payment_terms_days: TERMS | None = None
    supplier_type: SupplierType | None = None
    is_active: bool | None = None


class CustomerCreate(Body):
    company_id: ID
    code: CUSTOMER_CODE
    name: Annotated[T200, Field(min_length=1)]
    country_code: COUNTRY
    currency_code: CURRENCY
    payment_terms_days: TERMS
    credit_limit_minor: Annotated[StrictInt, Field(ge=0, le=MAX_AMOUNT_MINOR)] | None = None
    is_active: bool = True


class CustomerUpdate(Body):
    company_id: ID | None = None
    code: CUSTOMER_CODE | None = None
    name: Annotated[T200, Field(min_length=1)] | None = None
    country_code: COUNTRY | None = None
    currency_code: CURRENCY | None = None
    payment_terms_days: TERMS | None = None
    credit_limit_minor: Annotated[StrictInt, Field(ge=0, le=MAX_AMOUNT_MINOR)] | None = None
    is_active: bool | None = None


class ContractorCreate(Body):
    company_id: ID
    code: CONTRACTOR_CODE
    name: Annotated[T200, Field(min_length=1)]
    contact_name: T100 | None = None
    engagement_type: EngagementType
    currency_code: CURRENCY
    payment_terms_days: TERMS
    is_active: bool = True


class ContractorUpdate(Body):
    company_id: ID | None = None
    code: CONTRACTOR_CODE | None = None
    name: Annotated[T200, Field(min_length=1)] | None = None
    contact_name: T100 | None = None
    engagement_type: EngagementType | None = None
    currency_code: CURRENCY | None = None
    payment_terms_days: TERMS | None = None
    is_active: bool | None = None


class AssignmentCreate(Body):
    """The approver is named by user id or username (one of the two)."""

    company_id: ID
    contractor_code: CONTRACTOR_CODE
    project_code: Annotated[str, Field(min_length=1, max_length=10)]
    description: Annotated[T200, Field(min_length=1)]
    start_date: DAY
    end_date: DAY
    hourly_rate_minor: AMOUNT
    currency_code: CURRENCY | None = None
    approver_user_id: ID | None = None
    approver_username: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    assignment_number: ASSIGNMENT_NUMBER | None = None


class AssignmentUpdate(Body):
    description: Annotated[T200, Field(min_length=1)] | None = None
    approver_user_id: ID | None = None
    approver_username: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    status: AssignmentStatus | None = None
    start_date: DAY | None = None
    end_date: DAY | None = None
    hourly_rate_minor: AMOUNT | None = None
