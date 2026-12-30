"""Monthly financial periods FY2025/26-FY2027/28 for every company, with demo-date statuses."""

import calendar
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.go_live import FIRST_OPEN_DATE
from app.models import Company, FinancialPeriod

FISCAL_YEARS = (2025, 2026, 2027)
MONTH_ABBREVIATIONS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

# FY2025/26 (ended 30 September 2026) is closed history, matching the frozen bar. Day 9 brings
# the close workflow; Day 1 does not pretend to have closed any FY2026/27 period, so months from
# October 2026 up to the demo month are open.

MIN_DEMO_DATE = FIRST_OPEN_DATE
MAX_DEMO_DATE = date(2028, 9, 30)  # last day of FY2027/28 (start month taken from the company)


def period_status(start_date: date, demo_date: date) -> str:
    """Status of the monthly period starting on start_date for demo date D."""
    if start_date < FIRST_OPEN_DATE:
        return "closed"
    if (start_date.year, start_date.month) <= (demo_date.year, demo_date.month):
        return "open"
    return "future"


def closed_at_for(end_date: date) -> datetime:
    """Deterministic close time: midnight at the start of the day after the period ends."""
    return datetime.combine(end_date + timedelta(days=1), time(0, 0))


def month_bounds(fiscal_year: int, period_number: int, start_month: int) -> tuple[date, date]:
    """Start and end date of a fiscal period; `fiscal_year` is the year the FY starts in.

    Period 1 is the company's fiscal_year_start_month of `fiscal_year`.
    """
    index = start_month - 1 + period_number - 1
    year, month = fiscal_year + index // 12, index % 12 + 1
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def fiscal_year_label(fiscal_year: int, start_month: int) -> str:
    """FY2026/27 for an October-September year; FY2026 for a calendar year."""
    if start_month == 1:
        return f"FY{fiscal_year}"
    return f"FY{fiscal_year}/{(fiscal_year + 1) % 100:02d}"


def insert_periods(session: Session, demo_date: date) -> None:
    companies = session.execute(
        select(Company.id, Company.fiscal_year_start_month).order_by(Company.id)
    ).all()
    for company_id, start_month in companies:
        for fiscal_year in FISCAL_YEARS:
            for period_number in range(1, 13):
                start_date, end_date = month_bounds(fiscal_year, period_number, start_month)
                status = period_status(start_date, demo_date)
                session.add(
                    FinancialPeriod(
                        company_id=company_id,
                        fiscal_year=fiscal_year,
                        period_number=period_number,
                        name=f"{MONTH_ABBREVIATIONS[start_date.month - 1]} {start_date.year}",
                        start_date=start_date,
                        end_date=end_date,
                        status=status,
                        closed_at=closed_at_for(end_date) if status == "closed" else None,
                    )
                )
    session.flush()


def current_period(session: Session, company_id: int, demo_date: date) -> FinancialPeriod | None:
    """The open period of a company that contains the demo date, or None."""
    return session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == company_id,
            FinancialPeriod.status == "open",
            FinancialPeriod.start_date <= demo_date,
            FinancialPeriod.end_date >= demo_date,
        )
    ).first()
