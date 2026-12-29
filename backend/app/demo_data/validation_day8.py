"""Day 8 data-quality checks (reporting and FP&A); run by `run_data_quality`.

1. Statement mapping coverage (D6): every chart account sits on exactly one line of PL-STD
   (income, cost of sales, expense and finance types) or of BS-STD (asset, liability and equity
   types), nothing is unmapped, and every balance-sheet account carries a cash-flow role for
   CF-INDIRECT. PASS on the seed.
2. Every bank account's GL account is in the BS-STD `cash_at_bank` line. PASS on the seed.
3. `report_runs` holds no figure columns (plan D4) and every row's company and pack agree.
   NOT APPLICABLE while the table is empty (a structural fault still FAILS).
4. Day 8 workflow integrity: approver differs from preparer on budgets and forecast versions,
   issuer differs from preparer on packs, and a decided record names who decided it. NOT
   APPLICABLE while the three tables are empty.
5. The synthetic budget fixture (`fixtures/budget_mcuk_fy2027.csv`, loaded by the journeys through
   the budget import, never seeded) parses and covers only P&L accounts and FY2026/27 months.
   PASS on the seed.

Checks 3 and 4 are real functions that run on any database; the seed holds no report run, budget,
forecast or pack, so they report NOT APPLICABLE there, never PASS on empty data. The tests build
the records directly and corrupt them to show every check can fail.
"""

import csv
import json
import re
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.demo_data.validation import CheckResult, _result
from app.demo_data.validation_day3 import _result_or_na
from app.models import (
    BankAccount,
    Budget,
    ChartOfAccount,
    ForecastVersion,
    ManagementAccount,
    ReportDefinition,
    ReportLine,
    ReportLineAccount,
    ReportRun,
)

PL_DEFINITION, BS_DEFINITION, CF_DEFINITION = "PL-STD", "BS-STD", "CF-INDIRECT"
DEFINITION_STATEMENTS = {PL_DEFINITION: "pl", BS_DEFINITION: "bs", CF_DEFINITION: "cf"}
PL_TYPES = ("income", "cost_of_sales", "expense", "finance")
BS_TYPES = ("asset", "liability", "equity")
CASH_LINE = "cash_at_bank"

REPORT_RUN_COLUMNS = {
    "id",
    "company_id",
    "kind",
    "parameters",
    "format",
    "ledger_fingerprint",
    "management_account_id",
    "generated_by_user_id",
    "generated_at",
}
FIGURE_WORDS = ("minor", "amount", "balance", "figure", "total", "debit", "credit", "value")

BUDGET_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "budget_mcuk_fy2027.csv"
BUDGET_HEADER = ["account_code", "period", "amount"]
BUDGET_MONTHS = tuple(f"2026-{month:02d}" for month in (10, 11, 12)) + tuple(
    f"2027-{month:02d}" for month in range(1, 10)
)
AMOUNT_FORMAT = re.compile(r"^[0-9]+\.[0-9]{2}$")
PERIOD_FORMAT = re.compile(r"^[0-9]{4}-[0-9]{2}$")


# --- 1 and 2: statement mapping -----------------------------------------------------------------


def check_statement_mapping_coverage(session: Session) -> CheckResult:
    """PL-STD / BS-STD map every chart account exactly once, by account type; BS accounts carry a
    cash-flow role; CF-INDIRECT exists. The engine never drops an unmapped account (it shows an
    'Unmapped accounts' line), so this check is what keeps Day 9 and 10 accounts honest."""
    failures: list[str] = []
    definitions = {d.code: d for d in session.scalars(select(ReportDefinition))}
    for code, statement in DEFINITION_STATEMENTS.items():
        found = definitions.get(code)
        if found is None:
            failures.append(f"report definition {code} is missing")
        elif found.statement != statement:
            failures.append(f"report definition {code} is statement {found.statement!r}")
        elif not found.is_active:
            failures.append(f"report definition {code} is not active")
    accounts = session.scalars(select(ChartOfAccount).order_by(ChartOfAccount.code)).all()
    known_accounts = {account.id for account in accounts}
    lines = {line.id: line for line in session.scalars(select(ReportLine))}
    mapped: dict[tuple[int, int], list[ReportLineAccount]] = defaultdict(list)
    for row in session.scalars(select(ReportLineAccount).order_by(ReportLineAccount.id)):
        mapped[(row.definition_id, row.account_id)].append(row)
        line = lines.get(row.line_id)
        if line is None:
            failures.append(f"mapping row {row.id} names a line that does not exist")
        elif line.definition_id != row.definition_id:
            failures.append(f"mapping row {row.id}: its line belongs to another definition")
        if row.account_id not in known_accounts:
            failures.append(f"mapping row {row.id} names an account that does not exist")
    for code, statement_types in ((PL_DEFINITION, PL_TYPES), (BS_DEFINITION, BS_TYPES)):
        definition = definitions.get(code)
        if definition is None:
            continue
        for account in accounts:
            rows = mapped.get((definition.id, account.id), [])
            if account.account_type in statement_types:
                if len(rows) != 1:
                    failures.append(
                        f"account {account.code}: on {len(rows)} lines of {code}, not 1"
                    )
                elif code == BS_DEFINITION and not (rows[0].cash_flow_role or "").strip():
                    failures.append(
                        f"account {account.code}: no cash-flow role for {CF_DEFINITION}"
                    )
            elif rows:
                failures.append(
                    f"account {account.code} ({account.account_type}) must not be on {code}"
                )
    for account in accounts:
        if account.account_type not in PL_TYPES + BS_TYPES:
            failures.append(f"account {account.code}: type {account.account_type!r} is unmapped")
    for code in (PL_DEFINITION, BS_DEFINITION):
        definition = definitions.get(code)
        if definition is not None and not any(
            line.definition_id == definition.id for line in lines.values()
        ):
            failures.append(f"report definition {code} has no lines")
    return _result("Statement mapping coverage", len(accounts), failures)


def check_bank_accounts_in_cash_line(session: Session) -> CheckResult:
    """Every bank account's GL account is on the BS-STD `cash_at_bank` line."""
    failures: list[str] = []
    definition = session.scalar(
        select(ReportDefinition).where(ReportDefinition.code == BS_DEFINITION)
    )
    cash_accounts: set[int] = set()
    if definition is None:
        failures.append(f"report definition {BS_DEFINITION} is missing")
    else:
        cash_accounts = set(
            session.scalars(
                select(ReportLineAccount.account_id)
                .join(ReportLine, ReportLine.id == ReportLineAccount.line_id)
                .where(
                    ReportLineAccount.definition_id == definition.id,
                    ReportLine.code == CASH_LINE,
                )
            )
        )
    codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    banks = session.scalars(select(BankAccount).order_by(BankAccount.id)).all()
    for bank in banks:
        if bank.gl_account_id not in cash_accounts:
            failures.append(
                f"bank account {bank.code}: GL account {codes.get(bank.gl_account_id)} is not "
                f"in {BS_DEFINITION} line {CASH_LINE}"
            )
    return _result("Bank accounts on the cash at bank line", len(banks), failures)


# --- 3: report runs -----------------------------------------------------------------------------


def _keys(value) -> list[str]:
    """Every object key at any depth of a parsed JSON value."""
    if isinstance(value, dict):
        return [str(k) for k in value] + [key for v in value.values() for key in _keys(v)]
    if isinstance(value, list):
        return [key for v in value for key in _keys(v)]
    return []


def check_report_runs(session: Session) -> CheckResult:
    """`report_runs` stores parameters, who, when, format and the ledger fingerprint, never a
    figure (plan D4): no column beyond the planned ones, none named like a figure, no figure key
    in the parameters; a row's pack belongs to the row's company."""
    failures: list[str] = []
    inspector = inspect(session.connection())
    columns = {column["name"] for column in inspector.get_columns("report_runs")}
    for name in sorted(columns - REPORT_RUN_COLUMNS):
        failures.append(f"report_runs has an unplanned column {name}")
    for name in sorted(columns):
        if any(word in name.lower() for word in FIGURE_WORDS):
            failures.append(f"report_runs column {name} looks like a stored figure")
    packs = {pack.id: pack.company_id for pack in session.scalars(select(ManagementAccount))}
    rows = session.scalars(select(ReportRun).order_by(ReportRun.id)).all()
    for run in rows:
        label = f"report run {run.id}"
        try:
            parameters = json.loads(run.parameters)
        except ValueError:
            failures.append(f"{label}: parameters are not JSON")
            parameters = {}
        for key in _keys(parameters):
            if any(word in key.lower() for word in FIGURE_WORDS):
                failures.append(f"{label}: parameter {key} looks like a stored figure")
        if not (run.ledger_fingerprint or "").strip():
            failures.append(f"{label}: no ledger fingerprint")
        if run.management_account_id is not None:
            pack_company = packs.get(run.management_account_id)
            if pack_company is None:
                failures.append(f"{label}: its pack does not exist")
            elif pack_company != run.company_id:
                failures.append(f"{label}: its pack belongs to another company")
    return _result_or_na(
        "Report runs hold no figures", len(rows), failures, "no report runs exist at seed time"
    )


# --- 4: workflow integrity ----------------------------------------------------------------------


def check_day8_workflow(session: Session) -> CheckResult:
    """Approver differs from preparer on approved budgets and forecast versions; issuer differs
    from preparer on issued packs; an approved or issued record names who and when."""
    failures: list[str] = []
    checked = 0
    for model, label in ((Budget, "budget"), (ForecastVersion, "forecast version")):
        for record in session.scalars(select(model).order_by(model.id)):
            checked += 1
            name = f"{label} {record.code}"
            if (
                record.approved_by_user_id is not None
                and record.approved_by_user_id == record.prepared_by_user_id
            ):
                failures.append(f"{name}: approved by its preparer")
            if record.status == "approved" and (
                record.approved_by_user_id is None or record.approved_at is None
            ):
                failures.append(f"{name}: is approved but has no approver")
    for pack in session.scalars(select(ManagementAccount).order_by(ManagementAccount.id)):
        checked += 1
        name = f"pack {pack.id}"
        if (
            pack.issued_by_user_id is not None
            and pack.issued_by_user_id == pack.prepared_by_user_id
        ):
            failures.append(f"{name}: issued by its preparer")
        if pack.status == "issued" and (
            pack.issued_by_user_id is None
            or pack.issued_at is None
            or not (pack.issued_fingerprint or "").strip()
        ):
            failures.append(f"{name}: is issued without an issuer or fingerprint")
    return _result_or_na(
        "Reporting segregation of duties",
        checked,
        failures,
        "no budgets, forecast versions or packs exist at seed time",
    )


# --- 5: the budget fixture ----------------------------------------------------------------------


def parse_budget_fixture(path: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Rows (account_code, period, amount text) and the format errors of the fixture file."""
    errors: list[str] = []
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            records = list(csv.reader(handle))
    except (OSError, UnicodeDecodeError) as error:
        return [], [f"cannot read {path.name}: {error}"]
    if not records or records[0] != BUDGET_HEADER:
        return [], [f"header is not {','.join(BUDGET_HEADER)}"]
    rows: list[tuple[str, str, str]] = []
    for number, record in enumerate(records[1:], start=2):
        if len(record) != 3:
            errors.append(f"line {number}: {len(record)} fields, expected 3")
            continue
        rows.append((record[0], record[1], record[2]))
    return rows, errors


def check_budget_fixture(session: Session) -> CheckResult:
    """The fixture parses (header, `YYYY-MM`, positive amounts with exactly 2 decimals), covers
    only P&L accounts of the chart and only the FY2026/27 months, with no duplicate row and the
    twelve months for every account it names."""
    rows, failures = parse_budget_fixture(BUDGET_FIXTURE)
    types = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.account_type)).all())
    seen: set[tuple[str, str]] = set()
    months: dict[str, set[str]] = defaultdict(set)
    for account, period, amount in rows:
        where = f"{account} {period}"
        if account not in types:
            failures.append(f"{where}: account is not in the chart")
        elif types[account] not in PL_TYPES:
            failures.append(f"{where}: {types[account]} account is not a P&L account")
        if not PERIOD_FORMAT.match(period):
            failures.append(f"{where}: period is not YYYY-MM")
        elif period not in BUDGET_MONTHS:
            failures.append(f"{where}: period is outside FY2026/27")
        if not AMOUNT_FORMAT.match(amount) or float(amount) <= 0:
            failures.append(f"{where}: amount {amount!r} is not positive with 2 decimals")
        if (account, period) in seen:
            failures.append(f"{where}: duplicate row")
        seen.add((account, period))
        months[account].add(period)
    for account, found in sorted(months.items()):
        if found != set(BUDGET_MONTHS):
            failures.append(f"account {account}: covers {len(found)} of 12 months")
    if not rows and not failures:
        failures.append("the fixture has no rows")
    return _result("Budget fixture", len(rows), failures)


DAY8_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_statement_mapping_coverage,
    check_bank_accounts_in_cash_line,
    check_report_runs,
    check_day8_workflow,
    check_budget_fixture,
)
