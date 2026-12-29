"""FP&A (Day 8): budgets, budget versus actual, forecast versions and what-if scenarios."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, OptionalDate, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import fpa as schemas
from app.services import fpa as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
FiscalYearFilter = Annotated[
    int | None,
    Query(ge=2000, le=2100, description="The year the financial year starts in."),
]
SyntheticNote = " Budget figures are a synthetic demonstration budget."
SoD = " The approver must be a different user from the preparer (403 `segregation_of_duties`)."


# --- budgets ---------------------------------------------------------------------------------


@router.get(
    "/budgets",
    response_model=schemas.BudgetPage,
    tags=["budgets"],
    summary="List budgets",
    description="Needs `budgets.read`. By financial year and id. `allowed_actions` (edit_lines, "
    "import, submit, approve, reject) is what the server would accept from you now."
    + SyntheticNote,
    responses=PROTECTED,
)
def list_budgets(
    company_id: CompanyId,
    fiscal_year: FiscalYearFilter = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_budgets(db, access, company_id, fiscal_year)


@router.post(
    "/budgets",
    response_model=schemas.Budget,
    status_code=201,
    tags=["budgets"],
    summary="Create a budget",
    description="Needs `budgets.manage`. A draft budget for a company and financial year (the "
    "company needs the year's 12 periods, else 422 `validation_error`); code defaults to "
    "`BUD-{company}-{year}-{nn}`, 409 `duplicate_code`. Audited." + SyntheticNote,
    responses=WRITE,
)
def create_budget(body: schemas.BudgetCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_budget(db, access, body)


@router.get(
    "/budgets/{budget_id}",
    response_model=schemas.Budget,
    tags=["budgets"],
    summary="Get a budget with its lines",
    description="Needs `budgets.read`. Lines by account and month in the account's normal-side "
    "direction (income and costs both positive), the total per account and the year's `months`."
    + SyntheticNote,
    responses=PROTECTED,
)
def get_budget(budget_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.budget_detail(db, access, budget_id)


@router.put(
    "/budgets/{budget_id}/lines",
    response_model=schemas.Budget,
    tags=["budgets"],
    summary="Edit the lines of a draft budget",
    description="Needs `budgets.manage`. Each `{account_code, period, amount_minor}` is inserted "
    "or updated; `amount_minor: null` removes the line; `replace=true` clears the lines first. "
    "Profit and loss accounts only (422 `not_pl_account`), months of the year (422 "
    "`period_not_in_year`). Draft only: 409 `invalid_status` once submitted or decided. Audited.",
    responses=WRITE,
)
def set_budget_lines(
    budget_id: RowId, body: schemas.LinesBody, db: Session = Db, access: AccessContext = Access
):
    return service.set_budget_lines(db, access, budget_id, body)


@router.post(
    "/budgets/{budget_id}/import",
    response_model=schemas.BudgetImportResult,
    tags=["budgets"],
    summary="Import budget lines from CSV",
    description="Needs `budgets.manage`. `csv_text` with the exact header "
    "`account_code,period,amount` (period `YYYY-MM`, amount in major units with exactly 2 "
    "decimals). Every row is checked; any error refuses the whole file (422 `validation_error` "
    "with `errors`: `{row, code, message, ...}` where code is unknown_account, not_pl_account, "
    "period_not_in_year, bad_amount, duplicate_row, bad_header or bad_row; row 1 is the header). "
    "A valid import replaces the draft's lines. `validate_only=true` returns the same errors "
    "without importing (200, `valid` false). Draft only. Audited.",
    responses=WRITE,
)
def import_budget(
    budget_id: RowId, body: schemas.BudgetImport, db: Session = Db, access: AccessContext = Access
):
    return service.import_budget(db, access, budget_id, body)


@router.post(
    "/budgets/{budget_id}/submit",
    response_model=schemas.Budget,
    tags=["budgets"],
    summary="Submit a budget",
    description="Needs `budgets.manage`. Draft to submitted; 422 `no_lines` for an empty budget. "
    "Audited.",
    responses=WRITE,
)
def submit_budget(budget_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.budget_step(db, access, budget_id, "submit")


@router.post(
    "/budgets/{budget_id}/approve",
    response_model=schemas.Budget,
    tags=["budgets"],
    summary="Approve a budget",
    description="Needs `budgets.approve`. Submitted to approved." + SoD + " One approved budget "
    "per company and year (409 `budget_exists`); an approved budget is immutable. Audited.",
    responses=WRITE,
)
def approve_budget(budget_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.budget_step(db, access, budget_id, "approve")


@router.post(
    "/budgets/{budget_id}/reject",
    response_model=schemas.Budget,
    tags=["budgets"],
    summary="Reject a budget",
    description="Needs `budgets.approve`. Submitted to rejected with `reason` (5-500 characters, "
    "422 `invalid_reason`)." + SoD + " A rejected budget is final in this API; prepare a new one. "
    "Audited.",
    responses=WRITE,
)
def reject_budget(
    budget_id: RowId, body: schemas.ReasonBody, db: Session = Db, access: AccessContext = Access
):
    return service.budget_step(db, access, budget_id, "reject", body.reason)


@router.get(
    "/budget-variance",
    response_model=schemas.BudgetVariance,
    tags=["budgets"],
    summary="Budget versus actual",
    description="Needs `budgets.read`. For the month range `date_from`..`date_to` (whole months of "
    "the budget's financial year, 422 `range_not_period_aligned`; within one year, 422 "
    "`range_crosses_financial_year`) and year to date: actual (ledger), budget, variance, "
    "variance % (2 dp half-up from unrounded values; null with `variance_pct_reason` when the "
    "budget is 0) and `status` favourable / adverse / on_budget in words, per P&L account "
    "(normal-side amounts) and per P&L line (presentation signs), plus profit. Drill with "
    "`GET /reports/drill`. Computed live; nothing stored." + SyntheticNote,
    responses=PROTECTED,
)
def budget_variance(
    company_id: CompanyId,
    budget_id: Annotated[int, Query(ge=1, le=2**31 - 1)],
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    include_zero: Annotated[bool, Query(description="Show accounts and lines at 0.00.")] = False,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.budget_variance(
        db, access, company_id, budget_id, date_from, date_to, include_zero
    )


# --- forecasts -------------------------------------------------------------------------------


@router.get(
    "/forecasts",
    response_model=schemas.ForecastPage,
    tags=["forecasts"],
    summary="List forecast versions",
    description="Needs `forecasts.read`. `allowed_actions`: edit_lines, submit, approve, reject, "
    "copy, export - what the server would accept from you now." + SyntheticNote,
    responses=PROTECTED,
)
def list_forecasts(
    company_id: CompanyId,
    fiscal_year: FiscalYearFilter = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_forecasts(db, access, company_id, fiscal_year)


@router.post(
    "/forecasts",
    response_model=schemas.Forecast,
    status_code=201,
    tags=["forecasts"],
    summary="Create a forecast version from an approved budget",
    description="Needs `forecasts.manage`. A draft version whose lines start as the base budget's "
    "months after `actuals_through` (`YYYY-MM`). The base budget must be approved (409 "
    "`budget_not_approved`). Audited." + SyntheticNote,
    responses=WRITE,
)
def create_forecast(body: schemas.ForecastCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_forecast(db, access, body)


@router.get(
    "/forecasts/{version_id}",
    response_model=schemas.Forecast,
    tags=["forecasts"],
    summary="Get a forecast version with its outturn",
    description="Needs `forecasts.read`. Outturn per account and month: months up to and including "
    "`actuals_through` are `actual` (read live from the ledger, read-only), later months are "
    "`forecast` (stored; `editable_months`). Full-year outturn against the base budget "
    "(variance, variance %, favourable / adverse), the profit row and the assumptions."
    + SyntheticNote,
    responses=PROTECTED,
)
def get_forecast(version_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.forecast_detail(db, access, version_id)


@router.put(
    "/forecasts/{version_id}/lines",
    response_model=schemas.Forecast,
    tags=["forecasts"],
    summary="Edit the forecast months of a draft version",
    description="Needs `forecasts.manage`. Each `{account_code, period, amount_minor}`; only "
    "months after `actuals_through` can be edited (422 `period_is_actual`: actual months come "
    "from the ledger). `amount_minor: null` removes a line. Draft only (409 `invalid_status`). "
    "Audited.",
    responses=WRITE,
)
def set_forecast_lines(
    version_id: RowId, body: schemas.LinesBody, db: Session = Db, access: AccessContext = Access
):
    return service.set_forecast_lines(db, access, version_id, body)


@router.post(
    "/forecasts/{version_id}/copy",
    response_model=schemas.Forecast,
    status_code=201,
    tags=["forecasts"],
    summary="Copy a forecast version",
    description="Needs `forecasts.manage`. A draft copy of a version in any status, optionally "
    "with a different `actuals_through`. Audited.",
    responses=WRITE,
)
def copy_forecast(
    version_id: RowId, body: schemas.ForecastCopy, db: Session = Db, access: AccessContext = Access
):
    return service.copy_forecast(db, access, version_id, body)


@router.post(
    "/forecasts/{version_id}/submit",
    response_model=schemas.Forecast,
    tags=["forecasts"],
    summary="Submit a forecast version",
    description="Needs `forecasts.manage`. Draft to submitted. Audited.",
    responses=WRITE,
)
def submit_forecast(version_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.forecast_step(db, access, version_id, "submit")


@router.post(
    "/forecasts/{version_id}/approve",
    response_model=schemas.Forecast,
    tags=["forecasts"],
    summary="Approve a forecast version",
    description="Needs `forecasts.approve`. Submitted to approved."
    + SoD
    + " An approved version is "
    "immutable. Audited.",
    responses=WRITE,
)
def approve_forecast(version_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.forecast_step(db, access, version_id, "approve")


@router.post(
    "/forecasts/{version_id}/reject",
    response_model=schemas.Forecast,
    tags=["forecasts"],
    summary="Reject a forecast version",
    description="Needs `forecasts.approve`. Submitted to rejected with `reason` (5-500 "
    "characters, 422 `invalid_reason`)." + SoD + " Audited.",
    responses=WRITE,
)
def reject_forecast(
    version_id: RowId, body: schemas.ReasonBody, db: Session = Db, access: AccessContext = Access
):
    return service.forecast_step(db, access, version_id, "reject", body.reason)


# --- scenarios -------------------------------------------------------------------------------


@router.get(
    "/forecast-scenarios",
    response_model=schemas.ScenarioPage,
    tags=["scenarios"],
    summary="List what-if scenarios",
    description="Needs `forecasts.read`. What-if scenario - not a forecast of record.",
    responses=PROTECTED,
)
def list_scenarios(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.list_scenarios(db, access, company_id)


@router.post(
    "/forecast-scenarios",
    response_model=schemas.Scenario,
    status_code=201,
    tags=["scenarios"],
    summary="Create a what-if scenario on a forecast version",
    description="Needs `forecasts.manage`. A scenario is a base forecast version plus driver "
    "assumptions; it is never posted, never approved and never stored as figures. Audited.",
    responses=WRITE,
)
def create_scenario(body: schemas.ScenarioCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_scenario(db, access, body)


@router.get(
    "/forecast-scenarios/{scenario_id}",
    response_model=schemas.Scenario,
    tags=["scenarios"],
    summary="Get a scenario with its live result against the base",
    description="Needs `forecasts.read`. For every account and forecast month from the driver's "
    "start month the scenario amount is the base amount x (100 + pct) / 100, rounded half-up once "
    "per account and month; actual months are never changed. Shows base and scenario per month, "
    "totals by driver and the profit impact. What-if scenario - not a forecast of record.",
    responses=PROTECTED,
)
def get_scenario(scenario_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.scenario_detail(db, access, scenario_id)


@router.put(
    "/forecast-scenarios/{scenario_id}/assumptions",
    response_model=schemas.Scenario,
    tags=["scenarios"],
    summary="Set the assumptions of a scenario",
    description="Needs `forecasts.manage`. Replaces the set: at most one per driver "
    "(`revenue_pct`, `cost_of_sales_pct`, `payroll_pct`, `overheads_pct`; 422 `invalid_driver`, "
    "`duplicate_driver`), `value_pct` a 2-dp percentage from -100.00 to 1000.00 (422 "
    "`invalid_percentage`), applied from `from_period` (`YYYY-MM`). Audited.",
    responses=WRITE,
)
def set_assumptions(
    scenario_id: RowId,
    body: schemas.AssumptionsBody,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.set_assumptions(db, access, scenario_id, body)


@router.post(
    "/forecast-scenarios/{scenario_id}/create-version",
    response_model=schemas.Forecast,
    status_code=201,
    tags=["scenarios"],
    summary="Create a forecast version from a scenario",
    description="Needs `forecasts.manage`. A new draft forecast version holding the scenario's "
    "forecast-month amounts and assumptions; it then follows the normal submit and approve "
    "workflow. Audited.",
    responses=WRITE,
)
def create_version(
    scenario_id: RowId,
    body: schemas.ScenarioVersion,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_version(db, access, scenario_id, body)
