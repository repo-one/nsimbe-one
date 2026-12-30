"""Fixtures and helpers for the Day 7 payroll engine tests (no tests in this module).

Builds on `gl_world` (migrated temp database with reference data, chart, projects, users and a
1010 bank account per company) and installs the payroll data of scenario G, read from the frozen
YAML at run time: the stored rule set (`inputs.illustrative_rules`), the three employees (role,
cost centre, salary, allowance, post-tax deduction) with their season ticket loan b/f from
scenario H's opening 1190. Everything the bar leaves open (pay group, names, start dates,
allocation shares, actors) comes from `fixtures/day7_demo.yaml`. Rows are get-or-create by
employee number / rule set code / department name, so the same helper works in a world that
already holds them (the Day 7 seed adds the same rows).

Test modules re-export the fixtures:

    world_template = gl_world.world_template
    pay_template = payroll_world.pay_template
    pw = payroll_world.pw
"""

import re
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import gl_world
import pytest
import yaml
from approval_world import grant_roles
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.engines import payroll
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    CostCentre,
    Department,
    Employee,
    EmployeeCostAllocation,
    EmployeeLoan,
    EmployeePayElement,
    EmployeeSalary,
    JournalHeader,
    PayrollRuleSet,
    Project,
    User,
)

BAR = gl_world.BAR
FIXTURES = Path(__file__).resolve().parent / "fixtures"
DEMO = yaml.safe_load((FIXTURES / "day7_demo.yaml").read_text(encoding="utf-8"))


def scenario(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


G = scenario("G")
H = scenario("H")
G_INPUTS = G["inputs"]
RULES = G_INPUTS["illustrative_rules"]
RUN = G_INPUTS["run"]
EXPECTED = G["expected"]


def journal_spec(label: str) -> dict:
    return next(item for item in EXPECTED["journals"] if item["id"] == label)


def centi(hours) -> int:
    """Hours as written in the YAML (12.0, 6.5) to centi-hours."""
    return int((Decimal(str(hours)) * 100).to_integral_value())


def rule_values() -> dict:
    """The stored rule set columns, parsed from `inputs.illustrative_rules` of the YAML."""
    divisor = int(re.search(r"/\s*(\d+)", RULES["hourly_rate"]).group(1))
    multiplier = re.search(r"hours x ([\d.]+) x", RULES["overtime"]).group(1)
    return {
        "hours_divisor": divisor,
        "overtime_multiplier": multiplier,
        "employee_pension_pct": RULES["employee_pension"]["rate_pct"],
        "employer_pension_pct": RULES["employer_pension"]["rate_pct"],
        "income_tax_pct": RULES["income_tax"]["rate_pct"],
        "income_tax_threshold_minor": RULES["income_tax"]["threshold_minor"],
        "employee_nic_pct": RULES["employee_nic"]["rate_pct"],
        "employee_nic_threshold_minor": RULES["employee_nic"]["threshold_minor"],
        "employer_nic_pct": RULES["employer_nic"]["rate_pct"],
        "employer_nic_threshold_minor": RULES["employer_nic"]["threshold_minor"],
    }


# --- data installation (get-or-create) -----------------------------------------------------


def ensure_user(session: Session, username: str, company_id: int) -> int:
    found = session.scalars(select(User.id).where(User.username == username)).first()
    if found is not None:
        return found
    user = User(
        username=username,
        email=f"{username}@marrenby-construction.example",
        full_name=username.replace(".", " ").title(),
        job_title="Test user",
        home_company_id=company_id,
        department_id=session.scalars(select(User.department_id)).first(),
        password_hash="x",
    )
    session.add(user)
    session.flush()
    grant_roles(session, (username,))  # Day 9 P4: approver roles for the new users
    return user.id


def ensure_cost_centre(session: Session, company_id: int, department_name: str) -> CostCentre:
    department = session.scalars(
        select(Department).where(Department.name == department_name)
    ).first()
    if department is None:
        department = Department(code=department_name[:4].upper(), name=department_name)
        session.add(department)
        session.flush()
    found = session.scalars(
        select(CostCentre).where(
            CostCentre.company_id == company_id, CostCentre.department_id == department.id
        )
    ).first()
    if found is not None:
        return found
    company_code = session.get(Company, company_id).code
    found = CostCentre(
        code=f"CC-{company_code}-{department.code}",
        name=f"{department_name} - {company_code}",
        company_id=company_id,
        department_id=department.id,
    )
    session.add(found)
    session.flush()
    return found


def ensure_rule_set(session: Session, company_id: int) -> PayrollRuleSet:
    spec = DEMO["rule_set"]
    found = session.scalars(
        select(PayrollRuleSet).where(PayrollRuleSet.code == spec["code"])
    ).first()
    if found is not None:
        return found
    found = PayrollRuleSet(
        company_id=company_id,
        code=spec["code"],
        label=spec["label"],
        is_illustrative=True,
        effective_from=date.fromisoformat(spec["effective_from"]),
        scope_warning=G_INPUTS["scope_warning"],
        **rule_values(),
    )
    session.add(found)
    session.flush()
    return found


def account_id(session: Session, code: str) -> int:
    return session.scalars(select(ChartOfAccount.id).where(ChartOfAccount.code == code)).one()


def add_employee(
    session: Session,
    company_id: int,
    number: str,
    *,
    first_name: str,
    last_name: str,
    job_title: str,
    department: str,
    annual_salary_minor: int,
    start_date: str,
    pay_group: str | None = None,
    salary_from: str = "2026-04-01",
) -> Employee:
    found = session.scalars(select(Employee).where(Employee.employee_number == number)).first()
    if found is not None:
        return found
    cost_centre = ensure_cost_centre(session, company_id, department)
    employee = Employee(
        company_id=company_id,
        employee_number=number,
        first_name=first_name,
        last_name=last_name,
        job_title=job_title,
        department_id=cost_centre.department_id,
        cost_centre_id=cost_centre.id,
        employment_type="permanent",
        pay_group=pay_group or DEMO["pay_group"],
        start_date=date.fromisoformat(start_date),
    )
    session.add(employee)
    session.flush()
    session.add(
        EmployeeSalary(
            employee_id=employee.id,
            annual_salary_minor=annual_salary_minor,
            effective_from=date.fromisoformat(salary_from),
        )
    )
    session.flush()
    return employee


def add_pay_element(
    session: Session,
    employee: Employee,
    kind: str,
    name: str,
    monthly_minor: int,
    account_code: str,
    *,
    loan: EmployeeLoan | None = None,
    effective_from: str | None = None,
) -> EmployeePayElement:
    element = EmployeePayElement(
        employee_id=employee.id,
        kind=kind,
        name=name,
        monthly_minor=monthly_minor,
        account_id=account_id(session, account_code),
        employee_loan_id=loan.id if loan else None,
        effective_from=date.fromisoformat(effective_from or DEMO["pay_elements"]["effective_from"]),
    )
    session.add(element)
    session.flush()
    return element


def install_payroll_data(session: Session, company_ids: dict[str, int]) -> None:
    """The stored rule set, the three scenario G employees with pay elements, allocation shares and
    the season ticket loan (b/f = scenario H's opening 1190), and the demo actor users."""
    mcuk = company_ids["MCUK"]
    for username in DEMO["actors"].values():
        ensure_user(session, username, mcuk)
    ensure_rule_set(session, mcuk)
    elements = DEMO["pay_elements"]
    opening = H["inputs"]["opening_trial_balance"]
    bf_minor = next(row["dr_minor"] for row in opening["rows"] if row["account"] == "1190")
    for spec in G_INPUTS["employees"]:
        number = spec["id"]
        if session.scalars(select(Employee.id).where(Employee.employee_number == number)).first():
            continue
        demo = DEMO["employees"][number]
        employee = add_employee(
            session,
            mcuk,
            number,
            first_name=demo["first_name"],
            last_name=demo["last_name"],
            job_title=spec["role"],
            department=spec["cost_centre"],
            annual_salary_minor=spec["annual_salary_minor"],
            start_date=demo["start_date"],
            salary_from=demo["salary_effective_from"],
        )
        allowance = spec["allowance"]
        if allowance["monthly_minor"] > 0:
            add_pay_element(
                session,
                employee,
                "allowance",
                allowance["name"],
                allowance["monthly_minor"],
                elements["allowance_account"],
            )
        deduction = spec.get("post_tax_deduction")
        if deduction:
            loan = EmployeeLoan(
                employee_id=employee.id,
                description=elements["loan_description"],
                balance_bf_minor=bf_minor,
                bf_date=date.fromisoformat(opening["date"]),
            )
            session.add(loan)
            session.flush()
            add_pay_element(
                session,
                employee,
                "post_tax_deduction",
                deduction["name"],
                deduction["minor"],
                elements["loan_deduction_account"],
                loan=loan,
            )
        for share in demo["allocations"]:
            project = (
                session.scalars(select(Project.id).where(Project.code == share["project"])).one()
                if share.get("project")
                else None
            )
            session.add(
                EmployeeCostAllocation(
                    employee_id=employee.id,
                    cost_centre_id=employee.cost_centre_id,
                    project_id=project,
                    share=share["share"],
                    effective_from=date.fromisoformat(demo["salary_effective_from"]),
                )
            )
    session.flush()


# --- fixtures -------------------------------------------------------------------------------


class Pay(gl_world.World):
    """The GL world plus payroll helpers. `u('lauren.nicholls')` is a user id."""

    def u(self, username: str) -> int:
        return self.user_ids[username]

    @property
    def preparer(self) -> int:  # type: ignore[override]
        return self.user_ids[DEMO["actors"]["preparer"]]

    @property
    def approver(self) -> int:  # type: ignore[override]
        return self.user_ids[DEMO["actors"]["approver"]]


def _refresh_users(world: gl_world.World) -> Pay:
    return Pay(
        session=world.session,
        company_ids=world.company_ids,
        user_ids=dict(world.session.execute(select(User.username, User.id)).all()),
    )


@pytest.fixture(scope="module")
def pay_template(world_template, tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("pay_world") / "template.sqlite3"
    shutil.copy(world_template, path)
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        company_ids = dict(session.execute(select(Company.code, Company.id)).all())
        install_payroll_data(session, company_ids)
        session.commit()
    engine.dispose()
    return path


@pytest.fixture
def pw(pay_template, tmp_path):
    path = Path(shutil.copy(pay_template, tmp_path / "pay.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield _refresh_users(
            gl_world.World(
                session=session,
                company_ids=dict(session.execute(select(Company.code, Company.id)).all()),
                user_ids={},
            )
        )
    engine.dispose()


def pay_world_from(session: Session) -> Pay:
    """A `Pay` over any session (e.g. the Day 4 `recon` world) after installing payroll data."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    install_payroll_data(session, company_ids)
    return _refresh_users(gl_world.World(session=session, company_ids=company_ids, user_ids={}))


# --- helpers that walk the engine ----------------------------------------------------------


def bank_account_id(session: Session, company_id: int, gl_code: str | None = None) -> int:
    code = gl_code or RUN["net_pay_paid_from"]
    return session.scalars(
        select(BankAccount.id)
        .join(ChartOfAccount, ChartOfAccount.id == BankAccount.gl_account_id)
        .where(BankAccount.company_id == company_id, ChartOfAccount.code == code)
    ).first()


def run_data(pw: Pay, **overrides) -> dict:
    """Inputs of `create_payroll_run` for the bar run (ids, dates, pay-from account: the YAML)."""
    data = {
        "company_id": pw.mcuk,
        "run_number": RUN["id"],
        "pay_group": DEMO["pay_group"],
        "pay_period_start": RUN["pay_period_start"],
        "pay_period_end": RUN["pay_period_end"],
        "pay_date": RUN["pay_date"],
        "gl_date": RUN["gl_date"],
        "bank_account_id": bank_account_id(pw.session, pw.mcuk),
    }
    data.update(overrides)
    return data


def bar_overtime() -> list[dict]:
    return [
        {"employee_number": spec["id"], "overtime_hours_centi": centi(spec["overtime_hours"])}
        for spec in G_INPUTS["employees"]
    ]


def new_run(pw: Pay, **overrides):
    return payroll.create_payroll_run(pw.session, pw.preparer, run_data(pw, **overrides))


def calculated_run(pw: Pay, **overrides):
    run = new_run(pw, **overrides)
    payroll.set_run_inputs(pw.session, pw.preparer, run.id, bar_overtime())
    payroll.calculate_run(pw.session, pw.preparer, run.id)
    return run


def submitted_run(pw: Pay, **overrides):
    run = calculated_run(pw, **overrides)
    payroll.submit_run(pw.session, pw.preparer, run.id)
    return run


def approved_run(pw: Pay, **overrides):
    run = submitted_run(pw, **overrides)
    payroll.approve_run(pw.session, pw.approver, run.id)
    return run


def post_loan_opening(pw: Pay) -> JournalHeader:
    """H's opening 1190 balance as an opening-balance journal (Dr 1190 / Cr 3100), for worlds that
    have no opening balances yet."""
    opening = H["inputs"]["opening_trial_balance"]
    amount = next(row["dr_minor"] for row in opening["rows"] if row["account"] == "1190")
    journal = service.create_draft(
        pw.session,
        pw.u("james.holloway"),
        JournalInput(
            company_id=pw.mcuk,
            journal_type="standard",
            gl_date=date.fromisoformat(opening["date"]),
            description="Opening balance: employee loans",
            reference=f"OPENING-{opening['date']}",
            lines=[LineInput("1190", "Dr", amount), LineInput("3100", "Cr", amount)],
            source="opening_balance",
        ),
    )
    service.submit(pw.session, pw.u("james.holloway"), journal.id)
    service.approve(pw.session, pw.approver, journal.id)
    service.post(pw.session, pw.approver, journal.id)
    return journal


def post_stand_in(pw: Pay, *, reference: str | None = None, amount_delta: int = 0, **changes):
    """A manual stand-in for the run's net pay, like Day 4's L5: the lines of G-J2 from the YAML,
    prepared by james.holloway, approved and posted by richard.ashworth. `amount_delta` and
    `changes` (`gl_date`, `extra_line`) make a deliberately different journal."""
    spec = journal_spec("G-J2")
    amount = spec["lines"][0]["txn_amount_minor"] + amount_delta
    lines = [LineInput(line["account"], line["side"], amount) for line in spec["lines"]]
    if changes.get("extra_line"):
        lines.append(LineInput("6000", "Dr", 100))
        lines.append(LineInput("1010", "Cr", 100))
    james = pw.u(DEMO["actors"]["standin_preparer"])
    approver = pw.u(DEMO["actors"]["standin_approver"])
    journal = service.create_draft(
        pw.session,
        james,
        JournalInput(
            company_id=pw.mcuk,
            journal_type="standard",
            gl_date=date.fromisoformat(changes.get("gl_date", spec["gl_date"])),
            description="Manual stand-in for the October net pay",
            reference=reference if reference is not None else RUN["id"],
            lines=lines,
        ),
    )
    service.submit(pw.session, james, journal.id)
    service.approve(pw.session, approver, journal.id)
    service.post(pw.session, approver, journal.id)
    return journal
