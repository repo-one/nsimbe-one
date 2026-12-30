"""Audit findings (Day 9, AC5): raise, respond with actions, complete, remediate, verify and close.

Status flow (migration 0009 enforces the same at the database): open -> responded (needs at least
one action) -> remediated (every action done) -> closed (closer is not the owner; closed is
frozen). References are numbered per company and year: `AF-UK-2026-001`.

`audit_actions` has no note column and `audit_findings` has no closing-comment column, so the
completion note and the closing comment live in the audit event of that step (insert-only) and
`finding_detail` reads them back from there.

Who may call what (AUDITOR raises and closes, owner roles respond) is the API's permission
decision. The engine checks identity rules that depend on the record: the owner responds and
marks remediated, an action is completed by its owner or the finding owner, and the closer is not
the owner (403 `segregation_of_duties`, before the database CHECK). Overdue = an open action
whose due date is before the demo date (system setting `demo.date`, or `as_of` when given).
Callers own the transaction.
"""

import json
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.audit.log import record_audit_event
from app.engines.controls.evidence import attachment_summary, require_attachment
from app.engines.errors import DocumentError
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import (
    Attachment,
    AuditAction,
    AuditEvidence,
    AuditFinding,
    AuditLog,
    Company,
    ControlRegister,
    ControlTest,
    PeriodCloseAttempt,
    User,
)
from app.models.assurance import SEVERITIES
from app.services.settings import get_demo_date


def _error(code: str, message: str, http_status: int) -> DocumentError:
    return DocumentError(code, message, http_status)


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _error("validation_error", f"{label} is required.", 422)
    return value.strip()


def _user(session: Session, user_id: int, label: str) -> User:
    user = session.get(User, user_id) if isinstance(user_id, int) else None
    if user is None or not user.is_active:
        raise _error("validation_error", f"{label} is not an active user.", 422)
    return user


def _finding(session: Session, finding_id: int) -> AuditFinding:
    finding = session.get(AuditFinding, finding_id)
    if finding is None:
        raise _error("not_found", "Finding not found.", 404)
    return finding


def _action(session: Session, action_id: int) -> tuple[AuditAction, AuditFinding]:
    action = session.get(AuditAction, action_id)
    if action is None:
        raise _error("not_found", "Action not found.", 404)
    return action, session.get(AuditFinding, action.finding_id)


def finding_company_id(session: Session, finding_id: int) -> int:
    """The company of a finding (for the API's per-company permission check)."""
    return _finding(session, finding_id).company_id


def action_finding_id(session: Session, action_id: int) -> int:
    return _action(session, action_id)[0].finding_id


def _next_reference(session: Session, company: Company, year: int) -> str:
    prefix = ENTITY_PREFIXES.get(company.code, company.code)
    head = f"AF-{prefix}-{year}-"
    pattern = re.compile(rf"^{re.escape(head)}(\d+)\Z")
    highest = 0
    for reference in session.scalars(
        select(AuditFinding.reference).where(AuditFinding.reference.like(f"{head}%"))
    ):
        match = pattern.match(reference)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{head}{highest + 1:03d}"


def raise_finding(
    session: Session,
    auditor_id: int,
    company_id: int,
    *,
    title: str,
    severity: str,
    description: str,
    recommendation: str,
    owner_user_id: int,
    control_id: int | None = None,
    control_test_id: int | None = None,
    close_attempt_id: int | None = None,
) -> AuditFinding:
    """Raise a finding (status open) against a company, optionally linked to a control, a control
    test and/or a close attempt of the same company."""
    company = session.get(Company, company_id)
    if company is None:
        raise _error("not_found", "Company not found.", 404)
    if severity not in SEVERITIES:
        raise _error("validation_error", f"Severity must be one of {', '.join(SEVERITIES)}.", 422)
    title = _text(title, "The title")
    description = _text(description, "The description")
    recommendation = _text(recommendation, "The recommendation")
    owner = _user(session, owner_user_id, "The owner")
    if owner.id == auditor_id:
        raise _error(
            "validation_error",
            "The owner of a finding cannot be the auditor who raises it (the auditor must be "
            "able to verify and close it).",
            422,
        )
    if control_test_id is not None:
        test = session.get(ControlTest, control_test_id)
        test_control = session.get(ControlRegister, test.control_id) if test else None
        if test_control is None or test_control.company_id != company_id:
            raise _error("not_found", "Control test not found.", 404)
        if control_id is not None and control_id != test.control_id:
            raise _error(
                "validation_error", "The control test belongs to a different control.", 422
            )
        control_id = test.control_id
    if control_id is not None:
        control = session.get(ControlRegister, control_id)
        if control is None or control.company_id != company_id:
            raise _error("not_found", "Control not found.", 404)
    if close_attempt_id is not None:
        attempt = session.get(PeriodCloseAttempt, close_attempt_id)
        if attempt is None or attempt.company_id != company_id:
            raise _error("not_found", "Close attempt not found.", 404)
    year = get_demo_date(session).year
    finding = AuditFinding(
        company_id=company_id,
        reference=_next_reference(session, company, year),
        title=title,
        severity=severity,
        description=description,
        recommendation=recommendation,
        control_id=control_id,
        control_test_id=control_test_id,
        close_attempt_id=close_attempt_id,
        owner_user_id=owner.id,
        status="open",
        raised_by=auditor_id,
    )
    session.add(finding)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=auditor_id,
        company_id=company_id,
        action="audit_finding.raised",
        entity_type="audit_finding",
        entity_id=finding.id,
        detail={
            "reference": finding.reference,
            "severity": severity,
            "owner_user_id": owner.id,
            "control_id": control_id,
            "control_test_id": control_test_id,
            "close_attempt_id": close_attempt_id,
        },
    )
    return finding


def add_action(
    session: Session,
    user_id: int,
    finding_id: int,
    *,
    description: str,
    owner_user_id: int,
    due_date: date,
) -> AuditAction:
    """Add a remediation action to an open or responded finding."""
    finding = _finding(session, finding_id)
    if finding.status not in ("open", "responded"):
        raise _error(
            "invalid_status",
            f"Actions cannot be added to a finding that is {finding.status}.",
            409,
        )
    description = _text(description, "The action description")
    owner = _user(session, owner_user_id, "The action owner")
    if not isinstance(due_date, date):
        raise _error("validation_error", "The due date is required.", 422)
    action = AuditAction(
        finding_id=finding.id,
        description=description,
        owner_user_id=owner.id,
        due_date=due_date,
        status="open",
    )
    session.add(action)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=finding.company_id,
        action="audit_action.added",
        entity_type="audit_finding",
        entity_id=finding.id,
        detail={
            "reference": finding.reference,
            "action_id": action.id,
            "owner_user_id": owner.id,
            "due_date": due_date.isoformat(),
        },
    )
    return action


def _must_be_owner(finding: AuditFinding, user_id: int) -> None:
    if finding.owner_user_id != user_id:
        raise _error("forbidden", "Only the owner of the finding can do this.", 403)


def respond(session: Session, owner_id: int, finding_id: int) -> AuditFinding:
    """The owner responds to an open finding; it needs at least one action. open -> responded."""
    finding = _finding(session, finding_id)
    _must_be_owner(finding, owner_id)
    if finding.status != "open":
        raise _error(
            "invalid_status", f"Only an open finding can be responded to ({finding.status}).", 409
        )
    actions = session.scalars(
        select(AuditAction.id).where(AuditAction.finding_id == finding.id).limit(1)
    ).first()
    if actions is None:
        raise _error(
            "actions_required", "Add at least one action before responding to the finding.", 422
        )
    finding.status = "responded"
    session.flush()
    record_audit_event(
        session,
        actor_user_id=owner_id,
        company_id=finding.company_id,
        action="audit_finding.responded",
        entity_type="audit_finding",
        entity_id=finding.id,
        detail={"reference": finding.reference},
    )
    return finding


def complete_action(
    session: Session,
    user_id: int,
    action_id: int,
    *,
    attachment_id: int | None = None,
    note: str,
) -> AuditAction:
    """Complete an open action (by its owner or the finding owner), with an optional evidence
    attachment; the note is recorded in the audit event."""
    action, finding = _action(session, action_id)
    if user_id not in (action.owner_user_id, finding.owner_user_id):
        raise _error(
            "forbidden", "Only the action owner or the finding owner can complete an action.", 403
        )
    if finding.status not in ("open", "responded"):
        raise _error(
            "invalid_status", f"The finding is {finding.status}: its actions are fixed.", 409
        )
    if action.status != "open":
        raise _error("invalid_status", "The action is already done.", 409)
    note = _text(note, "The completion note")
    if attachment_id is not None:
        require_attachment(session, attachment_id, finding.company_id)
        session.add(
            AuditEvidence(
                finding_id=finding.id,
                action_id=action.id,
                attachment_id=attachment_id,
                added_by=user_id,
            )
        )
        session.flush()
    action.status = "done"
    action.completed_by = user_id
    action.completed_at = utc_now()
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=finding.company_id,
        action="audit_action.completed",
        entity_type="audit_action",
        entity_id=action.id,
        detail={
            "reference": finding.reference,
            "finding_id": finding.id,
            "note": note,
            "attachment_id": attachment_id,
        },
    )
    return action


def mark_remediated(session: Session, owner_id: int, finding_id: int) -> AuditFinding:
    """The owner declares the finding remediated once every action is done. responded ->
    remediated."""
    finding = _finding(session, finding_id)
    _must_be_owner(finding, owner_id)
    if finding.status != "responded":
        raise _error(
            "invalid_status",
            f"Only a responded finding can be marked remediated ({finding.status}).",
            409,
        )
    states = list(
        session.scalars(select(AuditAction.status).where(AuditAction.finding_id == finding.id))
    )
    if not states or any(state != "done" for state in states):
        raise _error(
            "actions_open", "Every action must be done before the finding is remediated.", 409
        )
    finding.status = "remediated"
    session.flush()
    record_audit_event(
        session,
        actor_user_id=owner_id,
        company_id=finding.company_id,
        action="audit_finding.remediated",
        entity_type="audit_finding",
        entity_id=finding.id,
        detail={"reference": finding.reference, "actions": len(states)},
    )
    return finding


def add_finding_evidence(
    session: Session,
    user_id: int,
    finding_id: int,
    *,
    attachment_id: int,
    action_id: int | None = None,
) -> AuditEvidence:
    """Attach an uploaded file to a finding (and optionally one of its actions) until it is
    closed."""
    finding = _finding(session, finding_id)
    if finding.status == "closed":
        raise _error("invalid_status", "Evidence cannot be added to a closed finding.", 409)
    require_attachment(session, attachment_id, finding.company_id)
    if action_id is not None:
        action = session.get(AuditAction, action_id)
        if action is None or action.finding_id != finding.id:
            raise _error("not_found", "Action not found on this finding.", 404)
    evidence = AuditEvidence(
        finding_id=finding.id,
        action_id=action_id,
        attachment_id=attachment_id,
        added_by=user_id,
    )
    session.add(evidence)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=finding.company_id,
        action="audit_finding.evidence_added",
        entity_type="audit_finding",
        entity_id=finding.id,
        detail={
            "reference": finding.reference,
            "evidence_id": evidence.id,
            "attachment_id": attachment_id,
            "action_id": action_id,
        },
    )
    return evidence


def close_finding(
    session: Session,
    auditor_id: int,
    finding_id: int,
    *,
    comment: str,
    attachment_id: int | None = None,
) -> AuditFinding:
    """The auditor verifies and closes a remediated finding. The closer is not the owner (403
    `segregation_of_duties`). remediated -> closed (frozen)."""
    finding = _finding(session, finding_id)
    if finding.status != "remediated":
        raise _error(
            "invalid_status", f"Only a remediated finding can be closed ({finding.status}).", 409
        )
    if auditor_id == finding.owner_user_id:
        raise _error("segregation_of_duties", "The owner of a finding cannot close it.", 403)
    comment = _text(comment, "The closing comment")
    if attachment_id is not None:
        require_attachment(session, attachment_id, finding.company_id)
        session.add(
            AuditEvidence(finding_id=finding.id, attachment_id=attachment_id, added_by=auditor_id)
        )
        session.flush()
    finding.status = "closed"
    finding.closed_by = auditor_id
    finding.closed_at = utc_now()
    session.flush()
    record_audit_event(
        session,
        actor_user_id=auditor_id,
        company_id=finding.company_id,
        action="audit_finding.closed",
        entity_type="audit_finding",
        entity_id=finding.id,
        detail={
            "reference": finding.reference,
            "comment": comment,
            "attachment_id": attachment_id,
        },
    )
    return finding


def _as_of(session: Session, as_of: date | None) -> date:
    return as_of if as_of is not None else get_demo_date(session)


def _is_overdue(action: AuditAction, today: date) -> bool:
    return action.status == "open" and action.due_date < today


def _summary(session: Session, finding: AuditFinding, today: date) -> dict:
    actions = list(session.scalars(select(AuditAction).where(AuditAction.finding_id == finding.id)))
    overdue = [action for action in actions if _is_overdue(action, today)]
    return {
        "id": finding.id,
        "company_id": finding.company_id,
        "reference": finding.reference,
        "title": finding.title,
        "severity": finding.severity,
        "status": finding.status,
        "owner_user_id": finding.owner_user_id,
        "raised_by": finding.raised_by,
        "raised_at": finding.raised_at,
        "closed_by": finding.closed_by,
        "closed_at": finding.closed_at,
        "control_id": finding.control_id,
        "control_test_id": finding.control_test_id,
        "close_attempt_id": finding.close_attempt_id,
        "action_count": len(actions),
        "open_action_count": sum(1 for action in actions if action.status == "open"),
        "overdue_action_count": len(overdue),
        "overdue": bool(overdue),
    }


def list_findings(
    session: Session,
    company_ids: list[int] | None,
    *,
    status: str | None = None,
    severity: str | None = None,
    owner_user_id: int | None = None,
    overdue_only: bool = False,
    as_of: date | None = None,
) -> list[dict]:
    """Findings of the given companies (None = all), newest first, with overdue flags."""
    today = _as_of(session, as_of)
    query = select(AuditFinding).order_by(AuditFinding.id.desc())
    if company_ids is not None:
        query = query.where(AuditFinding.company_id.in_(list(company_ids)))
    if status is not None:
        query = query.where(AuditFinding.status == status)
    if severity is not None:
        query = query.where(AuditFinding.severity == severity)
    if owner_user_id is not None:
        query = query.where(AuditFinding.owner_user_id == owner_user_id)
    rows = [_summary(session, finding, today) for finding in session.scalars(query)]
    return [row for row in rows if row["overdue"]] if overdue_only else rows


def _trail_detail(session: Session, entity_type: str, entity_id: int, action: str) -> dict:
    row = session.scalars(
        select(AuditLog)
        .where(
            AuditLog.entity_type == entity_type,
            AuditLog.entity_id == str(entity_id),
            AuditLog.action == action,
        )
        .order_by(AuditLog.id.desc())
        .limit(1)
    ).first()
    if row is None or not row.detail_json:
        return {}
    try:
        value = json.loads(row.detail_json)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def finding_detail(
    session: Session,
    finding_id: int,
    company_ids: list[int] | None = None,
    *,
    as_of: date | None = None,
) -> dict:
    """One finding with its actions (overdue flagged), evidence (attachment hash shown) and the
    closing comment. With `company_ids`, a finding of another company is a 404."""
    finding = _finding(session, finding_id)
    if company_ids is not None and finding.company_id not in company_ids:
        raise _error("not_found", "Finding not found.", 404)
    today = _as_of(session, as_of)
    detail = _summary(session, finding, today)
    actions = []
    for action in session.scalars(
        select(AuditAction).where(AuditAction.finding_id == finding.id).order_by(AuditAction.id)
    ):
        actions.append(
            {
                "id": action.id,
                "description": action.description,
                "owner_user_id": action.owner_user_id,
                "due_date": action.due_date,
                "status": action.status,
                "completed_by": action.completed_by,
                "completed_at": action.completed_at,
                "overdue": _is_overdue(action, today),
                "completion_note": _trail_detail(
                    session, "audit_action", action.id, "audit_action.completed"
                ).get("note"),
            }
        )
    evidence = []
    for row in session.scalars(
        select(AuditEvidence)
        .where(AuditEvidence.finding_id == finding.id)
        .order_by(AuditEvidence.id)
    ):
        evidence.append(
            {
                "id": row.id,
                "action_id": row.action_id,
                "added_by": row.added_by,
                "added_at": row.added_at,
                "attachment": attachment_summary(session.get(Attachment, row.attachment_id)),
            }
        )
    detail.update(
        {
            "description": finding.description,
            "recommendation": finding.recommendation,
            "actions": actions,
            "evidence": evidence,
            "closing_comment": _trail_detail(
                session, "audit_finding", finding.id, "audit_finding.closed"
            ).get("comment"),
        }
    )
    return detail
