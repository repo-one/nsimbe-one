"""Day 7 payroll seed data: the stored illustrative rule set and the pay data of employees
(docs/architecture/day-07-plan.md, AC1, AC2, AC5).

* `UK-ILLUSTRATIVE-2026` (MCUK) carries exactly `inputs.illustrative_rules` and
  `inputs.scope_warning` of `docs/financial-rules/bar/scenario-G.yaml`. The values are carried here
  (the seed does not read the bar folder); `tests/test_seed_day7.py` asserts seeded == YAML for
  every rule value and the warning, so a drift between the two breaks a test. `is_illustrative` is
  1: the rules are flat illustrative rules, not HMRC tables (CONVENTIONS section 7).
* Pay elements: the scenario-G allowances (account 6020) and the EMP-UK-0047 season ticket loan
  repayment (post-tax deduction on 1190, linked to its `employee_loans` row whose brought-forward
  balance is the scenario-H opening of 1190; the test reads scenario-H). The employees of the other
  cost centres get a few demonstration allowances (site staff and managers); they are in pay groups
  that are not processed in the demo. No other loan exists, so the loans register equals 1190.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.demo_data.employees import CURRENCY_PERCENT, employee_rows
from app.models import (
    ChartOfAccount,
    Company,
    Employee,
    EmployeeLoan,
    EmployeePayElement,
    PayrollRuleSet,
)

RULE_SET_COMPANY = "MCUK"
RULE_SET = {
    "code": "UK-ILLUSTRATIVE-2026",
    "label": "UK illustrative payroll rules 2026 (flat rules, not HMRC tables)",
    "effective_from": date(2026, 4, 1),
    "hours_divisor": 1950,
    "overtime_multiplier": "1.5",
    "employee_pension_pct": "5",
    "employer_pension_pct": "8",
    "income_tax_pct": "20",
    "income_tax_threshold_minor": 104750,
    "employee_nic_pct": "8",
    "employee_nic_threshold_minor": 104800,
    "employer_nic_pct": "15",
    "employer_nic_threshold_minor": 41667,
    "scope_warning": (
        "Statutory payroll is outside the validated scope of this demonstration. The tax, NIC and "
        "pension rules are illustrative flat rules, not HMRC tax tables."
    ),
}

ALLOWANCE_ACCOUNT = "6020"
LOAN_ACCOUNT = "1190"

# scenario-G.yaml inputs.employees: allowance name and monthly amount; the post-tax deduction.
G_ALLOWANCES = {
    "EMP-UK-0012": ("Site allowance", 25000),
    "EMP-UK-0047": ("Car allowance", 40000),
}
G_DEDUCTIONS = {"EMP-UK-0047": ("Season ticket loan repayment", 15000)}
G_DEDUCTION_FROM = date(2026, 10, 1)

# EMP-UK-0047's season ticket loan: brought forward at the scenario-H opening date and balance.
LOAN_EMPLOYEE = "EMP-UK-0047"
LOAN_DESCRIPTION = "Season ticket loan"
LOAN_BF_MINOR = 165000
LOAN_BF_DATE = date(2026, 9, 30)

# Demonstration allowances of the other employees (GBP major units, scaled by company currency).
SITE_ALLOWANCE_MAJOR = 200  # site staff of the Operations cost centres
CAR_ALLOWANCE_MAJOR = 350  # cost centre managers


def insert_rule_set(session: Session) -> None:
    company_id = session.scalar(select(Company.id).where(Company.code == RULE_SET_COMPANY))
    session.add(PayrollRuleSet(company_id=company_id, is_illustrative=True, **RULE_SET))
    session.flush()


def _scaled_minor(company_code: str, gbp_major: int) -> int:
    major = (gbp_major * CURRENCY_PERCENT[company_code] // 100 + 5) // 10 * 10  # nearest 10
    return major * 100


def pay_element_rows() -> list[dict]:
    """(employee number, kind, name, monthly minor, account code, effective from/to) in insert
    order. The G allowances and the deduction come from scenario G; the rest are demo values."""
    rows: list[dict] = []
    for row in employee_rows():
        allowance = None
        if row["kind"] == "scenario_g":
            allowance = G_ALLOWANCES.get(row["number"])
        elif row["kind"] == "manager":
            allowance = ("Car allowance", _scaled_minor(row["company"], CAR_ALLOWANCE_MAJOR))
        elif row["kind"] == "staff" and row["cost_centre"].split("-")[1] == "OPS":
            allowance = ("Site allowance", _scaled_minor(row["company"], SITE_ALLOWANCE_MAJOR))
        if allowance:
            rows.append(
                {
                    "number": row["number"],
                    "kind": "allowance",
                    "name": allowance[0],
                    "monthly_minor": allowance[1],
                    "account": ALLOWANCE_ACCOUNT,
                    "effective_from": row["start_date"],
                    "effective_to": row["leave_date"],
                }
            )
        deduction = G_DEDUCTIONS.get(row["number"])
        if deduction:
            rows.append(
                {
                    "number": row["number"],
                    "kind": "post_tax_deduction",
                    "name": deduction[0],
                    "monthly_minor": deduction[1],
                    "account": LOAN_ACCOUNT,
                    "effective_from": G_DEDUCTION_FROM,
                    "effective_to": None,
                }
            )
    return rows


def insert_pay_elements(session: Session) -> None:
    """The loan, the allowances and the repayment deduction; employees and the chart must exist."""
    accounts = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())
    employee_ids = dict(session.execute(select(Employee.employee_number, Employee.id)).all())
    loan = EmployeeLoan(
        employee_id=employee_ids[LOAN_EMPLOYEE],
        description=LOAN_DESCRIPTION,
        balance_bf_minor=LOAN_BF_MINOR,
        bf_date=LOAN_BF_DATE,
        created_at=SEED_TIMESTAMP,
    )
    session.add(loan)
    session.flush()
    for row in pay_element_rows():
        session.add(
            EmployeePayElement(
                employee_id=employee_ids[row["number"]],
                kind=row["kind"],
                name=row["name"],
                monthly_minor=row["monthly_minor"],
                account_id=accounts[row["account"]],
                employee_loan_id=loan.id if row["kind"] == "post_tax_deduction" else None,
                effective_from=row["effective_from"],
                effective_to=row["effective_to"],
            )
        )
    session.flush()
