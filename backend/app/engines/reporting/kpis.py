"""Management KPIs (Day 8 AC9): `generate_kpis(session, company_id, period)`.

Computed live from the Day 8 statements (`statements.generate_profit_and_loss` for the month with
its year-to-date comparative, `statements.generate_balance_sheet` at the month end); nothing is
stored (plan D4, no `financial_kpis` table). Every KPI states its formula and which statement lines
it comes from so it can be drilled (`drill`).

  * revenue            = the income lines of the profit and loss (every line whose accounts are
                         all income accounts), month and year to date. Minor units.
  * gross margin %     = gross profit / revenue x 100 (month; year to date).
  * operating margin % = operating profit / revenue x 100 (month; year to date).
  * cash               = balance sheet line `cash_at_bank` as at the month end (every bank GL
                         account). Minor units.
  * net current assets = balance sheet `current_assets` + `current_liabilities` as at the month end
                         (liabilities are negative in presentation signs, so the sum is the net).

Percentages are 2 dp HALF_UP strings from the unrounded integers; `null` with a reason when revenue
is 0. Money is integer minor units in the company's functional currency.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.reporting import statements
from app.engines.reporting.definitions import PL_DEFINITION, load_definition
from app.models import FinancialPeriod

KPI_NOTE = "Computed live from the statements; no KPI is stored."


def resolve_period(session: Session, company_id: int, period: object) -> FinancialPeriod:
    """The company's period named by a `YYYY-MM` key, a period id or a FinancialPeriod."""
    found = None
    if isinstance(period, FinancialPeriod):
        found = period
    elif isinstance(period, int) and not isinstance(period, bool):
        found = session.get(FinancialPeriod, period)
    elif isinstance(period, str) and len(period) == 7 and period[4] == "-":
        try:
            year, month = int(period[:4]), int(period[5:])
            start = date(year, month, 1)
        except ValueError:
            start = None
        if start is not None:
            found = session.scalars(
                select(FinancialPeriod).where(
                    FinancialPeriod.company_id == company_id, FinancialPeriod.start_date == start
                )
            ).first()
    if found is None or found.company_id != company_id:
        raise DocumentError("not_found", "Financial period not found for this company.", 404)
    return found


def pct_of(numerator: int, denominator: int) -> str | None:
    if denominator == 0:
        return None
    value = Decimal(numerator) * 100 / Decimal(denominator)
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def income_line_codes(session: Session) -> list[str]:
    """P&L lines whose mapped accounts are all income accounts (the revenue lines)."""
    definition = load_definition(session, PL_DEFINITION)
    return [
        line.code
        for line in definition.lines
        if line.line_type in ("accounts", "group")
        and line.accounts
        and all(m.account.account_type == "income" for m in line.accounts)
    ]


def _amount(statement, code: str, column: str | None = None) -> int:
    line = statement.line(code)
    if line is None:
        raise DocumentError(
            "report_definition_incomplete",
            f"Statement line {code!r} is missing from {statement.definition_code}.",
            409,
        )
    return line.amount_minor if column is None else line.comparatives.get(column, 0)


def generate_kpis(session: Session, company_id: int, period: object) -> dict:
    """The five management KPIs for a month (see the module docstring for the formulas)."""
    period_row = resolve_period(session, company_id, period)
    start, end = period_row.start_date, period_row.end_date
    pl = statements.generate_profit_and_loss(session, company_id, start, end, show_zero=True)
    bs = statements.generate_balance_sheet(session, company_id, end, show_zero=True)
    revenue_codes = income_line_codes(session)
    revenue = sum(_amount(pl, c) for c in revenue_codes)
    revenue_ytd = sum(_amount(pl, c, "ytd") for c in revenue_codes)
    gross, gross_ytd = _amount(pl, "gross_profit"), _amount(pl, "gross_profit", "ytd")
    operating, operating_ytd = (
        _amount(pl, "operating_profit"),
        _amount(pl, "operating_profit", "ytd"),
    )
    cash = _amount(bs, "cash_at_bank")
    net_current_assets = _amount(bs, "current_assets") + _amount(bs, "current_liabilities")

    def pct_kpi(code, label, formula, num, num_ytd, num_line):
        month_pct, ytd_pct = pct_of(num, revenue), pct_of(num_ytd, revenue_ytd)
        return {
            "code": code,
            "label": label,
            "unit": "pct",
            "formula": formula,
            "month": month_pct,
            "ytd": ytd_pct,
            "reason": None if month_pct is not None else "Revenue is 0 for the month.",
            "ytd_reason": None if ytd_pct is not None else "Revenue is 0 year to date.",
            "drill": {
                "statement": "pl",
                "lines": [num_line, *revenue_codes],
                "date_from": start,
                "date_to": end,
            },
        }

    kpis = [
        {
            "code": "revenue",
            "label": "Revenue",
            "unit": "minor",
            "formula": "Sum of the income lines of the profit and loss (income accounts).",
            "month": revenue,
            "ytd": revenue_ytd,
            "reason": None,
            "ytd_reason": None,
            "drill": {
                "statement": "pl",
                "lines": revenue_codes,
                "date_from": start,
                "date_to": end,
            },
        },
        pct_kpi(
            "gross_margin_pct",
            "Gross margin %",
            "Gross profit / revenue x 100 (2 dp, half-up, from unrounded values).",
            gross,
            gross_ytd,
            "gross_profit",
        ),
        pct_kpi(
            "operating_margin_pct",
            "Operating margin %",
            "Operating profit / revenue x 100 (2 dp, half-up, from unrounded values).",
            operating,
            operating_ytd,
            "operating_profit",
        ),
        {
            "code": "cash",
            "label": "Cash at bank",
            "unit": "minor",
            "formula": "Balance sheet cash at bank (every bank GL account) at the month end.",
            "month": cash,
            "ytd": None,
            "reason": None,
            "ytd_reason": None,
            "drill": {"statement": "bs", "lines": ["cash_at_bank"], "as_at": end},
        },
        {
            "code": "net_current_assets",
            "label": "Net current assets",
            "unit": "minor",
            "formula": (
                "Current assets + current liabilities at the month end (liabilities are negative, "
                "so the sum is assets less liabilities)."
            ),
            "month": net_current_assets,
            "ytd": None,
            "reason": None,
            "ytd_reason": None,
            "drill": {
                "statement": "bs",
                "lines": ["current_assets", "current_liabilities"],
                "as_at": end,
            },
        },
    ]
    return {
        "company_id": company_id,
        "company_code": pl.company_code,
        "currency_code": pl.currency_code,
        "period": f"{start:%Y-%m}",
        "date_from": start,
        "date_to": end,
        "kpis": kpis,
        "integrity_ok": pl.integrity.ok and bs.integrity.ok,
        "note": KPI_NOTE,
    }
