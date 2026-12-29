"""Trial balance (with opening, period and closing columns), profit and loss and balance sheet
(Day 8, plan "Engines"). Read-only, per company in its functional currency (no translation: Q3),
computed from `ledger_entries` when asked (D4). The caller owns the session and the transaction.

Presentation signs (minor units, integers): profit and loss income +, costs -, FX net gain +;
balance sheet assets +, liabilities -, equity +. A statement line is
`StatementLine(code, label, amount_minor, line_type, drillable, comparatives)`.

- `generate_profit_and_loss(session, company_id, date_from, date_to, *, show_zero=False)`: the
  period must lie within one financial year (422 `range_crosses_financial_year`). `amount_minor`
  is the period; `comparatives["ytd"]` is the financial year start to `date_to`.
- `generate_balance_sheet(session, company_id, as_at, *, compare=False, show_zero=False)`:
  `retained_earnings_bf` = 3100 plus every P&L account entry dated before the financial year
  start; `profit_for_period` = P&L from the year start to `as_at`; `comparatives["prior_month_end"]`
  when `compare`. `notes["retention_due_after_more_than_one_year_minor"]` is Day 6's
  `retention_schedule_for_company` output, not recomputed.
- `generate_trial_balance_columns(session, company_id, date_from, date_to, *, include_zero=False)`.

An account the definition does not cover is never dropped: an "Unmapped accounts" line carries it
(outside every subtotal) and the integrity block fails.
"""

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger import queries
from app.engines.projects.retention import retention_schedule_for_company
from app.engines.reporting.definitions import (
    BS_DEFINITION,
    BS_TYPES,
    CASH_ROLE,
    PL_DEFINITION,
    PL_TYPES,
    AccountInfo,
    Definition,
    UnmappedAccount,
    account_info,
    load_definition,
)
from app.engines.reporting.integrity import (
    Integrity,
    IntegrityCheck,
    agreement_check,
    build_integrity,
    ledger_balanced,
    ledger_profit,
)
from app.models import BankAccount, ChartOfAccount, Company, JournalHeader, LedgerEntry

UNMAPPED_CODE = "unmapped_accounts"
UNMAPPED_LABEL = "Unmapped accounts"

POLICIES = (
    "Management information - unaudited; VAT, CIS and corporation tax are out of scope.",
    "Prepared per company in its functional currency from posted ledger entries; nothing is "
    "translated or eliminated (no group consolidation).",
    "Foreign exchange gains and losses are shown below operating profit; LCT site costs, site pay "
    "and depreciation are in overheads, not cost of sales.",
)


@dataclass(frozen=True)
class StatementLine:
    code: str
    label: str
    amount_minor: int
    line_type: str
    drillable: bool
    comparatives: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Statement:
    company_id: int
    company_code: str
    currency_code: str
    statement: str  # 'pl' | 'bs' | 'cf'
    definition_code: str
    date_from: date | None  # None on a balance sheet (cumulative)
    date_to: date  # the period end, or the as-at date
    lines: list[StatementLine]
    integrity: Integrity
    policies: tuple[str, ...] = POLICIES
    notes: dict[str, int | str] = field(default_factory=dict)
    comparative_ranges: dict[str, tuple[date | None, date]] = field(default_factory=dict)

    @property
    def as_at(self) -> date:
        return self.date_to

    def line(self, code: str) -> StatementLine | None:
        return next((line for line in self.lines if line.code == code), None)


@dataclass(frozen=True)
class Contribution:
    """One account's share of a statement line, with the range its ledger entries are read over
    (`date_from` None = from the beginning); cash-flow contributions also carry the account's
    opening and closing balances (net debit). `sign` says how the ledger gives the amount:
    `amount_minor == sign * (sum of debits - credits)` of the account's entries in the range
    (limited to journals of `source` when set): +1 for balance-sheet assets and liabilities and
    for cash, -1 for income, costs, FX, equity and every cash-flow movement."""

    account: AccountInfo
    amount_minor: int
    date_from: date | None
    date_to: date
    opening_minor: int | None = None
    closing_minor: int | None = None
    source: str | None = None
    sign: int = -1


@dataclass
class Computed:
    """One column of a statement: every line value, each line's contributions, and the accounts
    the definition does not cover (with their amounts)."""

    values: dict[str, int]
    contributions: dict[str, list[Contribution]]
    unmapped: list[UnmappedAccount] = field(default_factory=list)


# --- ledger reads ---------------------------------------------------------------------------


def get_company(session: Session, company_id: int) -> Company:
    company = session.get(Company, company_id)
    if company is None:
        raise DocumentError("not_found", "Company not found.", 404)
    return company


def financial_year_bounds(company: Company, on: date) -> tuple[date, date]:
    """Start and end of the company's financial year that contains `on`."""
    start_month = company.fiscal_year_start_month
    year = on.year if on.month >= start_month else on.year - 1
    start = date(year, start_month, 1)
    end_index = start_month - 1 + 11
    end_year, end_month = year + end_index // 12, end_index % 12 + 1
    return start, date(end_year, end_month, monthrange(end_year, end_month)[1])


def require_range(company: Company, date_from: date, date_to: date) -> tuple[date, date]:
    """Validate a statement range and return its financial year (start, end)."""
    if date_from > date_to:
        raise DocumentError("validation_error", "date_from must not be after date_to.", 422)
    year = financial_year_bounds(company, date_from)
    if financial_year_bounds(company, date_to) != year:
        raise DocumentError(
            "range_crosses_financial_year",
            "A statement period must lie within one financial year.",
            422,
            {
                "financial_year_start": year[0].isoformat(),
                "financial_year_end": year[1].isoformat(),
            },
        )
    return year


def sums_by_account(
    session: Session,
    company_id: int,
    date_from: date | None,
    date_to: date,
    *,
    source: str | None = None,
) -> dict[int, tuple[int, int]]:
    """account id -> (debits, credits) of the company's ledger entries in the range."""
    query = (
        select(
            LedgerEntry.account_id,
            func.sum(LedgerEntry.debit_minor),
            func.sum(LedgerEntry.credit_minor),
        )
        .where(LedgerEntry.company_id == company_id, LedgerEntry.gl_date <= date_to)
        .group_by(LedgerEntry.account_id)
    )
    if date_from is not None:
        query = query.where(LedgerEntry.gl_date >= date_from)
    if source is not None:
        query = query.join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id).where(
            JournalHeader.source == source
        )
    return {account: (int(d), int(c)) for account, d, c in session.execute(query)}


def net_debit(sums: dict[int, tuple[int, int]], account_id: int) -> int:
    debit, credit = sums.get(account_id, (0, 0))
    return debit - credit


def present(account_type: str, debit: int, credit: int) -> int:
    """Presentation sign: assets and liabilities debit - credit (liabilities come out negative),
    equity and every profit and loss type credit - debit (income, FX gain +; costs -)."""
    if account_type in ("asset", "liability"):
        return debit - credit
    return credit - debit


def chart_by_type(session: Session, types: tuple[str, ...]) -> list[AccountInfo]:
    return [
        account_info(a)
        for a in session.scalars(
            select(ChartOfAccount)
            .where(ChartOfAccount.account_type.in_(types))
            .order_by(ChartOfAccount.code)
        )
    ]


# --- shared evaluation -----------------------------------------------------------------------


def evaluate(
    definition: Definition,
    contributions: dict[str, list[Contribution]],
    fixed: dict[str, int],
) -> dict[str, int]:
    """Line values in definition order: accounts/group = sum of contributions; fixed = `fixed`
    (else the sum of its contributions, else 0); subtotal = sum of its components."""
    values: dict[str, int] = {}
    for line in definition.lines:
        own = sum(c.amount_minor for c in contributions.get(line.code, ()))
        if line.line_type == "subtotal":
            values[line.code] = sum(values.get(code, 0) for code in line.components)
        elif line.line_type == "fixed":
            values[line.code] = fixed.get(line.code, own)
        else:
            values[line.code] = own
    return values


def line_visible(line_code: str, always_show: bool, amounts: list[int], show_zero: bool) -> bool:
    return always_show or show_zero or any(amount != 0 for amount in amounts)


def build_lines(
    definition: Definition,
    main: Computed,
    comparatives: dict[str, Computed],
    show_zero: bool,
) -> list[StatementLine]:
    lines: list[StatementLine] = []
    for line in definition.lines:
        amounts = [main.values[line.code]] + [c.values[line.code] for c in comparatives.values()]
        if not line_visible(line.code, line.always_show, amounts, show_zero):
            continue
        lines.append(
            StatementLine(
                code=line.code,
                label=line.label,
                amount_minor=main.values[line.code],
                line_type=line.line_type,
                drillable=line.code != "tax",
                comparatives={name: c.values[line.code] for name, c in comparatives.items()},
            )
        )
    columns = [main, *comparatives.values()]
    if any(item.amount_minor != 0 for column in columns for item in column.unmapped):
        lines.append(
            StatementLine(
                code=UNMAPPED_CODE,
                label=UNMAPPED_LABEL,
                amount_minor=sum(i.amount_minor for i in main.unmapped),
                line_type="fixed",
                drillable=True,
                comparatives={
                    name: sum(i.amount_minor for i in c.unmapped)
                    for name, c in comparatives.items()
                },
            )
        )
    return lines


def unmapped_nonzero(*columns: Computed) -> list[UnmappedAccount]:
    """Unmapped accounts with an amount in any column (largest column amount kept)."""
    found: dict[str, UnmappedAccount] = {}
    for column in columns:
        for item in column.unmapped:
            if item.amount_minor == 0:
                continue
            seen = found.get(item.code)
            if seen is None or abs(item.amount_minor) > abs(seen.amount_minor):
                found[item.code] = item
    return sorted(found.values(), key=lambda a: a.code)


def unmapped_check(unmapped: list[UnmappedAccount]) -> IntegrityCheck:
    if not unmapped:
        return IntegrityCheck("no_unmapped_accounts", True, "Every account is mapped to a line.")
    return IntegrityCheck(
        "no_unmapped_accounts",
        False,
        "Unmapped accounts with balances: " + ", ".join(a.code for a in unmapped) + ".",
    )


# --- profit and loss -------------------------------------------------------------------------


def compute_pl(
    session: Session, company_id: int, definition: Definition, start: date, end: date
) -> Computed:
    sums = sums_by_account(session, company_id, start, end)
    contributions: dict[str, list[Contribution]] = {}
    mapped: set[int] = set()
    for line in definition.lines:
        for item in line.accounts:
            mapped.add(item.account.id)
            if item.account.id in sums:
                debit, credit = sums[item.account.id]
                contributions.setdefault(line.code, []).append(
                    Contribution(item.account, credit - debit, start, end)
                )
    unmapped = [
        UnmappedAccount(a.code, a.name, a.account_type, present(a.account_type, *sums[a.id]), a.id)
        for a in chart_by_type(session, PL_TYPES)
        if a.id not in mapped and a.id in sums
    ]
    values = evaluate(definition, contributions, {"tax": 0})
    return Computed(values, contributions, unmapped)


def generate_profit_and_loss(
    session: Session,
    company_id: int,
    date_from: date,
    date_to: date,
    *,
    show_zero: bool = False,
) -> Statement:
    company = get_company(session, company_id)
    fy_start, _ = require_range(company, date_from, date_to)
    definition = load_definition(session, PL_DEFINITION)
    main = compute_pl(session, company_id, definition, date_from, date_to)
    ytd = (
        main
        if date_from == fy_start
        else compute_pl(session, company_id, definition, fy_start, date_to)
    )
    comparatives = {"ytd": ytd}
    unmapped = unmapped_nonzero(main, ytd)
    integrity = build_integrity(
        [
            ledger_balanced(session, company_id, date_to),
            unmapped_check(unmapped),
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
        statement="pl",
        definition_code=definition.code,
        date_from=date_from,
        date_to=date_to,
        lines=build_lines(definition, main, comparatives, show_zero),
        integrity=integrity,
        comparative_ranges={"ytd": (fy_start, date_to)},
    )


# --- balance sheet ---------------------------------------------------------------------------


def prior_month_end(as_at: date) -> date:
    return as_at.replace(day=1) - timedelta(days=1)


def compute_bs(
    session: Session,
    company_id: int,
    definition: Definition,
    pl_definition: Definition,
    as_at: date,
    fy_start: date,
) -> Computed:
    sums = sums_by_account(session, company_id, None, as_at)
    contributions: dict[str, list[Contribution]] = {}
    mapped: set[int] = set()
    for line in definition.lines:
        for item in line.accounts:
            mapped.add(item.account.id)
            if item.account.id in sums:
                debit, credit = sums[item.account.id]
                amount = present(item.account.account_type, debit, credit)
                contributions.setdefault(line.code, []).append(
                    Contribution(
                        item.account,
                        amount,
                        None,
                        as_at,
                        sign=1 if item.account.account_type in ("asset", "liability") else -1,
                    )
                )
    # Retained earnings brought forward also holds every profit and loss entry before the year.
    before = fy_start - timedelta(days=1)
    pl_before = sums_by_account(session, company_id, None, before)
    for line in pl_definition.lines:
        for item in line.accounts:
            if item.account.id in pl_before:
                debit, credit = pl_before[item.account.id]
                contributions.setdefault("retained_earnings_bf", []).append(
                    Contribution(item.account, credit - debit, None, before)
                )
    pl = compute_pl(session, company_id, pl_definition, fy_start, as_at)
    contributions["profit_for_period"] = [
        c
        for line in pl_definition.lines
        if line.line_type != "subtotal"
        for c in pl.contributions.get(line.code, ())
    ]
    unmapped = [
        UnmappedAccount(a.code, a.name, a.account_type, present(a.account_type, *sums[a.id]), a.id)
        for a in chart_by_type(session, BS_TYPES)
        if a.id not in mapped and a.id in sums
    ]
    values = evaluate(
        definition, contributions, {"profit_for_period": pl.values["profit_for_period"]}
    )
    # A profit and loss account the P&L does not map is missing from the profit and from retained
    # earnings brought forward; its whole effect on equity (every entry to the as-at date, so the
    # entries before the year start too) is shown here and named by the integrity block.
    pl_mapped = pl_definition.mapped_account_ids()
    unmapped += [
        UnmappedAccount(a.code, a.name, a.account_type, present(a.account_type, *sums[a.id]), a.id)
        for a in chart_by_type(session, PL_TYPES)
        if a.id not in pl_mapped and a.id in sums
    ]
    unmapped.sort(key=lambda account: account.code)
    return Computed(values, contributions, unmapped)


def bank_gl_account_ids(session: Session, company_id: int) -> set[int]:
    return set(
        session.scalars(
            select(BankAccount.gl_account_id).where(BankAccount.company_id == company_id)
        )
    )


def generate_balance_sheet(
    session: Session,
    company_id: int,
    as_at: date,
    *,
    compare: bool = False,
    show_zero: bool = False,
) -> Statement:
    company = get_company(session, company_id)
    fy_start, _ = financial_year_bounds(company, as_at)
    definition = load_definition(session, BS_DEFINITION)
    pl_definition = load_definition(session, PL_DEFINITION)
    main = compute_bs(session, company_id, definition, pl_definition, as_at, fy_start)
    comparatives: dict[str, Computed] = {}
    ranges: dict[str, tuple[date | None, date]] = {}
    if compare:
        prior = prior_month_end(as_at)
        prior_start, _ = financial_year_bounds(company, prior)
        comparatives["prior_month_end"] = compute_bs(
            session, company_id, definition, pl_definition, prior, prior_start
        )
        ranges["prior_month_end"] = (None, prior)

    unmapped = unmapped_nonzero(main, *comparatives.values())
    cash_ids = {
        item.account.id
        for line in definition.lines
        for item in line.accounts
        if item.cash_flow_role == CASH_ROLE
    }
    missing_bank = bank_gl_account_ids(session, company_id) - cash_ids
    ledger_cash = sum(
        net_debit(sums_by_account(session, company_id, None, as_at), account_id)
        for account_id in cash_ids
    )
    cash_ok = not missing_bank and main.values["cash_at_bank"] == ledger_cash
    integrity = build_integrity(
        [
            ledger_balanced(session, company_id, as_at),
            unmapped_check(unmapped),
            agreement_check(
                "balance_sheet_balances",
                "Net assets and total equity",
                main.values["net_assets"],
                main.values["total_equity"],
            ),
            agreement_check(
                "profit_agrees",
                "Profit for the period and the ledger's income and cost accounts",
                main.values["profit_for_period"],
                ledger_profit(session, company_id, fy_start, as_at),
            ),
            IntegrityCheck(
                "cash_reconciled",
                cash_ok,
                "Cash at bank covers every bank GL account and equals the ledger."
                if cash_ok
                else "A bank GL account is not in cash at bank, or cash differs from the ledger.",
            ),
        ],
        unmapped,
    )
    retention = retention_schedule_for_company(session, company_id, as_at)
    return Statement(
        company_id=company_id,
        company_code=company.code,
        currency_code=company.functional_currency_code,
        statement="bs",
        definition_code=definition.code,
        date_from=None,
        date_to=as_at,
        lines=build_lines(definition, main, comparatives, show_zero),
        integrity=integrity,
        notes={
            "retention_due_after_more_than_one_year_minor": (
                retention.due_after_more_than_one_year_minor
            )
        },
        comparative_ranges=ranges,
    )


# --- trial balance ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TrialBalanceColumnsRow:
    account_id: int
    code: str
    name: str
    account_type: str
    opening_debit_minor: int
    opening_credit_minor: int
    period_debit_minor: int
    period_credit_minor: int
    closing_debit_minor: int
    closing_credit_minor: int


@dataclass(frozen=True)
class TrialBalanceColumns:
    company_id: int
    company_code: str
    currency_code: str
    date_from: date
    date_to: date
    rows: list[TrialBalanceColumnsRow]
    opening_debit_total_minor: int
    opening_credit_total_minor: int
    period_debit_total_minor: int
    period_credit_total_minor: int
    closing_debit_total_minor: int
    closing_credit_total_minor: int
    integrity: Integrity
    policies: tuple[str, ...] = POLICIES


def _split(net: int) -> tuple[int, int]:
    return (net, 0) if net > 0 else (0, -net)


def generate_trial_balance_columns(
    session: Session,
    company_id: int,
    date_from: date,
    date_to: date,
    *,
    include_zero: bool = False,
) -> TrialBalanceColumns:
    """Opening (cumulative before `date_from`), period debits and credits, and closing
    (cumulative to `date_to`) per account. An account with no opening balance, no period activity
    and no closing balance is left out unless `include_zero` (so an account that cleared to zero
    in the period is still listed, at 0.00, and the period columns balance); the closing columns
    equal `queries.trial_balance(date_to, include_zero=True)` row by row (checked in the integrity
    block). The range may span years: Day 2 has no year-end roll-forward (Day 9)."""
    company = get_company(session, company_id)
    if date_from > date_to:
        raise DocumentError("validation_error", "date_from must not be after date_to.", 422)
    opening = sums_by_account(session, company_id, None, date_from - timedelta(days=1))
    period = sums_by_account(session, company_id, date_from, date_to)
    closing = sums_by_account(session, company_id, None, date_to)
    rows: list[TrialBalanceColumnsRow] = []
    for account in session.scalars(select(ChartOfAccount).order_by(ChartOfAccount.code)):
        close_net = net_debit(closing, account.id)
        open_net = net_debit(opening, account.id)
        period_dr, period_cr = period.get(account.id, (0, 0))
        if not (include_zero or close_net or open_net or period_dr or period_cr):
            continue
        open_dr, open_cr = _split(open_net)
        close_dr, close_cr = _split(close_net)
        rows.append(
            TrialBalanceColumnsRow(
                account.id,
                account.code,
                account.name,
                account.account_type,
                open_dr,
                open_cr,
                period_dr,
                period_cr,
                close_dr,
                close_cr,
            )
        )

    def total(name: str) -> int:
        return sum(getattr(row, name) for row in rows)

    day2 = queries.trial_balance(session, company_id, date_to, include_zero=True)
    day2_rows = {r.code: (r.debit_minor, r.credit_minor) for r in day2.rows}
    shown = {r.code: (r.closing_debit_minor, r.closing_credit_minor) for r in rows}
    matches = all(day2_rows[code] == value for code, value in shown.items()) and all(
        code in shown for code, value in day2_rows.items() if value != (0, 0)
    )
    integrity = build_integrity(
        [
            ledger_balanced(session, company_id, date_to),
            IntegrityCheck(
                "trial_balance_matches_ledger",
                matches,
                "The closing columns equal the Day 2 trial balance."
                if matches
                else "The closing columns differ from the Day 2 trial balance.",
            ),
            agreement_check(
                "period_balanced",
                "Period debits and credits",
                total("period_debit_minor"),
                total("period_credit_minor"),
            ),
        ]
    )
    return TrialBalanceColumns(
        company_id=company_id,
        company_code=company.code,
        currency_code=company.functional_currency_code,
        date_from=date_from,
        date_to=date_to,
        rows=rows,
        opening_debit_total_minor=total("opening_debit_minor"),
        opening_credit_total_minor=total("opening_credit_minor"),
        period_debit_total_minor=total("period_debit_minor"),
        period_credit_total_minor=total("period_credit_minor"),
        closing_debit_total_minor=total("closing_debit_minor"),
        closing_credit_total_minor=total("closing_credit_minor"),
        integrity=integrity,
    )
