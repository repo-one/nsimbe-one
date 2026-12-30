"""Live status of one register control for a period (Day 9, AC2).

`evaluate_control_status(session, control, period)` runs the control's evaluator against the
live ledger and returns a `ControlResult`. Nothing is stored: a stored result row (written by the
close attempt) carries only the measured values of that one evaluation.

An evaluator that cannot run (a failed lookup inside an earlier engine, for instance a missing
exchange rate) makes the control FAIL with the reason as its message; a control never passes
because it could not be evaluated.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.engines.controls.evaluators import EVALUATORS
from app.engines.errors import DocumentError
from app.engines.ledger.service import JournalError
from app.models import ControlRegister, FinancialPeriod


@dataclass(frozen=True)
class ControlResult:
    code: str
    name: str
    passed: bool
    measured: dict[str, Any] = field(default_factory=dict)
    message: str = ""
    control_id: int | None = None


def _refuse(code: str, message: str, http_status: int = 422) -> DocumentError:
    return DocumentError(code, message, http_status)


def control_parameters(control: ControlRegister) -> dict:
    try:
        value = json.loads(control.parameters or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def evaluate_control_status(
    session: Session, control: ControlRegister, period: FinancialPeriod
) -> ControlResult:
    """Evaluate an automated control for `period` (same company) against the live ledger."""
    if control.company_id != period.company_id:
        raise _refuse("not_found", "Control not found for this period.", 404)
    if control.control_type != "automated" or control.evaluator is None:
        raise _refuse(
            "control_not_automated", f"Control {control.code} is manual: it has no evaluator."
        )
    evaluator = EVALUATORS.get(control.evaluator)
    if evaluator is None:
        raise _refuse("unknown_evaluator", f"Control {control.code}: unknown evaluator.")
    try:
        outcome = evaluator(session, control.company_id, period, control_parameters(control))
    except (DocumentError, JournalError) as error:
        return ControlResult(
            control.code,
            control.name,
            False,
            {"error": error.code},
            f"Could not be evaluated: {error.message}",
            control.id,
        )
    return ControlResult(
        control.code,
        control.name,
        outcome.passed,
        outcome.measured,
        outcome.message,
        control.id,
    )
