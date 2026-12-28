"""Project budgets (Day 6 AC3).

`create_original_budget(session, user_id, data)`: data = project_id, lines (`{category: minor}` or
    `[{category, amount_minor}]`, categories incl. contingency, total > 0), notes?. One live
    (pending or approved) original budget per project (409 `budget_exists`). Status
    `pending_approval`, audit `project_budget.prepared`.
`approve_budget` / `reject_budget`: approver != preparer (403 `segregation_of_duties`), approved
    budgets are immutable (database triggers); audit `project_budget.approved|rejected`.
`calculate_project_budget(session, project_id, as_at)`: original (approved original budget),
    approved variations' cost change (effective date <= as_at), current = original + variations,
    per category. A variation's cost change has no category, so it is shown on its own line and the
    category rows show the ORIGINAL amounts.

Nothing here commits.
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.projects._common import (
    approve_record,
    audit,
    err,
    load_project,
    load_record,
    parse_category_amounts,
    reject_record,
    require_user,
)
from app.engines.projects.categories import BUDGET_CATEGORIES
from app.models import ProjectBudget, ProjectBudgetLine, ProjectVariation


def create_original_budget(session: Session, user_id: int, data: Mapping) -> ProjectBudget:
    require_user(session, user_id)
    project = load_project(session, data.get("project_id"))
    amounts = parse_category_amounts(
        data.get("lines"), label="Budget", allow_contingency=True, minimum_total=1
    )
    live = session.scalars(
        select(ProjectBudget.id).where(
            ProjectBudget.project_id == project.id,
            ProjectBudget.budget_type == "original",
            ProjectBudget.status != "rejected",
        )
    ).first()
    if live is not None:
        raise err(
            "budget_exists",
            f"Project {project.code} already has an original budget (pending or approved).",
            409,
        )
    notes = data.get("notes")
    budget = ProjectBudget(
        project_id=project.id,
        budget_type="original",
        total_minor=sum(amounts.values()),
        status="pending_approval",
        notes=notes.strip() if isinstance(notes, str) and notes.strip() else None,
        prepared_by_user_id=user_id,
    )
    session.add(budget)
    session.flush()
    for category, amount in amounts.items():
        session.add(ProjectBudgetLine(budget_id=budget.id, category=category, amount_minor=amount))
    session.flush()
    audit(
        session,
        user_id,
        [project.company_id],
        "project_budget",
        budget.id,
        "prepared",
        project=project.code,
        total_minor=budget.total_minor,
    )
    return budget


def approve_budget(session: Session, user_id: int, budget_id: int) -> ProjectBudget:
    budget = load_record(session, ProjectBudget, budget_id, "Budget")
    return approve_record(
        session, user_id, budget, "budget", "project_budget", total_minor=budget.total_minor
    )


def reject_budget(session: Session, user_id: int, budget_id: int, reason: str) -> ProjectBudget:
    budget = load_record(session, ProjectBudget, budget_id, "Budget")
    return reject_record(session, user_id, budget, reason, "budget", "project_budget")


def budget_lines(session: Session, budget_id: int) -> dict[str, int]:
    rows = session.execute(
        select(ProjectBudgetLine.category, ProjectBudgetLine.amount_minor).where(
            ProjectBudgetLine.budget_id == budget_id
        )
    )
    return {category: amount for category, amount in rows}


def approved_variation_cost_change(session: Session, project_id: int, as_at: date) -> int:
    return session.scalar(
        select(func.coalesce(func.sum(ProjectVariation.cost_change_minor), 0)).where(
            ProjectVariation.project_id == project_id,
            ProjectVariation.status == "approved",
            ProjectVariation.effective_on <= as_at,
        )
    )


def calculate_project_budget(session: Session, project_id: int, as_at: date) -> dict:
    project = load_project(session, project_id)
    budget = session.scalars(
        select(ProjectBudget).where(
            ProjectBudget.project_id == project.id,
            ProjectBudget.budget_type == "original",
            ProjectBudget.status == "approved",
        )
    ).first()
    by_category = {category: 0 for category in BUDGET_CATEGORIES}
    original = 0
    if budget is not None:
        by_category.update(budget_lines(session, budget.id))
        original = budget.total_minor
    variations = approved_variation_cost_change(session, project.id, as_at)
    return {
        "project_id": project.id,
        "as_at": as_at,
        "has_approved_budget": budget is not None,
        "budget_id": budget.id if budget else None,
        "original_minor": original,
        "variation_cost_change_minor": variations,
        "current_minor": original + variations,
        "original_by_category": by_category,
        "note": (
            "Approved variations change the current budget in total only; their cost change is "
            "not split by category."
        ),
    }
