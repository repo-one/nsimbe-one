"""Reporting schemas (Day 8): statements, trial balance, drill-down, KPIs, project profitability,
exports and the management accounts pack.

Money is integer `*_minor` in the company's functional currency (presentation signs on statements:
income and assets +, costs and liabilities shown as the statement defines them); percentages are
2-dp strings. Every figure is computed live from `ledger_entries` (plan D4); nothing here is a
stored balance. Statement responses carry the integrity block, the honesty labels (AC13),
drill parameters per line and `allowed_actions` for the caller. Engine payloads that are large
and engine-defined
(project rows, pack section data, variance and outturn rows) are passed through as objects and
documented in `docs/api/openapi.json` descriptions and the frontend contract notes.
"""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.schemas.documents import ID, Body, UserRef

StatementCode = Literal["pl", "bs", "cf"]
DrillColumn = Literal["amount", "ytd", "prior_month_end"]
ReportAction = Literal["drill", "export"]
PackStatus = Literal["draft", "in_review", "issued", "returned"]
PackAction = Literal["comment", "submit", "issue", "return", "export"]
PackSection = Literal[
    "kpis",
    "profit_and_loss",
    "balance_sheet",
    "cash_flow",
    "trial_balance",
    "project_profitability",
    "budget_variance",
    "forecast",
]
Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


# --- shared blocks ---------------------------------------------------------------------------


class IntegrityCheck(BaseModel):
    code: str
    ok: bool
    detail: str


class UnmappedAccount(BaseModel):
    account_id: int
    code: str
    name: str
    account_type: str
    amount_minor: int


class Integrity(BaseModel):
    """`ok` is false when any check fails (balanced ledger, no unmapped accounts, cash reconciled,
    profit agrees ...). A failing block is shown, never hidden."""

    ok: bool
    checks: list[IntegrityCheck]
    unmapped_accounts: list[UnmappedAccount]


class DateRange(BaseModel):
    date_from: date | None
    date_to: date


class DrillParams(BaseModel):
    """The parameters of `GET /reports/drill` for one line (add `column` for a comparative)."""

    statement: StatementCode
    line_code: str
    date_from: date | None
    date_to: date


class StatementLine(BaseModel):
    code: str
    label: str
    amount_minor: int
    amount: str  # major units, exactly 2 decimals ("-1234.50"); display text of amount_minor
    line_type: str
    drillable: bool
    comparatives: dict[str, int]
    drill: DrillParams | None = None


class VarianceCell(BaseModel):
    actual_minor: int
    budget_minor: int
    variance_minor: int
    variance_pct: str | None
    variance_pct_reason: str | None
    status: Literal["favourable", "adverse", "on_budget"]


class LineBudget(BaseModel):
    month: VarianceCell
    ytd: VarianceCell


class StatementBudget(BaseModel):
    """Budget and variance columns of a profit and loss, per line code (variance engine)."""

    available: bool
    budget_id: int | None = None
    budget_code: str | None = None
    label: str | None = None
    lines: dict[str, LineBudget]


class Statement(BaseModel):
    company_id: int
    company_code: str
    currency_code: str
    statement: StatementCode
    definition_code: str
    date_from: date | None  # null on a balance sheet (cumulative)
    date_to: date  # the period end, or the as-at date
    as_at: date | None  # the as-at date on a balance sheet
    show_zero: bool
    lines: list[StatementLine]
    comparative_ranges: dict[str, DateRange]
    notes: dict[str, int | str]
    integrity: Integrity
    policies: list[str]
    labels: list[str]
    budget: StatementBudget | None = None
    allowed_actions: list[ReportAction]


class TrialBalanceColumnsRow(BaseModel):
    account_id: int
    code: str
    name: str
    account_type: str
    opening_debit_minor: int
    opening_credit_minor: int
    period_debit_minor: int
    period_credit_minor: int
    closing_debit_minor: int
    closing_credit_minor: int


class TrialBalanceColumns(BaseModel):
    """Opening, period and closing columns of one company for a date range; the closing column is
    Day 2's trial balance for the end date (asserted by the integrity block)."""

    company_id: int
    company_code: str
    currency_code: str
    date_from: date
    date_to: date
    include_zero: bool
    rows: list[TrialBalanceColumnsRow]
    opening_debit_total_minor: int
    opening_credit_total_minor: int
    period_debit_total_minor: int
    period_credit_total_minor: int
    closing_debit_total_minor: int
    closing_credit_total_minor: int
    integrity: Integrity
    policies: list[str]
    labels: list[str]
    allowed_actions: list[ReportAction]


# --- drill-down ------------------------------------------------------------------------------


class DrillSourceDocument(BaseModel):
    type: str
    id: int
    number: str
    link: str | None  # frontend path of the document, null where the screen has no id route


class DrillEntry(BaseModel):
    entry_id: int
    gl_date: date
    journal_id: int
    journal_number: str | None
    journal_link: str  # /gl/journals/{id}
    line_number: int
    description: str | None
    journal_source: str
    source_document: DrillSourceDocument | None
    project_code: str | None
    counterparty_code: str | None
    reference: str | None
    bank_ref: str | None
    debit_minor: int
    credit_minor: int
    net_debit_minor: int


class DrillAccount(BaseModel):
    account_id: int
    code: str
    name: str
    account_type: str
    amount_minor: int
    date_from: date | None
    date_to: date
    sign: int
    opening_minor: int | None
    closing_minor: int | None
    movement_minor: int | None
    source: str | None
    entries: list[DrillEntry] | None = None
    entries_total_net_debit_minor: int | None = None


class DrillComponent(BaseModel):
    code: str
    label: str
    amount_minor: int


class Drill(BaseModel):
    """A line's drill-down: a subtotal drills to `components` (their sum is the line), any other
    line to `accounts` (their `amount_minor` sum is the line). With `include_entries` / `account_id`
    each account also lists its ledger entries (Day 2's account ledger for the range, with the
    journal and source document links); `sign * entries_total_net_debit_minor = amount_minor`."""

    company_id: int
    currency_code: str
    statement: StatementCode
    line_code: str
    label: str
    column: DrillColumn
    date_from: date | None
    date_to: date
    kind: Literal["accounts", "components", "none"]
    amount_minor: int
    amount: str
    accounts: list[DrillAccount]
    components: list[DrillComponent]
    labels: list[str]
    allowed_actions: list[ReportAction]


# --- KPIs ------------------------------------------------------------------------------------


class Kpi(BaseModel):
    code: str
    label: str
    unit: Literal["minor", "pct"]
    formula: str
    month: int | str | None  # minor units, or a 2-dp percentage string
    ytd: int | str | None
    reason: str | None
    ytd_reason: str | None
    drill: dict[str, Any]


class Kpis(BaseModel):
    company_id: int
    company_code: str
    currency_code: str
    period: str
    date_from: date
    date_to: date
    kpis: list[Kpi]
    integrity_ok: bool
    note: str
    labels: list[str]
    allowed_actions: list[ReportAction]


# --- project profitability -------------------------------------------------------------------


class ProjectProfitability(BaseModel):
    """One row per project (code order): Day 6's portfolio row and `project_finance_summary` figures
    unchanged (`figures` holds the 24 scenario-F keys), the separately shown take-on, the ledger
    tie-out and the illustrative WIP block."""

    company_id: int
    company_code: str
    currency_code: str
    as_at: date
    items: list[dict[str, Any]]
    total: int
    tie_out_agrees: bool
    labels: dict[str, str]
    notes: list[str]
    honesty: list[str]
    allowed_actions: list[ReportAction]


# --- exports ---------------------------------------------------------------------------------


class ExportRun(BaseModel):
    id: int
    company_id: int
    kind: str
    parameters: dict[str, Any]
    format: Literal["csv", "zip", "screen"]
    ledger_fingerprint: str
    management_account_id: int | None
    generated_by: UserRef | None
    generated_at: datetime


class ExportRunPage(BaseModel):
    items: list[ExportRun]
    total: int


# --- management accounts pack ----------------------------------------------------------------


class PackCreate(Body):
    company_id: ID
    period: Month
    budget_id: ID | None = None
    forecast_version_id: ID | None = None


class PackCommentInput(Body):
    section: PackSection
    line_code: str | None = Field(default=None, min_length=1, max_length=60)
    body: str = Field(max_length=4000, description="An empty body removes the comment.")


class PackComments(Body):
    comments: list[PackCommentInput] = Field(min_length=1, max_length=100)


class PackReturn(Body):
    reason: str = Field(min_length=1, max_length=500)


class PackHeader(BaseModel):
    id: int
    company_id: int
    company_code: str
    period: str
    period_id: int
    fiscal_year: int
    status: PackStatus
    budget_id: int | None
    forecast_version_id: int | None
    prepared_by: UserRef | None
    prepared_at: datetime | None
    submitted_by: UserRef | None
    submitted_at: datetime | None
    issued_by: UserRef | None
    issued_at: datetime | None
    returned_by: UserRef | None
    returned_at: datetime | None
    return_reason: str | None
    issued_fingerprint: str | None
    allowed_actions: list[PackAction]


class PackPage(BaseModel):
    items: list[PackHeader]
    total: int


class PackComment(BaseModel):
    id: int
    section: str
    line_code: str | None
    body: str
    author: UserRef | None
    created_at: datetime


class PackSectionOut(BaseModel):
    code: PackSection
    title: str
    data: Any  # the section's engine result (the screen's own payload); null when not applicable
    note: str | None
    comments: list[PackComment]


class LedgerChange(BaseModel):
    changed: bool
    entries_added: int
    message: str | None


class Pack(PackHeader):
    currency_code: str
    date_from: date
    date_to: date
    budget: dict[str, Any] | None
    forecast_version: dict[str, Any] | None
    ledger_fingerprint: str
    ledger_change: LedgerChange
    integrity: Integrity
    labels: list[str]
    section_order: list[PackSection]
    sections: dict[str, PackSectionOut]
