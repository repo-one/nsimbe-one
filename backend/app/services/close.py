"""Period close (Day 9, AC1): the live close page, close attempts and reopening.

The close engine (`engines.close.period_close`) evaluates the company's close controls against the
live ledger, stores the attempt and its results, closes the period when every control passes and
calls the approval matrix; this module judges permissions per company (404 for an inaccessible
company or period, 403 `forbidden` without `controls.read` / `periods.close` / `periods.reopen`),
runs the engine under the transaction contract, and attaches `allowed_actions`. Nothing here posts
a journal or stores a balance.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.close import period_close
from app.engines.go_live import FIRST_OPEN_DATE
from app.models import (
    Company,
    ControlRegister,
    FinancialPeriod,
    PeriodCloseAttempt,
    PeriodCloseSignoff,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas.close import CloseAttemptCreate
from app.services.assurance_common import held
from app.services.documents import Users, require_any, run
from app.services.errors import not_found

LABELS = [
    "A control result stores only the measured values of that evaluation; every balance is read "
    "from the ledger when asked.",
    "The close posts no journal.",
]


# --- shapes ------------------------------------------------------------------------------------


def period_view(period: FinancialPeriod) -> dict:
    return {
        "id": period.id,
        "company_id": period.company_id,
        "name": period.name,
        "start_date": period.start_date,
        "end_date": period.end_date,
        "status": period.status,
        "closed_at": period.closed_at,
    }


def _register(db: Session, company_id: int) -> dict[int, ControlRegister]:
    return {
        c.id: c
        for c in db.scalars(select(ControlRegister).where(ControlRegister.company_id == company_id))
    }


def _outcome(register: dict[int, ControlRegister], result) -> dict:
    control = register.get(result.control_id)
    message = getattr(result, "message", None)
    return {
        "control_id": result.control_id,
        "code": result.code,
        "name": result.name,
        "pass_condition": control.pass_condition if control else None,
        "owner_role_code": control.owner_role_code if control else None,
        "due_working_day": control.due_working_day if control else None,
        "passed": result.passed,
        "status": "pass" if result.passed else "fail",
        "measured": result.measured,
        "message": message or None,
    }


def attempt_view(
    users: Users, register: dict, attempt: PeriodCloseAttempt, results: list, failing: list[str]
) -> dict:
    return {
        "id": attempt.id,
        "company_id": attempt.company_id,
        "period_id": attempt.period_id,
        "attempt_number": attempt.attempt_number,
        "result": attempt.result,
        "failing_controls": failing,
        "attempted_by": users.need(attempt.attempted_by),
        "attempted_at": attempt.attempted_at,
        "controls": [_outcome(register, result) for result in results],
    }


def signoff_view(users: Users, row: PeriodCloseSignoff) -> dict:
    return {
        "id": row.id,
        "action": row.action,
        "close_attempt_id": row.close_attempt_id,
        "reason": row.reason,
        "by": users.need(row.by_user_id),
        "at": row.at,
    }


# --- allowed actions ---------------------------------------------------------------------------


def _closed_by(db: Session, period_id: int) -> int | None:
    return db.scalar(
        select(PeriodCloseSignoff.by_user_id)
        .where(PeriodCloseSignoff.period_id == period_id, PeriodCloseSignoff.action == "closed")
        .order_by(PeriodCloseSignoff.id.desc())
    )


def can_attempt_close(db: Session, access: AccessContext, period: FinancialPeriod) -> bool:
    """`periods.close`, an open period and no earlier period of the company still unclosed."""
    if codes.PERIODS_CLOSE not in held(access, period.company_id) or period.status != "open":
        return False
    earlier = db.scalar(
        select(FinancialPeriod.id).where(
            FinancialPeriod.company_id == period.company_id,
            FinancialPeriod.end_date < period.start_date,
            FinancialPeriod.status != "closed",
        )
    )
    return earlier is None


def can_reopen(db: Session, access: AccessContext, period: FinancialPeriod) -> bool:
    """`periods.reopen`, a closed period that is the company's latest closed one and starts at or
    after go-live, and the caller is not the user who closed it."""
    if codes.PERIODS_REOPEN not in held(access, period.company_id) or period.status != "closed":
        return False
    if period.start_date < FIRST_OPEN_DATE:
        return False
    later = db.scalar(
        select(FinancialPeriod.id).where(
            FinancialPeriod.company_id == period.company_id,
            FinancialPeriod.start_date > period.start_date,
            FinancialPeriod.status == "closed",
        )
    )
    if later is not None:
        return False
    return _closed_by(db, period.id) != access.user.id


def close_actions(db: Session, access: AccessContext, period: FinancialPeriod) -> list[str]:
    actions = []
    if can_attempt_close(db, access, period):
        actions.append("attempt_close")
    if can_reopen(db, access, period):
        actions.append("reopen")
    return actions


# --- lookups -----------------------------------------------------------------------------------


def _period(db: Session, company_id: int, period_id: int) -> FinancialPeriod:
    db.expire_all()
    period = db.get(FinancialPeriod, period_id)
    if period is None or period.company_id != company_id:
        raise not_found()
    return period


def _history(db: Session, company_id: int, period: FinancialPeriod, users: Users, register: dict):
    history = run(db, lambda: period_close.close_history(db, company_id, period.id))
    attempts = [
        attempt_view(users, register, record.attempt, record.results, record.failing_controls)
        for record in history.attempts
    ]
    return attempts, [signoff_view(users, row) for row in history.signoffs]


# --- the page ----------------------------------------------------------------------------------


def close_page(db: Session, access: AccessContext, company_id: int, period_id: int) -> dict:
    require_any(access, company_id, codes.CONTROLS_READ)
    period = _period(db, company_id, period_id)
    users, register = Users(db), _register(db, company_id)
    evaluation = run(db, lambda: period_close.evaluate_period_close(db, company_id, period.id))
    attempts, signoffs = _history(db, company_id, period, users, register)
    closer = _closed_by(db, period.id) if period.status == "closed" else None
    db.refresh(period)
    return {
        "company_id": company_id,
        "company_code": db.get(Company, company_id).code,
        "period": period_view(period),
        "evaluation": {
            "passed": evaluation.passed,
            "failing_controls": evaluation.failing_controls,
            "controls": [_outcome(register, result) for result in evaluation.results],
        },
        "attempts": attempts,
        "signoffs": signoffs,
        "closed_by": users.ref(closer),
        "labels": LABELS,
        "allowed_actions": close_actions(db, access, period),
    }


def attempt_close(db: Session, access: AccessContext, body: CloseAttemptCreate) -> dict:
    require_any(access, body.company_id, codes.PERIODS_CLOSE)
    _period(db, body.company_id, body.period_id)
    attempt = run(
        db,
        lambda: period_close.attempt_close(db, access.user.id, body.company_id, body.period_id),
    )
    period = _period(db, body.company_id, body.period_id)
    users, register = Users(db), _register(db, body.company_id)
    view = attempt_view(users, register, attempt.attempt, attempt.results, attempt.failing_controls)
    return {
        "result": attempt.result,
        "controls": view["controls"],
        "period_status": attempt.period_status,
        "attempt": view,
        "signoff": signoff_view(users, attempt.signoff) if attempt.signoff else None,
        "allowed_actions": close_actions(db, access, period),
    }


def attempt_detail(db: Session, access: AccessContext, attempt_id: int) -> dict:
    row = db.get(PeriodCloseAttempt, attempt_id)
    if row is None:
        raise not_found()
    require_any(access, row.company_id, codes.CONTROLS_READ)
    period = _period(db, row.company_id, row.period_id)
    users, register = Users(db), _register(db, row.company_id)
    history = run(db, lambda: period_close.close_history(db, row.company_id, period.id))
    record = next(r for r in history.attempts if r.attempt.id == row.id)
    return {
        "attempt": attempt_view(
            users, register, record.attempt, record.results, record.failing_controls
        ),
        "period": period_view(period),
        "allowed_actions": close_actions(db, access, period),
    }


def reopen(db: Session, access: AccessContext, period_id: int, reason: str) -> dict:
    period = db.get(FinancialPeriod, period_id)
    if period is None:
        raise not_found()
    require_any(access, period.company_id, codes.PERIODS_REOPEN)
    signoff = run(
        db,
        lambda: period_close.reopen_period(
            db, access.user.id, period.company_id, period.id, reason
        ),
    )
    period = _period(db, period.company_id, period_id)
    return {
        "period": period_view(period),
        "signoff": signoff_view(Users(db), signoff),
        "allowed_actions": close_actions(db, access, period),
    }
