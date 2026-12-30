"""Tests for the Day 7 seed (written for day08.1, now day09.1): the 13 Day 7 permissions (57
grants), the 4 workforce GL accounts, 250 employees, the illustrative payroll rule set, the
EMP-UK-0047 season ticket loan,
the memo allocation shares and 18 expense categories (P4); still no transactions and no Day 7
workflow records.

The permission grants are read from `docs/architecture/day-07-plan.md` at run time. The scenario-G
employees, the rule set, the warning and the allowances come from `docs/financial-rules/bar/
scenario-G.yaml` and the loan opening from `scenario-H.yaml`, loaded here at run time, so a change
to either source breaks these tests rather than leaving a stale copy in the seed. Names, start
dates, salaries of the generated employees and the expense limits are DEMO values (not bar
figures): they are pinned only where the plan or the bar names them.
"""

import hashlib
import re
import shutil
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_VERSION
from app.demo_data.access import ROLES
from app.demo_data.employees import (
    COUNTRY_CODES,
    DEMO_PAY_GROUP,
    PAY_GROUPS,
    employee_rows,
)
from app.demo_data.seed import run_seed
from app.demo_data.validation import DAY7_WORKFLOW_TABLES
from app.models import (
    ChartOfAccount,
    Company,
    CostCentre,
    Department,
    Employee,
    EmployeeCostAllocation,
    EmployeeLoan,
    EmployeePayElement,
    EmployeeSalary,
    ExpenseCategory,
    PayrollRuleSet,
    Permission,
    Project,
    Role,
    SystemSetting,
    User,
    UserRole,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
BAR = REPO / "docs" / "financial-rules" / "bar"
PLAN = REPO / "docs" / "architecture" / "day-07-plan.md"

NO_TRANSACTION_TABLES = (
    *DAY7_WORKFLOW_TABLES,
    "purchase_orders",
    "journal_headers",
    "journal_lines",
    "ledger_entries",
    "journal_sequences",
    "audit_logs",
)
DAY7_CODES = {
    "workforce.employees.read",
    "workforce.employees.manage",
    "payroll.read",
    "payroll.prepare",
    "payroll.approve",
    "expenses.claim",
    "expenses.read",
    "expenses.manager.approve",
    "expenses.finance.approve",
    "expenses.reimburse.prepare",
    "expenses.reimburse.approve",
    "procurement.requisitions.create",
    "procurement.requisitions.approve",
}
ALL_ROLES = {role["code"] for role in ROLES}
NO_EMPLOYEE_ROLES = {"AUDITOR", "SYS_ADMIN"}


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    from alembic import command
    from alembic.config import Config

    from app.demo_data.seed import ALEMBIC_INI

    path = tmp_path_factory.mktemp("seed_day7") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    finally:
        engine.dispose()
    return path


@pytest.fixture
def seeded(seeded_template, tmp_path) -> Session:
    path = Path(shutil.copy(seeded_template, tmp_path / "seeded.sqlite3"))
    seeded_engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=seeded_engine) as session:
        yield session
    seeded_engine.dispose()


def table_digest(session: Session) -> str:
    """sha256 over every row of every table in primary-key order, password hashes excluded."""
    digest = hashlib.sha256()
    for table in Base.metadata.sorted_tables:
        columns = [column for column in table.c if column.name != "password_hash"]
        digest.update(table.name.encode())
        for row in session.execute(select(*columns).order_by(*table.primary_key.columns)):
            digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


def _bar(name: str) -> dict:
    return yaml.safe_load((BAR / name).read_text(encoding="utf-8"))


def _roles_of(cell: str) -> set[str]:
    """The roles named in a cell of the plan's permissions table."""
    if cell.startswith("every role except"):
        return ALL_ROLES - set(re.findall(r"\b[A-Z][A-Z_]+\b", cell))
    if cell.startswith("every role with a linked employee"):
        return ALL_ROLES - NO_EMPLOYEE_ROLES  # the roles that can have a linked employee
    named = {token for token in re.findall(r"\b[A-Z][A-Z_]+\b", cell) if token in ALL_ROLES}
    if "PM and PA" in cell:
        named |= {"PROJECT_MANAGER", "PROJECT_ACCOUNTANT"}
    return named


def _plan_grants() -> dict[str, set[str]]:
    section = PLAN.read_text(encoding="utf-8").split("### Permissions added on Day 7")[1]
    section = section.split("\n## ")[0]
    grants: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^\| `([a-z._]+)`[^|]*\| ([^|]+) \|$", line)
        if match:
            grants[match.group(1)] = _roles_of(match.group(2))
    return grants


def _holders(session: Session) -> dict[str, set[str]]:
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in session.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ):
        holders.setdefault(permission_code, set()).add(role_code)
    return holders


def _employees(session: Session) -> dict[str, Employee]:
    return {e.employee_number: e for e in session.scalars(select(Employee).order_by(Employee.id))}


# --- version and counts -----------------------------------------


def test_seed_version_is_day09_1(seeded):
    assert SEED_VERSION == "day09.1"
    value = seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
    assert value == "day09.1"


def test_day7_counts(seeded):
    count = lambda table: seeded.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: E731
    assert count("permissions") == 101  # 61 + 13 + 11 + 16 (Day 8)
    assert count("role_permissions") == 423  # 269 + 57 + 43 + 54 (Day 8)
    assert count("chart_of_accounts") == 46  # 42 + 4
    assert count("employees") == 250
    assert count("employee_loans") == 1
    assert count("payroll_rule_sets") == 1
    assert count("expense_categories") == 18
    assert count("employee_cost_allocations") == 250
    assert count("users") == 37 and count("projects") == 12


def test_no_day7_workflow_records_or_transactions_are_seeded(seeded):
    assert len(DAY7_WORKFLOW_TABLES) == 10
    for table in NO_TRANSACTION_TABLES:
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


# --- chart -----------------------------------------


def test_the_four_new_accounts_are_added_and_2240_is_not_a_control_type(seeded):
    rows = {row.code: row for row in seeded.scalars(select(ChartOfAccount))}
    assert (rows["2240"].name, rows["2240"].account_type, rows["2240"].normal_side) == (
        "Employee expenses payable",
        "liability",
        "Cr",
    )
    assert rows["2240"].control_type is None  # the CHECK allows only customer and supplier
    for code, name in (
        ("6200", "Travel and subsistence"),
        ("6210", "Mileage"),
        ("6220", "Tools, PPE and site sundries"),
    ):
        assert (rows[code].name, rows[code].account_type, rows[code].normal_side) == (
            name,
            "expense",
            "Dr",
        )
        assert rows[code].is_active and not rows[code].is_contra and rows[code].control_type is None
    assert rows["1190"].name == "Employee loans"  # the bar accounts are untouched


# --- permissions -----------------------------------------


def test_day7_permissions_and_grants_equal_the_plan_table(seeded):
    plan = _plan_grants()
    assert set(plan) == DAY7_CODES
    holders = _holders(seeded)
    for code, roles in plan.items():
        assert holders.get(code) == roles, code
    assert sum(len(roles) for roles in plan.values()) == 57


def test_sys_admin_holds_none_and_the_auditor_is_read_only(seeded):
    holders = _holders(seeded)
    for code in DAY7_CODES:
        assert "SYS_ADMIN" not in holders[code], code
    auditor = {code for code in DAY7_CODES if "AUDITOR" in holders[code]}
    assert auditor == {
        "workforce.employees.read",
        "payroll.read",
        "expenses.read",
    }
    assert all(code.endswith(".read") for code in auditor)


def test_claim_and_requisition_roles_are_exactly_the_roles_with_a_linked_employee(seeded):
    holders = _holders(seeded)
    linked_roles = {
        role
        for (role,) in seeded.execute(
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .join(Employee, Employee.user_id == UserRole.user_id)
        )
    }
    assert holders["expenses.claim"] == linked_roles == ALL_ROLES - NO_EMPLOYEE_ROLES
    assert holders["procurement.requisitions.create"] == linked_roles
    assert "EMPLOYEE" in holders["expenses.claim"]


def test_pay_is_visible_only_with_payroll_read_not_employees_read(seeded):
    holders = _holders(seeded)
    assert {"PROJECT_MANAGER", "PROJECT_ACCOUNTANT"} <= holders["workforce.employees.read"]
    assert not {"PROJECT_MANAGER", "PROJECT_ACCOUNTANT"} & holders["payroll.read"]
    assert holders["payroll.prepare"] == {"HR_PAYROLL"} == holders["workforce.employees.manage"]
    assert not holders["payroll.prepare"] & holders["payroll.approve"]  # prepare and approve apart


def test_day7_permission_modules_and_earlier_permissions_are_unchanged(seeded):
    modules = dict(seeded.execute(select(Permission.code, Permission.module)).all())
    assert {modules[code] for code in DAY7_CODES if code.startswith("workforce")} == {"workforce"}
    assert {modules[code] for code in DAY7_CODES if code.startswith("payroll")} == {"payroll"}
    assert {modules[code] for code in DAY7_CODES if code.startswith("expenses")} == {"expenses"}
    assert {modules[code] for code in DAY7_CODES if code.startswith("procurement")} == {
        "procurement"
    }
    holders = _holders(seeded)
    assert holders["projects.finance.approve"] == {"GROUP_FD", "FD", "FC", "FM"}


# --- the three scenario-G employees (bar) -----------------------------------------


def test_the_g_employees_equal_scenario_g_exactly(seeded):
    spec = _bar("scenario-G.yaml")["inputs"]["employees"]
    assert len(spec) == 3
    employees = _employees(seeded)
    departments = {d.id: d.name for d in seeded.scalars(select(Department))}
    for item in spec:
        row = employees[item["id"]]
        assert row.job_title == item["role"]
        assert departments[row.department_id] == item["cost_centre"]  # cost centre = department
        assert row.pay_group == DEMO_PAY_GROUP
        assert row.status == "active" and row.employment_type == "permanent"
        company = seeded.get(Company, row.company_id)
        assert company.code == "MCUK"
        salary = seeded.scalars(
            select(EmployeeSalary).where(EmployeeSalary.employee_id == row.id)
        ).all()
        assert [s.annual_salary_minor for s in salary] == [item["annual_salary_minor"]]
        elements = seeded.scalars(
            select(EmployeePayElement).where(EmployeePayElement.employee_id == row.id)
        ).all()
        allowances = [e for e in elements if e.kind == "allowance"]
        deductions = [e for e in elements if e.kind == "post_tax_deduction"]
        allowance = item["allowance"]
        if allowance["monthly_minor"]:
            assert [(a.name, a.monthly_minor) for a in allowances] == [
                (allowance["name"], allowance["monthly_minor"])
            ]
        else:
            assert allowances == []
        deduction = item.get("post_tax_deduction")
        if isinstance(deduction, dict):
            assert [(d.name, d.monthly_minor) for d in deductions] == [
                (deduction["name"], deduction["minor"])
            ]
        else:
            assert item["post_tax_deduction_minor"] == 0 and deductions == []
    assert {e.employee_number for e in employees.values() if e.pay_group == DEMO_PAY_GROUP} == {
        item["id"] for item in spec
    }


def test_allowances_post_to_6020_and_the_deduction_is_a_loan_repayment_on_1190(seeded):
    accounts = dict(seeded.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    elements = seeded.scalars(select(EmployeePayElement)).all()
    assert all(accounts[e.account_id] == "6020" for e in elements if e.kind == "allowance")
    deductions = [e for e in elements if e.kind == "post_tax_deduction"]
    assert len(deductions) == 1 and accounts[deductions[0].account_id] == "1190"
    assert deductions[0].employee_loan_id is not None
    loan = seeded.get(EmployeeLoan, deductions[0].employee_loan_id)
    assert loan.employee_id == deductions[0].employee_id
    spec = _bar("scenario-G.yaml")["inputs"]["employees"]
    payer = next(i["id"] for i in spec if isinstance(i.get("post_tax_deduction"), dict))
    assert seeded.get(Employee, loan.employee_id).employee_number == payer


def test_the_loan_brought_forward_equals_the_scenario_h_opening_of_1190(seeded):
    rows = _bar("scenario-H.yaml")["inputs"]["opening_trial_balance"]["rows"]
    (opening,) = [r for r in rows if r["account"] == "1190"]
    assert "EMP-UK-0047" in opening["detail"]
    loans = seeded.scalars(select(EmployeeLoan)).all()
    assert [loan.balance_bf_minor for loan in loans] == [opening["dr_minor"]]
    assert sum(loan.balance_bf_minor for loan in loans) == opening["dr_minor"]  # register = 1190
    assert (
        loans[0].bf_date.isoformat()
        == _bar("scenario-H.yaml")["inputs"]["opening_trial_balance"]["date"]
    )


# --- employee population -----------------------------------------


def test_250_employees_with_unique_numbers_that_never_collide_with_g(seeded):
    employees = _employees(seeded)
    assert len(employees) == 250
    g_numbers = {i["id"] for i in _bar("scenario-G.yaml")["inputs"]["employees"]}
    generated = {n for n in employees if n not in g_numbers}
    assert len(generated) == 247 and not generated & g_numbers
    for number, employee in employees.items():
        match = re.fullmatch(r"EMP-([A-Z]{2})-(\d{4})", number)
        assert match, number
        company = seeded.get(Company, employee.company_id)
        assert match.group(1) == COUNTRY_CODES[company.code]
    by_company = Counter(seeded.get(Company, e.company_id).code for e in employees.values())
    assert by_company == {"MCUK": 150, "MIEG": 62, "MPME": 38}


def test_employees_are_spread_over_the_cost_centres_of_their_own_company(seeded):
    centres = {c.id: c for c in seeded.scalars(select(CostCentre))}
    used = Counter()
    for employee in _employees(seeded).values():
        centre = centres[employee.cost_centre_id]
        assert centre.company_id == employee.company_id
        assert centre.department_id == employee.department_id
        used[centre.code] += 1
    assert len(used) == 39  # every one of the 39 cost centres has people
    assert employees_in_group(seeded, "MCUK") > 100


def employees_in_group(session: Session, company_code: str) -> int:
    return session.scalar(
        text(
            "SELECT count(*) FROM employees e JOIN companies c ON c.id = e.company_id "
            "WHERE c.code = :c"
        ),
        {"c": company_code},
    )


def test_pay_groups_and_the_not_processed_label(seeded):
    groups = Counter(e.pay_group for e in _employees(seeded).values())
    assert groups == {"UK-MONTHLY-DEMO": 3, "UK-MONTHLY": 147, "DE-MONTHLY": 62, "AE-MONTHLY": 38}
    assert set(groups) == set(PAY_GROUPS)
    assert [code for code, (_c, _l, processed) in PAY_GROUPS.items() if processed] == [
        "UK-MONTHLY-DEMO"
    ]
    for code, (_company, label, processed) in PAY_GROUPS.items():
        assert processed or "not processed in the demo" in label, code
    mcuk = seeded.scalar(select(Company.id).where(Company.code == "MCUK"))
    for employee in _employees(seeded).values():
        if employee.pay_group.startswith("UK-"):
            assert employee.company_id == mcuk


def test_line_managers_are_set_in_the_same_company_and_the_chain_ends_at_the_md(seeded):
    employees = list(_employees(seeded).values())
    by_id = {e.id: e for e in employees}
    heads = [e for e in employees if e.line_manager_employee_id is None]
    assert {seeded.get(Company, e.company_id).code for e in heads} == {"MCUK", "MIEG", "MPME"}
    assert len(heads) == 3 and all(e.job_title == "Managing Director" for e in heads)
    for employee in employees:
        if employee.line_manager_employee_id is None:
            continue
        manager = by_id[employee.line_manager_employee_id]
        assert manager.company_id == employee.company_id and manager.id != employee.id
        seen, cursor = {employee.id}, manager
        while cursor.line_manager_employee_id is not None:
            assert cursor.id not in seen
            seen.add(cursor.id)
            cursor = by_id[cursor.line_manager_employee_id]
        assert cursor.job_title == "Managing Director"


def test_leavers_have_a_leave_date_and_nobody_reports_to_a_leaver(seeded):
    employees = list(_employees(seeded).values())
    leavers = [e for e in employees if e.status == "leaver"]
    assert leavers and all(e.leave_date is not None for e in leavers)
    leaver_ids = {e.id for e in leavers}
    assert not any(e.line_manager_employee_id in leaver_ids for e in employees)
    assert all(e.leave_date is None for e in employees if e.status == "active")
    assert all(e.start_date <= date(2026, 9, 30) for e in employees)


def test_the_generation_is_deterministic_and_equals_the_seeded_rows(seeded):
    rows = employee_rows()
    assert rows == employee_rows()
    employees = _employees(seeded)
    assert [r["number"] for r in rows] == list(employees)
    for row in rows:
        employee = employees[row["number"]]
        assert (employee.first_name, employee.last_name, employee.job_title) == (
            row["first_name"],
            row["last_name"],
            row["job_title"],
        )


# --- linked users -----------------------------------------


def test_linked_users_are_unique_and_of_the_employees_company(seeded):
    linked = [e for e in _employees(seeded).values() if e.user_id is not None]
    assert len({e.user_id for e in linked}) == len(linked) == 34
    users = {u.id: u for u in seeded.scalars(select(User))}
    roles = dict(
        seeded.execute(
            select(UserRole.user_id, Role.code).join(Role, Role.id == UserRole.role_id)
        ).all()
    )
    for employee in linked:
        user = users[employee.user_id]
        assert user.home_company_id == employee.company_id
        assert f"{employee.first_name} {employee.last_name}" == user.full_name
        assert roles[user.id] not in NO_EMPLOYEE_ROLES
    unlinked = {u.username for u in users.values()} - {users[e.user_id].username for e in linked}
    assert unlinked == {"samuel.fenwick", "victoria.lane", "daniel.pryor"}
    # every EMPLOYEE-role user can claim through a linked employee
    assert {users[e.user_id].username for e in linked if roles[e.user_id] == "EMPLOYEE"} == {
        "callum.reid",
        "megan.price",
        "katharina.vogel",
        "maria.santos",
    }


def test_callum_reid_is_linked_to_an_mcuk_employee_whose_manager_is_michael_brennans(seeded):
    users = dict(seeded.execute(select(User.username, User.id)).all())
    employees = list(_employees(seeded).values())
    callum = next(e for e in employees if e.user_id == users["callum.reid"])
    michael = next(e for e in employees if e.user_id == users["michael.brennan"])
    assert callum.line_manager_employee_id == michael.id
    mcuk = seeded.scalar(select(Company.id).where(Company.code == "MCUK"))
    assert callum.company_id == michael.company_id == mcuk
    assert callum.employee_number.startswith("EMP-UK-")
    assert callum.pay_group == "UK-MONTHLY"  # not one of the processed three
    assert callum.employee_number not in {
        i["id"] for i in _bar("scenario-G.yaml")["inputs"]["employees"]
    }
    # the claim chain actors each have a linked employee of the company
    for username in ("michael.brennan", "james.holloway", "sophie.hartley", "richard.ashworth"):
        assert any(e.user_id == users[username] for e in employees), username
    for username in ("rachel.stanton", "hannah.doyle", "lauren.nicholls"):
        assert any(e.user_id == users[username] for e in employees), username


# --- salary history and allocation (D3) -----------------------------------------


def test_every_employee_has_a_positive_salary_history_with_unique_dates(seeded):
    salaries: dict[int, list[EmployeeSalary]] = {}
    for row in seeded.scalars(select(EmployeeSalary).order_by(EmployeeSalary.id)):
        salaries.setdefault(row.employee_id, []).append(row)
    assert set(salaries) == {e.id for e in _employees(seeded).values()}
    history = 0
    for rows in salaries.values():
        assert all(r.annual_salary_minor > 0 for r in rows)
        assert len({r.effective_from for r in rows}) == len(rows)
        history += len(rows) > 1
    assert history > 50  # a salary change history exists for many employees
    assert sum(len(rows) for rows in salaries.values()) == 478


def test_allocation_shares_add_up_to_100_and_follow_d3(seeded):
    employees = _employees(seeded)
    totals: dict[int, str] = {}
    shares: dict[int, list[EmployeeCostAllocation]] = {}
    for row in seeded.scalars(select(EmployeeCostAllocation).order_by(EmployeeCostAllocation.id)):
        shares.setdefault(row.employee_id, []).append(row)
    assert set(shares) == {e.id for e in employees.values()}
    for employee_id, rows in shares.items():
        assert sum(int(r.share.replace(".", "")) for r in rows) == 10000, employee_id
        totals[employee_id] = rows[0].share
    centres = {c.id: c.code for c in seeded.scalars(select(CostCentre))}
    projects = {p.id: p.code for p in seeded.scalars(select(Project))}
    spec = _bar("scenario-G.yaml")["inputs"]["employees"]
    expected = {  # D3: the non-bar demo input of the plan (fixture, not bar)
        spec[0]["id"]: ("MCUK-OPS-100", "LCT"),
        spec[1]["id"]: ("MCUK-COM-100", None),
        spec[2]["id"]: ("MCUK-FIN-100", None),
    }
    for number, (centre, project) in expected.items():
        (row,) = shares[employees[number].id]
        assert (centres[row.cost_centre_id], projects.get(row.project_id), row.share) == (
            centre,
            project,
            "100.00",
        )
    for number, employee in employees.items():
        if number in expected:
            continue
        (row,) = shares[employee.id]
        assert row.cost_centre_id == employee.cost_centre_id and row.project_id is None
        assert row.share == "100.00"


# --- payroll rule set == scenario G -----------------------------------------


def test_the_seeded_rule_set_equals_scenario_g_for_every_value_and_the_warning(seeded):
    inputs = _bar("scenario-G.yaml")["inputs"]
    rules = inputs["illustrative_rules"]
    (rule_set,) = seeded.scalars(select(PayrollRuleSet)).all()
    assert rule_set.code == "UK-ILLUSTRATIVE-2026"
    assert seeded.get(Company, rule_set.company_id).code == inputs["run"]["entity"] == "MCUK"
    assert rule_set.is_illustrative is True
    assert rule_set.scope_warning == inputs["scope_warning"]  # verbatim
    assert rule_set.hours_divisor == int(re.search(r"/ (\d+)", rules["hourly_rate"])[1])
    assert Decimal(rule_set.overtime_multiplier) == Decimal(
        re.search(r"x ([\d.]+) x", rules["overtime"])[1]
    )
    assert rule_set.employee_pension_pct == rules["employee_pension"]["rate_pct"]
    assert rule_set.employer_pension_pct == rules["employer_pension"]["rate_pct"]
    assert rule_set.income_tax_pct == rules["income_tax"]["rate_pct"]
    assert rule_set.income_tax_threshold_minor == rules["income_tax"]["threshold_minor"]
    assert rule_set.employee_nic_pct == rules["employee_nic"]["rate_pct"]
    assert rule_set.employee_nic_threshold_minor == rules["employee_nic"]["threshold_minor"]
    assert rule_set.employer_nic_pct == rules["employer_nic"]["rate_pct"]
    assert rule_set.employer_nic_threshold_minor == rules["employer_nic"]["threshold_minor"]
    assert "illustrative" in rule_set.label and "not HMRC" in rule_set.label
    assert rule_set.effective_from <= date.fromisoformat(inputs["run"]["pay_period_start"])


# --- expense categories -----------------------------------------


def test_expense_categories_per_company_map_to_the_new_accounts_and_are_illustrative(seeded):
    accounts = dict(seeded.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    companies = dict(seeded.execute(select(Company.id, Company.code)).all())
    rows = seeded.scalars(select(ExpenseCategory).order_by(ExpenseCategory.id)).all()
    per_company: dict[str, list[ExpenseCategory]] = {}
    for row in rows:
        per_company.setdefault(companies[row.company_id], []).append(row)
    assert {code: len(v) for code, v in per_company.items()} == {"MCUK": 6, "MIEG": 6, "MPME": 6}
    for code, categories in per_company.items():
        assert {accounts[c.account_id] for c in categories} == {"6200", "6210", "6220"}, code
        assert all(c.is_illustrative and c.is_active for c in categories)
        (mileage,) = [c for c in categories if c.per == "mile"]
        assert accounts[mileage.account_id] == "6210"
        assert mileage.mileage_rate_minor > 0 and mileage.policy_limit_minor is None
        assert [c.mileage_rate_minor for c in categories if c.per != "mile"] == [None] * 5
        assert all(c.policy_limit_minor > 0 for c in categories if c.per != "mile")
        assert sum(accounts[c.account_id] == "6220" for c in categories) == 1


# --- determinism and reset -----------------------------------------


def test_two_resets_give_identical_tables_by_sha256(engine):
    digests = []
    for reset in (False, True, True):
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset)
        assert report.ok
        assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
        with SessionLocal(bind=engine) as session:
            digests.append(table_digest(session))
    assert len(set(digests)) == 1


def test_reset_clears_day7_records_and_reseeds_identically(engine):
    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        clean = table_digest(session)
        employee = session.scalars(select(Employee).where(Employee.user_id.is_(None))).first()
        session.execute(
            text(
                "INSERT INTO payroll_runs (company_id, run_number, pay_group, period_id, "
                "pay_period_start, pay_period_end, pay_date, gl_date, bank_account_id, "
                "rule_set_id, prepared_by_user_id, prepared_at, created_at, updated_at) "
                "SELECT :c, 'RUN-TEST', 'UK-MONTHLY', p.id, "
                "'2026-11-01', '2026-11-30', '2026-11-27', '2026-11-27', "
                "(SELECT id FROM bank_accounts LIMIT 1), (SELECT id FROM payroll_rule_sets), "
                "(SELECT id FROM users LIMIT 1), '2026-11-02 09:00:00', '2026-11-02 09:00:00', "
                "'2026-11-02 09:00:00' "
                "FROM financial_periods p "
                "WHERE p.company_id = :c AND p.end_date = '2026-11-30'"
            ),
            {"c": employee.company_id},
        )
        session.commit()
        assert session.scalar(text("SELECT count(*) FROM payroll_runs")) == 1
    assert run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True).ok
    with SessionLocal(bind=engine) as session:
        assert table_digest(session) == clean
        assert session.scalar(text("SELECT count(*) FROM payroll_runs")) == 0
