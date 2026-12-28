"""Day 7 data-quality checks (workforce, payroll and expenses integrity); run by
`run_data_quality`.

The master-data checks run on the seeded data and PASS there: employee master integrity (250
employees, numbers, company/department/cost centre consistency, managers and linked users of the
employee's company), employee pay data (salary history, pay elements on the right accounts, the
loan register), the stored payroll rule set against its carried values, memo allocation shares
adding up to 100.00 and the expense categories. The reconciliation and workflow checks (1190 loans
against the ledger, 2240 sub-ledger against the ledger, payroll run journal ties, segregation of
duties on runs, claims and batches) are real functions that run on any database; the seed stores no
payroll run, claim or batch and posts nothing, so they report NOT APPLICABLE on a fresh seed, never
PASS on empty data. The tests build the records directly and corrupt them to show every check can
fail.
"""

import re
from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.demo_data.employees import COUNTRY_CODES, DEMO_PAY_GROUP, G_EMPLOYEES
from app.demo_data.expenses import CATEGORIES, category_rows
from app.demo_data.payroll import ALLOWANCE_ACCOUNT, LOAN_ACCOUNT, RULE_SET, RULE_SET_COMPANY
from app.demo_data.validation import CheckResult, _result
from app.demo_data.validation_day3 import _result_or_na
from app.models import (
    ChartOfAccount,
    Company,
    CostCentre,
    Employee,
    EmployeeCostAllocation,
    EmployeeLoan,
    EmployeePayElement,
    EmployeeSalary,
    ExpenseCategory,
    ExpenseReimbursementBatch,
    ExpenseReport,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    PayrollComponent,
    PayrollEmployee,
    PayrollRuleSet,
    PayrollRun,
    Project,
    User,
    UserRole,
)

NUMBER_FORMAT = re.compile(r"^EMP-([A-Z]{2})-(\d{4})$")
EXPECTED_EMPLOYEES = 250
HUNDRED = Decimal("100.00")
EXPENSE_ACCOUNTS = {"6200", "6210", "6220"}
NET_PAY_ACCOUNT = "2230"
EMPLOYEE_PAYABLE_ACCOUNT = "2240"
WORKFORCE_SOURCES = ("payroll", "expense_claim", "expense_reimbursement")
LIVE_RUN_STATUSES = ("approved", "paid")  # a run with its journal posted


def _employee_label(employee: Employee) -> str:
    return f"employee {employee.employee_number}"


def _account_codes(session: Session) -> dict[int, str]:
    return dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())


# --- employee master data ----------------------------------------------------------------------


def check_employee_master(session: Session) -> CheckResult:
    """Employee numbers are EMP-{CC}-{NNNN} (CC = the company's country code), unique; the cost
    centre belongs to the employee's company and department; the line manager and the linked user
    belong to the employee's company and are not the employee; an employee does not report to a
    leaver. The seeded data has 250 employees and the 3 scenario-G employees exactly."""
    failures: list[str] = []
    employees = session.scalars(select(Employee).order_by(Employee.id)).all()
    by_id = {employee.id: employee for employee in employees}
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    centres = {row.id: row for row in session.scalars(select(CostCentre)) if row.id is not None}
    user_companies: dict[int, set[int | None]] = defaultdict(set)
    for user_id, home_id in session.execute(select(User.id, User.home_company_id)):
        user_companies[user_id].add(home_id)
    for user_id, role_company_id in session.execute(select(UserRole.user_id, UserRole.company_id)):
        user_companies[user_id].add(role_company_id)
    seen_numbers: dict[str, int] = {}
    seen_users: dict[int, str] = {}
    for employee in employees:
        label = _employee_label(employee)
        company_code = companies.get(employee.company_id)
        match = NUMBER_FORMAT.match(employee.employee_number or "")
        if not match:
            failures.append(f"{label}: number is not EMP-CC-NNNN")
        elif company_code in COUNTRY_CODES and match.group(1) != COUNTRY_CODES[company_code]:
            failures.append(
                f"{label}: country code {match.group(1)} does not match company {company_code}"
            )
        if employee.employee_number in seen_numbers:
            failures.append(f"{label}: number is used by more than one employee")
        seen_numbers[employee.employee_number] = employee.id
        centre = centres.get(employee.cost_centre_id)
        if centre is None:
            failures.append(f"{label}: its cost centre does not exist")
        else:
            if centre.company_id != employee.company_id:
                failures.append(f"{label}: cost centre {centre.code} belongs to another company")
            if centre.department_id != employee.department_id:
                failures.append(f"{label}: department is not that of cost centre {centre.code}")
        if employee.line_manager_employee_id is not None:
            manager = by_id.get(employee.line_manager_employee_id)
            if manager is None:
                failures.append(f"{label}: its line manager does not exist")
            elif manager.company_id != employee.company_id:
                failures.append(
                    f"{label}: line manager {manager.employee_number} is in another company"
                )
            elif manager.id == employee.id:
                failures.append(f"{label}: is their own line manager")
            elif manager.status == "leaver":
                failures.append(f"{label}: reports to leaver {manager.employee_number}")
        if employee.user_id is not None:
            if employee.company_id not in user_companies.get(employee.user_id, set()):
                failures.append(f"{label}: its linked user belongs to another company")
            if employee.user_id in seen_users:
                failures.append(
                    f"{label}: linked user is also linked to {seen_users[employee.user_id]}"
                )
            seen_users[employee.user_id] = employee.employee_number
        if employee.status == "leaver" and employee.leave_date is None:
            failures.append(f"{label}: is a leaver without a leave date")
        if employee.leave_date is not None and employee.leave_date < employee.start_date:
            failures.append(f"{label}: leaves before the start date")
    # a reporting chain must not loop
    for employee in employees:
        visited = {employee.id}
        cursor = by_id.get(employee.line_manager_employee_id)
        while cursor is not None:
            if cursor.id in visited:
                failures.append(f"{_employee_label(employee)}: line manager chain loops")
                break
            visited.add(cursor.id)
            cursor = by_id.get(cursor.line_manager_employee_id)
    if employees:  # the seeded population
        if len(employees) != EXPECTED_EMPLOYEES:
            failures.append(f"expected {EXPECTED_EMPLOYEES} employees, found {len(employees)}")
        in_demo_group = sorted(
            e.employee_number for e in employees if e.pay_group == DEMO_PAY_GROUP
        )
        wanted = sorted(row["number"] for row in G_EMPLOYEES)
        if in_demo_group != wanted:
            failures.append(f"pay group {DEMO_PAY_GROUP} holds {in_demo_group}, expected {wanted}")
    return _result("Employee master integrity", len(employees), failures)


def check_employee_pay_data(session: Session) -> CheckResult:
    """Every employee has a salary history with positive salaries, one per effective date; pay
    elements are on the right accounts (allowance 6020, deduction 1190 or a 2xxx account), within
    their dates and linked only to a loan of the same employee; every loan is of an existing
    employee with a non-negative brought-forward balance."""
    failures: list[str] = []
    accounts = _account_codes(session)
    employees = session.scalars(select(Employee).order_by(Employee.id)).all()
    salaries: dict[int, list] = defaultdict(list)
    for salary in session.scalars(select(EmployeeSalary).order_by(EmployeeSalary.id)):
        salaries[salary.employee_id].append(salary)
    loans = {loan.id: loan for loan in session.scalars(select(EmployeeLoan))}
    checked = len(employees)
    for employee in employees:
        rows = salaries.get(employee.id, [])
        if not rows:
            failures.append(f"{_employee_label(employee)}: has no salary")
            continue
        if any(row.annual_salary_minor <= 0 for row in rows):
            failures.append(f"{_employee_label(employee)}: has a salary that is not positive")
        dates = [row.effective_from for row in rows]
        if len(set(dates)) != len(dates):
            failures.append(f"{_employee_label(employee)}: two salaries share an effective date")
        if min(dates) > employee.start_date:
            failures.append(
                f"{_employee_label(employee)}: first salary starts after the start date"
            )
    by_id = {employee.id: employee for employee in employees}
    for element in session.scalars(select(EmployeePayElement).order_by(EmployeePayElement.id)):
        checked += 1
        owner = by_id.get(element.employee_id)
        label = f"pay element #{element.id} ({element.name}) of " + (
            _employee_label(owner) if owner else f"employee #{element.employee_id}"
        )
        code = accounts.get(element.account_id, "")
        if element.monthly_minor <= 0:
            failures.append(f"{label}: amount is not positive")
        if element.kind == "allowance" and code != ALLOWANCE_ACCOUNT:
            failures.append(f"{label}: an allowance must be on {ALLOWANCE_ACCOUNT}, not {code}")
        if element.kind == "post_tax_deduction" and not (
            code == LOAN_ACCOUNT or code.startswith("2")
        ):
            failures.append(f"{label}: a deduction must be on {LOAN_ACCOUNT} or a 2xxx account")
        if element.employee_loan_id is not None:
            loan = loans.get(element.employee_loan_id)
            if loan is None or loan.employee_id != element.employee_id:
                failures.append(f"{label}: its loan is not a loan of the same employee")
            elif code != LOAN_ACCOUNT:
                failures.append(f"{label}: a loan repayment must be on {LOAN_ACCOUNT}")
        if element.effective_to is not None and element.effective_to < element.effective_from:
            failures.append(f"{label}: ends before it starts")
    for loan in loans.values():
        checked += 1
        if loan.employee_id not in by_id:
            failures.append(f"loan #{loan.id}: its employee does not exist")
        if loan.balance_bf_minor < 0:
            failures.append(f"loan #{loan.id}: brought-forward balance is negative")
    return _result("Employee pay data", checked, failures)


def check_payroll_rule_set(session: Session) -> CheckResult:
    """The stored rule set UK-ILLUSTRATIVE-2026 equals its seed values (which a test compares with
    scenario G); every stored rule set is illustrative, carries a scope warning and has a valid
    divisor, multiplier and percentages. The seed holds exactly that rule set."""
    failures: list[str] = []
    rule_sets = session.scalars(select(PayrollRuleSet).order_by(PayrollRuleSet.id)).all()
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    for rule_set in rule_sets:
        label = f"rule set {rule_set.code}"
        if not rule_set.is_illustrative:
            failures.append(f"{label}: is not marked illustrative")
        if not (rule_set.scope_warning or "").strip():
            failures.append(f"{label}: has no scope warning")
        if rule_set.hours_divisor <= 0:
            failures.append(f"{label}: hours divisor is not positive")
        try:
            if Decimal(rule_set.overtime_multiplier) <= 0:
                failures.append(f"{label}: overtime multiplier is not positive")
            for field in (
                "employee_pension_pct",
                "employer_pension_pct",
                "income_tax_pct",
                "employee_nic_pct",
                "employer_nic_pct",
            ):
                if not Decimal("0") <= Decimal(getattr(rule_set, field)) <= Decimal("100"):
                    failures.append(f"{label}: {field} is outside 0 to 100")
        except ArithmeticError:
            failures.append(f"{label}: a rate is not a number")
        if rule_set.code == RULE_SET["code"]:
            if companies.get(rule_set.company_id) != RULE_SET_COMPANY:
                failures.append(f"{label}: belongs to {companies.get(rule_set.company_id)}")
            for field, wanted in RULE_SET.items():
                found = getattr(rule_set, field)
                if found != wanted:
                    failures.append(f"{label}: {field} is {found!r}, expected {wanted!r}")
    if not any(rule_set.code == RULE_SET["code"] for rule_set in rule_sets) and (
        session.scalar(select(func.count()).select_from(Employee))
    ):
        failures.append(f"rule set {RULE_SET['code']} is missing")
    return _result_or_na(
        "Payroll rule set",
        len(rule_sets),
        failures,
        "no payroll rule set exists",
    )


def check_allocation_shares(session: Session) -> CheckResult:
    """Every employee's memo allocation shares of one effective date add up to exactly 100.00;
    each share's cost centre and project belong to the employee's company; every employee has an
    allocation."""
    failures: list[str] = []
    employees = {e.id: e for e in session.scalars(select(Employee).order_by(Employee.id))}
    centre_company = dict(session.execute(select(CostCentre.id, CostCentre.company_id)).all())
    project_company = dict(session.execute(select(Project.id, Project.company_id)).all())
    totals: dict[tuple[int, object], Decimal] = defaultdict(Decimal)
    rows = session.scalars(select(EmployeeCostAllocation).order_by(EmployeeCostAllocation.id)).all()
    for row in rows:
        owner = employees.get(row.employee_id)
        if owner is None:
            failures.append(f"allocation #{row.id}: its employee does not exist")
            continue
        label = f"{_employee_label(owner)} allocation #{row.id}"
        totals[(row.employee_id, row.effective_from)] += Decimal(row.share)
        if centre_company.get(row.cost_centre_id) != owner.company_id:
            failures.append(f"{label}: cost centre belongs to another company")
        if row.project_id is not None and project_company.get(row.project_id) != owner.company_id:
            failures.append(f"{label}: project belongs to another company")
    for (employee_id, effective_from), total in sorted(totals.items(), key=lambda kv: kv[0][0]):
        if total != HUNDRED:
            failures.append(
                f"{_employee_label(employees[employee_id])} from {effective_from}: shares add up "
                f"to {total}, expected {HUNDRED}"
            )
    allocated = {employee_id for employee_id, _date in totals}
    failures += [
        f"{_employee_label(employee)}: has no allocation"
        for employee_id, employee in sorted(employees.items())
        if employee_id not in allocated
    ]
    return _result_or_na("Allocation shares", len(totals), failures, "no allocation shares exist")


def check_expense_categories(session: Session) -> CheckResult:
    """Every company has the six illustrative categories mapped to 6200, 6210 or 6220; limits and
    the mileage rate equal the seed values; only a per-mile category carries a rate."""
    failures: list[str] = []
    accounts = _account_codes(session)
    companies = session.scalars(select(Company).order_by(Company.code)).all()
    rows = session.scalars(select(ExpenseCategory).order_by(ExpenseCategory.id)).all()
    by_company: dict[int, dict[str, ExpenseCategory]] = defaultdict(dict)
    for row in rows:
        by_company[row.company_id][row.code] = row
        if accounts.get(row.account_id) not in EXPENSE_ACCOUNTS:
            failures.append(
                f"category {row.code} #{row.id}: account {accounts.get(row.account_id)} is not "
                f"one of {sorted(EXPENSE_ACCOUNTS)}"
            )
        if not row.is_illustrative:
            failures.append(f"category {row.code} #{row.id}: is not labelled illustrative")
        if (row.per == "mile") != (row.mileage_rate_minor is not None):
            failures.append(f"category {row.code} #{row.id}: only a per-mile category has a rate")
    for company in companies:
        found = by_company.get(company.id, {})
        if len(rows) == 0:
            break
        wanted = {row["code"]: row for row in category_rows(company.code)}
        failures += [
            f"{company.code}: category {code} is missing"
            for code in sorted(wanted.keys() - found.keys())
        ]
        for code in sorted(wanted.keys() & found.keys()):
            row = found[code]
            expected = wanted[code]
            values = {
                "account": accounts.get(row.account_id),
                "policy_limit_minor": row.policy_limit_minor,
                "per": row.per,
                "mileage_rate_minor": row.mileage_rate_minor,
            }
            for field, value in values.items():
                if value != expected[field]:
                    failures.append(
                        f"{company.code} category {code}: {field} is {value!r}, "
                        f"expected {expected[field]!r}"
                    )
    return _result_or_na(
        "Expense categories",
        len(rows),
        failures,
        f"no expense categories exist ({len(CATEGORIES)} per company are seeded)",
    )


# --- ledger reconciliations (NOT APPLICABLE until records exist) -----------------------------


def _ledger_net(session: Session, account_code: str) -> dict[int, int]:
    """company id -> debit-positive ledger balance of the account."""
    return {
        company_id: net
        for company_id, net in session.execute(
            select(
                LedgerEntry.company_id, func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor)
            )
            .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
            .where(ChartOfAccount.code == account_code)
            .group_by(LedgerEntry.company_id)
        )
    }


def _ledger_entry_count(session: Session, account_code: str) -> int:
    return session.scalar(
        select(func.count())
        .select_from(LedgerEntry)
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(ChartOfAccount.code == account_code)
    )


def check_employee_loans_ledger(session: Session) -> CheckResult:
    """Per company: the employee loan register (brought-forward balances less the repayments
    deducted in approved or paid payroll runs) equals the ledger balance of 1190. NOT APPLICABLE
    when the ledger holds no 1190 entry (the take-on journal is posted in the app, not seeded)."""
    loans = session.execute(
        select(EmployeeLoan, Employee).join(Employee, Employee.id == EmployeeLoan.employee_id)
    ).all()
    ledger = _ledger_net(session, LOAN_ACCOUNT)
    if _ledger_entry_count(session, LOAN_ACCOUNT) == 0:
        return _result_or_na(
            "Employee loans to ledger 1190",
            0,
            [],
            "the ledger holds no 1190 entry (the take-on balance is posted in the app)",
        )
    register: dict[int, int] = defaultdict(int)
    for loan, employee in loans:
        register[employee.company_id] += loan.balance_bf_minor
        repaid = session.scalar(
            select(func.coalesce(func.sum(EmployeePayElement.monthly_minor), 0))
            .select_from(PayrollEmployee)
            .join(PayrollRun, PayrollRun.id == PayrollEmployee.run_id)
            .join(
                EmployeePayElement,
                (EmployeePayElement.employee_id == PayrollEmployee.employee_id)
                & (EmployeePayElement.employee_loan_id == loan.id)
                & (EmployeePayElement.effective_from <= PayrollRun.pay_period_end)
                & (
                    (EmployeePayElement.effective_to.is_(None))
                    | (EmployeePayElement.effective_to >= PayrollRun.pay_period_start)
                ),
            )
            .where(
                PayrollEmployee.employee_id == employee.id,
                PayrollRun.status.in_(LIVE_RUN_STATUSES),
                PayrollRun.pay_period_start > loan.bf_date,
            )
        )
        register[employee.company_id] -= min(repaid, loan.balance_bf_minor)
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    failures = [
        f"{companies.get(company_id)}: loan register {register.get(company_id, 0)}, ledger 1190 "
        f"{ledger.get(company_id, 0)}"
        for company_id in sorted(register.keys() | ledger.keys())
        if register.get(company_id, 0) != ledger.get(company_id, 0)
    ]
    return _result("Employee loans to ledger 1190", len(register | ledger), failures)


def check_expense_payable_reconciliation(session: Session) -> CheckResult:
    """Per company and employee: claims approved and not yet reimbursed equal the ledger credit
    balance of 2240; every approved or paid claim has its journal and every journal's 2240 line
    carries the claimant's employee number. NOT APPLICABLE with no claims and no 2240 entries."""
    claims = session.execute(
        select(ExpenseReport, Employee.employee_number).join(
            Employee, Employee.id == ExpenseReport.employee_id
        )
    ).all()
    ledger_rows = session.execute(
        select(
            LedgerEntry.company_id,
            LedgerEntry.counterparty_type,
            LedgerEntry.counterparty_code,
            func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor),
        )
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(ChartOfAccount.code == EMPLOYEE_PAYABLE_ACCOUNT)
        .group_by(
            LedgerEntry.company_id, LedgerEntry.counterparty_type, LedgerEntry.counterparty_code
        )
    ).all()
    failures: list[str] = []
    expected: dict[tuple[int, str | None], int] = defaultdict(int)
    for claim, number in claims:
        if claim.status in ("approved", "paid") and claim.journal_id is None:
            failures.append(f"claim {claim.claim_number}: is {claim.status} without a journal")
        if claim.status == "approved":
            expected[(claim.company_id, number)] += claim.total_minor
    have: dict[tuple[int, str | None], int] = defaultdict(int)
    for company_id, counterparty_type, code, balance in ledger_rows:
        if counterparty_type != "employee" or code is None:
            failures.append(f"company #{company_id}: a 2240 entry has no employee counterparty")
        have[(company_id, code)] += balance
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    for key in sorted(expected.keys() | have.keys(), key=lambda k: (k[0], k[1] or "")):
        if expected.get(key, 0) != have.get(key, 0):
            failures.append(
                f"{companies.get(key[0])} {key[1]}: approved unpaid claims {expected.get(key, 0)}, "
                f"ledger 2240 {have.get(key, 0)}"
            )
    return _result_or_na(
        "Employee expenses payable to ledger 2240",
        len(expected.keys() | have.keys()) + len(claims),
        failures,
        "no expense claims and no 2240 ledger entries exist",
    )


def check_payroll_run_journals(session: Session) -> CheckResult:
    """Every approved or paid run has a posted, balanced journal of its company whose debits equal
    the run's employer cost and whose 2230 credit equals the run's net pay; a paid run's net pay
    journal debits 2230 by the net pay; the run journal and the net pay journal are different."""
    failures: list[str] = []
    accounts = _account_codes(session)
    runs = session.scalars(
        select(PayrollRun).where(PayrollRun.status.in_(LIVE_RUN_STATUSES)).order_by(PayrollRun.id)
    ).all()
    for run in runs:
        label = f"run {run.run_number}"
        journal = session.get(JournalHeader, run.journal_id) if run.journal_id else None
        if journal is None:
            failures.append(f"{label}: is {run.status} without its journal")
            continue
        if journal.company_id != run.company_id:
            failures.append(f"{label}: its journal belongs to another company")
        if journal.status != "posted":
            failures.append(f"{label}: its journal is {journal.status}, not posted")
        lines = session.scalars(
            select(JournalLine).where(JournalLine.journal_id == journal.id)
        ).all()
        debits = sum(line.functional_amount_minor for line in lines if line.side == "Dr")
        credits = sum(line.functional_amount_minor for line in lines if line.side == "Cr")
        if debits != credits:
            failures.append(f"{label}: its journal debits {debits} and credits {credits}")
        if debits != run.total_employer_cost_minor:
            failures.append(
                f"{label}: journal debits {debits}, employer cost {run.total_employer_cost_minor}"
            )
        net_credit = sum(
            line.functional_amount_minor
            for line in lines
            if line.side == "Cr" and accounts.get(line.account_id) == NET_PAY_ACCOUNT
        )
        if net_credit != run.total_net_pay_minor:
            failures.append(
                f"{label}: journal credits 2230 {net_credit}, net pay {run.total_net_pay_minor}"
            )
        for line in lines:
            if line.project_id is not None or line.counterparty_code is not None:
                failures.append(f"{label}: its journal has a dimension on line {line.line_number}")
                break
        if run.net_pay_journal_id is not None:
            net_lines = session.scalars(
                select(JournalLine).where(JournalLine.journal_id == run.net_pay_journal_id)
            ).all()
            net_debit = sum(
                line.functional_amount_minor
                for line in net_lines
                if line.side == "Dr" and accounts.get(line.account_id) == NET_PAY_ACCOUNT
            )
            if net_debit != run.total_net_pay_minor:
                failures.append(
                    f"{label}: net pay journal debits 2230 {net_debit}, "
                    f"net pay {run.total_net_pay_minor}"
                )
        elif run.status == "paid":
            failures.append(f"{label}: is paid without a net pay journal")
        total = session.scalar(
            select(func.coalesce(func.sum(PayrollComponent.amount_minor), 0)).where(
                PayrollComponent.run_id == run.id, PayrollComponent.component == "net_pay"
            )
        )
        if total and total != run.total_net_pay_minor:
            failures.append(
                f"{label}: payslip net pay {total}, run net pay {run.total_net_pay_minor}"
            )
    return _result_or_na(
        "Payroll run journal ties",
        len(runs),
        failures,
        "no approved payroll run exists at seed time (runs are created and approved in the app)",
    )


def check_workforce_journal_traceability(session: Session) -> CheckResult:
    """Every journal of source payroll, expense_claim or expense_reimbursement is claimed by exactly
    one payroll run (its journal or net pay journal), expense claim or reimbursement batch of the
    same company, and every journal a run, claim or batch names exists with the right source (an
    adopted net pay journal is a manual journal and is exempt from the source rule). NOT APPLICABLE
    with no such journal and no run, claim or batch."""
    failures: list[str] = []
    journals = {
        row.id: row
        for row in session.scalars(
            select(JournalHeader).where(JournalHeader.source.in_(WORKFORCE_SOURCES))
        )
    }
    claims: dict[int, list[str]] = defaultdict(list)
    named: list[tuple[str, int, int, str, bool]] = []  # label, journal id, company, source, adopted
    for run in session.scalars(select(PayrollRun).order_by(PayrollRun.id)):
        if run.journal_id is not None:
            named.append(
                (f"run {run.run_number}", run.journal_id, run.company_id, "payroll", False)
            )
        if run.net_pay_journal_id is not None:
            named.append(
                (
                    f"run {run.run_number} net pay",
                    run.net_pay_journal_id,
                    run.company_id,
                    "payroll",
                    run.net_pay_mode == "adopted",
                )
            )
    for claim in session.scalars(select(ExpenseReport).order_by(ExpenseReport.id)):
        if claim.journal_id is not None:
            named.append(
                (
                    f"claim {claim.claim_number}",
                    claim.journal_id,
                    claim.company_id,
                    "expense_claim",
                    False,
                )
            )
    for batch in session.scalars(
        select(ExpenseReimbursementBatch).order_by(ExpenseReimbursementBatch.id)
    ):
        if batch.journal_id is not None:
            named.append(
                (
                    f"batch {batch.batch_number}",
                    batch.journal_id,
                    batch.company_id,
                    "expense_reimbursement",
                    False,
                )
            )
    for label, journal_id, company_id, source, adopted in named:
        claims[journal_id].append(label)
        journal = session.get(JournalHeader, journal_id)
        if journal is None:
            failures.append(f"{label}: its journal #{journal_id} does not exist")
            continue
        if journal.company_id != company_id:
            failures.append(f"{label}: journal {journal.journal_number} is in another company")
        if journal.source != source and not adopted:
            failures.append(
                f"{label}: journal {journal.journal_number} source is {journal.source}, "
                f"expected {source}"
            )
    for journal in journals.values():
        count = len(claims.get(journal.id, []))
        if count != 1:
            failures.append(
                f"journal {journal.journal_number} ({journal.source}) is claimed by {count} "
                "records, expected 1"
            )
    return _result_or_na(
        "Workforce journal traceability",
        len(journals) + len(named),
        failures,
        "no payroll, expense claim or reimbursement journals or records exist at seed time",
    )


def check_workforce_sod(session: Session) -> CheckResult:
    """Segregation of duties on every payroll run, expense claim, reimbursement batch: approvers
    are not the preparer (or claimant), the finance approver is not the manager approver, and an
    approved or paid record names its approver."""
    failures: list[str] = []
    checked = 0
    for run in session.scalars(select(PayrollRun).order_by(PayrollRun.id)):
        checked += 1
        label = f"run {run.run_number}"
        if run.status in ("approved", "paid") and run.approved_by_user_id is None:
            failures.append(f"{label}: is {run.status} but has no approver")
        if (
            run.approved_by_user_id is not None
            and run.approved_by_user_id == run.prepared_by_user_id
        ):
            failures.append(f"{label}: approved by its preparer")
        if (
            run.rejected_by_user_id is not None
            and run.rejected_by_user_id == run.prepared_by_user_id
        ):
            failures.append(f"{label}: rejected by its preparer")
    for claim, claimant_user in session.execute(
        select(ExpenseReport, Employee.user_id).join(
            Employee, Employee.id == ExpenseReport.employee_id
        )
    ):
        checked += 1
        label = f"claim {claim.claim_number}"
        users = {claim.claimant_user_id, claimant_user} - {None}
        if (
            claim.manager_approved_by_user_id is not None
            and claim.manager_approved_by_user_id in users
        ):
            failures.append(f"{label}: manager approval by the claimant")
        if claim.approved_by_user_id is not None:
            if claim.approved_by_user_id in users:
                failures.append(f"{label}: finance approval by the claimant")
            if claim.approved_by_user_id == claim.manager_approved_by_user_id:
                failures.append(f"{label}: finance approval by the manager approver")
        if claim.status in ("approved", "paid") and (
            claim.approved_by_user_id is None or claim.manager_approved_by_user_id is None
        ):
            failures.append(f"{label}: is {claim.status} without both approvals")
    for batch in session.scalars(
        select(ExpenseReimbursementBatch).order_by(ExpenseReimbursementBatch.id)
    ):
        checked += 1
        label = f"batch {batch.batch_number}"
        if (
            batch.approved_by_user_id is not None
            and batch.approved_by_user_id == batch.prepared_by_user_id
        ):
            failures.append(f"{label}: approved by its preparer")
        if batch.status == "approved" and batch.approved_by_user_id is None:
            failures.append(f"{label}: is approved but has no approver")
    return _result_or_na(
        "Workforce segregation of duties",
        checked,
        failures,
        "no payroll runs, expense claims or reimbursement batches exist at seed time",
    )


DAY7_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_employee_master,
    check_employee_pay_data,
    check_payroll_rule_set,
    check_allocation_shares,
    check_expense_categories,
    check_employee_loans_ledger,
    check_expense_payable_reconciliation,
    check_payroll_run_journals,
    check_workforce_journal_traceability,
    check_workforce_sod,
)
