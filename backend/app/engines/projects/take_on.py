"""Project take-on: job-cost history brought forward at go-live (Day 6, lead decision D1).

A sub-ledger record, NOT a journal: cost to date by category and billed to date, dated in a CLOSED
period of the project's company AND before the go-live date `FIRST_OPEN_DATE` (422
`take_on_period_not_closed`; the closed-period rule is also a database trigger). The go-live rule
keeps a take-on from being dated in a period that Day 9's close has closed after go-live. One
live (pending or approved) take-on per project (409 `take_on_exists`). Contingency is not a
take-on category (422 `contingency_not_allowed`). Prepared by one user, approved by another.

`prepare_take_on(session, user_id, data)`: project_id, take_on_date, reference, notes?, costs
    (`{category: minor}` or list), billed_minor (>= 0, default 0). Audit `project_take_on.prepared`.
`approve_take_on` / `reject_take_on`: approver != preparer; approved take-ons are immutable.

Every screen labels it "Brought forward at go-live (30 Sep 2026) - not posted to this ledger".
"""

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.go_live import FIRST_OPEN_DATE
from app.engines.projects._common import (
    MAX_AMOUNT_MINOR,
    approve_record,
    as_date,
    as_int,
    as_text,
    audit,
    company_closed_period,
    err,
    load_project,
    load_record,
    parse_category_amounts,
    reject_record,
    require_user,
)
from app.models import ProjectCost, ProjectRevenue, ProjectTakeOn

LABEL = "Brought forward at go-live (30 Sep 2026) - not posted to this ledger"


def prepare_take_on(session: Session, user_id: int, data: Mapping) -> ProjectTakeOn:
    require_user(session, user_id)
    project = load_project(session, data.get("project_id"))
    take_on_date = as_date(data.get("take_on_date"), "take_on_date")
    if take_on_date >= FIRST_OPEN_DATE:
        raise err(
            "take_on_period_not_closed",
            f"The take-on date {take_on_date.isoformat()} must be before the go-live date "
            f"{FIRST_OPEN_DATE.isoformat()}: a take-on is history brought forward, and a period "
            "closed after go-live holds posted ledger activity.",
            422,
        )
    if not company_closed_period(session, project.company_id, take_on_date):
        raise err(
            "take_on_period_not_closed",
            f"The take-on date {take_on_date.isoformat()} must fall in a closed period.",
            422,
        )
    costs = parse_category_amounts(data.get("costs"), label="Take-on", allow_contingency=False)
    billed = as_int(data.get("billed_minor", 0), "billed_minor", 0, MAX_AMOUNT_MINOR)
    if sum(costs.values()) == 0 and billed == 0:
        raise err("empty_take_on", "A take-on needs cost or billing above zero.")
    live = session.scalars(
        select(ProjectTakeOn.id).where(
            ProjectTakeOn.project_id == project.id, ProjectTakeOn.status != "rejected"
        )
    ).first()
    if live is not None:
        raise err(
            "take_on_exists",
            f"Project {project.code} already has a take-on (pending or approved).",
            409,
        )
    notes = data.get("notes")
    take_on = ProjectTakeOn(
        project_id=project.id,
        take_on_date=take_on_date,
        reference=as_text(data.get("reference"), "reference", maximum=50),
        notes=notes.strip() if isinstance(notes, str) and notes.strip() else None,
        status="pending_approval",
        prepared_by_user_id=user_id,
    )
    session.add(take_on)
    session.flush()
    for category, amount in costs.items():
        session.add(
            ProjectCost(
                take_on_id=take_on.id,
                project_id=project.id,
                category=category,
                amount_minor=amount,
                description=f"Brought forward: {category}",
            )
        )
    if billed:
        session.add(
            ProjectRevenue(
                take_on_id=take_on.id, project_id=project.id, kind="billed", amount_minor=billed
            )
        )
    session.flush()
    audit(
        session,
        user_id,
        [project.company_id],
        "project_take_on",
        take_on.id,
        "prepared",
        project=project.code,
        cost_minor=sum(costs.values()),
        billed_minor=billed,
    )
    return take_on


def approve_take_on(session: Session, user_id: int, take_on_id: int) -> ProjectTakeOn:
    take_on = load_record(session, ProjectTakeOn, take_on_id, "Take-on")
    return approve_record(session, user_id, take_on, "take-on", "project_take_on")


def reject_take_on(session: Session, user_id: int, take_on_id: int, reason: str) -> ProjectTakeOn:
    take_on = load_record(session, ProjectTakeOn, take_on_id, "Take-on")
    return reject_record(session, user_id, take_on, reason, "take-on", "project_take_on")
