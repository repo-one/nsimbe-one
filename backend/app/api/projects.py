"""Project finance (Day 6): figures, cost report, actual costs, commitments, billing, budgets,
take-on, variations, forecasts, work in progress and retention."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import fx as fx_schemas
from app.schemas import projects as schemas
from app.schemas.documents import DAY
from app.schemas.gl import MAX_ID
from app.services import project_finance as service
from app.services import retention as retention_service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
AsAt = Annotated[
    DAY | None,
    Query(description="Figures as at this date, YYYY-MM-DD only (default: the demo date)."),
]
CategoryFilter = Annotated[schemas.CostCategory | None, Query()]
OptionalPeriodId = Annotated[int | None, Query(ge=1, le=MAX_ID)]
PAGED = "Newest first; `{items, total}` with `limit` and `offset`."

# --- portfolio and figures ------------------------------------------------------------------


@router.get(
    "/project-finance",
    response_model=schemas.Portfolio,
    tags=["project-finance"],
    summary="Project finance portfolio",
    description="One row per project of the company at `as_at`: contract value, budgets, actual "
    "cost, commitments, estimate at completion, revised margin and the overrun flag, in the "
    "company's functional currency. Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def portfolio(
    company_id: CompanyId,
    as_at: AsAt = None,
    limit: Limit = 200,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.portfolio(db, access, company_id, as_at, limit, offset)


@router.get(
    "/projects/{project_id}/finance",
    response_model=schemas.ProjectFinance,
    tags=["project-finance"],
    summary="Project finance figures",
    description="The 24 figures of the project overrun scenario at `as_at` (actual cost, "
    "commitments, estimate at completion, margins, percentage complete, earned revenue, billing "
    "and contract position), their breakdowns and a reason for each null. Illustrative cost-to-"
    "cost revenue recognition; the onerous provision and WIP are not posted. Needs "
    "`projects.finance.read`.",
    responses=PROTECTED,
)
def project_finance(
    project_id: RowId,
    as_at: AsAt = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.finance(db, access, project_id, as_at)


@router.get(
    "/projects/{project_id}/cost-report",
    response_model=schemas.CostReport,
    tags=["project-finance"],
    summary="Project cost report",
    description="Per cost category: original and current budget, actual, committed, uncommitted, "
    "estimate at completion and variance. Actual and committed are never mixed. Needs "
    "`projects.finance.read`.",
    responses=PROTECTED,
)
def cost_report(
    project_id: RowId, as_at: AsAt = None, db: Session = Db, access: AccessContext = Access
):
    return service.cost_report(db, access, project_id, as_at)


@router.get(
    "/projects/{project_id}/actual-costs",
    response_model=schemas.ActualCosts,
    tags=["project-finance"],
    summary="Project actual costs",
    description="Brought-forward take-on cost plus posted ledger entries carrying the project on "
    "cost accounts, every line traceable to its take-on or journal. `category` filters the lines "
    "(the totals stay whole). Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def actual_costs(
    project_id: RowId,
    as_at: AsAt = None,
    category: CategoryFilter = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.actual_costs(db, access, project_id, as_at, category)


@router.get(
    "/projects/{project_id}/commitments",
    response_model=schemas.Commitments,
    tags=["project-finance"],
    summary="Project commitments",
    description="Open committed cost from approved purchase orders carrying the project (not yet "
    "invoiced), per line, linked to the order. Committed cost is not in the ledger. Needs "
    "`projects.finance.read`.",
    responses=PROTECTED,
)
def commitments(
    project_id: RowId, as_at: AsAt = None, db: Session = Db, access: AccessContext = Access
):
    return service.commitments(db, access, project_id, as_at)


@router.get(
    "/projects/{project_id}/billing",
    response_model=schemas.Billing,
    tags=["project-finance"],
    summary="Project billing",
    description="Billed to date: the take-on billing plus approved standard customer invoices "
    "carrying the project (retention-release invoices are not billing), each line linked to its "
    "invoice, with ledger revenue shown separately and the income-account ledger lines behind it "
    "returned as `revenue_lines` (journal, GL date, line, account, signed amount). Needs "
    "`projects.finance.read`.",
    responses=PROTECTED,
)
def billing(
    project_id: RowId, as_at: AsAt = None, db: Session = Db, access: AccessContext = Access
):
    return service.billing(db, access, project_id, as_at)


# --- budgets --------------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}/budgets",
    response_model=schemas.Page[schemas.ProjectBudget],
    tags=["project-budgets"],
    summary="List project budgets",
    description=f"Budgets of the project. {PAGED} Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def list_budgets(
    project_id: RowId,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_budgets(db, access, project_id, limit, offset)


@router.post(
    "/projects/{project_id}/budgets",
    response_model=schemas.ProjectBudget,
    status_code=201,
    tags=["project-budgets"],
    summary="Prepare the original budget",
    description="Needs `projects.budgets.prepare`. Lines by cost category (contingency allowed), "
    "total above 0; one live original budget per project (409 `budget_exists`). Status "
    "`pending_approval`; approved budgets are immutable.",
    responses=WRITE,
)
def create_budget(
    project_id: RowId,
    body: schemas.ProjectBudgetInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_budget(db, access, project_id, body)


@router.post(
    "/project-budgets/{budget_id}/approve",
    response_model=schemas.ProjectBudget,
    tags=["project-budgets"],
    summary="Approve a budget",
    description="Needs `projects.finance.approve`, never the preparer (403 "
    "`segregation_of_duties`).",
    responses=WRITE,
)
def approve_budget(budget_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.decide_budget(db, access, budget_id, "approve")


@router.post(
    "/project-budgets/{budget_id}/reject",
    response_model=schemas.ProjectBudget,
    tags=["project-budgets"],
    summary="Reject a budget",
    description="Needs `projects.finance.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_budget(
    budget_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.decide_budget(db, access, budget_id, "reject", body.reason)


# --- take-on --------------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}/take-on",
    response_model=schemas.Page[schemas.ProjectTakeOn],
    tags=["project-take-on"],
    summary="List project take-ons",
    description=f"Job-cost history brought forward at go-live, a sub-ledger record that is not "
    f"posted to the ledger. {PAGED} Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def list_take_ons(
    project_id: RowId,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_take_ons(db, access, project_id, limit, offset)


@router.post(
    "/projects/{project_id}/take-on",
    response_model=schemas.ProjectTakeOn,
    status_code=201,
    tags=["project-take-on"],
    summary="Prepare a project take-on",
    description="Needs `projects.take_on.prepare`. Cost to date by category and billed to date, "
    "dated in a closed period (422 `take_on_period_not_closed`); one live take-on per project "
    "(409 `take_on_exists`). Not a journal: nothing is posted.",
    responses=WRITE,
)
def create_take_on(
    project_id: RowId,
    body: schemas.ProjectTakeOnInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_take_on(db, access, project_id, body)


@router.post(
    "/project-take-ons/{take_on_id}/approve",
    response_model=schemas.ProjectTakeOn,
    tags=["project-take-on"],
    summary="Approve a take-on",
    description="Needs `projects.finance.approve`, never the preparer (403 "
    "`segregation_of_duties`).",
    responses=WRITE,
)
def approve_take_on(take_on_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.decide_take_on(db, access, take_on_id, "approve")


@router.post(
    "/project-take-ons/{take_on_id}/reject",
    response_model=schemas.ProjectTakeOn,
    tags=["project-take-on"],
    summary="Reject a take-on",
    description="Needs `projects.finance.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_take_on(
    take_on_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.decide_take_on(db, access, take_on_id, "reject", body.reason)


# --- variations -----------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}/variations",
    response_model=schemas.ProjectVariations,
    tags=["project-variations"],
    summary="List project variations",
    description="Variations `VO-{project}-{NNN}` with their effect at `as_at` and the impact of "
    "the approved ones; a pending variation is shown as not approved and changes nothing. "
    "`{items, total}` with `limit` and `offset`. Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def list_variations(
    project_id: RowId,
    as_at: AsAt = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_variations(db, access, project_id, as_at, limit, offset)


@router.post(
    "/projects/{project_id}/variations",
    response_model=schemas.ProjectVariation,
    status_code=201,
    tags=["project-variations"],
    summary="Prepare a variation",
    description="Needs `projects.variations.prepare`. Signed revenue and cost changes, at least "
    "one non-zero (422 `variation_empty`), and an effective date. Status `pending_approval`.",
    responses=WRITE,
)
def create_variation(
    project_id: RowId,
    body: schemas.ProjectVariationInput,
    as_at: AsAt = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_variation(db, access, project_id, body, as_at)


@router.post(
    "/project-variations/{variation_id}/approve",
    response_model=schemas.ProjectVariation,
    tags=["project-variations"],
    summary="Approve a variation",
    description="Needs `projects.finance.approve`, never the preparer (403 "
    "`segregation_of_duties`).",
    responses=WRITE,
)
def approve_variation(
    variation_id: RowId, as_at: AsAt = None, db: Session = Db, access: AccessContext = Access
):
    return service.decide_variation(db, access, variation_id, "approve", None, as_at)


@router.post(
    "/project-variations/{variation_id}/reject",
    response_model=schemas.ProjectVariation,
    tags=["project-variations"],
    summary="Reject a variation",
    description="Needs `projects.finance.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_variation(
    variation_id: RowId,
    body: fx_schemas.RejectInput,
    as_at: AsAt = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.decide_variation(db, access, variation_id, "reject", body.reason, as_at)


# --- forecasts ------------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}/forecasts",
    response_model=schemas.Page[schemas.ProjectForecast],
    tags=["project-forecasts"],
    summary="List project forecasts",
    description="Uncommitted estimate to complete by category; approved forecasts carry the "
    "snapshot of the figures at their date (the forecast history). Newest forecast date first; "
    "`{items, total}` with `limit` and `offset`. Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def list_forecasts(
    project_id: RowId,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_forecasts(db, access, project_id, limit, offset)


@router.post(
    "/projects/{project_id}/forecasts",
    response_model=schemas.ProjectForecast,
    status_code=201,
    tags=["project-forecasts"],
    summary="Prepare a forecast",
    description="Needs `projects.forecasts.prepare`. Status `pending_approval`; only an approved "
    "forecast gives the uncommitted estimate.",
    responses=WRITE,
)
def create_forecast(
    project_id: RowId,
    body: schemas.ProjectForecastInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_forecast(db, access, project_id, body)


@router.post(
    "/project-forecasts/{forecast_id}/approve",
    response_model=schemas.ProjectForecast,
    tags=["project-forecasts"],
    summary="Approve a forecast",
    description="Needs `projects.finance.approve`, never the preparer (403 "
    "`segregation_of_duties`). The computed figures are stored on approval.",
    responses=WRITE,
)
def approve_forecast(forecast_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.decide_forecast(db, access, forecast_id, "approve")


@router.post(
    "/project-forecasts/{forecast_id}/reject",
    response_model=schemas.ProjectForecast,
    tags=["project-forecasts"],
    summary="Reject a forecast",
    description="Needs `projects.finance.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_forecast(
    forecast_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.decide_forecast(db, access, forecast_id, "reject", body.reason)


# --- work in progress -----------------------------------------------------------------------


@router.get(
    "/work-in-progress",
    response_model=schemas.Page[schemas.WipValuation],
    tags=["work-in-progress"],
    summary="List work-in-progress valuations",
    description=f"Valuations of the company's projects, optionally of one period. {PAGED} "
    "Illustrative; not posted. Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def list_wip(
    company_id: CompanyId,
    period_id: OptionalPeriodId = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_wip(db, access, company_id, period_id, limit, offset)


@router.post(
    "/projects/{project_id}/wip",
    response_model=schemas.WipValuation,
    status_code=201,
    tags=["work-in-progress"],
    summary="Prepare a work-in-progress valuation",
    description="Needs `projects.wip.prepare`. Stores the project figures at the period end "
    "(open or closed period); one live valuation per project and period (409 `wip_exists`). No "
    "journal is posted.",
    responses=WRITE,
)
def create_wip(
    project_id: RowId,
    body: schemas.WipInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_wip(db, access, project_id, body)


@router.get(
    "/work-in-progress/{wip_id}",
    response_model=schemas.WipValuation,
    tags=["work-in-progress"],
    summary="Get a work-in-progress valuation",
    description="Needs `projects.finance.read`.",
    responses=PROTECTED,
)
def get_wip(wip_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_wip(db, access, wip_id)


@router.post(
    "/work-in-progress/{wip_id}/approve",
    response_model=schemas.WipValuation,
    tags=["work-in-progress"],
    summary="Approve a valuation",
    description="Needs `projects.finance.approve`, never the preparer (403 "
    "`segregation_of_duties`). An approved valuation is immutable.",
    responses=WRITE,
)
def approve_wip(wip_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.decide_wip(db, access, wip_id, "approve")


@router.post(
    "/work-in-progress/{wip_id}/reject",
    response_model=schemas.WipValuation,
    tags=["work-in-progress"],
    summary="Reject a valuation",
    description="Needs `projects.finance.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_wip(
    wip_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.decide_wip(db, access, wip_id, "reject", body.reason)


# --- retention ------------------------------------------------------------------------------


@router.get(
    "/contracts/{contract_id}/retention",
    response_model=schemas.RetentionSchedule,
    tags=["retention"],
    summary="Retention schedule of a contract",
    description="Retention held at `as_at`, the two tranches with expected dates and amounts, "
    "the amount due after more than one year (disclosure), every 1110 entry with its journal and "
    "the releases with invoice, journal and receipt status. Needs `projects.finance.read`, "
    "`projects.retention.prepare` or `contracts.read` (409 `retention_contract_ambiguous` when "
    "several active contracts share the customer and project).",
    responses=PROTECTED,
)
def contract_retention(
    contract_id: RowId, as_at: AsAt = None, db: Session = Db, access: AccessContext = Access
):
    return retention_service.contract_schedule(db, access, contract_id, as_at)


@router.get(
    "/retention",
    response_model=schemas.CompanyRetention,
    tags=["retention"],
    summary="Company retention schedule",
    description="Held retention and the amount due after more than one year per contract of the "
    "company, with totals, at `as_at`. Needs `projects.finance.read`, "
    "`projects.retention.prepare` or `contracts.read`.",
    responses=PROTECTED,
)
def company_retention(
    company_id: CompanyId,
    as_at: AsAt = None,
    limit: Limit = 200,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return retention_service.company_schedule(db, access, company_id, as_at, limit, offset)


@router.post(
    "/contracts/{contract_id}/retention-releases",
    response_model=schemas.RetentionRelease,
    status_code=201,
    tags=["retention"],
    summary="Prepare a retention release",
    description="Needs `projects.retention.prepare`. A release on a practical completion or "
    "making good defects certificate with its release invoice number; one release per certificate "
    "type (409 `retention_release_exists`), nothing held is 409 `no_retention_held`. Status "
    "`pending_approval`; nothing is posted yet.",
    responses=WRITE,
)
def create_release(
    contract_id: RowId,
    body: schemas.RetentionReleaseInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return retention_service.create_release(db, access, contract_id, body)


@router.get(
    "/retention-releases/{release_id}",
    response_model=schemas.RetentionRelease,
    tags=["retention"],
    summary="Get a retention release",
    description="With its release invoice, journal (Dr 1100 / Cr 1110) and receipt status. Needs "
    "`projects.finance.read`, `projects.retention.prepare` or `contracts.read`.",
    responses=PROTECTED,
)
def get_release(release_id: RowId, db: Session = Db, access: AccessContext = Access):
    return retention_service.get_release(db, access, release_id)


@router.post(
    "/retention-releases/{release_id}/approve",
    response_model=schemas.RetentionRelease,
    tags=["retention"],
    summary="Approve and post a retention release",
    description="Needs `projects.finance.approve`, never the preparer (403 "
    "`segregation_of_duties`). Creates and posts the release invoice (source `ar_invoice`): "
    "Dr 1100 / Cr 1110. 409 `period_not_open`, `retention_stale`.",
    responses=WRITE,
)
def approve_release(release_id: RowId, db: Session = Db, access: AccessContext = Access):
    return retention_service.decide_release(db, access, release_id, "approve")


@router.post(
    "/retention-releases/{release_id}/reject",
    response_model=schemas.RetentionRelease,
    tags=["retention"],
    summary="Reject a retention release",
    description="Needs `projects.finance.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_release(
    release_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return retention_service.decide_release(db, access, release_id, "reject", body.reason)
