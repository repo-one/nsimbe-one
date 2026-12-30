"""Data-quality report run after every seed (MASTER_BUILD_PROMPT PART 4.4).

Each check returns PASS, FAIL or NOT APPLICABLE with a count and the details of any failure.
Checks for data that does not exist yet are reported NOT APPLICABLE, never PASS.

Day 3 adds master-data checks (party codes, party attributes, bar parties, contractor assignments,
exchange rates; the Day 3 grants join the permission-grants check) and sub-ledger integrity checks
(payment allocation, reconciliation of the AP/AR sub-ledgers to the 2100, 1100 and 1110 control
accounts, document <-> journal links, timesheet hours, journal balancing). They live in
validation_day3.py. The seed creates no transactions, so the integrity checks are NOT APPLICABLE on
a fresh seed; they are real functions that run on any database and are exercised against
hand-made documents in the tests.

Day 4 adds bank-account master-data checks (the 15 accounts, GL links and currency family, rules,
CSV mappings) and bank-reconciliation integrity checks (statements, bank-source journals, matches,
opening-balance journals), in validation_day4.py, with the same convention.

Day 5 adds exchange-rate checks (rules, the bar EURGBP rows, the synthetic demo rates equal their
generator) and integrity checks for revaluations, customer contracts, FX transactions and
intercompany records (journals, 1300 against 2300) and settlement bank accounts, in
validation_day5.py, with the same convention.

Day 6 adds project master-data integrity (dates, client customer and project manager of the
project's company; the seeded values equal project_master.py), project allocation integrity (a
ledger entry's project belongs to the entry's company) and integrity checks for budgets, take-ons,
retention releases, WIP valuations and the segregation of duties of every Day 6 workflow record, in
validation_day6.py. The seed creates no Day 6 workflow records, so all but the master-data check
are NOT APPLICABLE on a fresh seed.

Day 7 adds employee master integrity, employee pay data, the stored payroll rule set, allocation
shares and expense categories (PASS on the seed) and the 1190 loans, 2240 sub-ledger, payroll run
journal and workforce segregation-of-duties checks (NOT APPLICABLE on a fresh seed), in
validation_day7.py, with the same convention.

Day 8 adds statement mapping coverage, bank accounts on the cash at bank line and the synthetic
budget fixture (PASS on the seed) and the report-run and reporting segregation-of-duties checks
(NOT APPLICABLE on a fresh seed), in validation_day8.py, with the same convention.

Day 9 adds seven checks in validation_day9.py, all PASS on the seed: the nine close controls of each
company with resolvable bindings, the approval matrix bands (no gap) and their roles against the
seeded grants, zero unmitigated segregation-of-duties conflicts, compliance occurrences for
FY2026/27, and the Day 9 workflow tables and audit_logs empty after the seed.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.demo_data import SEED_VERSION
from app.demo_data.access import PERMISSIONS, ROLE_PERMISSIONS, ROLES
from app.demo_data.companies import OWNER_EXCLUDED_ROLES
from app.demo_data.day3_access import DAY3_PERMISSIONS, DAY3_ROLE_PERMISSIONS
from app.demo_data.day4_access import DAY4_PERMISSIONS, DAY4_ROLE_PERMISSIONS
from app.demo_data.day5_access import DAY5_PERMISSIONS, DAY5_ROLE_PERMISSIONS
from app.demo_data.day6_access import DAY6_PERMISSIONS, DAY6_ROLE_PERMISSIONS
from app.demo_data.day7_access import DAY7_PERMISSIONS, DAY7_ROLE_PERMISSIONS
from app.demo_data.day8_access import DAY8_PERMISSIONS, DAY8_ROLE_PERMISSIONS
from app.demo_data.day9_access import DAY9_PERMISSIONS, DAY9_ROLE_PERMISSIONS
from app.demo_data.exchange_rates import DEMO_RATE_COUNT, EURGBP_RATES
from app.demo_data.gl_access import GL_PERMISSIONS, GL_ROLE_PERMISSIONS
from app.demo_data.gl_reference import CHART_OF_ACCOUNTS, PROJECTS
from app.demo_data.periods import (
    FISCAL_YEARS,
    MONTH_ABBREVIATIONS,
    current_period,
    fiscal_year_label,
    month_bounds,
    period_status,
)
from app.models import (
    ChartOfAccount,
    Company,
    CostCentre,
    Currency,
    Department,
    FinancialPeriod,
    JournalHeader,
    JournalLine,
    JournalSequence,
    LedgerEntry,
    Permission,
    Project,
    Role,
    RolePermission,
    SystemSetting,
    User,
    UserRole,
)

PASS = "PASS"
FAIL = "FAIL"
NOT_APPLICABLE = "NOT APPLICABLE"

# Day 3 seeds master data only. PART 4.1 targets: 180 suppliers, 35 customers, 120 contractors.
EXPECTED_PARTY_COUNTS = {"suppliers": 180, "customers": 35, "contractors": 120}
DAY3_TRANSACTION_TABLES = (
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
    "supplier_invoices",
    "supplier_invoice_lines",
    "supplier_credit_notes",
    "payment_batches",
    "payment_batch_lines",
    "supplier_payments",
    "customer_invoices",
    "customer_invoice_lines",
    "customer_receipts",
    "receipt_allocations",
    "timesheets",
    "timesheet_lines",
)

# Day 4 seeds 15 bank accounts with one rules row and one standard CSV mapping each, and no
# statements, transactions, sessions, matches, adjustments, exceptions, suspense items or balance
# sheet reconciliations.
BANK_ACCOUNT_COUNT = 15
DAY4_TRANSACTION_TABLES = (
    "bank_statements",
    "bank_transactions",
    "reconciliation_sessions",
    "reconciliation_matches",
    "reconciliation_match_items",
    "reconciliation_adjustments",
    "reconciliation_exceptions",
    "suspense_items",
    "balance_sheet_reconciliations",
)

# Day 5 seeds permissions, two GL accounts and demo exchange rates only: no contracts, revaluations,
# FX transactions or intercompany records.
DAY5_TRANSACTION_TABLES = (
    "fx_revaluations",
    "fx_revaluation_lines",
    "contracts",
    "contract_milestones",
    "fx_transactions",
    "intercompany_transactions",
)

# Day 6 seeds permissions and project master data (dates, client, manager, description) only: no
# budgets, take-ons, variations, forecasts, WIP or retention releases (the bar journeys create
# them through the app).
DAY6_TRANSACTION_TABLES = (
    "project_budgets",
    "project_budget_lines",
    "project_take_ons",
    "project_costs",
    "project_revenue",
    "project_variations",
    "project_forecasts",
    "project_forecast_lines",
    "work_in_progress",
    "project_retention",
)

# Day 7 seeds 250 employees (salary history, pay elements, one loan, allocation shares), the
# illustrative payroll rule set and 18 expense categories (6 per company), and no payroll runs,
# expense claims, reimbursement batches or requisitions (journeys create them through the app).
DAY7_COUNTS = {
    "employees": 250,
    "employee_loans": 1,
    "payroll_rule_sets": 1,
    "expense_categories": 18,
}
DAY7_WORKFLOW_TABLES = (
    "payroll_runs",
    "payroll_employees",
    "payroll_components",
    "payroll_cost_allocations",
    "expense_reports",
    "expense_lines",
    "expense_approvals",
    "expense_reimbursement_batches",
    "purchase_requisitions",
    "purchase_requisition_lines",
)

# Day 8 seeds the 3 statement definitions (PL-STD, BS-STD, CF-INDIRECT, with their lines and the
# account mapping) and no budgets, forecasts, scenarios, packs or report runs.
DAY8_COUNTS = {"report_definitions": 3}
DAY8_WORKFLOW_TABLES = (
    "budgets",
    "budget_lines",
    "forecast_versions",
    "forecast_lines",
    "forecast_scenarios",
    "forecast_assumptions",
    "management_accounts",
    "management_account_comments",
    "report_runs",
)

# Day 9 seeds the control register (9 close controls CC1..CC9 and 5 manual key controls for each of
# the 3 companies), the approval matrix, the segregation-of-duties rules and the compliance
# obligations with their FY2026/27 occurrences (synthetic thresholds, illustrative deadlines). The
# workflow tables start empty: close attempts and sign-offs, control tests, sign-offs and evidence,
# attachments, findings, actions and evidence, and backups (people create them through the app).
DAY9_COUNTS = {
    "control_register": 42,
    "approval_matrix": 69,  # 23 per company: 2 open bands, 10 types x 2 bands, 1 type x 1 band
    "sod_rules": 17,
    "compliance_obligations": 11,  # MCUK 7, MIEG 2, MPME 2 (each incl. the month-end close)
    "compliance_calendar": 83,
}
DAY9_WORKFLOW_TABLES = (
    "period_close_attempts",
    "period_close_signoffs",
    "control_tests",
    "control_signoffs",
    "control_evidence",
    "attachments",
    "audit_findings",
    "audit_actions",
    "audit_evidence",
    "backup_history",
)

# Record counts promised by docs/architecture/day-01-plan.md to day-09-plan.md.
EXPECTED_COUNTS = {
    "companies": 3,
    "currencies": 4,
    "departments": 15,
    "cost_centres": 39,
    "roles": 13,
    "permissions": 13
    + len(DAY3_PERMISSIONS)
    + len(DAY4_PERMISSIONS)
    + len(DAY5_PERMISSIONS)
    + len(DAY6_PERMISSIONS)
    + len(DAY7_PERMISSIONS)
    + len(DAY8_PERMISSIONS)
    + len(DAY9_PERMISSIONS),
    "role_permissions": 107
    + sum(len(codes) for codes in DAY3_ROLE_PERMISSIONS.values())
    + sum(len(codes) for codes in DAY4_ROLE_PERMISSIONS.values())
    + sum(len(codes) for codes in DAY5_ROLE_PERMISSIONS.values())
    + sum(len(codes) for codes in DAY6_ROLE_PERMISSIONS.values())
    + sum(len(codes) for codes in DAY7_ROLE_PERMISSIONS.values())
    + sum(len(codes) for codes in DAY8_ROLE_PERMISSIONS.values())
    + sum(len(codes) for codes in DAY9_ROLE_PERMISSIONS.values()),
    "users": 37,
    "user_roles": 37,
    "financial_periods": 108,
    "chart_of_accounts": 46,  # 33 bar + 7 bank GL + 1300, 2300 + 2240, 6200, 6210, 6220
    "projects": 12,
    "journal_headers": 0,
    "journal_lines": 0,
    "ledger_entries": 0,
    "journal_sequences": 0,
    **EXPECTED_PARTY_COUNTS,
    "contractor_assignments": EXPECTED_PARTY_COUNTS["contractors"],
    "exchange_rates": len(EURGBP_RATES) + DEMO_RATE_COUNT,  # 8 bar + 496 synthetic demo
    **{table: 0 for table in DAY3_TRANSACTION_TABLES},
    "bank_accounts": BANK_ACCOUNT_COUNT,
    "reconciliation_rules": BANK_ACCOUNT_COUNT,
    "statement_import_mappings": BANK_ACCOUNT_COUNT,
    **{table: 0 for table in DAY4_TRANSACTION_TABLES},
    **{table: 0 for table in DAY5_TRANSACTION_TABLES},
    **{table: 0 for table in DAY6_TRANSACTION_TABLES},
    **DAY7_COUNTS,
    **{table: 0 for table in DAY7_WORKFLOW_TABLES},
    **DAY8_COUNTS,
    **{table: 0 for table in DAY8_WORKFLOW_TABLES},
    **DAY9_COUNTS,
    **{table: 0 for table in DAY9_WORKFLOW_TABLES},
}

REQUIRED_SETTINGS = ("group.name", "group.reporting_currency", "demo.date", "seed.version")
SYNTHETIC_EMAIL_DOMAIN = "@marrenby-construction.example"
SYNTHETIC_REGISTRATION_PREFIX = "SYN-"
ROOT_DEPARTMENT_CODE = "EXE"
MAX_DETAILS_SHOWN = 20
# CONVENTIONS s.2: the financial year runs 1 October to 30 September. Fixed by the bar, so the
# period check never trusts the start month stored in the database.
BAR_FISCAL_YEAR_START_MONTH = 10

# (check name, why it cannot run yet). Reported NOT APPLICABLE, never PASS.
NOT_APPLICABLE_CHECKS = (
    (
        "Scenario completeness",
        "no scenario records are seeded; the bar journeys are created in the app",
    ),
)


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    checked: int
    failures: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class DataQualityReport:
    results: tuple[CheckResult, ...]

    @property
    def ok(self) -> bool:
        return all(result.status != FAIL for result in self.results)

    def count(self, status: str) -> int:
        return sum(1 for result in self.results if result.status == status)

    @property
    def summary(self) -> str:
        return (
            f"{self.count(PASS)} PASS, {self.count(FAIL)} FAIL, "
            f"{self.count(NOT_APPLICABLE)} NOT APPLICABLE"
        )

    def to_text(self) -> str:
        lines = ["Data-quality report (synthetic demonstration data)"]
        for result in self.results:
            if result.status == NOT_APPLICABLE:
                lines.append(f"  {result.status:<15} {result.name}: {result.note}")
                continue
            lines.append(
                f"  {result.status:<15} {result.name} "
                f"(checked {result.checked}, failed {len(result.failures)})"
            )
            lines.extend(f"      - {detail}" for detail in _shown(result.failures))
        lines.append(f"Result: {self.summary}")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        lines = [
            "# Seed data-quality report",
            "",
            "All data in this database is synthetic and fictional.",
            "",
            "| Status | Check | Checked | Failed | Note |",
            "|---|---|---:|---:|---|",
        ]
        for result in self.results:
            applicable = result.status != NOT_APPLICABLE
            checked = str(result.checked) if applicable else ""
            failed = str(len(result.failures)) if applicable else ""
            lines.append(
                f"| {result.status} | {result.name} | {checked} | {failed} | {result.note} |"
            )
        for result in self.results:
            if result.failures:
                lines += ["", f"## Failures: {result.name}", ""]
                lines.extend(f"- {detail}" for detail in _shown(result.failures))
        lines += ["", f"Result: {self.summary}", ""]
        return "\n".join(lines)


def _shown(failures: tuple[str, ...]) -> list[str]:
    shown = list(failures[:MAX_DETAILS_SHOWN])
    if len(failures) > MAX_DETAILS_SHOWN:
        shown.append(f"... and {len(failures) - MAX_DETAILS_SHOWN} more")
    return shown


def _result(name: str, checked: int, failures: list[str]) -> CheckResult:
    return CheckResult(name, FAIL if failures else PASS, checked, tuple(failures))


def _count(session: Session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def _demo_date(session: Session) -> date | None:
    value = session.scalar(select(SystemSetting.value).where(SystemSetting.key == "demo.date"))
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def check_entity_relationships(session: Session) -> CheckResult:
    """Every foreign key value resolves to a parent row (explicit query, not the pragma)."""
    failures: list[str] = []
    checked = 0
    for table in Base.metadata.sorted_tables:
        for constraint in table.foreign_key_constraints:
            element = constraint.elements[0]
            child_column = table.c[element.parent.name]
            parent = element.column.table.alias()  # alias: departments reference themselves
            parent_column = parent.c[element.column.name]
            checked += 1
            orphans = session.scalar(
                select(func.count())
                .select_from(table)
                .outerjoin(parent, child_column == parent_column)
                .where(child_column.is_not(None), parent_column.is_(None))
            )
            if orphans:
                failures.append(
                    f"{table.name}.{child_column.name}: {orphans} row(s) reference "
                    f"a missing {element.column.table.name}.{element.column.name}"
                )
    return _result("Entity relationships", checked, failures)


def check_missing_references(session: Session) -> CheckResult:
    """Required links exist: users have roles, roles have permissions, companies have data."""
    failures: list[str] = []
    users_without_role = session.scalars(
        select(User.username)
        .outerjoin(UserRole, UserRole.user_id == User.id)
        .where(UserRole.id.is_(None))
        .order_by(User.username)
    ).all()
    failures += [f"user {name} has no role assignment" for name in users_without_role]
    roles_without_permission = session.scalars(
        select(Role.code)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .where(RolePermission.role_id.is_(None))
        .order_by(Role.code)
    ).all()
    failures += [f"role {code} holds no permission" for code in roles_without_permission]
    for model, label in ((CostCentre, "cost centre"), (FinancialPeriod, "financial period")):
        without = session.scalars(
            select(Company.code)
            .outerjoin(model, model.company_id == Company.id)
            .group_by(Company.id)
            .having(func.count(model.id) == 0)
            .order_by(Company.code)
        ).all()
        failures += [f"company {code} has no {label}" for code in without]
    checked = _count(session, User) + _count(session, Role) + 2 * _count(session, Company)
    return _result("Missing references", checked, failures)


def check_currencies(session: Session) -> CheckResult:
    """Currency codes are ISO-like, minor units in range and functional currencies exist."""
    failures: list[str] = []
    currencies = session.scalars(select(Currency).order_by(Currency.code)).all()
    codes = {currency.code for currency in currencies}
    for currency in currencies:
        if not re.fullmatch(r"[A-Z]{3}", currency.code or ""):
            failures.append(f"currency code {currency.code!r} is not three upper-case letters")
        if not 0 <= currency.minor_units <= 4:
            failures.append(f"currency {currency.code} minor_units {currency.minor_units} not 0-4")
    companies = session.scalars(select(Company).order_by(Company.code)).all()
    for company in companies:
        if company.functional_currency_code not in codes:
            failures.append(
                f"company {company.code} functional currency "
                f"{company.functional_currency_code!r} does not exist"
            )
    return _result("Invalid currencies", len(currencies) + len(companies), failures)


def check_ownership(session: Session) -> CheckResult:
    """Every user has a home company and department; every cost centre has a company."""
    failures: list[str] = []
    company_ids = set(session.scalars(select(Company.id)))
    department_ids = set(session.scalars(select(Department.id)))
    users = session.execute(
        select(User.username, User.home_company_id, User.department_id).order_by(User.username)
    ).all()
    for username, home_company_id, department_id in users:
        if home_company_id not in company_ids:
            failures.append(f"user {username} has no existing home company")
        if department_id not in department_ids:
            failures.append(f"user {username} has no existing department")
    cost_centres = session.execute(
        select(CostCentre.code, CostCentre.company_id, CostCentre.department_id).order_by(
            CostCentre.code
        )
    ).all()
    for code, company_id, department_id in cost_centres:
        if company_id not in company_ids:
            failures.append(f"cost centre {code} belongs to no existing company")
        if department_id not in department_ids:
            failures.append(f"cost centre {code} has no existing department")
    return _result("Transaction ownership", len(users) + len(cost_centres), failures)


def check_role_scope(session: Session) -> CheckResult:
    """Group-scope assignments only for roles that allow them; entity scopes exist."""
    failures: list[str] = []
    company_ids = set(session.scalars(select(Company.id)))
    rows = session.execute(
        select(User.username, Role.code, Role.allows_group_scope, UserRole.company_id)
        .select_from(UserRole)
        .outerjoin(User, User.id == UserRole.user_id)
        .outerjoin(Role, Role.id == UserRole.role_id)
        .order_by(UserRole.id)
    ).all()
    for username, role_code, allows_group_scope, company_id in rows:
        if username is None or role_code is None:
            failures.append("a role assignment references a missing user or role")
        elif company_id is None and not allows_group_scope:
            failures.append(f"user {username} has group scope but {role_code} does not allow it")
        elif company_id is not None and company_id not in company_ids:
            failures.append(f"user {username} role {role_code} references a missing company")
    return _result("Role scope", len(rows), failures)


def check_cost_centre_owners(session: Session) -> CheckResult:
    """Owners belong to the cost centre's company and are not auditors or employees."""
    failures: list[str] = []
    rows = session.execute(
        select(CostCentre.code, CostCentre.company_id, CostCentre.owner_user_id)
        .where(CostCentre.owner_user_id.is_not(None))
        .order_by(CostCentre.code)
    ).all()
    for code, company_id, owner_id in rows:
        owner = session.get(User, owner_id)
        if owner is None:
            failures.append(f"cost centre {code} owner does not exist")
            continue
        if owner.home_company_id != company_id:
            failures.append(f"cost centre {code} owner {owner.username} is from another company")
        excluded = session.scalars(
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == owner.id, Role.code.in_(OWNER_EXCLUDED_ROLES))
            .order_by(Role.code)
        ).all()
        failures += [
            f"cost centre {code} owner {owner.username} holds excluded role {role}"
            for role in excluded
        ]
    return _result("Cost-centre owner rules", len(rows), failures)


def _period_failures(company_code: str, period: FinancialPeriod, demo_date: date | None):
    label = f"{company_code} {period.name}"
    failures = []
    if 1 <= period.period_number <= 12:
        expected_dates = month_bounds(
            period.fiscal_year, period.period_number, BAR_FISCAL_YEAR_START_MONTH
        )
        if (period.start_date, period.end_date) != expected_dates:
            failures.append(f"{label}: dates {period.start_date}..{period.end_date} not one month")
        first = expected_dates[0]
        expected_name = f"{MONTH_ABBREVIATIONS[first.month - 1]} {first.year}"
        if period.name != expected_name:
            failures.append(f"{label}: name does not match its month, expected {expected_name}")
    if demo_date is not None:
        expected = period_status(period.start_date, demo_date)
        if period.status != expected:
            failures.append(f"{label}: status {period.status}, expected {expected} for {demo_date}")
    if (period.status == "closed") != (period.closed_at is not None):
        failures.append(f"{label}: status {period.status} but closed_at is {period.closed_at}")
    return failures


def check_financial_periods(session: Session) -> CheckResult:
    """12 contiguous monthly periods per company and year, statuses per the demo-date rule."""
    failures: list[str] = []
    demo_date = _demo_date(session)
    if demo_date is None:
        failures.append("system setting demo.date is missing or not a date")
    companies = session.scalars(select(Company).order_by(Company.code)).all()
    checked = 0
    for company in companies:
        if company.fiscal_year_start_month != BAR_FISCAL_YEAR_START_MONTH:
            failures.append(
                f"{company.code}: fiscal_year_start_month is {company.fiscal_year_start_month}, "
                f"the bar requires {BAR_FISCAL_YEAR_START_MONTH} (financial year 1 Oct-30 Sep)"
            )
        periods = session.scalars(
            select(FinancialPeriod)
            .where(FinancialPeriod.company_id == company.id)
            .order_by(FinancialPeriod.start_date, FinancialPeriod.id)
        ).all()
        checked += len(periods)
        years = sorted({period.fiscal_year for period in periods} | set(FISCAL_YEARS))
        for year in years:
            numbers = sorted(p.period_number for p in periods if p.fiscal_year == year)
            if numbers != list(range(1, 13)):
                label = fiscal_year_label(year, BAR_FISCAL_YEAR_START_MONTH)
                failures.append(
                    f"{company.code} {label}: expected periods 1-12, found {len(numbers)} "
                    f"({numbers})"
                )
        for earlier, later in zip(periods, periods[1:], strict=False):
            if later.start_date != earlier.end_date + timedelta(days=1):
                failures.append(
                    f"{company.code}: {earlier.name} ends {earlier.end_date} but "
                    f"{later.name} starts {later.start_date} (gap or overlap)"
                )
        for period in periods:
            failures += _period_failures(company.code, period, demo_date)
        if demo_date is not None and current_period(session, company.id, demo_date) is None:
            failures.append(f"{company.code}: no open period contains demo date {demo_date}")
    return _result("Financial period consistency", checked, failures)


def check_department_hierarchy(session: Session) -> CheckResult:
    """No cycles, every parent exists, and EXE is the single root."""
    failures: list[str] = []
    departments = session.execute(
        select(Department.id, Department.code, Department.parent_department_id).order_by(
            Department.code
        )
    ).all()
    parent_of = {dept_id: parent_id for dept_id, _code, parent_id in departments}
    for dept_id, code, parent_id in departments:
        if parent_id is not None and parent_id not in parent_of:
            failures.append(f"department {code} has a parent that does not exist")
            continue
        seen = {dept_id}
        cursor = parent_id
        while cursor is not None and cursor in parent_of:
            if cursor in seen:
                failures.append(f"department {code} is part of a reporting-line cycle")
                break
            seen.add(cursor)
            cursor = parent_of[cursor]
    roots = [code for _dept_id, code, parent_id in departments if parent_id is None]
    if roots != [ROOT_DEPARTMENT_CODE]:
        failures.append(f"expected single root {ROOT_DEPARTMENT_CODE}, found roots {roots}")
    return _result("Department hierarchy", len(departments), failures)


def check_counts(session: Session) -> CheckResult:
    """Record counts match the Day 1 plan."""
    failures = []
    for table_name, expected in EXPECTED_COUNTS.items():
        found = _count(session, Base.metadata.tables[table_name])
        if found != expected:
            failures.append(f"{table_name}: expected {expected}, found {found}")
    return _result("Record counts against plan", len(EXPECTED_COUNTS), failures)


def check_settings_and_labelling(session: Session) -> CheckResult:
    """Required settings exist and every record is labelled synthetic."""
    failures: list[str] = []
    settings = dict(session.execute(select(SystemSetting.key, SystemSetting.value)).all())
    for key in REQUIRED_SETTINGS:
        if not settings.get(key):
            failures.append(f"system setting {key} is missing")
    if settings.get("data.classification") != "synthetic":
        failures.append("system setting data.classification is not 'synthetic'")
    if settings.get("seed.version") and settings["seed.version"] != SEED_VERSION:
        failures.append(f"seed.version is {settings['seed.version']}, expected {SEED_VERSION}")
    reporting_currency = settings.get("group.reporting_currency")
    if reporting_currency and session.get(Currency, reporting_currency) is None:
        failures.append(f"group.reporting_currency {reporting_currency!r} is not a currency")
    bad_emails = session.scalars(
        select(User.username)
        .where(~User.email.like(f"%{SYNTHETIC_EMAIL_DOMAIN}"))
        .order_by(User.username)
    ).all()
    failures += [f"user {name} email is not on the synthetic domain" for name in bad_emails]
    bad_registrations = session.scalars(
        select(Company.code)
        .where(~Company.registration_number.like(f"{SYNTHETIC_REGISTRATION_PREFIX}%"))
        .order_by(Company.code)
    ).all()
    failures += [
        f"company {code} registration number is not labelled synthetic"
        for code in bad_registrations
    ]
    checked = len(REQUIRED_SETTINGS) + 2 + _count(session, User) + _count(session, Company)
    return _result("System settings and synthetic labelling", checked, failures)


def _compare(label: str, found: dict, expected: dict, failures: list[str]) -> None:
    for field, wanted in expected.items():
        if found[field] != wanted:
            failures.append(f"{label}: {field} is {found[field]!r}, expected {wanted!r}")


def check_chart_of_accounts(session: Session) -> CheckResult:
    """The chart equals CHART_OF_ACCOUNTS (CONVENTIONS s.8) exactly: no gaps, extras or edits."""
    failures: list[str] = []
    expected = {row["code"]: {**row, "is_active": True} for row in CHART_OF_ACCOUNTS}
    fields = tuple(next(iter(expected.values())))
    found = {row.code: row for row in session.scalars(select(ChartOfAccount))}
    failures += [f"account {code} is missing" for code in sorted(expected.keys() - found.keys())]
    failures += [
        f"account {code} is not in the bar chart of accounts"
        for code in sorted(found.keys() - expected.keys())
    ]
    for code in sorted(expected.keys() & found.keys()):
        row = found[code]
        values = {field: getattr(row, field) for field in fields}
        _compare(f"account {code}", values, expected[code], failures)
    return _result("Chart of accounts", len(expected), failures)


def check_projects(session: Session) -> CheckResult:
    """The 12 projects equal PROJECTS: name, company, location, type and currency, all active."""
    failures: list[str] = []
    fields = ("name", "company", "location", "project_type", "currency_code")
    expected = {
        code: dict(zip(fields, (name, company, location, kind, currency), strict=True))
        | {"status": "active"}
        for code, name, company, location, kind, currency in PROJECTS
    }
    rows = session.execute(
        select(Project, Company.code).outerjoin(Company, Company.id == Project.company_id)
    ).all()
    found = {
        project.code: {
            "name": project.name,
            "company": company_code,
            "location": project.location,
            "project_type": project.project_type,
            "currency_code": project.currency_code,
            "status": project.status,
        }
        for project, company_code in rows
    }
    failures += [f"project {code} is missing" for code in sorted(expected.keys() - found.keys())]
    failures += [
        f"project {code} is not a bar project" for code in sorted(found.keys() - expected.keys())
    ]
    for code in sorted(expected.keys() & found.keys()):
        _compare(f"project {code}", found[code], expected[code], failures)
    return _result("Projects", len(expected), failures)


def check_permission_grants(session: Session) -> CheckResult:
    """Permission catalogue, role flags and every role's grants equal the Day 1 to 9 data."""
    failures: list[str] = []
    expected_permissions = {
        p["code"]: p["module"]
        for p in (
            *PERMISSIONS,
            *GL_PERMISSIONS,
            *DAY3_PERMISSIONS,
            *DAY4_PERMISSIONS,
            *DAY5_PERMISSIONS,
            *DAY6_PERMISSIONS,
            *DAY7_PERMISSIONS,
            *DAY8_PERMISSIONS,
            *DAY9_PERMISSIONS,
        )
    }
    found_permissions = dict(session.execute(select(Permission.code, Permission.module)).all())
    failures += [
        f"permission {code} is missing"
        for code in sorted(expected_permissions.keys() - found_permissions.keys())
    ]
    failures += [
        f"permission {code} is not in the catalogue"
        for code in sorted(found_permissions.keys() - expected_permissions.keys())
    ]
    for code in sorted(expected_permissions.keys() & found_permissions.keys()):
        if found_permissions[code] != expected_permissions[code]:
            failures.append(
                f"permission {code}: module is {found_permissions[code]!r}, "
                f"expected {expected_permissions[code]!r}"
            )
    granted: dict[str, set[str]] = {}
    for role_code, permission_code in session.execute(
        select(Role.code, Permission.code)
        .select_from(RolePermission)
        .join(Role, Role.id == RolePermission.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    ):
        granted.setdefault(role_code, set()).add(permission_code)
    role_scope = dict(session.execute(select(Role.code, Role.allows_group_scope)).all())
    expected_roles = {role["code"]: role["allows_group_scope"] for role in ROLES}
    failures += [
        f"role {code} is missing" for code in sorted(expected_roles.keys() - role_scope.keys())
    ]
    failures += [
        f"role {code} is not a defined role"
        for code in sorted(role_scope.keys() - expected_roles.keys())
    ]
    for role_code in sorted(expected_roles):
        if role_code in role_scope and role_scope[role_code] != expected_roles[role_code]:
            failures.append(
                f"role {role_code}: allows_group_scope is {role_scope[role_code]}, "
                f"expected {expected_roles[role_code]}"
            )
        wanted = (
            set(ROLE_PERMISSIONS.get(role_code, ()))
            | set(GL_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY3_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY4_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY5_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY6_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY7_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY8_ROLE_PERMISSIONS.get(role_code, ()))
            | set(DAY9_ROLE_PERMISSIONS.get(role_code, ()))
        )
        have = granted.get(role_code, set())
        if have != wanted:
            failures.append(
                f"role {role_code}: missing grants {sorted(wanted - have)}, "
                f"unexpected grants {sorted(have - wanted)}"
            )
    return _result("Permission grants", len(expected_roles) + len(expected_permissions), failures)


def check_one_role_per_user(session: Session) -> CheckResult:
    """Every user holds exactly one role assignment."""
    rows = session.execute(
        select(User.username, func.count(UserRole.id))
        .outerjoin(UserRole, UserRole.user_id == User.id)
        .group_by(User.id)
        .order_by(User.username)
    ).all()
    failures = [
        f"user {username} holds {count} role assignments, expected exactly 1"
        for username, count in rows
        if count != 1
    ]
    return _result("One role per user", len(rows), failures)


def check_general_ledger_starts_empty(session: Session) -> CheckResult:
    """The seed creates no journals: the ledger starts empty, as the Day 2 bar requires."""
    failures: list[str] = []
    models = (JournalHeader, JournalLine, LedgerEntry, JournalSequence)
    for model in models:
        found = _count(session, model)
        if found:
            failures.append(
                f"{model.__tablename__} holds {found} row(s); the ledger must start empty"
            )
    return _result("General ledger starts empty", len(models), failures)


CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_entity_relationships,
    check_missing_references,
    check_currencies,
    check_ownership,
    check_role_scope,
    check_cost_centre_owners,
    check_financial_periods,
    check_department_hierarchy,
    check_counts,
    check_settings_and_labelling,
    check_chart_of_accounts,
    check_projects,
    check_permission_grants,
    check_one_role_per_user,
    check_general_ledger_starts_empty,
)


def run_data_quality(session: Session) -> DataQualityReport:
    # imported here: they import this module
    from app.demo_data.validation_day3 import DAY3_CHECKS
    from app.demo_data.validation_day4 import DAY4_CHECKS
    from app.demo_data.validation_day5 import DAY5_CHECKS
    from app.demo_data.validation_day6 import DAY6_CHECKS
    from app.demo_data.validation_day7 import DAY7_CHECKS
    from app.demo_data.validation_day8 import DAY8_CHECKS
    from app.demo_data.validation_day9 import DAY9_CHECKS

    results = [
        check(session)
        for check in (
            *CHECKS,
            *DAY3_CHECKS,
            *DAY4_CHECKS,
            *DAY5_CHECKS,
            *DAY6_CHECKS,
            *DAY7_CHECKS,
            *DAY8_CHECKS,
            *DAY9_CHECKS,
        )
    ]
    results += [
        CheckResult(name, NOT_APPLICABLE, 0, note=reason) for name, reason in NOT_APPLICABLE_CHECKS
    ]
    return DataQualityReport(tuple(results))
