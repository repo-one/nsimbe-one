"""Work-in-progress valuation (Day 6 AC10): a stored snapshot of a project's revenue figures at a
period end.

`prepare_wip(session, user_id, project_id, period_id)`: the period must belong to the project's
    company and be open or closed (a future period is 409 `period_not_valued`); one live
    valuation per project and period (409 `wip_exists`). The figures come from
    `project_finance_summary` at the period end date: revised contract value, actual cost, EAC,
    % complete, earned revenue, billed, contract position (earned - billed; > 0 contract asset,
    < 0 contract liability) and the onerous provision. EAC of 0 is 422 `wip_not_computable`.
    Audit `work_in_progress.prepared`.
`approve_wip` / `reject_wip`: approver != preparer; an approved valuation is immutable.
NO JOURNAL is posted (`journal_id` stays NULL): the valuation is illustrative (PART 8.5).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects._common import (
    approve_record,
    audit,
    err,
    load_project,
    load_record,
    reject_record,
    require_user,
)
from app.engines.projects.margin import project_finance_summary
from app.models import FinancialPeriod, WorkInProgress

STATEMENT = (
    "Illustrative work-in-progress valuation (cost-to-cost). Not posted to the ledger: no WIP "
    "journal is created on Day 6."
)


def prepare_wip(session: Session, user_id: int, project_id: int, period_id: int) -> WorkInProgress:
    require_user(session, user_id)
    project = load_project(session, project_id)
    period = session.get(FinancialPeriod, period_id) if isinstance(period_id, int) else None
    if period is None or period.company_id != project.company_id:
        raise err("unknown_period", "The period must be a period of the project's company.")
    if period.status not in ("open", "closed"):
        raise err(
            "period_not_valued",
            f"Period {period.name} is {period.status}; a valuation needs an open or closed period.",
            409,
            period=period.name,
            period_status=period.status,
        )
    live = session.scalars(
        select(WorkInProgress.id).where(
            WorkInProgress.project_id == project.id,
            WorkInProgress.period_id == period.id,
            WorkInProgress.status != "rejected",
        )
    ).first()
    if live is not None:
        raise err(
            "wip_exists",
            f"Project {project.code} already has a valuation for {period.name}.",
            409,
        )
    summary = project_finance_summary(session, project.id, period.end_date)
    figures = summary["figures"]
    if figures["earned_revenue_to_date_minor"] is None:
        raise err(
            "wip_not_computable",
            "The valuation cannot be computed: estimated total cost (EAC) is zero.",
        )
    wip = WorkInProgress(
        project_id=project.id,
        period_id=period.id,
        valuation_date=period.end_date,
        contract_value_minor=summary["contract_value_revised_minor"],
        actual_minor=figures["actual_cost_to_date_minor"],
        eac_minor=figures["revised_estimated_total_cost_eac_minor"],
        percent_complete=figures["percent_complete_cost_to_cost_pct"],
        earned_revenue_minor=figures["earned_revenue_to_date_minor"],
        billed_minor=figures["billed_to_date_minor"],
        contract_position_minor=figures["contract_asset_under_billed_minor"],
        onerous_provision_minor=figures["onerous_contract_provision_minor"],
        status="pending_approval",
        prepared_by_user_id=user_id,
        journal_id=None,
    )
    session.add(wip)
    session.flush()
    audit(
        session,
        user_id,
        [project.company_id],
        "work_in_progress",
        wip.id,
        "prepared",
        project=project.code,
        period=period.name,
        earned_revenue_minor=wip.earned_revenue_minor,
        contract_position_minor=wip.contract_position_minor,
    )
    return wip


def approve_wip(session: Session, user_id: int, wip_id: int) -> WorkInProgress:
    wip = load_record(session, WorkInProgress, wip_id, "Valuation")
    return approve_record(session, user_id, wip, "valuation", "work_in_progress")


def reject_wip(session: Session, user_id: int, wip_id: int, reason: str) -> WorkInProgress:
    wip = load_record(session, WorkInProgress, wip_id, "Valuation")
    return reject_record(session, user_id, wip, reason, "valuation", "work_in_progress")
