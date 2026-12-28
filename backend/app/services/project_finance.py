"""Project finance (Day 6): the figures, the cost report, actual costs, commitments, billing and the
budget, take-on, variation, forecast and work-in-progress workflows.

The project finance engines (`app.engines.projects`) own every rule. This module checks the
caller's permission in the project's company (404 when the company is not accessible, 403
`forbidden` without the permission, 403 `segregation_of_duties` for the preparer deciding their own
record), runs the engine under the transaction contract, computes `allowed_actions` for the caller
and maps the result to `schemas/projects.py`.
"""

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects import actuals as actuals_engine
from app.engines.projects import billing as billing_engine
from app.engines.projects import budgets as budgets_engine
from app.engines.projects import commitments as commitments_engine
from app.engines.projects import forecasts as forecasts_engine
from app.engines.projects import margin as margin_engine
from app.engines.projects import take_on as take_on_engine
from app.engines.projects import variations as variations_engine
from app.engines.projects import wip as wip_engine
from app.models import (
    Company,
    FinancialPeriod,
    Project,
    ProjectBudget,
    ProjectBudgetLine,
    ProjectCost,
    ProjectForecast,
    ProjectForecastLine,
    ProjectRevenue,
    ProjectTakeOn,
    ProjectVariation,
    WorkInProgress,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import projects as schemas
from app.services.documents import Users, load_row, paginate, require_any, require_company, run
from app.services.errors import ApiError, not_found
from app.services.settings import get_demo_date

SOD_MESSAGE = "The approver must be a different user from the preparer."
READ = codes.PROJECTS_FINANCE_READ


def _as_at(db: Session, as_at: date | None) -> date:
    return as_at or get_demo_date(db)


def functional_currency(db: Session, company_id: int) -> str:
    return db.get(Company, company_id).functional_currency_code


def _project(db: Session, access: AccessContext, project_id: int, *permissions: str) -> Project:
    return load_row(db, access, Project, project_id, *permissions)


# --- decisions -------------------------------------------------------------------------------


def decision_actions(access: AccessContext, row: Any, company_id: int) -> list[str]:
    """`approve` and `reject` on a pending record for a caller who may approve and did not
    prepare it."""
    if row.status != "pending_approval":
        return []
    if (
        codes.PROJECTS_FINANCE_APPROVE in access.permissions_for(company_id)
        and row.prepared_by_user_id != access.user.id
    ):
        return ["approve", "reject"]
    return []


def audit_fields(users: Users, row: Any) -> dict:
    return {
        "prepared_by": users.need(row.prepared_by_user_id),
        "prepared_at": row.prepared_at,
        "approved_by": users.ref(row.approved_by_user_id),
        "approved_at": row.approved_at,
        "rejected_by": users.ref(row.rejected_by_user_id),
        "rejected_at": row.rejected_at,
        "rejection_reason": row.rejection_reason,
    }


def check_decision(access: AccessContext, row: Any, company_id: int) -> None:
    """404 for an inaccessible company, SoD 403 for the preparer, 403 without the approve
    permission."""
    require_company(access, company_id)
    if row.status == "pending_approval" and row.prepared_by_user_id == access.user.id:
        raise ApiError(403, "segregation_of_duties", SOD_MESSAGE)
    require_any(access, company_id, codes.PROJECTS_FINANCE_APPROVE)


def _company_of(db: Session, row: Any) -> int:
    return db.get(Project, row.project_id).company_id


def _decide(
    db: Session,
    access: AccessContext,
    model: Any,
    record_id: int,
    action: str,
    reason: str | None,
    approve,
    reject,
    detail,
):
    row = db.get(model, record_id)
    if row is None:
        raise not_found()
    check_decision(access, row, _company_of(db, row))
    if action == "approve":
        run(db, lambda: approve(db, access.user.id, row.id))
    else:
        run(db, lambda: reject(db, access.user.id, row.id, reason or ""))
    return detail(db, access, row)


# --- figures ---------------------------------------------------------------------------------


def finance(
    db: Session, access: AccessContext, project_id: int, as_at: date | None
) -> schemas.ProjectFinance:
    project = _project(db, access, project_id, READ)
    data = run(db, lambda: margin_engine.project_finance_summary(db, project.id, _as_at(db, as_at)))
    return schemas.ProjectFinance(**data)


def portfolio(
    db: Session,
    access: AccessContext,
    company_id: int,
    as_at: date | None,
    limit: int,
    offset: int,
) -> schemas.Portfolio:
    require_any(access, company_id, READ)
    data = run(db, lambda: margin_engine.portfolio(db, company_id, _as_at(db, as_at)))
    rows = data["items"]
    return schemas.Portfolio(
        company_id=data["company_id"],
        as_at=data["as_at"],
        currency_code=data["currency_code"],
        items=rows[offset : offset + limit],
        total=len(rows),
    )


def cost_report(
    db: Session, access: AccessContext, project_id: int, as_at: date | None
) -> schemas.CostReport:
    project = _project(db, access, project_id, READ)
    data = run(db, lambda: margin_engine.cost_report(db, project.id, _as_at(db, as_at)))
    return schemas.CostReport(**data)


def actual_costs(
    db: Session, access: AccessContext, project_id: int, as_at: date | None, category: str | None
) -> schemas.ActualCosts:
    project = _project(db, access, project_id, READ)
    data = run(
        db, lambda: actuals_engine.calculate_project_actuals(db, project.id, _as_at(db, as_at))
    )
    lines = [line for line in data["lines"] if category is None or line["category"] == category]
    return schemas.ActualCosts(
        **{**data, "lines": lines, "currency_code": functional_currency(db, project.company_id)}
    )


def commitments(
    db: Session, access: AccessContext, project_id: int, as_at: date | None
) -> schemas.Commitments:
    project = _project(db, access, project_id, READ)
    data = run(
        db,
        lambda: commitments_engine.calculate_project_commitments(db, project.id, _as_at(db, as_at)),
    )
    return schemas.Commitments(**data)


def billing(
    db: Session, access: AccessContext, project_id: int, as_at: date | None
) -> schemas.Billing:
    project = _project(db, access, project_id, READ)
    data = run(
        db, lambda: billing_engine.calculate_project_billing(db, project.id, _as_at(db, as_at))
    )
    return schemas.Billing(**data, currency_code=functional_currency(db, project.company_id))


# --- budgets ---------------------------------------------------------------------------------


def budget_detail(db: Session, access: AccessContext, row: ProjectBudget) -> schemas.ProjectBudget:
    company_id = _company_of(db, row)
    lines = db.scalars(
        select(ProjectBudgetLine)
        .where(ProjectBudgetLine.budget_id == row.id)
        .order_by(ProjectBudgetLine.id)
    )
    return schemas.ProjectBudget(
        id=row.id,
        project_id=row.project_id,
        company_id=company_id,
        budget_type=row.budget_type,
        total_minor=row.total_minor,
        status=row.status,
        notes=row.notes,
        lines=[
            schemas.CategoryLine(category=x.category, amount_minor=x.amount_minor) for x in lines
        ],
        allowed_actions=decision_actions(access, row, company_id),
        **audit_fields(Users(db), row),
    )


def list_budgets(
    db: Session, access: AccessContext, project_id: int, limit: int, offset: int
) -> schemas.Page[schemas.ProjectBudget]:
    project = _project(db, access, project_id, READ)
    rows, total = paginate(
        db,
        select(ProjectBudget).where(ProjectBudget.project_id == project.id),
        [ProjectBudget.id.desc()],
        limit,
        offset,
    )
    return schemas.Page(items=[budget_detail(db, access, r) for r in rows], total=total)


def create_budget(
    db: Session, access: AccessContext, project_id: int, body: schemas.ProjectBudgetInput
) -> schemas.ProjectBudget:
    project = _project(db, access, project_id, codes.PROJECTS_BUDGETS_PREPARE)
    data = {**body.model_dump(mode="json"), "project_id": project.id}
    row = run(db, lambda: budgets_engine.create_original_budget(db, access.user.id, data))
    return budget_detail(db, access, row)


def decide_budget(db, access, budget_id: int, action: str, reason: str | None = None):
    return _decide(
        db,
        access,
        ProjectBudget,
        budget_id,
        action,
        reason,
        budgets_engine.approve_budget,
        budgets_engine.reject_budget,
        budget_detail,
    )


# --- take-on ---------------------------------------------------------------------------------


def take_on_detail(db: Session, access: AccessContext, row: ProjectTakeOn) -> schemas.ProjectTakeOn:
    company_id = _company_of(db, row)
    costs = [
        schemas.TakeOnCost(category=c.category, amount_minor=c.amount_minor)
        for c in db.scalars(
            select(ProjectCost).where(ProjectCost.take_on_id == row.id).order_by(ProjectCost.id)
        )
    ]
    billed = sum(
        r.amount_minor
        for r in db.scalars(select(ProjectRevenue).where(ProjectRevenue.take_on_id == row.id))
    )
    return schemas.ProjectTakeOn(
        id=row.id,
        project_id=row.project_id,
        company_id=company_id,
        take_on_date=row.take_on_date,
        reference=row.reference,
        notes=row.notes,
        costs=costs,
        total_cost_minor=sum(c.amount_minor for c in costs),
        billed_minor=billed,
        status=row.status,
        label=take_on_engine.LABEL,
        allowed_actions=decision_actions(access, row, company_id),
        **audit_fields(Users(db), row),
    )


def list_take_ons(
    db: Session, access: AccessContext, project_id: int, limit: int, offset: int
) -> schemas.Page[schemas.ProjectTakeOn]:
    project = _project(db, access, project_id, READ)
    rows, total = paginate(
        db,
        select(ProjectTakeOn).where(ProjectTakeOn.project_id == project.id),
        [ProjectTakeOn.id.desc()],
        limit,
        offset,
    )
    return schemas.Page(items=[take_on_detail(db, access, r) for r in rows], total=total)


def create_take_on(
    db: Session, access: AccessContext, project_id: int, body: schemas.ProjectTakeOnInput
) -> schemas.ProjectTakeOn:
    project = _project(db, access, project_id, codes.PROJECTS_TAKE_ON_PREPARE)
    data = {**body.model_dump(mode="json"), "project_id": project.id}
    row = run(db, lambda: take_on_engine.prepare_take_on(db, access.user.id, data))
    return take_on_detail(db, access, row)


def decide_take_on(db, access, take_on_id: int, action: str, reason: str | None = None):
    return _decide(
        db,
        access,
        ProjectTakeOn,
        take_on_id,
        action,
        reason,
        take_on_engine.approve_take_on,
        take_on_engine.reject_take_on,
        take_on_detail,
    )


# --- variations ------------------------------------------------------------------------------


def _variation(
    db: Session,
    access: AccessContext,
    users: Users,
    row: ProjectVariation,
    effect: str,
) -> schemas.ProjectVariation:
    company_id = _company_of(db, row)
    return schemas.ProjectVariation(
        id=row.id,
        project_id=row.project_id,
        company_id=company_id,
        contract_id=row.contract_id,
        variation_number=row.variation_number,
        description=row.description,
        revenue_change_minor=row.revenue_change_minor,
        cost_change_minor=row.cost_change_minor,
        effective_on=row.effective_on,
        status=row.status,
        effect=effect,
        allowed_actions=decision_actions(access, row, company_id),
        **audit_fields(users, row),
    )


def variation_detail(
    db: Session, access: AccessContext, row: ProjectVariation, as_at: date | None = None
) -> schemas.ProjectVariation:
    impact = variations_engine.calculate_variation_impact(db, row.project_id, _as_at(db, as_at))
    effect = next(v["effect"] for v in impact["variations"] if v["variation_id"] == row.id)
    return _variation(db, access, Users(db), row, effect)


def list_variations(
    db: Session,
    access: AccessContext,
    project_id: int,
    as_at: date | None,
    limit: int,
    offset: int,
) -> schemas.ProjectVariations:
    project = _project(db, access, project_id, READ)
    on = _as_at(db, as_at)
    impact = run(db, lambda: variations_engine.calculate_variation_impact(db, project.id, on))
    rows = {
        v.id: v
        for v in db.scalars(
            select(ProjectVariation).where(ProjectVariation.project_id == project.id)
        )
    }
    users = Users(db)
    entries = impact["variations"]
    items = [
        _variation(db, access, users, rows[e["variation_id"]], e["effect"])
        for e in entries[offset : offset + limit]
    ]
    return schemas.ProjectVariations(
        items=items,
        total=len(entries),
        project_id=project.id,
        as_at=on,
        currency_code=functional_currency(db, project.company_id),
        approved_revenue_change_minor=impact["approved_revenue_change_minor"],
        approved_cost_change_minor=impact["approved_cost_change_minor"],
        pending_revenue_change_minor=impact["pending_revenue_change_minor"],
        pending_cost_change_minor=impact["pending_cost_change_minor"],
        impact=impact["impact"],
        pending_label=impact["pending_label"],
        note=impact["note"],
    )


def create_variation(
    db: Session,
    access: AccessContext,
    project_id: int,
    body: schemas.ProjectVariationInput,
    as_at: date | None = None,
) -> schemas.ProjectVariation:
    project = _project(db, access, project_id, codes.PROJECTS_VARIATIONS_PREPARE)
    data = {**body.model_dump(mode="json"), "project_id": project.id}
    row = run(db, lambda: variations_engine.prepare_variation(db, access.user.id, data))
    return variation_detail(db, access, row, as_at)


def decide_variation(
    db, access, variation_id: int, action: str, reason: str | None = None, as_at: date | None = None
):
    return _decide(
        db,
        access,
        ProjectVariation,
        variation_id,
        action,
        reason,
        variations_engine.approve_variation,
        variations_engine.reject_variation,
        lambda d, a, r: variation_detail(d, a, r, as_at),
    )


# --- forecasts -------------------------------------------------------------------------------


def forecast_detail(
    db: Session, access: AccessContext, row: ProjectForecast
) -> schemas.ProjectForecast:
    company_id = _company_of(db, row)
    lines = [
        schemas.ForecastLine(category=x.category, uncommitted_minor=x.uncommitted_minor)
        for x in db.scalars(
            select(ProjectForecastLine)
            .where(ProjectForecastLine.forecast_id == row.id)
            .order_by(ProjectForecastLine.id)
        )
    ]
    snapshot = (
        schemas.ForecastSnapshot(
            actual_minor=row.actual_minor,
            committed_minor=row.committed_minor,
            uncommitted_minor=row.uncommitted_minor,
            eac_minor=row.eac_minor,
            revised_margin_minor=row.revised_margin_minor,
        )
        if row.status == "approved" and row.eac_minor is not None
        else None
    )
    return schemas.ProjectForecast(
        id=row.id,
        project_id=row.project_id,
        company_id=company_id,
        forecast_date=row.forecast_date,
        commentary=row.commentary,
        lines=lines,
        total_uncommitted_minor=sum(x.uncommitted_minor for x in lines),
        status=row.status,
        snapshot=snapshot,
        allowed_actions=decision_actions(access, row, company_id),
        **audit_fields(Users(db), row),
    )


def list_forecasts(
    db: Session, access: AccessContext, project_id: int, limit: int, offset: int
) -> schemas.Page[schemas.ProjectForecast]:
    project = _project(db, access, project_id, READ)
    rows, total = paginate(
        db,
        select(ProjectForecast).where(ProjectForecast.project_id == project.id),
        [ProjectForecast.forecast_date.desc(), ProjectForecast.id.desc()],
        limit,
        offset,
    )
    return schemas.Page(items=[forecast_detail(db, access, r) for r in rows], total=total)


def create_forecast(
    db: Session, access: AccessContext, project_id: int, body: schemas.ProjectForecastInput
) -> schemas.ProjectForecast:
    project = _project(db, access, project_id, codes.PROJECTS_FORECASTS_PREPARE)
    data = {
        **body.model_dump(mode="json"),
        "project_id": project.id,
        # the engine reads `{category, amount_minor}` lines
        "lines": [
            {"category": x.category, "amount_minor": x.uncommitted_minor} for x in body.lines
        ],
    }
    row = run(db, lambda: forecasts_engine.prepare_forecast(db, access.user.id, data))
    return forecast_detail(db, access, row)


def decide_forecast(db, access, forecast_id: int, action: str, reason: str | None = None):
    return _decide(
        db,
        access,
        ProjectForecast,
        forecast_id,
        action,
        reason,
        forecasts_engine.approve_forecast,
        forecasts_engine.reject_forecast,
        forecast_detail,
    )


# --- work in progress ------------------------------------------------------------------------


def wip_detail(db: Session, access: AccessContext, row: WorkInProgress) -> schemas.WipValuation:
    project = db.get(Project, row.project_id)
    period = db.get(FinancialPeriod, row.period_id)
    return schemas.WipValuation(
        id=row.id,
        project_id=project.id,
        project_code=project.code,
        project_name=project.name,
        company_id=project.company_id,
        period_id=period.id,
        period_name=period.name,
        valuation_date=row.valuation_date,
        currency_code=functional_currency(db, project.company_id),
        contract_value_minor=row.contract_value_minor,
        actual_minor=row.actual_minor,
        eac_minor=row.eac_minor,
        percent_complete=row.percent_complete,
        earned_revenue_minor=row.earned_revenue_minor,
        billed_minor=row.billed_minor,
        contract_position_minor=row.contract_position_minor,
        onerous_provision_minor=row.onerous_provision_minor,
        status=row.status,
        journal_id=row.journal_id,
        statement=wip_engine.STATEMENT,
        allowed_actions=decision_actions(access, row, project.company_id),
        **audit_fields(Users(db), row),
    )


def list_wip(
    db: Session,
    access: AccessContext,
    company_id: int,
    period_id: int | None,
    limit: int,
    offset: int,
) -> schemas.Page[schemas.WipValuation]:
    require_any(access, company_id, READ)
    stmt = (
        select(WorkInProgress)
        .join(Project, Project.id == WorkInProgress.project_id)
        .where(Project.company_id == company_id)
    )
    if period_id is not None:
        stmt = stmt.where(WorkInProgress.period_id == period_id)
    rows, total = paginate(
        db, stmt, [WorkInProgress.valuation_date.desc(), WorkInProgress.id.desc()], limit, offset
    )
    return schemas.Page(items=[wip_detail(db, access, r) for r in rows], total=total)


def get_wip(db: Session, access: AccessContext, wip_id: int) -> schemas.WipValuation:
    row = db.get(WorkInProgress, wip_id)
    if row is None:
        raise not_found()
    require_any(access, _company_of(db, row), READ)
    return wip_detail(db, access, row)


def create_wip(
    db: Session, access: AccessContext, project_id: int, body: schemas.WipInput
) -> schemas.WipValuation:
    project = _project(db, access, project_id, codes.PROJECTS_WIP_PREPARE)
    row = run(db, lambda: wip_engine.prepare_wip(db, access.user.id, project.id, body.period_id))
    return wip_detail(db, access, row)


def decide_wip(db, access, wip_id: int, action: str, reason: str | None = None):
    return _decide(
        db,
        access,
        WorkInProgress,
        wip_id,
        action,
        reason,
        wip_engine.approve_wip,
        wip_engine.reject_wip,
        wip_detail,
    )
