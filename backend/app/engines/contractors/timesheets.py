"""Timesheets: record, approve (with disputed hours), reject, and the approved payable.

Hours are integer hundredths (160.00 h = 16000). Value = HALF_UP(hours_centi x rate / 100) over the
total hours of a kind, so submitted = approved + disputed in value up to one minor unit of
rounding. Nothing here posts to the ledger: disputed hours never reach it, and approved hours reach
it through the self-billed supplier invoice (see selfbill.py).

Write order (P1 triggers): the lines' approved hours are updated BEFORE the timesheet status.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.database.base import utc_now
from app.engines.ar.common import (
    as_date,
    as_text,
    audit,
    err,
    get_company,
    invalid_status,
    require_user,
    segregation,
)
from app.engines.numbering import next_number, validate_number
from app.models import ContractorAssignment, Timesheet, TimesheetLine

MAX_WEEK_HOURS_CENTI = 16800
MAX_LINES = 53


def value_of_hours(hours_centi: int, rate_minor: int) -> int:
    """HALF_UP(hours_centi x rate / 100): the value in minor units of hours (in hundredths)."""
    return (hours_centi * rate_minor + 50) // 100


def _centi(raw: Mapping, centi_key: str, hours_key: str, label: str) -> int:
    """Hours as integer hundredths from `<centi_key>` (int) or `<hours_key>` (text/Decimal/int)."""
    if raw.get(centi_key) is not None:
        value = raw[centi_key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise err("invalid_hours", f"{label}: {centi_key} must be a whole number.")
        return value
    value = raw.get(hours_key)
    if value is None or isinstance(value, bool | float):
        raise err("invalid_hours", f"{label}: give {centi_key} (int) or {hours_key} (text).")
    text = str(value).strip()
    if not re.fullmatch(r"-?\d+(\.\d+)?", text):
        raise err("invalid_hours", f"{label}: {value!r} is not a number of hours.")
    hours = Decimal(text)
    centi = hours * 100
    if centi != centi.to_integral_value():
        raise err("invalid_hours", f"{label}: hours have at most 2 decimal places.")
    return int(centi)


@dataclass(frozen=True)
class ApprovedPayable:
    submitted_value_minor: int
    approved_payable_minor: int
    disputed_value_minor: int
    hours_submitted_centi: int
    hours_approved_centi: int
    hours_disputed_centi: int
    hourly_rate_minor: int
    currency_code: str


def calculate_approved_payable(timesheet: Timesheet) -> ApprovedPayable:
    """Submitted value, approved payable and disputed value of a timesheet at the assignment rate.

    A timesheet not yet decided has nothing approved: payable 0, disputed 0.
    """
    session = object_session(timesheet)
    assignment = session.get(ContractorAssignment, timesheet.assignment_id)
    rate = assignment.hourly_rate_minor
    approved = timesheet.hours_approved_centi or 0
    disputed = timesheet.hours_disputed_centi or 0
    return ApprovedPayable(
        submitted_value_minor=value_of_hours(timesheet.hours_submitted_centi, rate),
        approved_payable_minor=value_of_hours(approved, rate),
        disputed_value_minor=value_of_hours(disputed, rate),
        hours_submitted_centi=timesheet.hours_submitted_centi,
        hours_approved_centi=approved,
        hours_disputed_centi=disputed,
        hourly_rate_minor=rate,
        currency_code=assignment.currency_code,
    )


def record_timesheet(session: Session, user_id: int, data: Mapping) -> Timesheet:
    """Record a timesheet as submitted by the contractor.

    data: `assignment_id` (or `assignment_number`), `period_start`, `period_end`, `submitted_date`,
    `lines` [{week_start, hours_centi | hours}], optional `number` (TS-UK-YYYY-NNNN, year of the
    submitted date).
    """
    require_user(session, user_id)
    if data.get("assignment_id") is not None:
        assignment = session.get(ContractorAssignment, data["assignment_id"])
    else:
        assignment = session.scalars(
            select(ContractorAssignment).where(
                ContractorAssignment.assignment_number == data.get("assignment_number")
            )
        ).first()
    if assignment is None:
        raise err("unknown_assignment", "The assignment does not exist.", 404)
    company = get_company(session, {"company_id": assignment.company_id})
    if data.get("company_id") is not None and data["company_id"] != company.id:
        raise err("unknown_assignment", "The assignment does not belong to this company.", 404)
    if assignment.status != "active":
        raise err("assignment_ended", "The assignment has ended.", 409)
    start = as_date(data.get("period_start"), "period_start")
    end = as_date(data.get("period_end"), "period_end")
    submitted = as_date(data.get("submitted_date"), "submitted_date")
    if end < start:
        raise err("invalid_dates", "The period end cannot be before the period start.")
    if start < assignment.start_date or end > assignment.end_date:
        raise err(
            "outside_assignment",
            f"The period {start} to {end} is outside the assignment dates "
            f"{assignment.start_date} to {assignment.end_date}.",
        )
    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list | tuple) or not 1 <= len(raw_lines) <= MAX_LINES:
        raise err("invalid_lines", f"A timesheet takes 1 to {MAX_LINES} weekly lines.")
    lines: list[tuple[date, int]] = []
    weeks: set[date] = set()
    for number, raw in enumerate(raw_lines, start=1):
        label = f"Line {number}"
        week = as_date(raw.get("week_start") if isinstance(raw, Mapping) else None, "week_start")
        hours = _centi(raw, "hours_centi", "hours", label)
        if not 1 <= hours <= MAX_WEEK_HOURS_CENTI:
            raise err("invalid_hours", f"{label}: hours must be above 0 and at most 168.00.")
        if not start <= week <= end:
            raise err(
                "outside_assignment",
                f"{label}: week {week} is outside the period {start} to {end}.",
            )
        if week in weeks:
            raise err("duplicate_week", f"{label}: week {week} appears twice.")
        weeks.add(week)
        lines.append((week, hours))
    overlap = session.scalars(
        select(Timesheet.timesheet_number).where(
            Timesheet.assignment_id == assignment.id,
            Timesheet.status != "rejected",
            Timesheet.period_start <= end,
            Timesheet.period_end >= start,
        )
    ).first()
    if overlap:
        raise err("overlapping_timesheet", f"The period overlaps timesheet {overlap}.", 409)
    number = data.get("number")
    if number:
        number = validate_number(session, company, "timesheet", number, submitted)
    else:
        number = next_number(session, company, "timesheet", submitted)
    timesheet = Timesheet(
        company_id=company.id,
        timesheet_number=number,
        assignment_id=assignment.id,
        period_start=start,
        period_end=end,
        submitted_date=submitted,
        hours_submitted_centi=sum(hours for _, hours in lines),
        status="submitted",
        recorded_by_user_id=user_id,
    )
    session.add(timesheet)
    session.flush()
    for week, hours in sorted(lines):
        session.add(TimesheetLine(timesheet_id=timesheet.id, week_start=week, hours_centi=hours))
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        "timesheet",
        timesheet.id,
        "created",
        number=number,
        assignment=assignment.assignment_number,
        hours_submitted_centi=timesheet.hours_submitted_centi,
    )
    return timesheet


def _decider_checks(session: Session, user_id: int, timesheet_id: int) -> Timesheet:
    require_user(session, user_id)
    timesheet = session.get(Timesheet, timesheet_id)
    if timesheet is None:
        raise err("not_found", "Timesheet not found.", 404)
    if timesheet.status != "submitted":
        raise invalid_status("timesheet", timesheet.status, "submitted")
    if user_id == timesheet.recorded_by_user_id:
        raise segregation("The approver must be a different user from the person who recorded it.")
    assignment = session.get(ContractorAssignment, timesheet.assignment_id)
    if user_id != assignment.approver_user_id:
        raise err(
            "not_named_approver",
            "Only the approver named on the assignment can decide this timesheet.",
            403,
        )
    return timesheet


def _db_lines(session: Session, timesheet: Timesheet) -> list[TimesheetLine]:
    return list(
        session.scalars(
            select(TimesheetLine)
            .where(TimesheetLine.timesheet_id == timesheet.id)
            .order_by(TimesheetLine.week_start)
        )
    )


def approve_timesheet(
    session: Session,
    user_id: int,
    timesheet_id: int,
    lines: list[Mapping],
    dispute_reason: str | None = None,
) -> Timesheet:
    """Approve a timesheet with approved hours per week line (every line must be given).

    Only the assignment named approver, who must not be the recorder. 0 <= approved <= submitted
    per line; disputed = submitted - approved; a reason of 5 to 500 characters is required when any
    hours are disputed. Status becomes `approved` or `partially_approved`; approving nothing is a
    rejection (`reject_timesheet`).
    """
    timesheet = _decider_checks(session, user_id, timesheet_id)
    rows = {row.id: row for row in _db_lines(session, timesheet)}
    given: dict[int, int] = {}
    for number, raw in enumerate(lines or [], start=1):
        label = f"Line {number}"
        line_id = raw.get("line_id") if isinstance(raw, Mapping) else None
        if line_id not in rows:
            raise err("unknown_line", f"{label}: line {line_id!r} is not on this timesheet.")
        if line_id in given:
            raise err("duplicate_line", f"{label}: line {line_id} given twice.")
        approved = _centi(raw, "hours_approved_centi", "hours_approved", label)
        if not 0 <= approved <= rows[line_id].hours_centi:
            raise err(
                "invalid_hours",
                f"{label}: approved hours must be between 0 and the submitted "
                f"{rows[line_id].hours_centi / 100:.2f}.",
            )
        given[line_id] = approved
    if set(given) != set(rows):
        raise err("lines_missing", "Approved hours are needed for every line of the timesheet.")
    approved_total = sum(given.values())
    disputed_total = timesheet.hours_submitted_centi - approved_total
    if approved_total == 0:
        raise err("nothing_approved", "No hours are approved: reject the timesheet instead.")
    reason = None
    if disputed_total > 0:
        reason = as_text(dispute_reason, "dispute_reason", minimum=5, maximum=500, required=False)
        if reason is None:
            raise err(
                "dispute_reason_required",
                "A dispute reason of 5 to 500 characters is required when hours are disputed.",
            )
    for line_id, approved in given.items():
        rows[line_id].hours_approved_centi = approved
    session.flush()  # lines first; the timesheet status flip comes second
    timesheet.hours_approved_centi = approved_total
    timesheet.hours_disputed_centi = disputed_total
    timesheet.dispute_reason = reason
    timesheet.approved_by_user_id = user_id
    timesheet.approved_at = utc_now()
    timesheet.status = "partially_approved" if disputed_total else "approved"
    session.flush()
    audit(
        session,
        user_id,
        timesheet.company_id,
        "timesheet",
        timesheet.id,
        "approved",
        number=timesheet.timesheet_number,
        status=timesheet.status,
        hours_approved_centi=approved_total,
        hours_disputed_centi=disputed_total,
        dispute_reason=reason,
    )
    return timesheet


def reject_timesheet(session: Session, user_id: int, timesheet_id: int, reason: str) -> Timesheet:
    """Reject a timesheet: all hours disputed, reason of 5 to 500 characters required."""
    timesheet = _decider_checks(session, user_id, timesheet_id)
    reason = as_text(reason, "reason", minimum=5, maximum=500)
    for row in _db_lines(session, timesheet):
        row.hours_approved_centi = 0
    session.flush()
    timesheet.hours_approved_centi = 0
    timesheet.hours_disputed_centi = timesheet.hours_submitted_centi
    timesheet.dispute_reason = reason
    timesheet.approved_by_user_id = user_id
    timesheet.approved_at = utc_now()
    timesheet.status = "rejected"
    session.flush()
    audit(
        session,
        user_id,
        timesheet.company_id,
        "timesheet",
        timesheet.id,
        "rejected",
        number=timesheet.timesheet_number,
        reason=reason,
    )
    return timesheet
