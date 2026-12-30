"""Period close (Day 9, plan D6 and D8; AC1).

- `evaluate_period_close`: a dry run. It runs every ACTIVE close-category automated control of the
  company, in register order, against the live ledger and stores nothing.
- `attempt_close`: refuses an already closed period (409 `period_already_closed`), a future one
  (409 `period_not_closable`) and one with an earlier period of the company not yet closed
  (409 `earlier_period_open`); evaluates; stores the attempt (next gapless attempt number, result
  `blocked` or `passed`, failing control codes in register order) and one insert-only automated
  `control_tests` row per control with its measured JSON; when every control passes, the period
  becomes `closed` (with `closed_at`) and a `period_close_signoffs` row (action `closed`) records
  who and when. Every step is written to `audit_logs`. The close posts no journal.
- `reopen_period` (plan D8): only the latest closed period of the company, never one that starts
  before go-live, a reason is required, and the user must not be the one who closed it
  (403 `segregation_of_duties`; the same rule is a trigger on the sign-off table). The period
  returns to `open`, `closed_at` is cleared, a sign-off (action `reopened`) and audit rows are
  written; the attempt history is kept and later attempts continue its numbering.
- `close_history`: the attempts of a period with their stored per-control results, and the
  sign-offs, oldest first.

The caller owns the transaction (nothing is committed here) and the permission checks. The
approval-matrix hooks of the close and the reopening are added later (piece P4): each function
checks its own business rules first and then does its work in one place, so a hook is one call.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.audit.log import record_audit_event
from app.engines.controls.status import ControlResult, evaluate_control_status
from app.engines.errors import DocumentError
from app.engines.go_live import FIRST_OPEN_DATE
from app.models import (
    ControlRegister,
    ControlTest,
    FinancialPeriod,
    PeriodCloseAttempt,
    PeriodCloseSignoff,
    User,
)

PERIOD_ENTITY = "financial_period"
ATTEMPT_ENTITY = "period_close_attempt"
TEST_ENTITY = "control_test"


def _refuse(code: str, message: str, http_status: int = 409, **extra: Any) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


@dataclass
class CloseEvaluation:
    """A dry-run result: one `ControlResult` per active close control, in register order."""

    company_id: int
    period_id: int
    period_name: str
    period_status: str
    results: list[ControlResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)

    @property
    def failing_controls(self) -> list[str]:
        return [result.code for result in self.results if not result.passed]


@dataclass
class CloseAttempt:
    """A stored attempt with the results it was decided on."""

    attempt: PeriodCloseAttempt
    results: list[ControlResult]
    period_status: str
    signoff: PeriodCloseSignoff | None = None

    @property
    def id(self) -> int:
        return self.attempt.id

    @property
    def attempt_number(self) -> int:
        return self.attempt.attempt_number

    @property
    def result(self) -> str:
        return self.attempt.result

    @property
    def failing_controls(self) -> list[str]:
        return json.loads(self.attempt.failing_controls)


@dataclass
class StoredResult:
    control_id: int
    code: str
    name: str
    passed: bool
    measured: dict[str, Any]


@dataclass
class AttemptRecord:
    attempt: PeriodCloseAttempt
    failing_controls: list[str]
    results: list[StoredResult]


@dataclass
class CloseHistory:
    attempts: list[AttemptRecord]
    signoffs: list[PeriodCloseSignoff]


# --- lookups --------------------------------------------------------------------------------


def _period(session: Session, company_id: int, period_id: int) -> FinancialPeriod:
    period = session.scalars(
        select(FinancialPeriod)
        .where(FinancialPeriod.id == period_id)
        .execution_options(populate_existing=True)
    ).first()
    if period is None or period.company_id != company_id:
        raise _refuse("not_found", "Financial period not found.", 404)
    return period


def _require_user(session: Session, user_id: int) -> None:
    if session.get(User, user_id) is None:
        raise _refuse("not_found", "User not found.", 404)


def close_controls(session: Session, company_id: int) -> list[ControlRegister]:
    """The active automated close-category controls of the company in register order. Nothing
    else gates a close (manual key controls never do)."""
    return list(
        session.scalars(
            select(ControlRegister)
            .where(
                ControlRegister.company_id == company_id,
                ControlRegister.category == "close",
                ControlRegister.control_type == "automated",
                ControlRegister.is_active.is_(True),
            )
            .order_by(ControlRegister.sort_order, ControlRegister.id)
        )
    )


# --- dry run --------------------------------------------------------------------------------


def evaluate_period_close(session: Session, company_id: int, period_id: int) -> CloseEvaluation:
    """Run every active close control for the period and return the results. Stores nothing."""
    period = _period(session, company_id, period_id)
    controls = close_controls(session, company_id)
    if not controls:
        raise _refuse(
            "no_close_controls",
            "The company has no active close controls, so a close cannot be evaluated.",
            422,
        )
    return CloseEvaluation(
        company_id=company_id,
        period_id=period.id,
        period_name=period.name,
        period_status=period.status,
        results=[evaluate_control_status(session, control, period) for control in controls],
    )


# --- the attempt ----------------------------------------------------------------------------


def _earlier_period_not_closed(session: Session, period: FinancialPeriod) -> FinancialPeriod | None:
    return session.scalars(
        select(FinancialPeriod)
        .where(
            FinancialPeriod.company_id == period.company_id,
            FinancialPeriod.end_date < period.start_date,
            FinancialPeriod.status != "closed",
        )
        .order_by(FinancialPeriod.start_date)
    ).first()


def attempt_close(session: Session, user_id: int, company_id: int, period_id: int) -> CloseAttempt:
    """Attempt to close the period: store the attempt and its results and, if every control
    passes, close the period. A blocked attempt leaves the period open."""
    _require_user(session, user_id)
    period = _period(session, company_id, period_id)
    if period.status == "closed":
        raise _refuse(
            "period_already_closed", f"Period {period.name} is already closed.", period=period.name
        )
    if period.status != "open":
        raise _refuse(
            "period_not_closable",
            f"Period {period.name} is {period.status}; only an open period can be closed.",
            period=period.name,
            period_status=period.status,
        )
    earlier = _earlier_period_not_closed(session, period)
    if earlier is not None:
        raise _refuse(
            "earlier_period_open",
            f"Period {earlier.name} is {earlier.status}; close earlier periods first.",
            period=period.name,
            earlier_period=earlier.name,
        )
    require_approval(  # Day 9 approval matrix (P4 hand-over)
        session,
        document_type="period_close",
        company_id=company_id,
        amount_minor=0,
        approver_user_id=user_id,
        preparer_user_id=None,
    )
    evaluation = evaluate_period_close(session, company_id, period_id)
    failing = evaluation.failing_controls
    number = (
        session.scalar(
            select(func.coalesce(func.max(PeriodCloseAttempt.attempt_number), 0)).where(
                PeriodCloseAttempt.period_id == period.id
            )
        )
        + 1
    )
    attempt = PeriodCloseAttempt(
        company_id=company_id,
        period_id=period.id,
        attempt_number=number,
        result="blocked" if failing else "passed",
        failing_controls=json.dumps(failing),
        attempted_by=user_id,
        attempted_at=utc_now(),
    )
    session.add(attempt)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=company_id,
        action="period_close.attempted",
        entity_type=PERIOD_ENTITY,
        entity_id=period.id,
        detail={
            "period": period.name,
            "attempt_id": attempt.id,
            "attempt_number": number,
            "result": attempt.result,
            "failing_controls": failing,
            "controls": {result.code: result.passed for result in evaluation.results},
        },
    )
    for result in evaluation.results:
        test = ControlTest(
            control_id=result.control_id,
            period_id=period.id,
            close_attempt_id=attempt.id,
            kind="automated",
            result="pass" if result.passed else "fail",
            measured=json.dumps(result.measured, sort_keys=True),
            status="recorded",
            tested_by=user_id,
        )
        session.add(test)
        session.flush()
        record_audit_event(
            session,
            actor_user_id=user_id,
            company_id=company_id,
            action="control_test.recorded",
            entity_type=TEST_ENTITY,
            entity_id=test.id,
            detail={
                "control": result.code,
                "result": test.result,
                "attempt_id": attempt.id,
                "period": period.name,
            },
        )
    signoff = None
    if not failing:
        period.status = "closed"
        period.closed_at = utc_now()
        signoff = PeriodCloseSignoff(
            company_id=company_id,
            period_id=period.id,
            action="closed",
            close_attempt_id=attempt.id,
            by_user_id=user_id,
            at=period.closed_at,
        )
        session.add(signoff)
        session.flush()
        record_audit_event(
            session,
            actor_user_id=user_id,
            company_id=company_id,
            action="period.closed",
            entity_type=PERIOD_ENTITY,
            entity_id=period.id,
            detail={
                "period": period.name,
                "attempt_id": attempt.id,
                "attempt_number": number,
                "signoff_id": signoff.id,
            },
        )
    session.flush()
    return CloseAttempt(attempt, evaluation.results, period.status, signoff)


# --- reopening ------------------------------------------------------------------------------


def reopen_period(
    session: Session, user_id: int, company_id: int, period_id: int, reason: object
) -> PeriodCloseSignoff:
    """Reopen the latest closed period of the company (plan D8). Returns the sign-off row."""
    _require_user(session, user_id)
    period = _period(session, company_id, period_id)
    text = reason.strip() if isinstance(reason, str) else ""
    if not text:
        raise _refuse("reason_required", "A reason is required to reopen a period.", 422)
    if period.status != "closed":
        raise _refuse(
            "period_not_closed",
            f"Period {period.name} is {period.status}; only a closed period can be reopened.",
            period=period.name,
        )
    if period.start_date < FIRST_OPEN_DATE:
        raise _refuse(
            "period_before_go_live",
            f"Period {period.name} starts before go-live ({FIRST_OPEN_DATE}) and is never "
            "reopened.",
            period=period.name,
        )
    later = session.scalars(
        select(FinancialPeriod)
        .where(
            FinancialPeriod.company_id == company_id,
            FinancialPeriod.start_date > period.start_date,
            FinancialPeriod.status == "closed",
        )
        .order_by(FinancialPeriod.start_date.desc())
    ).first()
    if later is not None:
        raise _refuse(
            "not_latest_closed_period",
            f"Only the latest closed period can be reopened; {later.name} is closed after "
            f"{period.name}.",
            period=period.name,
            latest_closed=later.name,
        )
    closer = session.scalar(
        select(PeriodCloseSignoff.by_user_id)
        .where(PeriodCloseSignoff.period_id == period.id, PeriodCloseSignoff.action == "closed")
        .order_by(PeriodCloseSignoff.id.desc())
    )
    if closer == user_id:
        raise _refuse(
            "segregation_of_duties",
            "A period cannot be reopened by the user who closed it.",
            403,
        )
    require_approval(  # Day 9 approval matrix (P4 hand-over)
        session,
        document_type="period_reopen",
        company_id=company_id,
        amount_minor=0,
        approver_user_id=user_id,
        preparer_user_id=None,
    )
    period.status = "open"
    period.closed_at = None
    signoff = PeriodCloseSignoff(
        company_id=company_id,
        period_id=period.id,
        action="reopened",
        reason=text,
        by_user_id=user_id,
        at=utc_now(),
    )
    session.add(signoff)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=company_id,
        action="period.reopened",
        entity_type=PERIOD_ENTITY,
        entity_id=period.id,
        detail={"period": period.name, "reason": text, "signoff_id": signoff.id},
    )
    session.flush()
    return signoff


# --- history --------------------------------------------------------------------------------


def close_history(session: Session, company_id: int, period_id: int) -> CloseHistory:
    """Attempts (oldest first) with their stored results in register order, and the sign-offs."""
    period = _period(session, company_id, period_id)
    attempts = session.scalars(
        select(PeriodCloseAttempt)
        .where(PeriodCloseAttempt.period_id == period.id)
        .order_by(PeriodCloseAttempt.attempt_number)
    ).all()
    records = []
    for attempt in attempts:
        rows = session.execute(
            select(ControlTest, ControlRegister)
            .join(ControlRegister, ControlRegister.id == ControlTest.control_id)
            .where(ControlTest.close_attempt_id == attempt.id)
            .order_by(ControlRegister.sort_order, ControlRegister.id)
        ).all()
        records.append(
            AttemptRecord(
                attempt=attempt,
                failing_controls=json.loads(attempt.failing_controls),
                results=[
                    StoredResult(
                        control_id=control.id,
                        code=control.code,
                        name=control.name,
                        passed=test.result == "pass",
                        measured=json.loads(test.measured),
                    )
                    for test, control in rows
                ],
            )
        )
    signoffs = list(
        session.scalars(
            select(PeriodCloseSignoff)
            .where(PeriodCloseSignoff.period_id == period.id)
            .order_by(PeriodCloseSignoff.id)
        )
    )
    return CloseHistory(records, signoffs)
