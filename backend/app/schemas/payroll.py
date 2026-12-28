"""Payroll schemas (Day 7, scenario G). Money is integer `*_minor` in the company's functional
currency. Payslip components are keyed by the scenario-G key names (`salary_minor` ...
`employer_cost_minor`). Every response that shows a figure carries `scope_warning`, read verbatim
from the stored rule set: statutory payroll is outside the validated scope (illustrative rules)."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, StrictInt

from app.schemas.documents import DAY, ID, T30, T100, Body, DimensionRef, JournalLink, UserRef
from app.schemas.workforce import Page, RuleSet

RunStatus = Literal["draft", "calculated", "pending_approval", "approved", "paid"]
RunAction = Literal[
    "set_inputs", "calculate", "submit", "approve", "reject", "pay", "adopt_net_pay"
]
NetPayMode = Literal["posted", "adopted"]


class Components(BaseModel):
    """The twelve payslip components (scenario-G `expected.per_employee` keys). Empty before the
    run is calculated (every key null)."""

    salary_minor: int | None = None
    overtime_minor: int | None = None
    allowances_minor: int | None = None
    gross_pay_minor: int | None = None
    employee_pension_minor: int | None = None
    income_tax_minor: int | None = None
    employee_nic_minor: int | None = None
    other_deductions_minor: int | None = None
    net_pay_minor: int | None = None
    employer_nic_minor: int | None = None
    employer_pension_minor: int | None = None
    employer_cost_minor: int | None = None


class Totals(BaseModel):
    """Σ of every component (scenario-G `expected.totals` keys)."""

    salary_minor: int
    overtime_minor: int
    allowances_minor: int
    gross_pay_minor: int
    employee_pension_minor: int
    income_tax_minor: int
    employee_nic_minor: int
    other_deductions_minor: int
    net_pay_minor: int
    employer_nic_minor: int
    employer_pension_minor: int
    employer_cost_minor: int


class Figures(BaseModel):
    """The run's headline figures (scenario-G `expected.figures`; the three ledger balances are
    read at `figures_as_at`, default the pay period end: 2210, 2220 and 2230 as credit balances)."""

    gross_pay_minor: int
    overtime_minor: int
    allowances_minor: int
    total_employee_deductions_minor: int
    net_pay_minor: int
    employer_nic_minor: int
    employer_pension_minor: int
    total_employer_cost_minor: int
    paye_and_nic_payable_minor: int
    pension_payable_minor: int
    net_wages_payable_after_payment_minor: int


class JournalLineView(BaseModel):
    line: int
    account: str
    side: Literal["Dr", "Cr"]
    txn_currency: str
    txn_amount_minor: int
    rate: str
    functional_amount_minor: int
    dimensions: dict[str, Any]


class JournalTotals(BaseModel):
    dr_functional_minor: int
    cr_functional_minor: int


class JournalPreview(BaseModel):
    """A journal as the run would post it (G-J1 shape: aggregated by account, no dimensions)."""

    run_number: str
    company_id: int
    gl_date: date
    description: str
    source: str
    lines: list[JournalLineView]
    totals: JournalTotals


class Payslip(BaseModel):
    run_id: int
    run_number: str
    employee_id: int
    employee_number: str
    employee_name: str
    job_title: str
    cost_centre_id: int
    overtime_hours_centi: int
    components: Components
    scope_warning: str


class PayslipDetail(Payslip):
    run_status: str
    pay_period_start: date
    pay_period_end: date
    pay_date: date
    currency_code: str
    cost_centre: DimensionRef


class Candidate(BaseModel):
    """A posted manual journal referencing the run: a stand-in for its net pay (e.g. Day 4's L5)."""

    journal_id: int
    journal_number: str | None
    gl_date: date
    reference: str | None
    description: str
    lines: list[JournalLineView]
    adoptable: bool
    differences: list[dict[str, Any]]
    blocks_posting: bool


class CandidatePage(Page[Candidate]):
    run_id: int
    run_number: str
    status: str
    net_pay_minor: int
    net_pay_preview: JournalPreview | None
    scope_warning: str


class LastRejection(BaseModel):
    by: UserRef
    at: datetime
    reason: str


class AllocationLine(BaseModel):
    employee_id: int
    employee_number: str
    cost_centre_id: int
    cost_centre_code: str
    cost_centre_name: str
    project_id: int | None
    project_code: str | None
    share: str
    amount_minor: int


class AllocationByCostCentre(BaseModel):
    cost_centre_id: int
    code: str
    amount_minor: int


class AllocationByProject(BaseModel):
    project_id: int
    code: str
    amount_minor: int


class Allocation(BaseModel):
    """Memo allocation (decision D3): NOT posted to the ledger and not in project actual cost."""

    run_id: int
    run_number: str
    label: str
    posted: bool
    lines: list[AllocationLine]
    by_cost_centre: list[AllocationByCostCentre]
    by_project: list[AllocationByProject]
    total_minor: int
    employer_cost_minor: int
    difference_minor: int
    ties_to_employer_cost: bool
    scope_warning: str


class BankAccountRef(BaseModel):
    id: int
    code: str
    name: str
    gl_account_code: str


class RunSummary(BaseModel):
    id: int
    company_id: int
    run_number: str
    pay_group: str
    pay_period_start: date
    pay_period_end: date
    pay_date: date
    gl_date: date
    status: RunStatus
    employee_count: int
    currency_code: str
    total_net_pay_minor: int
    total_employer_cost_minor: int
    rule_set_code: str
    scope_warning: str
    allowed_actions: list[RunAction]


class RunPage(Page[RunSummary]):
    pass


class Run(RunSummary):
    period_id: int
    bank_account: BankAccountRef
    rule_set: RuleSet
    totals: Totals
    figures: Figures
    figures_as_at: date
    payslips: list[Payslip]
    journal: JournalLink | None  # G-J1 once approved
    net_pay_journal: JournalLink | None  # G-J2: posted by the run or an adopted stand-in
    net_pay_mode: NetPayMode | None
    journal_preview: JournalPreview | None  # before approval
    net_pay_preview: JournalPreview | None  # when approved and the net pay is not yet settled
    net_pay_candidates: list[Candidate]
    prepared_by: UserRef
    submitted_by: UserRef | None
    approved_by: UserRef | None
    adopted_by: UserRef | None
    last_rejection: LastRejection | None
    allocation: Allocation
    loan_repayments: list[dict[str, Any]]


class OvertimeInput(Body):
    employee_id: ID | None = None
    employee_number: T30 | None = None
    overtime_hours_centi: StrictInt  # centi-hours, whole number, range checked by the engine


class RunInputs(Body):
    items: list[OvertimeInput]


class RunCreate(Body):
    company_id: ID
    pay_group: T30
    pay_period_start: DAY
    pay_period_end: DAY
    pay_date: DAY
    gl_date: DAY
    bank_account_id: ID | None = None
    bank_account_code: T30 | None = None
    run_number: T100 | None = None
    rule_set_code: T30 | None = None


class AdoptBody(Body):
    journal_id: ID


# --- liabilities and loans ------------------------------------------------------------------


class LiabilityAccount(BaseModel):
    account: str
    name: str
    ledger_minor: int
    subledger_minor: int
    difference_minor: int


class LiabilityRun(BaseModel):
    run_id: int
    run_number: str
    status: str
    gl_date: date
    paye_nic_minor: int
    pension_minor: int
    net_wages_minor: int
    net_wages_paid_minor: int
    net_wages_unpaid_minor: int


class LoanRepayment(BaseModel):
    run_id: int
    run_number: str
    gl_date: date
    amount_minor: int


class Loan(BaseModel):
    loan_id: int
    employee_id: int
    employee_number: str
    description: str
    bf_date: date
    balance_bf_minor: int
    repayments: list[LoanRepayment]
    repaid_minor: int
    balance_minor: int


class LoanRegister(BaseModel):
    company_id: int
    as_at: date
    currency_code: str
    loans: list[Loan]
    total_balance_minor: int
    ledger_1190_minor: int
    difference_minor: int
    scope_warning: str | None


class Liabilities(BaseModel):
    company_id: int
    as_at: date
    currency_code: str
    accounts: list[LiabilityAccount]
    runs: list[LiabilityRun]
    loans: LoanRegister
    note: str
    scope_warning: str | None


__all__ = ["Page", "RuleSet"]
