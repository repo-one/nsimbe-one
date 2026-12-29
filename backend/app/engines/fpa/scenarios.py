"""What-if scenarios on a forecast version (Day 8 AC8). "What-if scenario — not a forecast of
record": a scenario is never posted, never approved and never stored as figures.

A scenario = a base forecast version + driver assumptions (`revenue_pct`, `cost_of_sales_pct`,
`payroll_pct`, `overheads_pct`; each a signed percentage with exactly 2 decimals, e.g. `5.00`,
`-2.50`, applied FROM a chosen month). `scenario_result` computes the result live: for every
account and every FORECAST month of the base version from the driver's start month onward,
scenario amount = HALF_UP(base amount x (100 + pct) / 100), rounded once per account and month.
Actual months (read from the ledger) are never changed; a driver that starts inside the actual
months applies from the first forecast month. The result sits beside the base with the profit
impact (scenario profit less base profit, presentation signs: income +, costs -).

Drivers map to accounts by type: `revenue_pct` = income accounts; `cost_of_sales_pct` = cost of
sales accounts; `payroll_pct` = the payroll accounts (the labour category of Day 6's project
categories: 6000, 6010, 6020, 6100, 6110); `overheads_pct` = every other expense account. Finance
accounts (FX) have no driver and are unchanged.

`create_version_from_scenario` makes a new DRAFT forecast version (copy of the base with the
scenario's forecast-month amounts and the assumptions recorded on it), which then follows the normal
submit / approve (approver != preparer) workflow. Every workflow call writes `audit_logs`
(`forecast_scenario.*`, `forecast_version.created_from_scenario`). Nothing posts a journal.
"""

from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.engines.fpa._common import (
    audit,
    err,
    fiscal_periods,
    load_company,
    nature_of,
    period_by_key,
    period_key,
    pl_accounts,
    presentation_sign,
    signed_pct_text,
)
from app.engines.fpa.forecasts import (
    ACTUAL,
    FORECAST,
    copy_forecast_version,
    forecast_header,
    load_version,
    outturn_amounts,
)
from app.engines.projects.categories import CATEGORY_ACCOUNT_CODES, LABOUR
from app.engines.treasury._common import next_sequence, require_user
from app.models import (
    ChartOfAccount,
    FinancialPeriod,
    ForecastAssumption,
    ForecastLine,
    ForecastScenario,
    ForecastVersion,
)
from app.models.fpa import SCENARIO_DRIVERS

SCENARIO_LABEL = "What-if scenario — not a forecast of record"
PAYROLL_CODES = CATEGORY_ACCOUNT_CODES[LABOUR]
MAX_ASSUMPTION_NOTE = 300


def driver_of(account: ChartOfAccount) -> str | None:
    """The scenario driver that moves an account, or None (finance accounts)."""
    if account.account_type == "income":
        return "revenue_pct"
    if account.account_type == "cost_of_sales":
        return "cost_of_sales_pct"
    if account.account_type == "expense":
        return "payroll_pct" if account.code in PAYROLL_CODES else "overheads_pct"
    return None


def load_scenario(session: Session, scenario_id: object) -> ForecastScenario:
    scenario = None
    if isinstance(scenario_id, int) and not isinstance(scenario_id, bool):
        scenario = session.get(ForecastScenario, scenario_id)
    if scenario is None:
        raise err("not_found", "Scenario not found.", 404)
    return scenario


def create_scenario(
    session: Session,
    user_id: int,
    company_id: int,
    base_version_id: int,
    name: str,
    *,
    code: str | None = None,
) -> ForecastScenario:
    require_user(session, user_id)
    company = load_company(session, company_id)
    base = load_version(session, base_version_id)
    if base.company_id != company.id:
        raise err("not_found", "Forecast version not found.", 404)
    clean = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(clean) <= 150:
        raise err("validation_error", "The scenario name must have 1 to 150 characters.")
    if code is None:
        code = next_sequence(session, ForecastScenario.code, f"SCN-{company.code}-", 2)
    else:
        code = code.strip() if isinstance(code, str) else ""
        if not 1 <= len(code) <= 30:
            raise err("validation_error", "The scenario code must have 1 to 30 characters.")
        if session.scalars(
            select(ForecastScenario.id).where(
                ForecastScenario.company_id == company.id, ForecastScenario.code == code
            )
        ).first():
            raise err("duplicate_code", f"Scenario code {code} already exists.", 409)
    scenario = ForecastScenario(
        company_id=company.id,
        base_version_id=base.id,
        code=code,
        name=clean,
        created_by_user_id=user_id,
    )
    session.add(scenario)
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "forecast_scenario",
        scenario.id,
        "created",
        code=scenario.code,
        base_version_id=base.id,
    )
    return scenario


def set_scenario_assumptions(
    session: Session, user_id: int, scenario_id: int, assumptions: Iterable[Mapping]
) -> ForecastScenario:
    """Replace the scenario's assumptions: `{driver, value_pct, from_period 'YYYY-MM', note?}`,
    at most one per driver."""
    require_user(session, user_id)
    scenario = load_scenario(session, scenario_id)
    base = load_version(session, scenario.base_version_id)
    periods = fiscal_periods(session, base.company_id, base.fiscal_year)
    parsed = []
    seen: set[str] = set()
    for index, item in enumerate(list(assumptions), start=1):
        if not isinstance(item, Mapping):
            raise err("validation_error", f"Assumption {index} must be an object.")
        driver = item.get("driver")
        if driver not in SCENARIO_DRIVERS:
            raise err(
                "invalid_driver",
                f"Assumption {index}: driver must be one of {', '.join(SCENARIO_DRIVERS)}.",
            )
        if driver in seen:
            raise err("duplicate_driver", f"Assumption {index}: {driver} appears twice.")
        seen.add(driver)
        value = signed_pct_text(item.get("value_pct"), f"Assumption {index} value_pct")
        period = period_by_key(periods, item.get("from_period"))
        if period is None:
            raise err(
                "period_not_in_year",
                f"Assumption {index}: from_period must be a month (YYYY-MM) of year "
                f"{base.fiscal_year}.",
            )
        note = item.get("note")
        if note is not None:
            if not isinstance(note, str) or len(note.strip()) > MAX_ASSUMPTION_NOTE:
                raise err(
                    "validation_error",
                    f"Assumption {index}: note must be text of up to {MAX_ASSUMPTION_NOTE} "
                    "characters.",
                )
            note = note.strip() or None
        parsed.append((driver, value, period.id, note))
    session.execute(delete(ForecastAssumption).where(ForecastAssumption.scenario_id == scenario.id))
    session.flush()
    for driver, value, period_id, note in parsed:
        session.add(
            ForecastAssumption(
                scenario_id=scenario.id,
                driver=driver,
                value_pct=value,
                from_period_id=period_id,
                note=note,
            )
        )
    session.flush()
    audit(
        session,
        user_id,
        [scenario.company_id],
        "forecast_scenario",
        scenario.id,
        "assumptions_set",
        drivers=sorted(seen),
    )
    return scenario


def _assumptions(session: Session, scenario_id: int) -> list[dict]:
    rows = session.execute(
        select(ForecastAssumption, FinancialPeriod)
        .join(FinancialPeriod, FinancialPeriod.id == ForecastAssumption.from_period_id)
        .where(ForecastAssumption.scenario_id == scenario_id)
        .order_by(ForecastAssumption.id)
    ).all()
    return [
        {
            "driver": a.driver,
            "value_pct": a.value_pct,
            "from_period": period_key(p),
            "from_period_number": p.period_number,
            "note": a.note,
        }
        for a, p in rows
    ]


def _scaled(amount: int, pct: str) -> int:
    value = Decimal(amount) * (Decimal(100) + Decimal(pct)) / Decimal(100)
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _compute(session: Session, scenario: ForecastScenario):
    """(base version, periods, through, accounts, base amounts, scenario amounts, assumptions)
    with amounts as {account_id: {period_id: normal-side amount}} for all 12 months."""
    base = load_version(session, scenario.base_version_id)
    periods = fiscal_periods(session, base.company_id, base.fiscal_year)
    through = next(p for p in periods if p.id == base.actuals_through_period_id)
    accounts = pl_accounts(session)
    assumptions = _assumptions(session, scenario.id)
    by_driver = {a["driver"]: a for a in assumptions}
    raw = outturn_amounts(session, base)
    base_amounts: dict[int, dict[int, int]] = {}
    scenario_amounts: dict[int, dict[int, int]] = {}
    for account_id, by_period in raw.items():
        driver = driver_of(accounts[account_id])
        assumption = by_driver.get(driver) if driver else None
        base_amounts[account_id] = {}
        scenario_amounts[account_id] = {}
        for period in periods:
            if period.id not in by_period:
                continue
            amount, source = by_period[period.id]
            base_amounts[account_id][period.id] = amount
            if (
                assumption is not None
                and source == FORECAST
                and period.period_number >= assumption["from_period_number"]
            ):
                scenario_amounts[account_id][period.id] = _scaled(amount, assumption["value_pct"])
            else:
                scenario_amounts[account_id][period.id] = amount
    return base, periods, through, accounts, base_amounts, scenario_amounts, assumptions


def scenario_result(session: Session, scenario_id: int) -> dict:
    """The live result beside the base: per account and month (base and scenario), totals by
    driver group and the profit impact by month and for the year. Never stored, never posted."""
    scenario = load_scenario(session, scenario_id)
    company = load_company(session, scenario.company_id)
    base, periods, through, accounts, base_amts, scen_amts, assumptions = _compute(
        session, scenario
    )
    rows = []
    base_profit = {p.id: 0 for p in periods}
    scen_profit = {p.id: 0 for p in periods}
    groups: dict[str, dict] = {}
    for account_id, account in accounts.items():
        if account_id not in base_amts:
            continue
        sign = presentation_sign(account)
        driver = driver_of(account)
        base_months = [base_amts[account_id].get(p.id, 0) for p in periods]
        scen_months = [scen_amts[account_id].get(p.id, 0) for p in periods]
        for p, b, s in zip(periods, base_months, scen_months, strict=True):
            base_profit[p.id] += sign * b
            scen_profit[p.id] += sign * s
        group = groups.setdefault(
            driver or "no_driver", {"base_minor": 0, "scenario_minor": 0, "impact_minor": 0}
        )
        group["base_minor"] += sum(base_months)
        group["scenario_minor"] += sum(scen_months)
        group["impact_minor"] += sign * (sum(scen_months) - sum(base_months))
        rows.append(
            {
                "account_code": account.code,
                "account_name": account.name,
                "account_type": account.account_type,
                "nature": nature_of(account),
                "driver": driver,
                "base_months_minor": base_months,
                "scenario_months_minor": scen_months,
                "base_total_minor": sum(base_months),
                "scenario_total_minor": sum(scen_months),
                "difference_minor": sum(scen_months) - sum(base_months),
            }
        )
    by_month = [
        {
            "period": period_key(p),
            "source": ACTUAL if p.period_number <= through.period_number else FORECAST,
            "base_profit_minor": base_profit[p.id],
            "scenario_profit_minor": scen_profit[p.id],
            "profit_impact_minor": scen_profit[p.id] - base_profit[p.id],
        }
        for p in periods
    ]
    return {
        "label": SCENARIO_LABEL,
        "scenario": {
            "id": scenario.id,
            "company_id": scenario.company_id,
            "code": scenario.code,
            "name": scenario.name,
            "base_version_id": scenario.base_version_id,
            "created_by_user_id": scenario.created_by_user_id,
        },
        "base_version": forecast_header(base, period_key(through)),
        "currency_code": company.functional_currency_code,
        "assumptions": [
            {k: v for k, v in a.items() if k != "from_period_number"} for a in assumptions
        ],
        "months": [
            {
                "period": period_key(p),
                "source": ACTUAL if p.period_number <= through.period_number else FORECAST,
            }
            for p in periods
        ],
        "accounts": rows,
        "by_driver": groups,
        "profit": {
            "base_minor": sum(base_profit.values()),
            "scenario_minor": sum(scen_profit.values()),
            "impact_minor": sum(scen_profit.values()) - sum(base_profit.values()),
            "by_month": by_month,
        },
        "notes": [
            "Computed live; each account and month is rounded half-up once. Nothing is posted or "
            "stored as a figure.",
            "Actual months come from the ledger and are never changed by a driver.",
            "Profit uses presentation signs (income +, costs -).",
        ],
    }


def create_version_from_scenario(
    session: Session, user_id: int, scenario_id: int, name: str, *, code: str | None = None
) -> ForecastVersion:
    """A new DRAFT forecast version holding the scenario's forecast-month amounts."""
    require_user(session, user_id)
    scenario = load_scenario(session, scenario_id)
    base, periods, through, _accounts, _base_amts, scen_amts, assumptions = _compute(
        session, scenario
    )
    version = copy_forecast_version(session, user_id, base.id, name, code=code)
    later = {p.id for p in periods if p.period_number > through.period_number}
    lines = {
        (line.account_id, line.period_id): line
        for line in session.scalars(
            select(ForecastLine).where(ForecastLine.version_id == version.id)
        )
    }
    for (account_id, period_id), line in lines.items():
        line.amount_minor = scen_amts.get(account_id, {}).get(period_id, line.amount_minor)
    for account_id, by_period in scen_amts.items():
        for period_id, amount in by_period.items():
            if period_id in later and (account_id, period_id) not in lines and amount != 0:
                session.add(
                    ForecastLine(
                        version_id=version.id,
                        account_id=account_id,
                        period_id=period_id,
                        amount_minor=amount,
                    )
                )
    for assumption in assumptions:
        period = next(p for p in periods if period_key(p) == assumption["from_period"])
        session.add(
            ForecastAssumption(
                version_id=version.id,
                driver=assumption["driver"],
                value_pct=assumption["value_pct"],
                from_period_id=period.id,
                note=assumption["note"],
            )
        )
    session.flush()
    audit(
        session,
        user_id,
        [scenario.company_id],
        "forecast_version",
        version.id,
        "created_from_scenario",
        scenario_id=scenario.id,
        scenario_code=scenario.code,
        base_version_id=base.id,
    )
    return version


def list_scenarios(session: Session, company_id: int) -> dict:
    items = [
        {
            "id": s.id,
            "company_id": s.company_id,
            "code": s.code,
            "name": s.name,
            "base_version_id": s.base_version_id,
            "created_by_user_id": s.created_by_user_id,
            "label": SCENARIO_LABEL,
        }
        for s in session.scalars(
            select(ForecastScenario)
            .where(ForecastScenario.company_id == company_id)
            .order_by(ForecastScenario.id)
        )
    ]
    return {"items": items, "total": len(items)}


__all__ = [
    "SCENARIO_LABEL",
    "create_scenario",
    "create_version_from_scenario",
    "driver_of",
    "list_scenarios",
    "scenario_result",
    "set_scenario_assumptions",
]
