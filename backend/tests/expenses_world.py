"""Fixtures and helpers for the Day 7 expenses and requisition engine tests (no tests here).

Builds on `ap_world` (migrated temp database with reference data, chart, projects, bar parties and
the demo actors) and adds, each get-or-create by code so the helpers work with and without piece
P4's seed rows:

- accounts 2240 Employee expenses payable, 6200 Travel and subsistence, 6210 Mileage, 6220 Tools,
  PPE and site sundries (P4 adds them to gl_reference; the world adds any that are missing);
- bank account BA-UK-GBP-02 on GL 1011 (the demo reimbursement account, decision D4);
- users `callum.reid` (claimant), employees EMP-UK-0200 (line manager, user michael.brennan),
  EMP-UK-0201 (claimant, user callum.reid, manager 0200), EMP-UK-0202 (no line manager),
  EMP-UK-0203 (manager 0200, no linked user);
- expense categories with ILLUSTRATIVE limits and mileage rate (test values, not bar figures).

Demo choices (decision D4, not bar): MCUK, November 2026, project MRD, reimbursement from
BA-UK-GBP-02. Test modules re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    expenses_template = expenses_world.expenses_template
    ex = expenses_world.ex
"""

import shutil
from datetime import date
from pathlib import Path

import ap_world
import gl_world
import pytest
from approval_world import grant_roles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.engines import expenses as expenses_engine
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    CostCentre,
    Department,
    Employee,
    ExpenseCategory,
    JournalHeader,
    User,
)

NOV = date(2026, 11, 10)
CLAIMANT_USER = "callum.reid"
MANAGER_USER = "michael.brennan"
FINANCE_USER = "james.holloway"
PREPARER_USER = "sophie.hartley"
BATCH_APPROVER_USER = "richard.ashworth"
BANK_CODE = "BA-UK-GBP-02"
BANK_GL = "1011"
DEMO_PROJECT = "MRD"

ACCOUNTS = (
    ("2240", "Employee expenses payable", "liability", "Cr"),
    ("6200", "Travel and subsistence", "expense", "Dr"),
    ("6210", "Mileage", "expense", "Dr"),
    ("6220", "Tools, PPE and site sundries", "expense", "Dr"),
)
# code -> (name, account, policy_limit_minor, per, mileage_rate_minor): illustrative test values.
CATEGORIES = {
    "TRAVEL": ("Travel", "6200", 15000, "item", None),
    "MEALS": ("Meals and subsistence", "6200", 2500, "day", None),
    "MILEAGE": ("Mileage", "6210", None, "mile", 45),
    "TOOLS": ("Tools, PPE and site sundries", "6220", 10000, "item", None),
    "OTHER": ("Other (no limit)", "6220", None, "item", None),
}
# number -> (first name, last name, user, manager number)
EMPLOYEES = {
    "EMP-UK-0200": ("Michael", "Brennan", MANAGER_USER, None),
    "EMP-UK-0201": ("Callum", "Reid", CLAIMANT_USER, "EMP-UK-0200"),
    "EMP-UK-0202": ("Nora", "Nomanager", None, None),
    "EMP-UK-0203": ("Paul", "Nologin", None, "EMP-UK-0200"),
}


def ensure_accounts(session: Session) -> None:
    for code, name, kind, side in ACCOUNTS:
        if session.scalars(select(ChartOfAccount.id).where(ChartOfAccount.code == code)).first():
            continue
        session.add(
            ChartOfAccount(
                code=code,
                name=name,
                account_type=kind,
                normal_side=side,
                is_contra=False,
                is_active=True,
            )
        )
    session.flush()


def ensure_user(session: Session, username: str, company_id: int) -> User:
    found = session.scalars(select(User).where(User.username == username)).first()
    if found is not None:
        return found
    user = User(
        username=username,
        email=f"{username}@marrenby-construction.example",
        full_name=username.replace(".", " ").title(),
        job_title="Test user",
        home_company_id=company_id,
        department_id=session.scalars(select(Department.id)).first(),
        password_hash="x",
    )
    session.add(user)
    session.flush()
    grant_roles(session, (username,))  # Day 9 P4: approver roles for the new users
    return user


def ensure_bank_account(
    session: Session, company_id: int, code: str = BANK_CODE, gl_code: str = BANK_GL
) -> BankAccount:
    found = session.scalars(select(BankAccount).where(BankAccount.code == code)).first()
    if found is not None:
        return found
    account = BankAccount(
        company_id=company_id,
        code=code,
        name=f"Bank account {code}",
        bank_name="Synthetic Bank plc (demo)",
        masked_account_number="SYN-****0002",
        currency_code="GBP",
        purpose="payroll",
        gl_account_id=session.scalars(
            select(ChartOfAccount.id).where(ChartOfAccount.code == gl_code)
        ).one(),
    )
    session.add(account)
    session.flush()
    return account


def ensure_category(
    session: Session,
    company_id: int,
    code: str,
    name: str,
    account_code: str,
    limit: int | None,
    per: str,
    rate: int | None,
) -> ExpenseCategory:
    found = session.scalars(
        select(ExpenseCategory).where(
            ExpenseCategory.company_id == company_id, ExpenseCategory.code == code
        )
    ).first()
    if found is not None:
        return found
    category = ExpenseCategory(
        company_id=company_id,
        code=code,
        name=name,
        account_id=session.scalars(
            select(ChartOfAccount.id).where(ChartOfAccount.code == account_code)
        ).one(),
        policy_limit_minor=limit,
        per=per,
        mileage_rate_minor=rate,
        is_illustrative=True,
    )
    session.add(category)
    session.flush()
    return category


def ensure_employee(
    session: Session,
    company_id: int,
    number: str,
    first: str,
    last: str,
    *,
    user: str | None = None,
    manager: str | None = None,
) -> Employee:
    found = session.scalars(select(Employee).where(Employee.employee_number == number)).first()
    if found is not None:
        return found
    cost_centre = session.scalars(
        select(CostCentre).where(CostCentre.company_id == company_id).order_by(CostCentre.id)
    ).first()
    manager_row = (
        session.scalars(select(Employee).where(Employee.employee_number == manager)).one()
        if manager
        else None
    )
    employee = Employee(
        company_id=company_id,
        employee_number=number,
        first_name=first,
        last_name=last,
        job_title="Test employee",
        department_id=cost_centre.department_id,
        cost_centre_id=cost_centre.id,
        employment_type="permanent",
        pay_group="UK-MONTHLY",
        start_date=date(2024, 1, 1),
        line_manager_employee_id=manager_row.id if manager_row else None,
        user_id=session.scalars(select(User.id).where(User.username == user)).one()
        if user
        else None,
    )
    session.add(employee)
    session.flush()
    return employee


def ensure_expenses_data(session: Session) -> None:
    """Accounts, bank account, users, employees and categories (idempotent, get-or-create)."""
    mcuk = session.scalars(select(Company.id).where(Company.code == "MCUK")).one()
    ensure_accounts(session)
    ensure_bank_account(session, mcuk)
    ensure_user(session, CLAIMANT_USER, mcuk)
    for number, (first, last, user, manager) in EMPLOYEES.items():
        ensure_employee(session, mcuk, number, first, last, user=user, manager=manager)
    for code, (name, account, limit, per, rate) in CATEGORIES.items():
        ensure_category(session, mcuk, code, name, account, limit, per, rate)
    session.flush()


@pytest.fixture(scope="module")
def expenses_template(ap_template, tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("expenses_world") / "template.sqlite3"
    shutil.copy(ap_template, path)
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        ensure_expenses_data(session)
        session.commit()
    engine.dispose()
    return path


class Ex(ap_world.Ap):
    """The AP world plus expense helpers."""

    def employee(self, number: str = "EMP-UK-0201") -> Employee:
        return self.session.scalars(
            select(Employee).where(Employee.employee_number == number)
        ).one()

    def bank(self) -> BankAccount:
        return self.session.scalars(select(BankAccount).where(BankAccount.code == BANK_CODE)).one()

    def journal_count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(JournalHeader))

    def line(self, category: str = "TRAVEL", amount: int = 4200, **extra) -> dict:
        line = {
            "expense_date": NOV,
            "category_code": category,
            "description": f"{category.title()} line",
            "amount_minor": amount,
            "project_code": DEMO_PROJECT,
        }
        if category == "MILEAGE":
            line.pop("amount_minor")
            line["miles_centi"] = 2500
        line.update(extra)
        return line

    def draft(self, lines: list[dict] | None = None, number: str = "EMP-UK-0201", **extra):
        """A draft claim by the employee's own user (callum.reid for EMP-UK-0201)."""
        employee = self.employee(number)
        user = employee.user_id or self.u(PREPARER_USER)
        return expenses_engine.create_claim(
            self.session,
            user,
            {
                "employee_number": number,
                "purpose": "Site visit, November",
                "claim_date": NOV,
                "lines": lines if lines is not None else [self.line()],
                **extra,
            },
        )

    def submitted(self, lines: list[dict] | None = None, **extra):
        claim = self.draft(lines, **extra)
        expenses_engine.submit_claim(
            self.session, claim.claimant_user_id or claim.created_by_user_id, claim.id
        )
        return claim

    def manager_approved(self, lines: list[dict] | None = None, **extra):
        claim = self.submitted(lines, **extra)
        expenses_engine.manager_approve(self.session, self.u(MANAGER_USER), claim.id)
        return claim

    def approved(self, lines: list[dict] | None = None, gl_date: date | None = None, **extra):
        claim = self.manager_approved(lines, **extra)
        expenses_engine.finance_approve(self.session, self.u(FINANCE_USER), claim.id, gl_date)
        return claim


@pytest.fixture
def ex(expenses_template, tmp_path):
    path = Path(shutil.copy(expenses_template, tmp_path / "expenses.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield Ex(
            session=session,
            company_ids={c: i for c, i in session.execute(select(Company.code, Company.id))},
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine.dispose()


# Keep gl_world importable for re-export in test modules.
world_template = gl_world.world_template
