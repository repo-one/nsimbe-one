from datetime import date

from pydantic import BaseModel

from app.schemas.common import Currency, DepartmentRef


class FinancialPeriod(BaseModel):
    id: int
    company_id: int
    fiscal_year: int
    period_number: int
    name: str
    start_date: date
    end_date: date
    status: str


class Company(BaseModel):
    id: int
    code: str
    legal_name: str
    short_name: str
    country_code: str
    country_name: str
    functional_currency: Currency
    registration_number: str
    registered_address: str
    timezone: str
    fiscal_year_start_month: int
    current_period: FinancialPeriod | None


class CostCentreOwner(BaseModel):
    id: int
    full_name: str
    job_title: str


class CostCentre(BaseModel):
    id: int
    code: str
    name: str
    company_id: int
    department: DepartmentRef
    owner: CostCentreOwner | None
    is_active: bool


class DepartmentCostCentre(BaseModel):
    id: int
    code: str
    name: str
    company_id: int


class Department(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    parent: DepartmentRef | None
    cost_centres: list[DepartmentCostCentre]
