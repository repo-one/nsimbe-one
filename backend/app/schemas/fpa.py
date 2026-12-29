"""FP&A schemas (Day 8): budgets, budget versus actual, forecast versions and what-if scenarios.

Money is integer `*_minor` in the company's functional currency. Budget and forecast lines are in
the account's normal-side direction (income and costs both positive); variance rows say in words
whether a variance is favourable or adverse. Actual figures are read live from the ledger and
nothing here is a stored balance (plan D4). Every response that shows a budget figure carries the
label
"Synthetic demonstration budget"; scenarios carry "What-if scenario - not a forecast of record".
"""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StrictInt

from app.schemas.documents import ID, Body, UserRef
from app.schemas.reports import Month

WorkflowStatus = Literal["draft", "submitted", "approved", "rejected"]
BudgetAction = Literal["edit_lines", "import", "submit", "approve", "reject"]
ForecastAction = Literal["edit_lines", "submit", "approve", "reject", "copy", "export"]
ScenarioAction = Literal["edit_assumptions", "create_version"]
Driver = Literal["revenue_pct", "cost_of_sales_pct", "payroll_pct", "overheads_pct"]
Amount = Annotated[StrictInt, Field(ge=-(10**13), le=10**13)]
Name = Annotated[str, Field(min_length=1, max_length=150)]
Code = Annotated[str, Field(min_length=1, max_length=30)]
FiscalYear = Annotated[StrictInt, Field(ge=2000, le=2100)]


# --- requests --------------------------------------------------------------------------------


class BudgetCreate(Body):
    company_id: ID
    fiscal_year: FiscalYear
    name: Name
    code: Code | None = None


class LineInput(Body):
    account_code: str = Field(min_length=1, max_length=20)
    period: Month
    amount_minor: Amount | None = Field(
        default=None, description="Normal-side minor units; null removes the line."
    )


class LinesBody(Body):
    lines: list[LineInput] = Field(min_length=1, max_length=3000)
    replace: bool = Field(default=False, description="Remove every existing line first.")


class BudgetImport(Body):
    csv_text: str = Field(
        min_length=1,
        max_length=2_000_000,
        description="CSV with the exact header account_code,period,amount (YYYY-MM, 2 decimals).",
    )
    validate_only: bool = Field(
        default=False, description="Check the file and return its row errors without importing."
    )


class ReasonBody(Body):
    reason: str = Field(min_length=1, max_length=500)


class ForecastCreate(Body):
    company_id: ID
    name: Name
    base_budget_id: ID
    actuals_through: Month
    code: Code | None = None


class ForecastCopy(Body):
    name: Name
    actuals_through: Month | None = None
    code: Code | None = None


class ScenarioCreate(Body):
    company_id: ID
    base_version_id: ID
    name: Name
    code: Code | None = None


class AssumptionInput(Body):
    driver: Driver
    value_pct: str = Field(
        pattern=r"^-?\d+\.\d{2}$",
        description="A percentage with exactly 2 decimals, -100.00..1000.00.",
    )
    from_period: Month
    note: str | None = Field(default=None, max_length=300)


class AssumptionsBody(Body):
    assumptions: list[AssumptionInput] = Field(max_length=4, description="Replaces the set.")


class ScenarioVersion(Body):
    name: Name
    code: Code | None = None


# --- budgets ---------------------------------------------------------------------------------


class BudgetHeader(BaseModel):
    id: int
    company_id: int
    company_code: str
    fiscal_year: int
    code: str
    name: str
    status: WorkflowStatus
    prepared_by: UserRef | None
    prepared_at: datetime | None
    submitted_by: UserRef | None
    submitted_at: datetime | None
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    reject_reason: str | None
    labels: list[str]
    allowed_actions: list[BudgetAction]


class BudgetPage(BaseModel):
    items: list[BudgetHeader]
    total: int


class BudgetLine(BaseModel):
    account_code: str
    account_name: str
    period: str
    amount_minor: int


class Budget(BudgetHeader):
    currency_code: str
    months: list[str]  # the twelve YYYY-MM months of the financial year
    lines: list[BudgetLine]
    totals_by_account: dict[str, int]
    note: str


class BudgetImportResult(BaseModel):
    budget_id: int
    valid: bool
    imported: int
    row_count: int
    errors: list[dict[str, Any]]
    budget: Budget | None = None


class BudgetVariance(BaseModel):
    """Month and year-to-date actual (ledger), budget, variance, variance % and
    favourable / adverse, per P&L account (normal-side amounts) and per P&L line (presentation
    signs). `variance_pct` is null with `variance_pct_reason` when the budget is 0."""

    company_id: int
    company_code: str
    currency_code: str
    budget: dict[str, Any]
    date_from: date
    date_to: date
    ytd_from: date
    months: list[str]
    accounts: list[dict[str, Any]]
    lines: list[dict[str, Any]]
    lines_source: str | None
    profit: dict[str, Any]
    sign_convention: str
    notes: list[str]
    labels: list[str]
    allowed_actions: list[Literal["drill", "export"]]


# --- forecasts -------------------------------------------------------------------------------


class ForecastHeader(BaseModel):
    id: int
    company_id: int
    company_code: str
    fiscal_year: int
    code: str
    name: str
    status: WorkflowStatus
    base_budget_id: int
    base_budget_code: str
    copied_from_id: int | None
    actuals_through: str  # YYYY-MM: months up to and including it are actual (ledger)
    prepared_by: UserRef | None
    prepared_at: datetime | None
    submitted_by: UserRef | None
    submitted_at: datetime | None
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    reject_reason: str | None
    labels: list[str]
    allowed_actions: list[ForecastAction]


class ForecastPage(BaseModel):
    items: list[ForecastHeader]
    total: int


class Forecast(ForecastHeader):
    """The version with its outturn: per account and month the live actual (months up to
    `actuals_through`, read-only) or the stored forecast amount, the full-year outturn against the
    base budget and the profit row."""

    currency_code: str
    months: list[dict[str, Any]]  # {period, source: actual|forecast}
    editable_months: list[str]
    accounts: list[dict[str, Any]]
    profit: dict[str, Any]
    assumptions: list[dict[str, Any]]
    sign_convention: str
    notes: list[str]


# --- scenarios -------------------------------------------------------------------------------


class ScenarioHeader(BaseModel):
    id: int
    company_id: int
    company_code: str
    code: str
    name: str
    base_version_id: int
    base_version_code: str
    created_by: UserRef | None
    created_at: datetime
    label: str
    allowed_actions: list[ScenarioAction]


class ScenarioPage(BaseModel):
    items: list[ScenarioHeader]
    total: int


class Scenario(ScenarioHeader):
    """The live result beside the base. Never posted, never stored as figures."""

    currency_code: str
    base_version: dict[str, Any]
    assumptions: list[dict[str, Any]]
    months: list[dict[str, Any]]
    accounts: list[dict[str, Any]]
    by_driver: dict[str, dict[str, int]]
    profit: dict[str, Any]
    notes: list[str]
    labels: list[str]
