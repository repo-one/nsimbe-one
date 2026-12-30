"""The Day 9 compliance calendar data (AC6): obligations per entity and their FY2026/27
occurrences, with an idempotent `seed_compliance(session)`.

EVERY deadline here is illustrative and labelled so ("Illustrative deadline — not legal advice"):
the rules are simplified (weekends are skipped for the internal close deadline; no bank holidays,
no extensions, no entity-specific accounting dates beyond the stated ones). Only filing and
payment DATES are listed; VAT, CIS, PAYE and corporation tax FIGURES are out of scope.

Window (stated, not hidden): an external obligation gets every occurrence whose DUE DATE falls in
FY2026/27 (1 October 2026 to 30 September 2027); the internal month-end close gets one occurrence
for each of the twelve periods of FY2026/27 (October 2026 to September 2027), linked by its
period label (`YYYY-MM`) to the company's `financial_periods` row, whose status the engine reads
live (the close item is never completed by hand).

Period labels: monthly `YYYY-MM` (the month the obligation relates to), quarterly `QE-YYYY-MM`
(the quarter end month), annual `YE-YYYY-MM` (the year end month) and `CS-YYYY` (confirmation
statement year).

| Entity | Code | Rule (illustrative) |
|---|---|---|
| MCUK | PAYE_RTI | payment on the 22nd of the month following the pay month |
| MCUK | CIS_RETURN | monthly return on the 19th of the month following |
| MCUK | VAT_RETURN | quarters ending Dec/Mar/Jun/Sep: last day of the following month + 7 days |
| MCUK | CH_CONFIRMATION | annual, synthetic review date 14 March 2027 |
| MCUK | CH_ACCOUNTS | 9 months after the 30 September year end (30 June 2027) |
| MCUK | CT600 | 12 months after the 30 September year end (30 September 2027) |
| MIEG | USTVA | monthly, the 10th of the month following |
| MPME | UAE_VAT | quarters ending Dec/Mar/Jun/Sep (assumed): the 28th day after quarter end |
| all | MONTH_END_CLOSE | working day 5 after month end |
"""

import calendar
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.models import Company, ComplianceCalendar, ComplianceObligation

LABEL = "Illustrative deadline — not legal advice"
MONTH_END_CODE = "MONTH_END_CLOSE"
WINDOW_START = date(2026, 10, 1)
WINDOW_END = date(2027, 9, 30)
FY_MONTHS = tuple((2026 + (9 + i) // 12, (9 + i) % 12 + 1) for i in range(12))  # Oct 26 .. Sep 27
QUARTER_END_MONTHS = (3, 6, 9, 12)


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def add_months(year: int, month: int, months: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + months
    return index // 12, index % 12 + 1


def working_day(year: int, month: int, number: int) -> date:
    """The `number`-th Monday-to-Friday day of the month (no bank holidays: illustrative)."""
    day = date(year, month, 1)
    counted = 0
    while True:
        if day.weekday() < 5:
            counted += 1
            if counted == number:
                return day
        day += timedelta(days=1)


def month_end_close_due(year: int, month: int) -> date:
    """Working day 5 of the month after the period `year`-`month`."""
    next_year, next_month = add_months(year, month, 1)
    return working_day(next_year, next_month, 5)


@dataclass(frozen=True)
class Occurrence:
    period_label: str
    due_date: date


@dataclass(frozen=True)
class ObligationSpec:
    company: str
    code: str
    name: str
    authority: str
    frequency: str
    due_rule: str
    owner_role: str
    detail: str
    occurrences: Callable[[], Iterator[Occurrence]]


def _in_window(due: date) -> bool:
    return WINDOW_START <= due <= WINDOW_END


def _monthly(due_day: int) -> Callable[[], Iterator[Occurrence]]:
    """The month after each month from Sep 2026 on, kept when its due date is in the window."""

    def generate() -> Iterator[Occurrence]:
        for offset in range(-1, 13):
            year, month = add_months(2026, 10, offset)
            due_year, due_month = add_months(year, month, 1)
            due = date(due_year, due_month, due_day)
            if _in_window(due):
                yield Occurrence(f"{year}-{month:02d}", due)

    return generate


def _quarterly(due_for: Callable[[int, int], date]) -> Callable[[], Iterator[Occurrence]]:
    def generate() -> Iterator[Occurrence]:
        for offset in range(-2, 13):
            year, month = add_months(2026, 10, offset)
            if month not in QUARTER_END_MONTHS:
                continue
            due = due_for(year, month)
            if _in_window(due):
                yield Occurrence(f"QE-{year}-{month:02d}", due)

    return generate


def _vat_uk_due(year: int, month: int) -> date:
    next_year, next_month = add_months(year, month, 1)
    return month_end(next_year, next_month) + timedelta(days=7)


def _uae_vat_due(year: int, month: int) -> date:
    return month_end(year, month) + timedelta(days=28)


def _single(label: str, due: date) -> Callable[[], Iterator[Occurrence]]:
    def generate() -> Iterator[Occurrence]:
        yield Occurrence(label, due)

    return generate


def _month_end_close() -> Iterator[Occurrence]:
    for year, month in FY_MONTHS:
        yield Occurrence(f"{year}-{month:02d}", month_end_close_due(year, month))


def _specs() -> list[ObligationSpec]:
    specs = [
        ObligationSpec(
            "MCUK",
            "PAYE_RTI",
            "PAYE and RTI monthly payment",
            "HMRC",
            "monthly",
            "22nd of the month following the pay month",
            "HR_PAYROLL",
            "Filing and payment date only; payroll figures are not listed here.",
            _monthly(22),
        ),
        ObligationSpec(
            "MCUK",
            "CIS_RETURN",
            "CIS monthly return",
            "HMRC",
            "monthly",
            "19th of the month following the tax month",
            "FC",
            "Filing date only; Construction Industry Scheme figures are not listed here.",
            _monthly(19),
        ),
        ObligationSpec(
            "MCUK",
            "VAT_RETURN",
            "VAT quarterly return",
            "HMRC",
            "quarterly",
            "1 month and 7 days after the quarter end (quarters ending Dec, Mar, Jun, Sep)",
            "FC",
            "Filing date only; VAT figures are not listed here.",
            _quarterly(_vat_uk_due),
        ),
        ObligationSpec(
            "MCUK",
            "CH_CONFIRMATION",
            "Companies House confirmation statement",
            "Companies House",
            "annual",
            "Annual; synthetic review date 14 March 2027",
            "FC",
            "The review date is synthetic, not Marrenby's real incorporation anniversary.",
            _single("CS-2027", date(2027, 3, 14)),
        ),
        ObligationSpec(
            "MCUK",
            "CH_ACCOUNTS",
            "Companies House annual accounts",
            "Companies House",
            "annual",
            "9 months after the 30 September year end",
            "FC",
            "Accounts for the year ended 30 September 2026; filing date only.",
            _single("YE-2026-09", date(2027, 6, 30)),
        ),
        ObligationSpec(
            "MCUK",
            "CT600",
            "Corporation tax return (CT600)",
            "HMRC",
            "annual",
            "12 months after the 30 September year end",
            "FC",
            "Return for the year ended 30 September 2026; filing date only, no tax figures.",
            _single("YE-2026-09", date(2027, 9, 30)),
        ),
        ObligationSpec(
            "MIEG",
            "USTVA",
            "Umsatzsteuer-Voranmeldung (UStVA)",
            "German tax authority",
            "monthly",
            "10th of the month following",
            "FC",
            "Filing date only; VAT figures are not listed here.",
            _monthly(10),
        ),
        ObligationSpec(
            "MPME",
            "UAE_VAT",
            "UAE VAT quarterly return",
            "UAE Federal Tax Authority",
            "quarterly",
            "28th day after the quarter end (quarter ends assumed Dec, Mar, Jun, Sep)",
            "FC",
            "Filing date only; VAT figures are not listed here. The tax periods are assumed.",
            _quarterly(_uae_vat_due),
        ),
    ]
    for company in ("MCUK", "MIEG", "MPME"):
        specs.append(
            ObligationSpec(
                company,
                MONTH_END_CODE,
                "Internal month-end close",
                "Internal",
                "monthly",
                "Working day 5 after month end",
                "FC",
                "Completed when the period is closed; read live from the period status.",
                _month_end_close,
            )
        )
    return specs


def seed_compliance(session: Session) -> dict[str, int]:
    """Insert the missing obligations and FY2026/27 occurrences (never changes an existing row,
    so a completed item stays as it is). Returns the numbers inserted."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    inserted = {"obligations": 0, "occurrences": 0}
    for spec in _specs():
        company_id = company_ids.get(spec.company)
        if company_id is None:
            continue
        obligation = session.scalars(
            select(ComplianceObligation).where(
                ComplianceObligation.company_id == company_id,
                ComplianceObligation.code == spec.code,
            )
        ).first()
        if obligation is None:
            obligation = ComplianceObligation(
                company_id=company_id,
                code=spec.code,
                name=spec.name,
                authority=spec.authority,
                frequency=spec.frequency,
                due_rule=spec.due_rule,
                owner_role_code=spec.owner_role,
                note=f"{LABEL}. {spec.detail}",
                created_at=SEED_TIMESTAMP,
            )
            session.add(obligation)
            session.flush()
            inserted["obligations"] += 1
        existing = set(
            session.scalars(
                select(ComplianceCalendar.period_label).where(
                    ComplianceCalendar.obligation_id == obligation.id
                )
            )
        )
        for occurrence in spec.occurrences():
            if occurrence.period_label in existing:
                continue
            session.add(
                ComplianceCalendar(
                    obligation_id=obligation.id,
                    company_id=company_id,
                    period_label=occurrence.period_label,
                    due_date=occurrence.due_date,
                    status="open",
                )
            )
            inserted["occurrences"] += 1
    session.flush()
    return inserted
