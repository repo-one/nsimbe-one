"""Audit findings (Day 9, AC5): raise, respond with actions, complete, remediate, close.

Permissions are judged in the finding's company: `findings.read` to read, `findings.raise` (the
auditor) to raise, `findings.respond` (FD, FC, FM) to respond, add actions and evidence, complete
actions and mark remediated, `findings.close` (the auditor) to verify and close. On top of the
permission: the finding owner responds, adds the actions and marks it remediated; an action is
completed by its owner or the finding owner; evidence is added by the finding owner or an action
owner; the closer is not the owner (engine and DB). The finding owner and every action owner must
hold `findings.respond` in the finding's company (422 `invalid_owner`), so an auditor can never own
a remediation action.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.access.matrix import access_context
from app.engines.assurance import findings as engine
from app.models import AuditAction, AuditFinding, User
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas.findings import (
    ActionComplete,
    ActionCreate,
    FindingClose,
    FindingCreate,
    FindingEvidenceCreate,
)
from app.services.assurance_common import held
from app.services.documents import Users, require_any, run
from app.services.errors import ApiError, not_found


def _require_responder(db: Session, user_id: int, company_id: int, label: str) -> None:
    """The user exists, is active and holds `findings.respond` in the company."""
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise ApiError(422, "validation_error", f"{label} is not an active user.")
    if codes.FINDINGS_RESPOND not in access_context(db, user).permissions_for(company_id):
        raise ApiError(
            422,
            "invalid_owner",
            f"{label} must hold the permission to respond to findings (findings.respond) in "
            "this company.",
        )


def _finding(db: Session, finding_id: int) -> AuditFinding:
    finding = db.get(AuditFinding, finding_id)
    if finding is None:
        raise not_found()
    return finding


def _action_owner_ids(db: Session, finding_id: int) -> set[int]:
    return set(
        db.scalars(select(AuditAction.owner_user_id).where(AuditAction.finding_id == finding_id))
    )


# --- allowed actions ---------------------------------------------------------------------------


def _action_allowed(access: AccessContext, finding: dict, action: dict, company_id: int) -> list:
    """`complete` for the action owner or the finding owner with `findings.respond`, on an open
    action of an open or responded finding."""
    if codes.FINDINGS_RESPOND not in held(access, company_id):
        return []
    if finding["status"] not in ("open", "responded") or action["status"] != "open":
        return []
    mine = access.user.id
    return ["complete"] if mine in (action["owner_user_id"], finding["owner_user_id"]) else []


def finding_actions(
    access: AccessContext, finding: dict, action_owners: set[int], action_states: list[str]
) -> list[str]:
    company_id = finding["company_id"]
    permissions = held(access, company_id)
    mine = access.user.id
    status = finding["status"]
    owner = finding["owner_user_id"] == mine
    actions: list[str] = []
    responder = codes.FINDINGS_RESPOND in permissions
    if responder and owner and status in ("open", "responded"):
        actions.append("add_action")
    if responder and owner and status == "open" and action_states:
        actions.append("respond")
    if (
        responder
        and owner
        and status == "responded"
        and action_states
        and all(state == "done" for state in action_states)
    ):
        actions.append("remediate")
    if responder and status != "closed" and (owner or mine in action_owners):
        actions.append("add_evidence")
    if codes.FINDINGS_CLOSE in permissions and status == "remediated" and not owner:
        actions.append("close")
    return actions


def _summary_view(db: Session, access: AccessContext, users: Users, row: dict) -> dict:
    owners = _action_owner_ids(db, row["id"])
    states = list(db.scalars(select(AuditAction.status).where(AuditAction.finding_id == row["id"])))
    return {
        **{k: v for k, v in row.items() if k not in ("owner_user_id", "raised_by", "closed_by")},
        "owner": users.need(row["owner_user_id"]),
        "raised_by": users.need(row["raised_by"]),
        "closed_by": users.ref(row["closed_by"]),
        "allowed_actions": finding_actions(access, row, owners, states),
    }


def _detail_view(db: Session, access: AccessContext, row: dict) -> dict:
    users = Users(db)
    view = _summary_view(db, access, users, row)
    view["description"] = row["description"]
    view["recommendation"] = row["recommendation"]
    view["closing_comment"] = row["closing_comment"]
    view["actions"] = [
        {
            "id": a["id"],
            "description": a["description"],
            "owner": users.need(a["owner_user_id"]),
            "due_date": a["due_date"],
            "status": a["status"],
            "completed_by": users.ref(a["completed_by"]),
            "completed_at": a["completed_at"],
            "overdue": a["overdue"],
            "completion_note": a["completion_note"],
            "allowed_actions": _action_allowed(access, row, a, row["company_id"]),
        }
        for a in row["actions"]
    ]
    view["evidence"] = [
        {
            "id": e["id"],
            "action_id": e["action_id"],
            "added_by": users.need(e["added_by"]),
            "added_at": e["added_at"],
            "attachment": e["attachment"],
        }
        for e in row["evidence"]
    ]
    return view


def _detail(db: Session, access: AccessContext, finding_id: int) -> dict:
    company_id = run(db, lambda: engine.finding_company_id(db, finding_id))
    require_any(access, company_id, codes.FINDINGS_READ)
    row = run(db, lambda: engine.finding_detail(db, finding_id, [company_id]))
    return _detail_view(db, access, row)


# --- reads -------------------------------------------------------------------------------------


def list_findings(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    severity: str | None,
    owner_user_id: int | None,
    overdue_only: bool,
) -> dict:
    require_any(access, company_id, codes.FINDINGS_READ)
    rows = run(
        db,
        lambda: engine.list_findings(
            db,
            [company_id],
            status=status,
            severity=severity,
            owner_user_id=owner_user_id,
            overdue_only=overdue_only,
        ),
    )
    users = Users(db)
    items = [_summary_view(db, access, users, row) for row in rows]
    return {"items": items, "total": len(items)}


def get_finding(db: Session, access: AccessContext, finding_id: int) -> dict:
    return _detail(db, access, finding_id)


# --- writes ------------------------------------------------------------------------------------


def raise_finding(db: Session, access: AccessContext, body: FindingCreate) -> dict:
    require_any(access, body.company_id, codes.FINDINGS_RAISE)
    _require_responder(db, body.owner_user_id, body.company_id, "The owner")
    finding = run(
        db,
        lambda: engine.raise_finding(
            db,
            access.user.id,
            body.company_id,
            title=body.title,
            severity=body.severity,
            description=body.description,
            recommendation=body.recommendation,
            owner_user_id=body.owner_user_id,
            control_id=body.control_id,
            control_test_id=body.control_test_id,
            close_attempt_id=body.close_attempt_id,
        ),
    )
    return _detail(db, access, finding.id)


def _responder_on(db: Session, access: AccessContext, finding_id: int) -> AuditFinding:
    finding = _finding(db, finding_id)
    require_any(access, finding.company_id, codes.FINDINGS_RESPOND)
    return finding


def add_action(db: Session, access: AccessContext, finding_id: int, body: ActionCreate) -> dict:
    finding = _responder_on(db, access, finding_id)
    if finding.owner_user_id != access.user.id:
        raise ApiError(403, "forbidden", "Only the owner of the finding adds its actions.")
    _require_responder(db, body.owner_user_id, finding.company_id, "The action owner")
    run(
        db,
        lambda: engine.add_action(
            db,
            access.user.id,
            finding_id,
            description=body.description,
            owner_user_id=body.owner_user_id,
            due_date=body.due_date,
        ),
    )
    return _detail(db, access, finding_id)


def complete_action(
    db: Session, access: AccessContext, action_id: int, body: ActionComplete
) -> dict:
    finding_id = run(db, lambda: engine.action_finding_id(db, action_id))
    finding = _finding(db, finding_id)
    require_any(access, finding.company_id, codes.FINDINGS_RESPOND)
    run(
        db,
        lambda: engine.complete_action(
            db,
            access.user.id,
            action_id,
            attachment_id=body.attachment_id,
            note=body.note,
        ),
    )
    return _detail(db, access, finding_id)


def add_evidence(
    db: Session, access: AccessContext, finding_id: int, body: FindingEvidenceCreate
) -> dict:
    finding = _responder_on(db, access, finding_id)
    if access.user.id != finding.owner_user_id and access.user.id not in _action_owner_ids(
        db, finding_id
    ):
        raise ApiError(
            403,
            "forbidden",
            "Only the owner of the finding or of one of its actions adds evidence.",
        )
    run(
        db,
        lambda: engine.add_finding_evidence(
            db,
            access.user.id,
            finding_id,
            attachment_id=body.attachment_id,
            action_id=body.action_id,
        ),
    )
    return _detail(db, access, finding_id)


def respond(db: Session, access: AccessContext, finding_id: int) -> dict:
    _responder_on(db, access, finding_id)
    run(db, lambda: engine.respond(db, access.user.id, finding_id))
    return _detail(db, access, finding_id)


def remediate(db: Session, access: AccessContext, finding_id: int) -> dict:
    _responder_on(db, access, finding_id)
    run(db, lambda: engine.mark_remediated(db, access.user.id, finding_id))
    return _detail(db, access, finding_id)


def close(db: Session, access: AccessContext, finding_id: int, body: FindingClose) -> dict:
    finding = _finding(db, finding_id)
    require_any(access, finding.company_id, codes.FINDINGS_CLOSE)
    run(
        db,
        lambda: engine.close_finding(
            db,
            access.user.id,
            finding_id,
            comment=body.comment,
            attachment_id=body.attachment_id,
        ),
    )
    return _detail(db, access, finding_id)
