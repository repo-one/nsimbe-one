"""Forecast versions (Day 8 AC7).

A version belongs to a company and fiscal year, has a base budget (an APPROVED budget of the same
company and year) and an actuals-through month. Its OUTTURN per account and month is
  * actual months (up to and including the actuals-through month): read live from the ledger when
    asked, never stored (plan D4), so an approved version's actual months move with the ledger;
  * forecast months (after it): the stored `forecast_lines`.
Full-year outturn = the sum of the 12 months, shown against the full-year base budget.

Workflow: `create_forecast_version` (from a budget; draft, lines start as the budget's months
after the actuals month) or `copy_forecast_version` (draft copy of a version) ->
`set_forecast_lines`
(draft only, forecast months only: 422 `period_is_actual` otherwise) -> `submit_forecast` ->
`approve_forecast` (approver != preparer, 403 `segregation_of_duties`) or `reject_forecast`
(reason 5-500 characters; `reopen_forecast` returns it to draft). Approved versions are immutable
(engine checks and triggers). Every call writes `audit_logs` (`forecast_version.*`). Nothing posts a
journal.

Amounts are normal-side minor units (income and costs positive; see `engines.fpa._common`); the
profit rows use presentation signs (income +, costs -).
"""

from collections.abc import Iterable, Mapping

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.fpa._common import (
    MAX_AMOUNT_MINOR,
    PL_TYPES,
    account_by_code,
    audit,
    favourable_text,
    fiscal_periods,
    load_company,
    nature_of,
    pct_text,
    period_by_key,
    period_key,
    pl_accounts,
    presentation_sign,
    require_status,
)
from app.engines.fpa.budgets import budget_amounts, load_budget
from app.engines.treasury._common import clean_reason, err, next_sequence, require_user
from app.models import (
    FinancialPeriod,
    ForecastAssumption,
    ForecastLine,
    ForecastVersion,
    LedgerEntry,
)

ACTUAL = "actual"
FORECAST = "forecast"
OUTTURN_NOTE = (
    "Actual months are read live from the ledger; only forecast months are stored. "
    "Synthetic demonstration budget in the demonstration data."
)


def load_version(session: Session, version_id: object) -> ForecastVersion:
    version = None
    if isinstance(version_id, int) and not isinstance(version_id, bool):
        version = session.get(ForecastVersion, version_id)
    if version is None:
        raise err("not_found", "Forecast version not found.", 404)
    return version


def _through_period(
    periods: list[FinancialPeriod], value: object, label: str = "actuals_through"
) -> FinancialPeriod:
    """The period named by `value`: a `YYYY-MM` key or a period id of the year."""
    found = None
    if isinstance(value, int) and not isinstance(value, bool):
        found = next((p for p in periods if p.id == value), None)
    else:
        found = period_by_key(periods, value)
    if found is None:
        raise err(
            "period_not_in_year", f"{label} must be a month (YYYY-MM) of the forecast's year."
        )
    return found


def _clean_name(name: object) -> str:
    text = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(text) <= 150:
        raise err("validation_error", "The forecast name must have 1 to 150 characters.")
    return text


def create_forecast_version(
    session: Session,
    user_id: int,
    company_id: int,
    name: str,
    base_budget_id: int,
    actuals_through: object,
    *,
    code: str | None = None,
) -> ForecastVersion:
    """A DRAFT forecast version from an approved budget. Its lines start as the budget's lines for
    the months after `actuals_through` (`YYYY-MM` or a period id)."""
    require_user(session, user_id)
    company = load_company(session, company_id)
    budget = load_budget(session, base_budget_id)
    if budget.company_id != company.id:
        raise err("not_found", "Budget not found.", 404)
    if budget.status != "approved":
        raise err(
            "budget_not_approved",
            f"Budget {budget.code} is {budget.status}; a forecast needs an approved base budget.",
            409,
            status=budget.status,
        )
    periods = fiscal_periods(session, company.id, budget.fiscal_year)
    through = _through_period(periods, actuals_through)
    clean = _clean_name(name)
    if code is None:
        code = next_sequence(
            session, ForecastVersion.code, f"FC-{company.code}-{budget.fiscal_year}-", 2
        )
    elif not isinstance(code, str) or not 1 <= len(code.strip()) <= 30:
        raise err("validation_error", "The forecast code must have 1 to 30 characters.")
    else:
        code = code.strip()
        if session.scalars(select(ForecastVersion.id).where(ForecastVersion.code == code)).first():
            raise err("duplicate_code", f"Forecast code {code} already exists.", 409)
    version = ForecastVersion(
        company_id=company.id,
        fiscal_year=budget.fiscal_year,
        code=code,
        name=clean,
        base_budget_id=budget.id,
        actuals_through_period_id=through.id,
        status="draft",
        prepared_by_user_id=user_id,
    )
    session.add(version)
    session.flush()
    later = {p.id for p in periods if p.period_number > through.period_number}
    for (account_id, period_id), amount in sorted(budget_amounts(session, budget.id).items()):
        if period_id in later:
            session.add(
                ForecastLine(
                    version_id=version.id,
                    account_id=account_id,
                    period_id=period_id,
                    amount_minor=amount,
                )
            )
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "forecast_version",
        version.id,
        "created",
        code=version.code,
        base_budget_id=budget.id,
        actuals_through=period_key(through),
    )
    return version


def copy_forecast_version(
    session: Session,
    user_id: int,
    version_id: int,
    name: str,
    *,
    actuals_through: object | None = None,
    code: str | None = None,
) -> ForecastVersion:
    """A DRAFT copy of a version (any status). With a later `actuals_through` the lines of the
    months that become actual are dropped; with an earlier one the months that become forecast
    start from the base budget."""
    require_user(session, user_id)
    source = load_version(session, version_id)
    company = load_company(session, source.company_id)
    periods = fiscal_periods(session, company.id, source.fiscal_year)
    source_through = next(p for p in periods if p.id == source.actuals_through_period_id)
    through = (
        source_through if actuals_through is None else _through_period(periods, actuals_through)
    )
    clean = _clean_name(name)
    if code is None:
        code = next_sequence(
            session, ForecastVersion.code, f"FC-{company.code}-{source.fiscal_year}-", 2
        )
    else:
        code = code.strip() if isinstance(code, str) else ""
        if not 1 <= len(code) <= 30:
            raise err("validation_error", "The forecast code must have 1 to 30 characters.")
        if session.scalars(select(ForecastVersion.id).where(ForecastVersion.code == code)).first():
            raise err("duplicate_code", f"Forecast code {code} already exists.", 409)
    copy = ForecastVersion(
        company_id=company.id,
        fiscal_year=source.fiscal_year,
        code=code,
        name=clean,
        base_budget_id=source.base_budget_id,
        copied_from_id=source.id,
        actuals_through_period_id=through.id,
        status="draft",
        prepared_by_user_id=user_id,
    )
    session.add(copy)
    session.flush()
    stored = {
        (line.account_id, line.period_id): line.amount_minor
        for line in session.scalars(
            select(ForecastLine).where(ForecastLine.version_id == source.id)
        )
    }
    budget = budget_amounts(session, source.base_budget_id)
    for period in periods:
        if period.period_number <= through.period_number:
            continue
        if period.period_number > source_through.period_number:
            source_amounts = {k: v for k, v in stored.items() if k[1] == period.id}
        else:  # an actual month of the source becomes a forecast month: start from the budget
            source_amounts = {k: v for k, v in budget.items() if k[1] == period.id}
        for (account_id, period_id), amount in sorted(source_amounts.items()):
            session.add(
                ForecastLine(
                    version_id=copy.id,
                    account_id=account_id,
                    period_id=period_id,
                    amount_minor=amount,
                )
            )
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "forecast_version",
        copy.id,
        "copied",
        code=copy.code,
        copied_from_id=source.id,
        actuals_through=period_key(through),
    )
    return copy


def set_forecast_lines(
    session: Session,
    user_id: int,
    version_id: int,
    lines: Iterable[Mapping],
    *,
    replace: bool = False,
) -> ForecastVersion:
    """Edit a DRAFT version's forecast lines: `{account_code, period 'YYYY-MM', amount_minor}`
    insert or update; `amount_minor: None` removes the line. Only months after the actuals-through
    month can be edited (422 `period_is_actual`): actual months come from the ledger."""
    require_user(session, user_id)
    version = load_version(session, version_id)
    require_status(version, "draft", "forecast version")
    periods = fiscal_periods(session, version.company_id, version.fiscal_year)
    through = next(p for p in periods if p.id == version.actuals_through_period_id)
    parsed: dict[tuple[int, int], int | None] = {}
    for index, item in enumerate(list(lines), start=1):
        if not isinstance(item, Mapping):
            raise err("validation_error", f"Line {index} must be an object.")
        account = account_by_code(session, item.get("account_code"))
        if account is None:
            raise err(
                "unknown_account", f"Line {index}: unknown account {item.get('account_code')!r}."
            )
        if account.account_type not in PL_TYPES:
            raise err(
                "not_pl_account", f"Line {index}: {account.code} is not a profit and loss account."
            )
        period = period_by_key(periods, item.get("period"))
        if period is None:
            raise err(
                "period_not_in_year",
                f"Line {index}: period {item.get('period')!r} is not a month of year "
                f"{version.fiscal_year}.",
            )
        if period.period_number <= through.period_number:
            raise err(
                "period_is_actual",
                f"Line {index}: {period_key(period)} is an actual month (read from the ledger); "
                "only months after the actuals-through month can be forecast.",
            )
        amount = item.get("amount_minor")
        if amount is not None and (
            isinstance(amount, bool)
            or not isinstance(amount, int)
            or abs(amount) > MAX_AMOUNT_MINOR
        ):
            raise err("bad_amount", f"Line {index}: amount_minor must be a whole number or null.")
        key = (account.id, period.id)
        if key in parsed:
            raise err("duplicate_row", f"Line {index}: account and period appear twice.")
        parsed[key] = amount
    if replace:
        session.execute(delete(ForecastLine).where(ForecastLine.version_id == version.id))
        session.flush()
    existing = {
        (line.account_id, line.period_id): line
        for line in session.scalars(
            select(ForecastLine).where(ForecastLine.version_id == version.id)
        )
    }
    for key, amount in parsed.items():
        line = existing.get(key)
        if amount is None:
            if line is not None:
                session.delete(line)
        elif line is not None:
            line.amount_minor = amount
        else:
            session.add(
                ForecastLine(
                    version_id=version.id,
                    account_id=key[0],
                    period_id=key[1],
                    amount_minor=amount,
                )
            )
    version.updated_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [version.company_id],
        "forecast_version",
        version.id,
        "lines_set",
        changed=len(parsed),
        replace=replace,
    )
    return version


# --- workflow ----------------------------------------------------------------------------------


def submit_forecast(session: Session, user_id: int, version_id: int) -> ForecastVersion:
    require_user(session, user_id)
    version = load_version(session, version_id)
    require_status(version, "draft", "forecast version")
    version.status = "submitted"
    version.submitted_by_user_id = user_id
    version.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, [version.company_id], "forecast_version", version.id, "submitted")
    return version


def _require_other_user(version: ForecastVersion, user_id: int, action: str) -> None:
    if version.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            f"A forecast version must be {action} by a different user from the preparer.",
            403,
        )


def approve_forecast(session: Session, user_id: int, version_id: int) -> ForecastVersion:
    require_user(session, user_id)
    version = load_version(session, version_id)
    require_status(version, "submitted", "forecast version")
    _require_other_user(version, user_id, "approved")
    version.status = "approved"
    version.approved_by_user_id = user_id
    version.approved_at = utc_now()
    session.flush()
    audit(session, user_id, [version.company_id], "forecast_version", version.id, "approved")
    return version


def reject_forecast(
    session: Session, user_id: int, version_id: int, reason: str
) -> ForecastVersion:
    require_user(session, user_id)
    version = load_version(session, version_id)
    require_status(version, "submitted", "forecast version")
    _require_other_user(version, user_id, "rejected")
    text = clean_reason(reason)
    version.status = "rejected"
    version.rejected_by_user_id = user_id
    version.rejected_at = utc_now()
    version.reject_reason = text
    session.flush()
    audit(
        session,
        user_id,
        [version.company_id],
        "forecast_version",
        version.id,
        "rejected",
        reason=text,
    )
    return version


def reopen_forecast(session: Session, user_id: int, version_id: int) -> ForecastVersion:
    require_user(session, user_id)
    version = load_version(session, version_id)
    require_status(version, "rejected", "forecast version")
    version.status = "draft"
    session.flush()
    audit(session, user_id, [version.company_id], "forecast_version", version.id, "reopened")
    return version


# --- reads -------------------------------------------------------------------------------------


def forecast_header(version: ForecastVersion, through_key: str | None = None) -> dict:
    return {
        "id": version.id,
        "company_id": version.company_id,
        "fiscal_year": version.fiscal_year,
        "code": version.code,
        "name": version.name,
        "status": version.status,
        "base_budget_id": version.base_budget_id,
        "copied_from_id": version.copied_from_id,
        "actuals_through": through_key,
        "prepared_by_user_id": version.prepared_by_user_id,
        "submitted_by_user_id": version.submitted_by_user_id,
        "approved_by_user_id": version.approved_by_user_id,
        "rejected_by_user_id": version.rejected_by_user_id,
        "reject_reason": version.reject_reason,
    }


def list_forecast_versions(
    session: Session, company_id: int, fiscal_year: int | None = None
) -> dict:
    stmt = select(ForecastVersion).where(ForecastVersion.company_id == company_id)
    if fiscal_year is not None:
        stmt = stmt.where(ForecastVersion.fiscal_year == fiscal_year)
    items = []
    for version in session.scalars(stmt.order_by(ForecastVersion.fiscal_year, ForecastVersion.id)):
        through = session.get(FinancialPeriod, version.actuals_through_period_id)
        items.append(forecast_header(version, period_key(through)))
    return {"items": items, "total": len(items)}


def latest_approved_forecast(
    session: Session, company_id: int, fiscal_year: int
) -> ForecastVersion | None:
    """The most recently approved forecast version of the company and year."""
    return session.scalars(
        select(ForecastVersion)
        .where(
            ForecastVersion.company_id == company_id,
            ForecastVersion.fiscal_year == fiscal_year,
            ForecastVersion.status == "approved",
        )
        .order_by(ForecastVersion.approved_at.desc(), ForecastVersion.id.desc())
    ).first()


def version_assumptions(session: Session, version_id: int) -> list[dict]:
    rows = session.execute(
        select(ForecastAssumption, FinancialPeriod)
        .join(FinancialPeriod, FinancialPeriod.id == ForecastAssumption.from_period_id)
        .where(ForecastAssumption.version_id == version_id)
        .order_by(ForecastAssumption.id)
    ).all()
    return [
        {
            "driver": a.driver,
            "value_pct": a.value_pct,
            "from_period": period_key(p),
            "note": a.note,
        }
        for a, p in rows
    ]


def outturn_amounts(
    session: Session, version: ForecastVersion
) -> dict[int, dict[int, tuple[int, str]]]:
    """{account_id: {period_id: (normal-side amount, 'actual' | 'forecast')}} for every period of
    the year in which the account has an actual or a forecast value. Actual months come from the
    ledger now; forecast months from the stored lines."""
    accounts = pl_accounts(session)
    periods = fiscal_periods(session, version.company_id, version.fiscal_year)
    through = next(p for p in periods if p.id == version.actuals_through_period_id)
    actual_ids = [p.id for p in periods if p.period_number <= through.period_number]
    out: dict[int, dict[int, tuple[int, str]]] = {}
    for account_id, period_id, debit, credit in session.execute(
        select(
            LedgerEntry.account_id,
            LedgerEntry.period_id,
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
            func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
        )
        .where(
            LedgerEntry.company_id == version.company_id,
            LedgerEntry.period_id.in_(actual_ids),
            LedgerEntry.account_id.in_(list(accounts)),
        )
        .group_by(LedgerEntry.account_id, LedgerEntry.period_id)
    ):
        sign = presentation_sign(accounts[account_id])
        out.setdefault(account_id, {})[period_id] = (sign * (credit - debit), ACTUAL)
    for line in session.scalars(select(ForecastLine).where(ForecastLine.version_id == version.id)):
        out.setdefault(line.account_id, {})[line.period_id] = (line.amount_minor, FORECAST)
    return out


def _variance_cell(outturn: int, budget: int, nature: str) -> dict:
    variance = outturn - budget
    pct = pct_text(variance, budget)
    return {
        "outturn_minor": outturn,
        "budget_minor": budget,
        "variance_minor": variance,
        "variance_pct": pct,
        "variance_pct_reason": None if pct is not None else "The budget is 0.",
        "status": favourable_text(variance, nature),
    }


def forecast_outturn(session: Session, version_id: int) -> dict:
    """The version with its outturn per account and month (live actuals + stored forecast), the
    full-year outturn against the base budget and the profit outturn against budget profit."""
    version = load_version(session, version_id)
    company = load_company(session, version.company_id)
    periods = fiscal_periods(session, version.company_id, version.fiscal_year)
    through = next(p for p in periods if p.id == version.actuals_through_period_id)
    accounts = pl_accounts(session)
    amounts = outturn_amounts(session, version)
    budget = budget_amounts(session, version.base_budget_id)
    budget_by_account: dict[int, int] = {}
    for (account_id, _period_id), amount in budget.items():
        budget_by_account[account_id] = budget_by_account.get(account_id, 0) + amount
    rows = []
    profit_outturn = 0
    profit_budget = 0
    actual_profit_to_date = 0
    for account_id, account in accounts.items():
        by_period = amounts.get(account_id, {})
        budget_total = budget_by_account.get(account_id, 0)
        if not by_period and budget_total == 0:
            continue
        months = []
        total = 0
        actual_to_date = 0
        for period in periods:
            amount = by_period.get(period.id, (0, None))[0]
            source = ACTUAL if period.period_number <= through.period_number else FORECAST
            months.append({"period": period_key(period), "amount_minor": amount, "source": source})
            total += amount
            if source == ACTUAL:
                actual_to_date += amount
        sign = presentation_sign(account)
        profit_outturn += sign * total
        profit_budget += sign * budget_total
        actual_profit_to_date += sign * actual_to_date
        rows.append(
            {
                "account_id": account.id,
                "account_code": account.code,
                "account_name": account.name,
                "account_type": account.account_type,
                "nature": nature_of(account),
                "months": months,
                "actual_to_date_minor": actual_to_date,
                "forecast_remaining_minor": total - actual_to_date,
                **_variance_cell(total, budget_total, nature_of(account)),
            }
        )
    return {
        "version": forecast_header(version, period_key(through)),
        "currency_code": company.functional_currency_code,
        "months": [
            {
                "period": period_key(p),
                "source": ACTUAL if p.period_number <= through.period_number else FORECAST,
            }
            for p in periods
        ],
        "accounts": rows,
        "profit": {
            **_variance_cell(profit_outturn, profit_budget, "income"),
            "actual_to_date_minor": actual_profit_to_date,
        },
        "assumptions": version_assumptions(session, version.id),
        "sign_convention": (
            "Account rows: normal-side amounts (income and costs positive); variance = outturn - "
            "budget. Profit: presentation signs (income +, costs -); positive is favourable."
        ),
        "notes": [OUTTURN_NOTE],
    }
