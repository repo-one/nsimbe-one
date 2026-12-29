"""Cash flow statement, indirect method (Day 8, plan `CF-INDIRECT`). Read-only; per company in its
functional currency; computed from `ledger_entries` when asked.

`generate_cash_flow(session, company_id, date_from, date_to, *, show_zero=False)`: the period must
lie within one financial year (422 `range_crosses_financial_year`); opening cash is the balance the
day before `date_from`. `amount_minor` is the period and `comparatives["ytd"]` the financial year
start to `date_to`. Every non-cash balance-sheet account has a `cash_flow_role` (on BS-STD); its
line = minus the movement of its net debit balance (so an increase in an asset is an outflow, an
increase in a liability an inflow). Working-capital lines use GBP carrying amounts; only the
revaluation of cash itself (entries on cash accounts from `fx_revaluation` journals) is separated:
`less_unrealised_fx_cash` (operating) and `fx_effect_cash`. Identity: opening cash + net increase =
the ledger's cash at the end date; any difference is an "Unclassified movement" line and fails the
integrity block (an account with no role, a movement on retained earnings, an unmapped account).

Stated simplifications (plan): disposals are not modelled; realised FX on conversions between
bank accounts stays in operating cash flow; intercompany and suspense are operating.
"""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.engines.reporting.definitions import (
    BS_DEFINITION,
    BS_TYPES,
    CASH_ROLE,
    CF_DEFINITION,
    PL_DEFINITION,
    RETAINED_EARNINGS_ROLE,
    AccountInfo,
    Definition,
    UnmappedAccount,
    load_definition,
)
from app.engines.reporting.integrity import (
    IntegrityCheck,
    agreement_check,
    build_integrity,
    ledger_balanced,
    ledger_profit,
)
from app.engines.reporting.statements import (
    Computed,
    Contribution,
    Statement,
    build_lines,
    chart_by_type,
    compute_pl,
    evaluate,
    get_company,
    net_debit,
    require_range,
    sums_by_account,
    unmapped_check,
    unmapped_nonzero,
)

REVALUATION_SOURCE = "fx_revaluation"


def compute_cf(
    session: Session,
    company_id: int,
    cf: Definition,
    bs: Definition,
    pl: Definition,
    start: date,
    end: date,
) -> Computed:
    day_before = start - timedelta(days=1)
    opening = sums_by_account(session, company_id, None, day_before)
    closing = sums_by_account(session, company_id, None, end)
    revaluation = sums_by_account(session, company_id, start, end, source=REVALUATION_SOURCE)
    line_codes = {line.code for line in cf.lines if line.line_type == "group"}

    contributions: dict[str, list[Contribution]] = {}
    cash: list[AccountInfo] = []
    covered: set[int] = set()
    uncovered: list[Contribution] = []
    for line in bs.lines:
        for item in line.accounts:
            account = item.account
            covered.add(account.id)
            open_net = net_debit(opening, account.id)
            close_net = net_debit(closing, account.id)
            if item.cash_flow_role == CASH_ROLE:
                cash.append(account)
            elif item.cash_flow_role in line_codes:
                contributions.setdefault(item.cash_flow_role, []).append(
                    Contribution(account, open_net - close_net, start, end, open_net, close_net)
                )
            else:  # retained earnings or no recognised role: no line (shows as unclassified)
                uncovered.append(
                    Contribution(account, open_net - close_net, start, end, open_net, close_net)
                )
    for account in chart_by_type(session, BS_TYPES):
        if account.id not in covered:
            open_net, close_net = net_debit(opening, account.id), net_debit(closing, account.id)
            uncovered.append(
                Contribution(account, open_net - close_net, start, end, open_net, close_net)
            )

    profit = compute_pl(session, company_id, pl, start, end)
    contributions["profit_for_period"] = [
        c
        for line in pl.lines
        if line.line_type != "subtotal"
        for c in profit.contributions.get(line.code, ())
    ]
    uncovered.extend(
        Contribution(
            AccountInfo(item.account_id, item.code, item.name, item.account_type),
            item.amount_minor,
            start,
            end,
        )
        for item in profit.unmapped
    )

    revalued = {a.id: net_debit(revaluation, a.id) for a in cash}
    fx_total = sum(revalued.values())
    contributions["less_unrealised_fx_cash"] = [
        Contribution(a, -revalued[a.id], start, end, source=REVALUATION_SOURCE)
        for a in cash
        if revalued[a.id]
    ]
    contributions["fx_effect_cash"] = [
        Contribution(a, revalued[a.id], start, end, source=REVALUATION_SOURCE, sign=1)
        for a in cash
        if revalued[a.id]
    ]
    open_cash = sum(net_debit(opening, a.id) for a in cash)
    close_cash = sum(net_debit(closing, a.id) for a in cash)
    contributions["cash_opening"] = [
        Contribution(
            a,
            net_debit(opening, a.id),
            None,
            day_before,
            net_debit(opening, a.id),
            net_debit(opening, a.id),
            sign=1,
        )
        for a in cash
    ]
    contributions["cash_closing"] = [
        Contribution(
            a,
            net_debit(closing, a.id),
            None,
            end,
            net_debit(closing, a.id),
            net_debit(closing, a.id),
            sign=1,
        )
        for a in cash
    ]
    fixed = {
        "profit_for_period": profit.values["profit_for_period"],
        "less_unrealised_fx_cash": -fx_total,
        "fx_effect_cash": fx_total,
        "cash_opening": open_cash,
        "cash_closing": close_cash,
        "unclassified_movement": 0,
    }
    explained = evaluate(cf, contributions, fixed)["net_increase_cash"]
    fixed["unclassified_movement"] = (close_cash - open_cash) - explained
    contributions["unclassified_movement"] = [c for c in uncovered if c.amount_minor]
    values = evaluate(cf, contributions, fixed)

    unmapped = [
        UnmappedAccount(
            c.account.code,
            c.account.name,
            c.account.account_type,
            c.amount_minor,
            c.account.id,
        )
        for c in uncovered
        if _is_unmapped(c, bs)
    ]
    return Computed(values, contributions, unmapped)


def _is_unmapped(contribution: Contribution, bs: Definition) -> bool:
    """An uncovered account is "unmapped" unless it carries the retained-earnings role."""
    for line in bs.lines:
        for item in line.accounts:
            if item.account.code == contribution.account.code:
                return item.cash_flow_role != RETAINED_EARNINGS_ROLE
    return True


def generate_cash_flow(
    session: Session,
    company_id: int,
    date_from: date,
    date_to: date,
    *,
    show_zero: bool = False,
) -> Statement:
    company = get_company(session, company_id)
    fy_start, _ = require_range(company, date_from, date_to)
    cf = load_definition(session, CF_DEFINITION)
    bs = load_definition(session, BS_DEFINITION)
    pl = load_definition(session, PL_DEFINITION)
    main = compute_cf(session, company_id, cf, bs, pl, date_from, date_to)
    ytd = (
        main
        if date_from == fy_start
        else compute_cf(session, company_id, cf, bs, pl, fy_start, date_to)
    )
    unmapped = unmapped_nonzero(main, ytd)
    unclassified = main.values["unclassified_movement"]
    integrity = build_integrity(
        [
            ledger_balanced(session, company_id, date_to),
            unmapped_check(unmapped),
            IntegrityCheck(
                "cash_reconciled",
                unclassified == 0,
                "Opening cash plus the net increase equals the ledger's cash."
                if unclassified == 0
                else f"Unclassified movement of {unclassified} (minor units) between opening "
                "cash plus the net increase and the ledger's cash.",
            ),
            agreement_check(
                "profit_agrees",
                "Profit for the period and the ledger's income and cost accounts",
                main.values["profit_for_period"],
                ledger_profit(session, company_id, date_from, date_to),
            ),
        ],
        unmapped,
    )
    return Statement(
        company_id=company_id,
        company_code=company.code,
        currency_code=company.functional_currency_code,
        statement="cf",
        definition_code=cf.code,
        date_from=date_from,
        date_to=date_to,
        lines=build_lines(cf, main, {"ytd": ytd}, show_zero),
        integrity=integrity,
        comparative_ranges={"ytd": (fy_start, date_to)},
    )
