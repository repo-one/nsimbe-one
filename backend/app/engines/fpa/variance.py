"""Budget versus actual (Day 8 AC6): `generate_budget_variance`.

For a company, a budget and a date range (the "month" columns; normally one month) it returns,
per P&L account and per P&L statement line, the month and the year-to-date (financial-year start
to `date_to`): actual from `ledger_entries` (posted entries only exist there), budget, variance,
variance % and favourable / adverse. Nothing is stored; every call reads the ledger.

Sign convention (stated on every result in `sign_convention`):
  * ACCOUNT rows are in the account's normal-side direction (income and costs both positive).
    variance = actual - budget. `nature` says which way is good: for `income` rows a positive
    variance is favourable, for `cost` rows a positive variance (overspend) is adverse.
  * LINE rows (and `profit`) are in presentation signs: income and net finance gains positive,
    costs negative, subtotals add their components. A positive variance is always favourable.
  * variance % = variance / |budget| x 100, 2 dp HALF_UP from the unrounded integers; `null` with
    a reason (`variance_pct_reason`) when the budget is 0.
  * favourable / adverse / on_budget is given in words (`status`); no colour-only meaning.

The line structure comes from the seeded P&L definition `PL-STD` (`engines.reporting.definitions`);
when it is not in the database, `lines` is empty and `lines_source` is None (per account only).
An account that the definition does not map appears on an "Unmapped accounts" line, never dropped.

The date range must start on a period start and end on a period end of the budget's financial
year (422 `range_not_period_aligned`) and must not cross a financial year (422
`range_crosses_financial_year`). Money is integer minor units in the company's functional currency.
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.fpa._common import (
    favourable_text,
    fiscal_periods,
    load_company,
    nature_of,
    pct_text,
    period_key,
    pl_accounts,
    presentation_sign,
)
from app.engines.fpa.budgets import budget_for_range, load_budget
from app.engines.reporting.definitions import PL_DEFINITION, load_definition
from app.engines.treasury._common import DocumentError, as_date, err
from app.models import LedgerEntry

SIGN_CONVENTION = (
    "Account rows: normal-side amounts (income and costs positive); variance = actual - budget, "
    "favourable for income when positive and for costs when negative. Line rows and profit: "
    "presentation signs (income +, costs -); a positive variance is favourable. Variance % = "
    "variance / |budget|, 2 dp half-up from unrounded values; not given when the budget is 0."
)
UNMAPPED_CODE = "unmapped"


def ledger_actuals(
    session: Session, company_id: int, date_from: date, date_to: date
) -> dict[int, int]:
    """Presentation amount (credit less debit) per P&L account for the range, from the ledger."""
    accounts = pl_accounts(session)
    totals: dict[int, int] = {}
    for account_id, debit, credit in session.execute(
        select(
            LedgerEntry.account_id,
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
            func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
        )
        .where(
            LedgerEntry.company_id == company_id,
            LedgerEntry.gl_date >= date_from,
            LedgerEntry.gl_date <= date_to,
            LedgerEntry.account_id.in_(list(accounts)),
        )
        .group_by(LedgerEntry.account_id)
    ):
        totals[account_id] = credit - debit
    return totals


def _cell(actual: int, budget: int, nature: str) -> dict:
    variance = actual - budget
    pct = pct_text(variance, budget)
    return {
        "actual_minor": actual,
        "budget_minor": budget,
        "variance_minor": variance,
        "variance_pct": pct,
        "variance_pct_reason": None if pct is not None else "The budget is 0.",
        "status": favourable_text(variance, nature),
    }


def _definition_or_none(session: Session):
    try:
        return load_definition(session, PL_DEFINITION)
    except DocumentError as exc:
        if exc.code == "report_definition_missing":
            return None
        raise


def _line_amounts(definition, by_account: dict[int, int]) -> dict[str, int]:
    """Presentation amount per line code for `by_account` (presentation amounts per account id);
    subtotals add their components; accounts no line maps go to the `unmapped` line."""
    amounts: dict[str, int] = {}
    mapped: set[int] = set()
    for line in definition.lines:
        if line.line_type in ("accounts", "group"):
            amounts[line.code] = sum(by_account.get(m.account.id, 0) for m in line.accounts)
            mapped.update(m.account.id for m in line.accounts)
        elif line.line_type == "fixed":
            amounts[line.code] = 0
    amounts[UNMAPPED_CODE] = sum(v for k, v in by_account.items() if k not in mapped)
    resolving: set[str] = set()

    def resolve(code: str) -> int:
        if code in amounts:
            return amounts[code]
        line = definition.line(code)
        if line is None or line.line_type != "subtotal" or code in resolving:
            return 0
        resolving.add(code)
        amounts[code] = sum(resolve(c) for c in line.components)
        resolving.discard(code)
        return amounts[code]

    for line in definition.lines:
        if line.line_type == "subtotal":
            resolve(line.code)
    return amounts


def generate_budget_variance(
    session: Session,
    company_id: int,
    budget_id: int,
    date_from: date | str,
    date_to: date | str,
    *,
    include_zero: bool = False,
) -> dict:
    """The month (`date_from`..`date_to`) and year-to-date variance by account and line."""
    company = load_company(session, company_id)
    budget = load_budget(session, budget_id)
    if budget.company_id != company.id:
        raise err("not_found", "Budget not found.", 404)
    date_from = as_date(date_from, "date_from")
    date_to = as_date(date_to, "date_to")
    if date_to < date_from:
        raise err("invalid_date", "date_to must not be before date_from.")
    periods = fiscal_periods(session, company.id, budget.fiscal_year)
    year_start, year_end = periods[0].start_date, periods[-1].end_date
    if date_from < year_start or date_to > year_end:
        raise err(
            "range_crosses_financial_year",
            f"The range must lie within the budget's financial year ({year_start} to {year_end}).",
            422,
        )
    ytd_from = year_start
    columns = {"month": (date_from, date_to), "ytd": (ytd_from, date_to)}
    actual: dict[str, dict[int, int]] = {}
    budget_norm: dict[str, dict[int, int]] = {}
    for column, (start, end) in columns.items():
        actual[column] = ledger_actuals(session, company.id, start, end)
        budget_norm[column] = budget_for_range(session, budget.id, start, end)

    accounts = pl_accounts(session)
    account_rows = []
    pres_actual = {c: {} for c in columns}
    pres_budget = {c: {} for c in columns}
    for account_id, account in accounts.items():
        sign = presentation_sign(account)
        cells = {}
        any_value = False
        for column in columns:
            actual_pres = actual[column].get(account_id, 0)
            budget_n = budget_norm[column].get(account_id, 0)
            pres_actual[column][account_id] = actual_pres
            pres_budget[column][account_id] = sign * budget_n
            actual_n = sign * actual_pres
            any_value = any_value or actual_n != 0 or budget_n != 0
            cells[column] = _cell(actual_n, budget_n, nature_of(account))
        if any_value or include_zero:
            account_rows.append(
                {
                    "account_id": account.id,
                    "account_code": account.code,
                    "account_name": account.name,
                    "account_type": account.account_type,
                    "nature": nature_of(account),
                    **cells,
                }
            )

    profit = {
        column: _cell(
            sum(pres_actual[column].values()), sum(pres_budget[column].values()), "income"
        )
        for column in columns
    }

    definition = _definition_or_none(session)
    lines = []
    if definition is not None:
        line_actual = {c: _line_amounts(definition, pres_actual[c]) for c in columns}
        line_budget = {c: _line_amounts(definition, pres_budget[c]) for c in columns}
        entries = [
            (line.code, line.label, line.line_type, line.always_show, line.accounts)
            for line in definition.lines
            if line.line_type != "note"
        ]
        entries.append(
            (UNMAPPED_CODE, "Unmapped accounts", "unmapped", False, ()),
        )
        for code, label, line_type, always_show, mapped in entries:
            cells = {
                column: _cell(line_actual[column][code], line_budget[column][code], "income")
                for column in columns
            }
            nonzero = any(
                cell["actual_minor"] != 0 or cell["budget_minor"] != 0 for cell in cells.values()
            )
            if code == UNMAPPED_CODE and not nonzero:
                continue
            if not (nonzero or always_show or line_type == "subtotal" or include_zero):
                continue
            lines.append(
                {
                    "line_code": code,
                    "label": label,
                    "line_type": line_type,
                    "account_codes": [m.account.code for m in mapped],
                    **cells,
                }
            )
    return {
        "company_id": company.id,
        "currency_code": company.functional_currency_code,
        "budget": {
            "id": budget.id,
            "code": budget.code,
            "name": budget.name,
            "status": budget.status,
            "fiscal_year": budget.fiscal_year,
        },
        "date_from": date_from,
        "date_to": date_to,
        "ytd_from": ytd_from,
        "months": [
            period_key(p) for p in periods if p.start_date >= date_from and p.end_date <= date_to
        ],
        "accounts": account_rows,
        "lines": lines,
        "lines_source": definition.code if definition is not None else None,
        "profit": profit,
        "sign_convention": SIGN_CONVENTION,
        "notes": [
            "Actuals are read from the ledger when this is generated; nothing is stored.",
            "Budgets in the demonstration data are a synthetic demonstration budget.",
        ],
    }


__all__ = [
    "SIGN_CONVENTION",
    "generate_budget_variance",
    "ledger_actuals",
]
