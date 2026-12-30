"""Manual control tests (Day 9, AC2): the workflow for category `key` manual controls.

A tester records the sample, the steps and the result (`effective` / `deficient`) as a draft, adds
evidence (a file, a note, or a system snapshot), and submits it. A different user signs it off
(`accepted`) or returns it with a reason. Migration 0009's triggers enforce the same rules at the
database (draft -> submitted -> signed_off | returned, returned -> submitted; the sign-off row
exists before the status moves; signer differs from tester; evidence only while draft or
returned); the engine checks them first so the caller gets a clean error.

Automated close-control rows belong to the close engine and are never created or changed here.
A system snapshot (for instance the access report of the quarterly access review) is stored as an
evidence attachment: canonical JSON saved as a TXT file, so it carries a sha256 like any other
evidence. Who may call each function (permissions) is the API's decision; the engine checks
workflow identity (the tester edits and submits, the signer is not the tester) and status.
Callers own the transaction.
"""

import base64
import json
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.audit.log import record_audit_event
from app.engines.controls.evidence import (
    attachment_summary,
    require_attachment,
    store_attachment,
)
from app.engines.errors import DocumentError
from app.models import (
    Attachment,
    Company,
    ControlEvidence,
    ControlRegister,
    ControlSignoff,
    ControlTest,
    FinancialPeriod,
)
from app.models.controls import SIGNOFF_DECISIONS

MANUAL_RESULTS = ("effective", "deficient")
EDITABLE = ("draft", "returned")


def _error(code: str, message: str, http_status: int) -> DocumentError:
    return DocumentError(code, message, http_status)


def _text(value: object, label: str, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise _error("validation_error", f"{label} is required.", 422)
        return None
    if not isinstance(value, str):
        raise _error("validation_error", f"{label} must be text.", 422)
    value = value.strip()
    if required and not value:
        raise _error("validation_error", f"{label} is required.", 422)
    return value or None


def _result(value: object) -> str:
    if value not in MANUAL_RESULTS:
        raise _error(
            "validation_error", f"The test result must be one of {', '.join(MANUAL_RESULTS)}.", 422
        )
    return str(value)


def _manual_test(session: Session, test_id: int) -> tuple[ControlTest, ControlRegister]:
    test = session.get(ControlTest, test_id)
    if test is None or test.kind != "manual":
        raise _error("not_found", "Control test not found.", 404)
    control = session.get(ControlRegister, test.control_id)
    return test, control


def _must_be_tester(test: ControlTest, user_id: int) -> None:
    if test.tested_by != user_id:
        raise _error("forbidden", "Only the tester can change or submit this control test.", 403)


def _must_be_editable(test: ControlTest) -> None:
    if test.status not in EDITABLE:
        raise _error(
            "invalid_status",
            f"A control test that is {test.status} can no longer be changed.",
            409,
        )


def test_company_id(session: Session, test_id: int) -> int:
    """The company a manual test belongs to (for the API's per-company permission check)."""
    return _manual_test(session, test_id)[1].company_id


def create_test(
    session: Session,
    tester_id: int,
    control_id: int,
    period_id: int,
    *,
    sample_description: str | None,
    steps: str | None,
    result: str,
) -> ControlTest:
    """Record a manual test of a `key` manual control for a period, as a draft."""
    control = session.get(ControlRegister, control_id)
    period = session.get(FinancialPeriod, period_id)
    if control is None or period is None or control.company_id != period.company_id:
        raise _error("not_found", "Control or period not found.", 404)
    if control.control_type != "manual" or control.category != "key":
        raise _error(
            "control_not_manual",
            f"Control {control.code} is not a manual key control: it cannot be tested by hand.",
            409,
        )
    if not control.is_active:
        raise _error("control_inactive", f"Control {control.code} is not active.", 409)
    if period.status == "future":
        raise _error("period_not_testable", "A future period cannot be tested yet.", 409)
    test = ControlTest(
        control_id=control.id,
        period_id=period.id,
        kind="manual",
        result=_result(result),
        sample_description=_text(sample_description, "The sample", required=False),
        steps=_text(steps, "The steps", required=False),
        status="draft",
        tested_by=tester_id,
    )
    session.add(test)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=tester_id,
        company_id=control.company_id,
        action="control_test.created",
        entity_type="control_test",
        entity_id=test.id,
        detail={"control": control.code, "period_id": period.id, "result": test.result},
    )
    return test


def update_test(
    session: Session,
    user_id: int,
    test_id: int,
    *,
    sample_description: str | None = None,
    steps: str | None = None,
    result: str | None = None,
) -> ControlTest:
    """Change the sample, steps or result of the tester's own draft or returned test (a field left
    as None is unchanged)."""
    test, control = _manual_test(session, test_id)
    _must_be_tester(test, user_id)
    _must_be_editable(test)
    changed = []
    if sample_description is not None:
        test.sample_description = _text(sample_description, "The sample", required=False)
        changed.append("sample_description")
    if steps is not None:
        test.steps = _text(steps, "The steps", required=False)
        changed.append("steps")
    if result is not None:
        test.result = _result(result)
        changed.append("result")
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=control.company_id,
        action="control_test.updated",
        entity_type="control_test",
        entity_id=test.id,
        detail={"control": control.code, "changed": changed, "result": test.result},
    )
    return test


def _snapshot_attachment(
    session: Session, user_id: int, test: ControlTest, control: ControlRegister, snapshot: dict
) -> Attachment:
    text = json.dumps(snapshot, sort_keys=True, indent=2, default=_json_default)
    return store_attachment(
        session,
        user_id,
        control.company_id,
        filename=f"snapshot-{control.code}-test-{test.id}.txt",
        content_type="text/plain",
        content_base64=base64.b64encode(text.encode("utf-8")).decode("ascii"),
    )


def _json_default(value: Any) -> str:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value)


def add_test_evidence(
    session: Session,
    user_id: int,
    test_id: int,
    *,
    attachment_id: int | None = None,
    description: str,
    snapshot: dict | None = None,
) -> ControlEvidence:
    """Add evidence to the tester's draft or returned test: an uploaded attachment, a system
    snapshot (stored as an attachment), or a note alone."""
    test, control = _manual_test(session, test_id)
    _must_be_tester(test, user_id)
    _must_be_editable(test)
    note = _text(description, "The evidence description")
    if attachment_id is not None and snapshot is not None:
        raise _error("validation_error", "Give an attachment or a system snapshot, not both.", 422)
    if snapshot is not None:
        if not isinstance(snapshot, dict):
            raise _error("validation_error", "The system snapshot must be an object.", 422)
        attachment_id = _snapshot_attachment(session, user_id, test, control, snapshot).id
    elif attachment_id is not None:
        require_attachment(session, attachment_id, control.company_id)
    evidence = ControlEvidence(
        control_test_id=test.id, attachment_id=attachment_id, description=note, added_by=user_id
    )
    session.add(evidence)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=control.company_id,
        action="control_test.evidence_added",
        entity_type="control_test",
        entity_id=test.id,
        detail={
            "control": control.code,
            "evidence_id": evidence.id,
            "attachment_id": attachment_id,
            "snapshot": snapshot is not None,
        },
    )
    return evidence


def submit_test(session: Session, user_id: int, test_id: int) -> ControlTest:
    """Submit the tester's draft (or returned) test for sign-off. Needs the sample, the steps and
    at least one piece of evidence."""
    test, control = _manual_test(session, test_id)
    _must_be_tester(test, user_id)
    _must_be_editable(test)
    if not (test.sample_description or "").strip():
        raise _error("validation_error", "Describe the sample before submitting.", 422)
    if not (test.steps or "").strip():
        raise _error("validation_error", "Record the steps before submitting.", 422)
    has_evidence = session.scalars(
        select(ControlEvidence.id).where(ControlEvidence.control_test_id == test.id).limit(1)
    ).first()
    if has_evidence is None:
        raise _error("evidence_required", "Add evidence before submitting the test.", 422)
    was = test.status
    test.status = "submitted"
    test.submitted_at = utc_now()
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=control.company_id,
        action="control_test.submitted",
        entity_type="control_test",
        entity_id=test.id,
        detail={"control": control.code, "was": was, "result": test.result},
    )
    return test


def sign_off_test(
    session: Session,
    signer_id: int,
    test_id: int,
    *,
    decision: str,
    comment: str | None,
) -> ControlTest:
    """Accept or return a submitted test. The signer is not the tester (403
    `segregation_of_duties`); a return needs a comment. The sign-off row is inserted first, then
    the status moves."""
    test, control = _manual_test(session, test_id)
    if decision not in SIGNOFF_DECISIONS:
        raise _error(
            "validation_error",
            f"The decision must be one of {', '.join(SIGNOFF_DECISIONS)}.",
            422,
        )
    if test.status != "submitted":
        raise _error(
            "invalid_status",
            f"Only a submitted control test can be signed off or returned (this one is "
            f"{test.status}).",
            409,
        )
    if signer_id == test.tested_by:
        raise _error(
            "segregation_of_duties",
            "The person who performed the test cannot sign it off.",
            403,
        )
    note = _text(comment, "The comment", required=decision == "returned")
    session.add(
        ControlSignoff(
            control_test_id=test.id, decision=decision, comment=note, signed_by=signer_id
        )
    )
    session.flush()
    test.status = "signed_off" if decision == "accepted" else "returned"
    session.flush()
    record_audit_event(
        session,
        actor_user_id=signer_id,
        company_id=control.company_id,
        action="control_test.signed_off" if decision == "accepted" else "control_test.returned",
        entity_type="control_test",
        entity_id=test.id,
        detail={
            "control": control.code,
            "decision": decision,
            "result": test.result,
            "tested_by": test.tested_by,
            "comment": note,
        },
    )
    return test


def can_raise_finding(test: ControlTest) -> bool:
    """A signed-off deficient manual test offers "Raise finding"."""
    return test.kind == "manual" and test.status == "signed_off" and test.result == "deficient"


def _summary(test: ControlTest, control: ControlRegister, period: FinancialPeriod) -> dict:
    return {
        "id": test.id,
        "company_id": control.company_id,
        "control_id": control.id,
        "control_code": control.code,
        "control_name": control.name,
        "period_id": period.id,
        "period_name": period.name,
        "result": test.result,
        "status": test.status,
        "tested_by": test.tested_by,
        "tested_at": test.tested_at,
        "submitted_at": test.submitted_at,
        "can_raise_finding": can_raise_finding(test),
    }


def list_tests(
    session: Session,
    company_ids: list[int] | None,
    *,
    control_id: int | None = None,
    period_id: int | None = None,
    status: str | None = None,
    tested_by: int | None = None,
) -> list[dict]:
    """Manual tests in the given companies (None = all), newest first."""
    query = (
        select(ControlTest, ControlRegister, FinancialPeriod)
        .join(ControlRegister, ControlRegister.id == ControlTest.control_id)
        .join(FinancialPeriod, FinancialPeriod.id == ControlTest.period_id)
        .where(ControlTest.kind == "manual")
        .order_by(ControlTest.id.desc())
    )
    if company_ids is not None:
        query = query.where(ControlRegister.company_id.in_(list(company_ids)))
    if control_id is not None:
        query = query.where(ControlTest.control_id == control_id)
    if period_id is not None:
        query = query.where(ControlTest.period_id == period_id)
    if status is not None:
        query = query.where(ControlTest.status == status)
    if tested_by is not None:
        query = query.where(ControlTest.tested_by == tested_by)
    return [_summary(*row) for row in session.execute(query).all()]


def test_detail(session: Session, test_id: int, company_ids: list[int] | None = None) -> dict:
    """One manual test with its sample, steps, evidence (attachment hash shown), sign-offs and
    `can_raise_finding`. With `company_ids`, a test of another company is a 404."""
    test, control = _manual_test(session, test_id)
    if company_ids is not None and control.company_id not in company_ids:
        raise _error("not_found", "Control test not found.", 404)
    period = session.get(FinancialPeriod, test.period_id)
    company = session.get(Company, control.company_id)
    evidence = []
    for row in session.scalars(
        select(ControlEvidence)
        .where(ControlEvidence.control_test_id == test.id)
        .order_by(ControlEvidence.id)
    ):
        attachment = session.get(Attachment, row.attachment_id) if row.attachment_id else None
        evidence.append(
            {
                "id": row.id,
                "description": row.description,
                "added_by": row.added_by,
                "added_at": row.added_at,
                "attachment": attachment_summary(attachment) if attachment else None,
            }
        )
    signoffs = [
        {
            "id": s.id,
            "decision": s.decision,
            "comment": s.comment,
            "signed_by": s.signed_by,
            "signed_at": s.signed_at,
        }
        for s in session.scalars(
            select(ControlSignoff)
            .where(ControlSignoff.control_test_id == test.id)
            .order_by(ControlSignoff.id)
        )
    ]
    detail = _summary(test, control, period)
    detail.update(
        {
            "company_code": company.code,
            "sample_description": test.sample_description,
            "steps": test.steps,
            "evidence": evidence,
            "signoffs": signoffs,
        }
    )
    return detail


# The public names `test_company_id` and `test_detail` start with "test_": keep a test module that
# imports them from being collected by pytest as test functions.
test_company_id.__test__ = False
test_detail.__test__ = False
