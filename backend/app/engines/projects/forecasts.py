"""Project forecasts: the uncommitted estimate to complete (Day 6 AC8).

`prepare_forecast(session, user_id, data)`: project_id, forecast_date, commentary?, lines
    (`{category: minor}` or list; contingency allowed). Audit `project_forecast.prepared`.
`approve_forecast` / `reject_forecast`: approver != preparer. On approval the computed figures
    (actual, committed, uncommitted, EAC, revised margin at the forecast date) are snapshotted on
    the forecast: the forecast history.
`latest_forecast(session, project_id, as_at)`: the latest APPROVED forecast dated <= as_at (None
    when there is none; the uncommitted estimate is then 0, stated on screen).
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects._common import (
    as_date,
    audit,
    err,
    load_project,
    load_record,
    parse_category_amounts,
    reject_record,
    require_pending,
    require_user,
)
from app.engines.projects.categories import BUDGET_CATEGORIES
from app.models import ProjectForecast, ProjectForecastLine

NO_FORECAST = "No approved forecast on or before the as-at date: uncommitted estimate is 0."


def prepare_forecast(session: Session, user_id: int, data: Mapping) -> ProjectForecast:
    require_user(session, user_id)
    project = load_project(session, data.get("project_id"))
    forecast_date = as_date(data.get("forecast_date"), "forecast_date")
    amounts = parse_category_amounts(data.get("lines"), label="Forecast", allow_contingency=True)
    commentary = data.get("commentary")
    if commentary is not None and not isinstance(commentary, str):
        raise err("invalid_text", "commentary must be text.")
    if commentary and len(commentary.strip()) > 1000:
        raise err("invalid_text", "commentary must be at most 1000 characters.")
    forecast = ProjectForecast(
        project_id=project.id,
        forecast_date=forecast_date,
        commentary=commentary.strip() if commentary and commentary.strip() else None,
        status="pending_approval",
        prepared_by_user_id=user_id,
    )
    session.add(forecast)
    session.flush()
    for category, amount in amounts.items():
        session.add(
            ProjectForecastLine(
                forecast_id=forecast.id, category=category, uncommitted_minor=amount
            )
        )
    session.flush()
    audit(
        session,
        user_id,
        [project.company_id],
        "project_forecast",
        forecast.id,
        "prepared",
        project=project.code,
        uncommitted_minor=sum(amounts.values()),
    )
    return forecast


def approve_forecast(session: Session, user_id: int, forecast_id: int) -> ProjectForecast:
    from app.database.base import utc_now
    from app.engines.projects.margin import project_finance_summary
    from app.models import Project

    forecast = load_record(session, ProjectForecast, forecast_id, "Forecast")
    require_user(session, user_id)
    require_pending(forecast, "forecast")
    if forecast.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            "The forecast must be approved by a different user from the preparer.",
            403,
        )
    # Snapshot at the forecast date with THIS forecast counted as the approved one; written in the
    # same update as the status change (an approved row is frozen by trigger).
    summary = project_finance_summary(
        session, forecast.project_id, forecast.forecast_date, forecast_id=forecast.id
    )
    figures = summary["figures"]
    forecast.actual_minor = figures["actual_cost_to_date_minor"]
    forecast.committed_minor = figures["open_commitments_minor"]
    forecast.uncommitted_minor = figures["uncommitted_estimate_to_complete_minor"]
    forecast.eac_minor = figures["revised_estimated_total_cost_eac_minor"]
    forecast.revised_margin_minor = figures["revised_forecast_margin_minor"]
    forecast.status = "approved"
    forecast.approved_by_user_id = user_id
    forecast.approved_at = utc_now()
    session.flush()
    project = session.get(Project, forecast.project_id)
    audit(
        session,
        user_id,
        [project.company_id],
        "project_forecast",
        forecast.id,
        "approved",
        eac_minor=forecast.eac_minor,
        uncommitted_minor=forecast.uncommitted_minor,
    )
    return forecast


def reject_forecast(
    session: Session, user_id: int, forecast_id: int, reason: str
) -> ProjectForecast:
    forecast = load_record(session, ProjectForecast, forecast_id, "Forecast")
    return reject_record(session, user_id, forecast, reason, "forecast", "project_forecast")


def latest_forecast(session: Session, project_id: int, as_at: date) -> ProjectForecast | None:
    return session.scalars(
        select(ProjectForecast)
        .where(
            ProjectForecast.project_id == project_id,
            ProjectForecast.status == "approved",
            ProjectForecast.forecast_date <= as_at,
        )
        .order_by(ProjectForecast.forecast_date.desc(), ProjectForecast.id.desc())
    ).first()


def forecast_uncommitted(
    session: Session, project_id: int, as_at: date, forecast_id: int | None = None
) -> dict:
    """The uncommitted estimate by category from the latest approved forecast (zero if none).
    `forecast_id` forces a specific forecast (used to snapshot a forecast as it is approved)."""
    forecast = (
        session.get(ProjectForecast, forecast_id)
        if forecast_id is not None
        else latest_forecast(session, project_id, as_at)
    )
    by_category = {category: 0 for category in BUDGET_CATEGORIES}
    if forecast is not None:
        for line in session.scalars(
            select(ProjectForecastLine).where(ProjectForecastLine.forecast_id == forecast.id)
        ):
            by_category[line.category] = line.uncommitted_minor
    return {
        "forecast_id": forecast.id if forecast else None,
        "forecast_date": forecast.forecast_date if forecast else None,
        "commentary": forecast.commentary if forecast else None,
        "total_minor": sum(by_category.values()),
        "by_category": by_category,
        "note": None if forecast else NO_FORECAST,
    }
