"""Control register, live status and manual control tests (Day 9, AC2).

Permissions are judged in the control's company: `controls.read` for the register, live status,
history and tests; `controls.test` to record, change, evidence and submit a manual test;
`controls.signoff` to accept or return one (the signer is never the tester: engine and DB). Who may
record which test (plan, carried requirement): the quarterly user access review (`KC1`) is tested
by the AUDITOR only, and the auditor tests nothing else; the other manual key controls are tested
by the roles that hold `controls.test` outside the auditor (FC, FM). The system evidence of the
access review is the live segregation-of-duties and access report taken when it is attached, built
here from the access engines, never supplied by the client.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access import matrix, sod
from app.engines.controls import tests as tests_engine
from app.engines.controls.status import control_parameters, evaluate_control_status
from app.models import (
    Company,
    ControlRegister,
    ControlTest,
    FinancialPeriod,
    PeriodCloseAttempt,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas.controls import ControlTestCreate, ControlTestUpdate, EvidenceCreate
from app.services.assurance_common import (
    AUDITOR,
    held,
    parse_object,
    roles_granting,
    roles_in_force,
)
from app.services.documents import Users, require_any, run
from app.services.errors import ApiError, not_found

ACCESS_REVIEW_CODE = "KC1"  # the seeded "Quarterly user access review" key control
HISTORY_LIMIT = 200


# --- who may test what -------------------------------------------------------------------------


def _testing_roles(db: Session, access: AccessContext, company_id: int) -> set[str]:
    return roles_granting(db, roles_in_force(access, company_id), codes.CONTROLS_TEST)


def may_test(db: Session, access: AccessContext, control: ControlRegister) -> bool:
    """`controls.test` plus the role rule (access review: auditor only; others: not the auditor)."""
    if codes.CONTROLS_TEST not in held(access, control.company_id):
        return False
    if control.control_type != "manual" or control.category != "key" or not control.is_active:
        return False
    roles = _testing_roles(db, access, control.company_id)
    if control.code == ACCESS_REVIEW_CODE:
        return AUDITOR in roles
    return bool(roles - {AUDITOR})


def _require_tester(db: Session, access: AccessContext, control: ControlRegister) -> None:
    require_any(access, control.company_id, codes.CONTROLS_TEST)
    if control.control_type != "manual" or control.category != "key":
        return  # the engine answers 409 control_not_manual
    roles = _testing_roles(db, access, control.company_id)
    if control.code == ACCESS_REVIEW_CODE:
        if AUDITOR not in roles:
            raise ApiError(
                403, "forbidden", "Only the auditor records a test of the user access review."
            )
    elif not roles - {AUDITOR}:
        raise ApiError(
            403, "forbidden", "The auditor tests only the user access review, not this control."
        )


# --- register ----------------------------------------------------------------------------------


def control_view(db: Session, access: AccessContext, control: ControlRegister) -> dict:
    return {
        "id": control.id,
        "company_id": control.company_id,
        "code": control.code,
        "name": control.name,
        "pass_condition": control.pass_condition,
        "description": control.description,
        "control_type": control.control_type,
        "category": control.category,
        "evaluator": control.evaluator,
        "parameters": control_parameters(control),
        "owner_role_code": control.owner_role_code,
        "due_working_day": control.due_working_day,
        "frequency": control.frequency,
        "risk": control.risk,
        "sort_order": control.sort_order,
        "is_active": control.is_active,
        "allowed_actions": ["test"] if may_test(db, access, control) else [],
    }


def list_controls(db: Session, access: AccessContext, company_id: int, category: str | None):
    require_any(access, company_id, codes.CONTROLS_READ)
    query = select(ControlRegister).where(ControlRegister.company_id == company_id)
    if category is not None:
        query = query.where(ControlRegister.category == category)
    rows = db.scalars(query.order_by(ControlRegister.sort_order, ControlRegister.id)).all()
    items = [control_view(db, access, row) for row in rows]
    return {"items": items, "total": len(items)}


def control_detail(
    db: Session, access: AccessContext, control_id: int, period_id: int | None
) -> dict:
    control = db.get(ControlRegister, control_id)
    if control is None:
        raise not_found()
    require_any(access, control.company_id, codes.CONTROLS_READ)
    period = None
    if period_id is not None:
        period = db.get(FinancialPeriod, period_id)
        if period is None or period.company_id != control.company_id:
            raise not_found()
    live = None
    if control.control_type == "automated" and period is not None:
        result = run(db, lambda: evaluate_control_status(db, control, period))
        live = {
            "period_id": period.id,
            "period_name": period.name,
            "passed": result.passed,
            "status": "pass" if result.passed else "fail",
            "measured": result.measured,
            "message": result.message,
        }
    query = (
        select(ControlTest, FinancialPeriod, PeriodCloseAttempt.attempt_number)
        .join(FinancialPeriod, FinancialPeriod.id == ControlTest.period_id)
        .outerjoin(PeriodCloseAttempt, PeriodCloseAttempt.id == ControlTest.close_attempt_id)
        .where(ControlTest.control_id == control.id)
    )
    if period is not None:
        query = query.where(ControlTest.period_id == period.id)
    users = Users(db)
    history = [
        {
            "id": test.id,
            "period_id": test.period_id,
            "period_name": test_period.name,
            "kind": test.kind,
            "result": test.result,
            "status": test.status,
            "close_attempt_id": test.close_attempt_id,
            "attempt_number": attempt_number,
            "measured": parse_object(test.measured) if test.measured else None,
            "tested_by": users.need(test.tested_by),
            "tested_at": test.tested_at,
            "submitted_at": test.submitted_at,
        }
        for test, test_period, attempt_number in db.execute(
            query.order_by(ControlTest.id.desc()).limit(HISTORY_LIMIT)
        ).all()
    ]
    view = control_view(db, access, control)
    return {
        "control": view,
        "live": live,
        "history": history,
        "allowed_actions": view["allowed_actions"],
    }


# --- manual tests ------------------------------------------------------------------------------


def manual_test_actions(
    db: Session, access: AccessContext, test: dict, control: ControlRegister | None = None
) -> list[str]:
    """What the caller could do to this manual test now (server rules: tester edits and submits
    while draft or returned; a different `controls.signoff` holder signs off or returns it)."""
    company_id = test["company_id"]
    permissions = held(access, company_id)
    status, mine = test["status"], test["tested_by_id"] == access.user.id
    actions: list[str] = []
    if status in ("draft", "returned") and mine and codes.CONTROLS_TEST in permissions:
        actions += ["edit", "add_evidence", "submit"]
    if status == "submitted" and codes.CONTROLS_SIGNOFF in permissions and not mine:
        actions += ["sign_off", "return"]
    if test["can_raise_finding"] and codes.FINDINGS_RAISE in permissions:
        actions.append("raise_finding")
    return actions


def _summary_view(db: Session, access: AccessContext, users: Users, row: dict) -> dict:
    return {
        **{k: v for k, v in row.items() if k != "tested_by"},
        "tested_by": users.need(row["tested_by"]),
        "allowed_actions": manual_test_actions(
            db, access, {**row, "tested_by_id": row["tested_by"]}
        ),
    }


def _detail_view(db: Session, access: AccessContext, users: Users, row: dict) -> dict:
    view = _summary_view(db, access, users, row)
    view["evidence"] = [{**e, "added_by": users.need(e["added_by"])} for e in row["evidence"]]
    view["signoffs"] = [{**s, "signed_by": users.need(s["signed_by"])} for s in row["signoffs"]]
    return view


def list_tests(
    db: Session,
    access: AccessContext,
    company_id: int,
    control_id: int | None,
    period_id: int | None,
    status: str | None,
) -> dict:
    require_any(access, company_id, codes.CONTROLS_READ)
    rows = tests_engine.list_tests(
        db, [company_id], control_id=control_id, period_id=period_id, status=status
    )
    users = Users(db)
    items = [_summary_view(db, access, users, row) for row in rows]
    return {"items": items, "total": len(items)}


def _detail(db: Session, access: AccessContext, test_id: int) -> dict:
    company_id = run(db, lambda: tests_engine.test_company_id(db, test_id))
    require_any(access, company_id, codes.CONTROLS_READ)
    row = run(db, lambda: tests_engine.test_detail(db, test_id, [company_id]))
    return _detail_view(db, access, Users(db), row)


def get_test(db: Session, access: AccessContext, test_id: int) -> dict:
    return _detail(db, access, test_id)


def create_test(db: Session, access: AccessContext, body: ControlTestCreate) -> dict:
    control = db.get(ControlRegister, body.control_id)
    if control is None:
        raise not_found()
    _require_tester(db, access, control)
    test = run(
        db,
        lambda: tests_engine.create_test(
            db,
            access.user.id,
            body.control_id,
            body.period_id,
            sample_description=body.sample_description,
            steps=body.steps,
            result=body.result,
        ),
    )
    return _detail(db, access, test.id)


def _tested(db: Session, access: AccessContext, test_id: int) -> ControlRegister:
    """The control of a manual test the caller may test (404 / 403 first, then the engine)."""
    company_id = run(db, lambda: tests_engine.test_company_id(db, test_id))
    require_any(access, company_id, codes.CONTROLS_TEST)
    test = db.get(ControlTest, test_id)
    control = db.get(ControlRegister, test.control_id)
    _require_tester(db, access, control)
    return control


def update_test(db: Session, access: AccessContext, test_id: int, body: ControlTestUpdate) -> dict:
    _tested(db, access, test_id)
    run(
        db,
        lambda: tests_engine.update_test(
            db,
            access.user.id,
            test_id,
            sample_description=body.sample_description,
            steps=body.steps,
            result=body.result,
        ),
    )
    return _detail(db, access, test_id)


def access_review_snapshot(db: Session, company_id: int) -> dict:
    """The live SoD and access report of the company, taken now (system evidence of the review)."""
    company = db.get(Company, company_id)
    conflicts = sod.sod_conflicts(db, company_id)
    accesses = matrix.effective_access(db, company_id)
    return {
        "source": "live segregation-of-duties and effective access report",
        "taken_at": utc_now().isoformat(),
        "company_id": company_id,
        "company_code": company.code,
        "sod_conflict_count": len(conflicts),
        "sod_unmitigated_count": len(sod.unmitigated(conflicts)),
        "sod_conflicts": [
            {
                "username": c.username,
                "rule": c.rule_code,
                "permission_a": c.permission_a,
                "permission_b": c.permission_b,
                "roles_a": list(c.roles_a),
                "roles_b": list(c.roles_b),
                "mitigated": c.mitigated,
            }
            for c in conflicts
        ],
        "users": [
            {
                "username": a.username,
                "full_name": a.full_name,
                "roles": list(a.roles),
                "permissions": sorted(a.permissions),
            }
            for a in accesses
        ],
    }


def add_evidence(db: Session, access: AccessContext, test_id: int, body: EvidenceCreate) -> dict:
    control = _tested(db, access, test_id)
    snapshot = None
    if body.system_snapshot:
        if control.code != ACCESS_REVIEW_CODE:
            raise ApiError(
                422,
                "snapshot_not_available",
                "A system snapshot exists only for the user access review.",
            )
        snapshot = access_review_snapshot(db, control.company_id)
    run(
        db,
        lambda: tests_engine.add_test_evidence(
            db,
            access.user.id,
            test_id,
            attachment_id=body.attachment_id,
            description=body.description,
            snapshot=snapshot,
        ),
    )
    return _detail(db, access, test_id)


def submit_test(db: Session, access: AccessContext, test_id: int) -> dict:
    _tested(db, access, test_id)
    run(db, lambda: tests_engine.submit_test(db, access.user.id, test_id))
    return _detail(db, access, test_id)


def _signer(db: Session, access: AccessContext, test_id: int) -> None:
    company_id = run(db, lambda: tests_engine.test_company_id(db, test_id))
    require_any(access, company_id, codes.CONTROLS_SIGNOFF)


def sign_off(db: Session, access: AccessContext, test_id: int, comment: str | None) -> dict:
    _signer(db, access, test_id)
    run(
        db,
        lambda: tests_engine.sign_off_test(
            db, access.user.id, test_id, decision="accepted", comment=comment
        ),
    )
    return _detail(db, access, test_id)


def return_test(db: Session, access: AccessContext, test_id: int, reason: str) -> dict:
    _signer(db, access, test_id)
    run(
        db,
        lambda: tests_engine.sign_off_test(
            db, access.user.id, test_id, decision="returned", comment=reason
        ),
    )
    return _detail(db, access, test_id)
