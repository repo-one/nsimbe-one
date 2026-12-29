"""Helpers shared by the FP&A engines: periods, accounts, signs, percentages, workflow steps.

Sign conventions (stated once, used everywhere in `engines/fpa`):
  * STORED / account rows ("normal side"): budget and forecast lines, and the account rows of the
    variance and outturn results, are in the account's normal-side direction: income and finance
    (`normal_side` Cr or either) = credit less debit; cost of sales and expense (Dr) = debit less
    credit. Income and costs are therefore both positive.
  * PRESENTATION ("profit effect"): credit less debit for every P&L account, so income and net
    finance gains are positive and costs are negative. Statement lines and profit use this, so a
    positive variance is always favourable.
"""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.treasury._common import audit, err
from app.models import ChartOfAccount, Company, FinancialPeriod

PL_TYPES = ("income", "cost_of_sales", "expense", "finance")
INCOME_NATURE_TYPES = ("income", "finance")
PERIOD_KEY = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_AMOUNT_MINOR = 10**13

__all__ = [
    "MAX_AMOUNT_MINOR",
    "PL_TYPES",
    "account_by_code",
    "audit",
    "err",
    "favourable_text",
    "fiscal_periods",
    "load_company",
    "nature_of",
    "normal_to_presentation",
    "pct_text",
    "period_by_key",
    "period_key",
    "pl_accounts",
    "presentation_sign",
    "require_status",
    "signed_pct_text",
]


def load_company(session: Session, company_id: object) -> Company:
    company = None
    if isinstance(company_id, int) and not isinstance(company_id, bool):
        company = session.get(Company, company_id)
    if company is None:
        raise err("not_found", "Company not found.", 404)
    return company


def period_key(period: FinancialPeriod) -> str:
    """`YYYY-MM` of a monthly period (its start date)."""
    return f"{period.start_date:%Y-%m}"


def fiscal_periods(session: Session, company_id: int, fiscal_year: int) -> list[FinancialPeriod]:
    return list(
        session.scalars(
            select(FinancialPeriod)
            .where(
                FinancialPeriod.company_id == company_id,
                FinancialPeriod.fiscal_year == fiscal_year,
            )
            .order_by(FinancialPeriod.period_number)
        )
    )


def period_by_key(periods: list[FinancialPeriod], key: object) -> FinancialPeriod | None:
    """The period of a `YYYY-MM` key within a fiscal year's period list, else None."""
    if not isinstance(key, str) or not PERIOD_KEY.match(key):
        return None
    for period in periods:
        if period_key(period) == key:
            return period
    return None


def account_by_code(session: Session, code: object) -> ChartOfAccount | None:
    if not isinstance(code, str):
        return None
    return session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == code.strip())
    ).first()


def pl_accounts(session: Session) -> dict[int, ChartOfAccount]:
    return {
        a.id: a
        for a in session.scalars(
            select(ChartOfAccount)
            .where(ChartOfAccount.account_type.in_(PL_TYPES))
            .order_by(ChartOfAccount.code)
        )
    }


def presentation_sign(account: ChartOfAccount) -> int:
    """+1 when the normal-side amount is already the profit effect (Cr / either), else -1."""
    return -1 if account.normal_side == "Dr" else 1


def normal_to_presentation(account: ChartOfAccount, amount_minor: int) -> int:
    return presentation_sign(account) * amount_minor


def nature_of(account: ChartOfAccount) -> str:
    """'income' (higher is favourable) or 'cost' (lower is favourable)."""
    return "income" if account.account_type in INCOME_NATURE_TYPES else "cost"


def favourable_text(variance_minor: int, nature: str) -> str:
    """'favourable', 'adverse' or 'on_budget' for a variance of actual less budget in normal-side
    terms (nature income: positive is favourable; cost: negative is favourable)."""
    if variance_minor == 0:
        return "on_budget"
    good = variance_minor > 0 if nature == "income" else variance_minor < 0
    return "favourable" if good else "adverse"


def pct_text(numerator: int, denominator: int) -> str | None:
    """numerator / |denominator| x 100 as a 2-dp HALF_UP string from the exact values; None when
    the denominator is 0."""
    if denominator == 0:
        return None
    value = Decimal(numerator) * 100 / Decimal(abs(denominator))
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def signed_pct_text(value: object, label: str) -> str:
    """Validate a driver percentage: a decimal string with exactly 2 decimals within -100..1000."""
    if not isinstance(value, str) or not re.fullmatch(r"-?\d+\.\d{2}", value.strip()):
        raise err("invalid_percentage", f"{label} must be a percentage with 2 decimals, e.g. 5.00.")
    text = value.strip()
    number = Decimal(text)
    if not Decimal(-100) <= number <= Decimal(1000):
        raise err("invalid_percentage", f"{label} must be between -100.00 and 1000.00.")
    return str(number.quantize(Decimal("0.01")))


def require_status(record, expected: str, label: str) -> None:
    if record.status != expected:
        raise err(
            "invalid_status",
            f"The {label} is {record.status}; this action needs {expected}.",
            409,
            status=record.status,
        )


def month_range(period: FinancialPeriod) -> tuple[date, date]:
    return period.start_date, period.end_date
