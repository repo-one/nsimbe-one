"""Project variations (Day 6 AC7).

`prepare_variation(session, user_id, data)`: project_id, description, revenue_change_minor and
    cost_change_minor (signed whole minor units, at least one non-zero), effective_on, contract_id?
    (default: the project's only active contract, else none). Number `VO-{project code}-{NNN}` per
    project. Audit `project_variation.prepared`.
`approve_variation` / `reject_variation`: approver != preparer.
`calculate_variation_impact(session, project_id, as_at)`: every variation with its status; an
    approved one with effective date <= as_at changes the revised contract value and the current
    budget; a pending one is shown as "Not approved - not in the forecast" and changes nothing.
    Forecast margin impact = the revenue change: the estimate at completion comes from the
    forecast, so a cost change moves the current budget only until the forecast is updated.
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects._common import (
    MAX_AMOUNT_MINOR,
    approve_record,
    as_date,
    as_text,
    audit,
    err,
    load_project,
    load_record,
    next_sequence,
    reject_record,
    require_user,
)
from app.models import Contract, ProjectVariation

NOT_APPROVED = "Not approved - not in the forecast"


def _signed(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or abs(value) > MAX_AMOUNT_MINOR:
        raise err("invalid_amount", f"{label} must be a whole number of minor units.")
    return value


def prepare_variation(session: Session, user_id: int, data: Mapping) -> ProjectVariation:
    require_user(session, user_id)
    project = load_project(session, data.get("project_id"))
    description = as_text(data.get("description"), "description", maximum=300)
    revenue = _signed(data.get("revenue_change_minor", 0), "revenue_change_minor")
    cost = _signed(data.get("cost_change_minor", 0), "cost_change_minor")
    if revenue == 0 and cost == 0:
        raise err(
            "variation_empty", "A variation needs a revenue change or a cost change (not both 0)."
        )
    effective_on = as_date(data.get("effective_on"), "effective_on")
    contract_id = data.get("contract_id")
    if contract_id is not None:
        contract = session.get(Contract, contract_id) if isinstance(contract_id, int) else None
        if contract is None or contract.project_id != project.id:
            raise err("unknown_contract", "The contract must be a contract of the project.")
    else:
        contracts = session.scalars(
            select(Contract.id).where(
                Contract.project_id == project.id, Contract.status == "active"
            )
        ).all()
        contract_id = contracts[0] if len(contracts) == 1 else None
    prefix = f"VO-{project.code}-"
    variation = ProjectVariation(
        project_id=project.id,
        contract_id=contract_id,
        variation_number=next_sequence(session, ProjectVariation.variation_number, prefix, 3),
        description=description,
        revenue_change_minor=revenue,
        cost_change_minor=cost,
        effective_on=effective_on,
        status="pending_approval",
        prepared_by_user_id=user_id,
    )
    session.add(variation)
    session.flush()
    audit(
        session,
        user_id,
        [project.company_id],
        "project_variation",
        variation.id,
        "prepared",
        number=variation.variation_number,
        revenue_change_minor=revenue,
        cost_change_minor=cost,
    )
    return variation


def approve_variation(session: Session, user_id: int, variation_id: int) -> ProjectVariation:
    variation = load_record(session, ProjectVariation, variation_id, "Variation")
    return approve_record(
        session,
        user_id,
        variation,
        "variation",
        "project_variation",
        number=variation.variation_number,
    )


def reject_variation(
    session: Session, user_id: int, variation_id: int, reason: str
) -> ProjectVariation:
    variation = load_record(session, ProjectVariation, variation_id, "Variation")
    return reject_record(session, user_id, variation, reason, "variation", "project_variation")


def approved_revenue_change(session: Session, project_id: int, as_at: date) -> int:
    return sum(
        v.revenue_change_minor
        for v in session.scalars(
            select(ProjectVariation).where(
                ProjectVariation.project_id == project_id,
                ProjectVariation.status == "approved",
                ProjectVariation.effective_on <= as_at,
            )
        )
    )


def calculate_variation_impact(session: Session, project_id: int, as_at: date) -> dict:
    project = load_project(session, project_id)
    items = []
    approved_revenue = approved_cost = pending_revenue = pending_cost = 0
    for v in session.scalars(
        select(ProjectVariation)
        .where(ProjectVariation.project_id == project.id)
        .order_by(ProjectVariation.variation_number)
    ):
        if v.status == "approved" and v.effective_on <= as_at:
            effect = "included"
            approved_revenue += v.revenue_change_minor
            approved_cost += v.cost_change_minor
        elif v.status == "approved":
            effect = "approved - effective after the as-at date"
        elif v.status == "pending_approval":
            effect = NOT_APPROVED
            pending_revenue += v.revenue_change_minor
            pending_cost += v.cost_change_minor
        else:
            effect = "rejected"
        items.append(
            {
                "variation_id": v.id,
                "variation_number": v.variation_number,
                "description": v.description,
                "revenue_change_minor": v.revenue_change_minor,
                "cost_change_minor": v.cost_change_minor,
                "effective_on": v.effective_on,
                "status": v.status,
                "effect": effect,
                "contract_id": v.contract_id,
            }
        )
    return {
        "project_id": project.id,
        "as_at": as_at,
        "variations": items,
        "approved_revenue_change_minor": approved_revenue,
        "approved_cost_change_minor": approved_cost,
        "pending_revenue_change_minor": pending_revenue,
        "pending_cost_change_minor": pending_cost,
        "impact": {
            "contract_value_change_minor": approved_revenue,
            "budget_change_minor": approved_cost,
            "forecast_margin_change_minor": approved_revenue,
        },
        "pending_label": NOT_APPROVED,
        "note": (
            "Forecast margin moves by the approved revenue change; the estimate at completion "
            "comes from the approved forecast, so a cost change shows in the current budget until "
            "the forecast is updated."
        ),
    }
