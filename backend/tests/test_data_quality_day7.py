"""Day 7 data-quality checks: employee master, pay data, the rule set, allocation shares and expense
categories (PASS on the seed) and the 1190 loans, 2240 sub-ledger, payroll run journal and
segregation-of-duties checks (NOT APPLICABLE on the seed, never PASS on empty data).

A seeded database is given a small clean Day 7 world (a take-on journal for the loan, one paid
payroll run with its two journals, an approved and a reimbursed expense claim with their journals
and a reimbursement batch, posted through the ledger engine's sub-ledger path) so that every check
is shown to PASS on clean data, which is also what the e2e database looks like after the journeys.
Each check is then shown to FAIL on a hand-made corruption applied the way a damaged database would
allow (no triggers, no foreign keys, no checks). The figures are the test's own, not bar figures.
"""

import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, create_db_engine
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import FAIL, NOT_APPLICABLE, PASS, run_data_quality
from app.demo_data.validation_day7 import DAY7_CHECKS
from app.engines.ledger import service as ledger
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    BankAccount,
    Company,
    Employee,
    EmployeeLoan,
    EmployeePayElement,
    ExpenseReimbursementBatch,
    ExpenseReport,
    FinancialPeriod,
    PayrollEmployee,
    PayrollRuleSet,
    PayrollRun,
    Project,
    User,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
STAMP = datetime(2026, 11, 2, 9, 0, 0)

MASTER = "Employee master integrity"
PAY_DATA = "Employee pay data"
RULES = "Payroll rule set"
SHARES = "Allocation shares"
CATEGORIES = "Expense categories"
LOANS = "Employee loans to ledger 1190"
PAYABLE = "Employee expenses payable to ledger 2240"
RUN_JOURNALS = "Payroll run journal ties"
SOD = "Workforce segregation of duties"
SEED_CHECKS = (MASTER, PAY_DATA, RULES, SHARES, CATEGORIES)
TRACE = "Workforce journal traceability"
INTEGRITY_CHECKS = (LOANS, PAYABLE, RUN_JOURNALS, TRACE, SOD)
DAY7_TABLES = (
    "payroll_runs",
    "payroll_employees",
    "payroll_components",
    "payroll_cost_allocations",
    "expense_reports",
    "expense_lines",
    "expense_approvals",
    "expense_reimbursement_batches",
)

# The test's own figures (GBP minor units).
EMPLOYER_COST, EMPLOYER_NIC, EMPLOYER_PENSION = 1_000_000, 120_000, 80_000
TAX_AND_NIC, PENSION_TOTAL = 200_000, 120_000
SALARY_COST = EMPLOYER_COST - EMPLOYER_NIC - EMPLOYER_PENSION
CLAIM_OPEN, CLAIM_PAID = 4_200, 1_500
RUN_NUMBER = "PAYROLL-TEST-2026-10"
CLAIMS = ("EXP-UK-2026-0001", "EXP-UK-2026-0002")
BATCH = "REIMB-UK-2026-0001"


def _drop_triggers(session: Session, only_tables: tuple[str, ...]) -> None:
    rows = session.execute(text("SELECT name, tbl_name FROM sqlite_master WHERE type='trigger'"))
    for name, table in rows.all():
        if table in only_tables:
            session.execute(text(f'DROP TRIGGER "{name}"'))


def build_day7_world(session: Session) -> None:
    _drop_triggers(session, DAY7_TABLES)  # rows are inserted as decided records
    ids: dict[str, int] = {}
    ids.update(session.execute(select(Company.code, Company.id)).all())
    ids.update(session.execute(select(Project.code, Project.id)).all())
    ids.update(session.execute(select(User.username, User.id)).all())
    ids.update(session.execute(select(BankAccount.code, BankAccount.id)).all())
    lauren, richard = ids["lauren.nicholls"], ids["richard.ashworth"]
    james, sophie, michael = ids["james.holloway"], ids["sophie.hartley"], ids["michael.brennan"]
    callum = ids["callum.reid"]
    loan = session.scalars(select(EmployeeLoan)).one()
    repayment = session.scalar(
        select(EmployeePayElement.monthly_minor).where(
            EmployeePayElement.employee_loan_id == loan.id
        )
    )
    net_pay = EMPLOYER_COST - TAX_AND_NIC - PENSION_TOTAL - repayment

    def post(source, reference, gl_date, lines, preparer, approver):
        return post_subledger_journal(
            session,
            company_id=ids["MCUK"],
            source=source,
            source_reference=reference,
            gl_date=gl_date,
            description=f"{source} {reference}",
            lines=lines,
            prepared_by_user_id=preparer,
            approved_by_user_id=approver,
            posted_by_user_id=approver,
        )

    # the loan take-on (the register's brought-forward balance, read from the seed) as a manual
    # journal: it is not a workforce-source journal and no run or claim owns it
    take_on = ledger.create_draft(
        session,
        lauren,
        ledger.JournalInput(
            company_id=ids["MCUK"],
            journal_type="standard",
            gl_date=date(2026, 10, 2),
            description="Loan take-on (test)",
            lines=[
                ledger.LineInput("1190", "Dr", loan.balance_bf_minor),
                ledger.LineInput("3100", "Cr", loan.balance_bf_minor),
            ],
        ),
    )
    ledger.submit(session, lauren, take_on.id)
    ledger.approve(session, richard, take_on.id)
    ledger.post(session, james, take_on.id)
    # a payroll run journal (no dimensions) and its net pay journal
    run_journal = post(
        "payroll",
        RUN_NUMBER,
        date(2026, 10, 28),
        [
            SubledgerLine("6000", "Dr", "GBP", SALARY_COST, "1.0000"),
            SubledgerLine("6100", "Dr", "GBP", EMPLOYER_NIC, "1.0000"),
            SubledgerLine("6110", "Dr", "GBP", EMPLOYER_PENSION, "1.0000"),
            SubledgerLine("2210", "Cr", "GBP", TAX_AND_NIC, "1.0000"),
            SubledgerLine("2220", "Cr", "GBP", PENSION_TOTAL, "1.0000"),
            SubledgerLine("1190", "Cr", "GBP", repayment, "1.0000"),
            SubledgerLine("2230", "Cr", "GBP", net_pay, "1.0000"),
        ],
        lauren,
        richard,
    )  # fmt: skip
    net_journal = post(
        "payroll",
        f"{RUN_NUMBER}-NET",
        date(2026, 10, 28),
        [
            SubledgerLine("2230", "Dr", "GBP", net_pay, "1.0000"),
            SubledgerLine("1010", "Cr", "GBP", net_pay, "1.0000"),
        ],
        lauren,
        richard,
    )
    october = session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == ids["MCUK"],
            FinancialPeriod.end_date == date(2026, 10, 31),
        )
    ).one()
    run = PayrollRun(
        company_id=ids["MCUK"],
        run_number=RUN_NUMBER,
        pay_group="UK-MONTHLY-DEMO",
        period_id=october.id,
        pay_period_start=date(2026, 10, 1),
        pay_period_end=date(2026, 10, 31),
        pay_date=date(2026, 10, 28),
        gl_date=date(2026, 10, 28),
        bank_account_id=ids["BA-UK-GBP-01"],
        rule_set_id=session.scalars(select(PayrollRuleSet)).one().id,
        status="paid",
        employee_count=1,
        total_net_pay_minor=net_pay,
        total_employer_nic_minor=EMPLOYER_NIC,
        total_employer_pension_minor=EMPLOYER_PENSION,
        total_employer_cost_minor=EMPLOYER_COST,
        journal_id=run_journal.id,
        net_pay_journal_id=net_journal.id,
        net_pay_mode="posted",
        prepared_by_user_id=lauren,
        approved_by_user_id=richard,
        approved_at=STAMP,
        paid_at=STAMP,
    )
    session.add(run)
    session.flush()
    payer = session.get(EmployeeLoan, loan.id).employee_id
    session.add(PayrollEmployee(run_id=run.id, employee_id=payer, overtime_hours_centi=0))

    # two expense claims by callum.reid's employee: one approved, one reimbursed
    claimant = session.scalars(select(Employee).where(Employee.user_id == callum)).one()
    employee = {"counterparty_type": "employee", "counterparty_code": claimant.employee_number}

    def claim_journal(reference, amount, gl_date):
        return post(
            "expense_claim",
            reference,
            gl_date,
            [
                SubledgerLine("6200", "Dr", "GBP", amount, "1.0000", project_code="MRD"),
                SubledgerLine(
                    "2240", "Cr", "GBP", amount, "1.0000", reference=reference, **employee
                ),
            ],
            sophie,
            james,
        )

    open_journal = claim_journal(CLAIMS[0], CLAIM_OPEN, date(2026, 11, 3))
    paid_journal = claim_journal(CLAIMS[1], CLAIM_PAID, date(2026, 11, 4))
    batch_journal = post(
        "expense_reimbursement",
        BATCH,
        date(2026, 11, 10),
        [
            SubledgerLine("2240", "Dr", "GBP", CLAIM_PAID, "1.0000", reference=BATCH, **employee),
            SubledgerLine("1011", "Cr", "GBP", CLAIM_PAID, "1.0000"),
        ],
        sophie,
        richard,
    )
    batch = ExpenseReimbursementBatch(
        company_id=ids["MCUK"],
        batch_number=BATCH,
        bank_account_id=ids["BA-UK-GBP-02"],
        payment_date=date(2026, 11, 10),
        status="approved",
        total_minor=CLAIM_PAID,
        prepared_by_user_id=sophie,
        approved_by_user_id=richard,
        approved_at=STAMP,
        journal_id=batch_journal.id,
    )
    session.add(batch)
    session.flush()
    for number, total, journal, status, batch_id in (
        (CLAIMS[0], CLAIM_OPEN, open_journal, "approved", None),
        (CLAIMS[1], CLAIM_PAID, paid_journal, "paid", batch.id),
    ):
        session.add(
            ExpenseReport(
                company_id=ids["MCUK"],
                claim_number=number,
                employee_id=claimant.id,
                claimant_user_id=callum,
                purpose="Site visit (test)",
                status=status,
                total_minor=total,
                created_by_user_id=callum,
                submitted_by_user_id=callum,
                submitted_at=STAMP,
                manager_approved_by_user_id=michael,
                manager_approved_at=STAMP,
                approved_by_user_id=james,
                approved_at=STAMP,
                journal_id=journal.id,
                reimbursement_batch_id=batch_id,
            )
        )
    session.flush()


def _template(tmp_path_factory, name: str, build=None) -> Path:
    path = tmp_path_factory.mktemp(name) / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
        if build is not None:
            with SessionLocal(bind=engine) as session:
                build(session)
                session.commit()
    finally:
        engine.dispose()
    return path


@pytest.fixture(scope="module")
def fresh_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day7_fresh")


@pytest.fixture(scope="module")
def world_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day7_world", build_day7_world)


def _open(template: Path, tmp_path: Path):
    path = Path(shutil.copy(template, tmp_path / "work.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with SessionLocal(bind=engine) as opened:
        yield path, opened
    engine.dispose()


@pytest.fixture
def fresh(fresh_template, tmp_path):
    yield from (opened for _path, opened in _open(fresh_template, tmp_path))


@pytest.fixture
def db(world_template, tmp_path):
    yield from _open(world_template, tmp_path)


@pytest.fixture
def session(db):
    return db[1]


@pytest.fixture
def corrupt(db):
    """Run raw SQL as a damaged database would allow: no triggers, no foreign keys, no checks."""
    path, opened = db

    def apply(*statements: str) -> None:
        connection = sqlite3.connect(path)
        try:
            connection.execute("PRAGMA foreign_keys=OFF")
            connection.execute("PRAGMA ignore_check_constraints=ON")
            triggers = connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            for (name,) in triggers.fetchall():
                connection.execute(f'DROP TRIGGER "{name}"')
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
        opened.rollback()

    return apply


def result_of(session, name):
    (result,) = [r for r in run_data_quality(session).results if r.name == name]
    return result


def assert_fails(session, name, *fragments):
    result = result_of(session, name)
    assert result.status == FAIL, f"{name} should FAIL but was {result.status}: {result.note}"
    for fragment in fragments:
        assert any(fragment in detail for detail in result.failures), (fragment, result.failures)
    assert run_data_quality(session).ok is False


def emp(number: str) -> str:
    return f"(SELECT id FROM employees WHERE employee_number = '{number}')"


# --- registration and the fresh seed -----------------------------------------


def test_day7_checks_are_registered_once_each():
    assert [check.__name__ for check in DAY7_CHECKS] == [
        "check_employee_master",
        "check_employee_pay_data",
        "check_payroll_rule_set",
        "check_allocation_shares",
        "check_expense_categories",
        "check_employee_loans_ledger",
        "check_expense_payable_reconciliation",
        "check_payroll_run_journals",
        "check_workforce_journal_traceability",
        "check_workforce_sod",
    ]


def test_the_seeded_checks_pass_on_the_fresh_seed_and_count_the_population(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    assert results[MASTER].status == PASS and results[MASTER].checked == 250
    assert results[SHARES].status == PASS and results[SHARES].checked == 250
    assert results[RULES].status == PASS and results[RULES].checked == 1
    assert results[CATEGORIES].status == PASS and results[CATEGORIES].checked == 18
    # 250 employees + 87 pay elements + 1 loan
    assert results[PAY_DATA].status == PASS and results[PAY_DATA].checked == 338


def test_integrity_checks_are_not_applicable_on_the_fresh_seed_never_pass(fresh):
    report = run_data_quality(fresh)
    results = {r.name: r for r in report.results}
    for name in INTEGRITY_CHECKS:
        assert results[name].status == NOT_APPLICABLE, name
        assert results[name].checked == 0 and results[name].note
    assert "1190" in results[LOANS].note  # the ledger holds no 1190 entry at seed time
    assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
    assert report.ok


# --- the clean Day 7 world -----------------------------------------


def test_the_clean_world_makes_every_day7_check_applicable_and_pass(session):
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    for name in (*SEED_CHECKS, *INTEGRITY_CHECKS):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results[LOANS].checked == 1  # MCUK
    assert results[RUN_JOURNALS].checked == 1
    assert results[TRACE].checked == 10  # 5 workforce journals + the 5 records that name them
    assert results[SOD].checked == 4  # a run, two claims, a batch
    # only the checks that insist the seed itself stored no transactions object to the world
    assert {r.name for r in report.results if r.status == FAIL} == {
        "Record counts against plan",
        "General ledger starts empty",
        "Audit log empty after the seed",  # the bar journeys write audit rows
    }


def test_earlier_checks_accept_the_payroll_and_expense_journals(session):
    results = {r.name: r for r in run_data_quality(session).results}
    for name in ("Journal balancing", "Document and journal traceability"):
        assert results[name].status != FAIL, (name, results[name].failures)


# --- employee master -----------------------------------------


def test_a_number_that_is_not_emp_cc_nnnn_fails(session, corrupt):
    corrupt(f"UPDATE employees SET employee_number = 'EMP-UK-12' WHERE id = {emp('EMP-UK-0012')}")
    assert_fails(session, MASTER, "EMP-UK-12", "number is not EMP-CC-NNNN")


def test_a_number_with_the_wrong_country_code_fails(session, corrupt):
    corrupt("UPDATE employees SET employee_number = 'EMP-DE-0999' WHERE id = 1")
    assert_fails(session, MASTER, "country code DE does not match company MCUK")


def test_a_cost_centre_of_another_company_fails(session, corrupt):
    corrupt(
        "UPDATE employees SET cost_centre_id = (SELECT id FROM cost_centres "
        "WHERE code = 'MIEG-FIN-100') WHERE id = 1"
    )
    assert_fails(session, MASTER, "cost centre MIEG-FIN-100 belongs to another company")


def test_a_department_that_is_not_the_cost_centres_fails(session, corrupt):
    corrupt(
        "UPDATE employees SET department_id = (SELECT id FROM departments WHERE code = 'LEG') "
        "WHERE id = 1"
    )
    assert_fails(session, MASTER, "department is not that of cost centre MCUK-OPS-100")


def test_a_line_manager_of_another_company_fails(session, corrupt):
    corrupt(
        "UPDATE employees SET line_manager_employee_id = (SELECT id FROM employees "
        "WHERE employee_number LIKE 'EMP-DE-%' LIMIT 1) WHERE id = 1"
    )
    assert_fails(session, MASTER, "is in another company")


def test_an_employee_who_is_their_own_manager_fails(session, corrupt):
    corrupt("UPDATE employees SET line_manager_employee_id = 5 WHERE id = 5")
    assert_fails(session, MASTER, "is their own line manager")


def test_a_line_manager_loop_fails(session, corrupt):
    corrupt(
        "UPDATE employees SET line_manager_employee_id = 7 WHERE id = 6",
        "UPDATE employees SET line_manager_employee_id = 6 WHERE id = 7",
    )
    assert_fails(session, MASTER, "line manager chain loops")


def test_a_linked_user_of_another_company_fails(session, corrupt):
    corrupt(
        "UPDATE users SET home_company_id = (SELECT id FROM companies WHERE code = 'MIEG') "
        "WHERE username = 'callum.reid'",
        "UPDATE user_roles SET company_id = (SELECT id FROM companies WHERE code = 'MIEG') "
        "WHERE user_id = (SELECT id FROM users WHERE username = 'callum.reid')",
    )
    assert_fails(session, MASTER, "linked user belongs to another company")


def test_a_leaver_without_a_leave_date_and_a_leaver_manager_fail(session, corrupt):
    corrupt("UPDATE employees SET status = 'leaver' WHERE id = 20")
    assert_fails(session, MASTER, "is a leaver without a leave date")


def test_a_missing_employee_or_a_changed_demo_pay_group_fails(session, corrupt):
    corrupt(
        "DELETE FROM employees WHERE id = 250",
        f"UPDATE employees SET pay_group = 'UK-MONTHLY' WHERE id = {emp('EMP-UK-0012')}",
    )
    assert_fails(session, MASTER, "expected 250 employees, found 249", "pay group UK-MONTHLY-DEMO")


# --- pay data -----------------------------------------


def test_an_employee_without_a_salary_or_with_a_non_positive_one_fails(session, corrupt):
    corrupt(
        "DELETE FROM employee_salaries WHERE employee_id = 5",
        "UPDATE employee_salaries SET annual_salary_minor = 0 WHERE employee_id = 6",
    )
    assert_fails(session, PAY_DATA, "has no salary", "has a salary that is not positive")


def test_an_allowance_off_6020_and_a_deduction_off_1190_fail(session, corrupt):
    corrupt(
        "UPDATE employee_pay_elements SET account_id = (SELECT id FROM chart_of_accounts "
        "WHERE code = '6000') WHERE kind = 'allowance' AND id = 1",
        "UPDATE employee_pay_elements SET account_id = (SELECT id FROM chart_of_accounts "
        "WHERE code = '6000') WHERE kind = 'post_tax_deduction'",
    )
    assert_fails(
        session, PAY_DATA, "an allowance must be on 6020", "a deduction must be on 1190 or a 2xxx"
    )


def test_a_repayment_linked_to_another_employees_loan_fails(session, corrupt):
    corrupt("UPDATE employee_loans SET employee_id = 1")
    assert_fails(session, PAY_DATA, "its loan is not a loan of the same employee")


def test_a_negative_loan_and_a_pay_element_ending_before_it_starts_fail(session, corrupt):
    corrupt(
        "UPDATE employee_loans SET balance_bf_minor = -1",
        "UPDATE employee_pay_elements SET effective_to = '1999-01-01' WHERE id = 1",
    )
    assert_fails(session, PAY_DATA, "brought-forward balance is negative", "ends before it starts")


# --- rule set -----------------------------------------


def test_a_changed_rate_a_blank_warning_or_a_non_illustrative_flag_fails(session, corrupt):
    corrupt(
        "UPDATE payroll_rule_sets SET income_tax_pct = '21', scope_warning = '  ', "
        "is_illustrative = 0"
    )
    assert_fails(
        session,
        RULES,
        "income_tax_pct is '21'",
        "has no scope warning",
        "is not marked illustrative",
    )


def test_a_changed_divisor_and_a_missing_rule_set_fail(session, corrupt):
    corrupt("UPDATE payroll_rule_sets SET hours_divisor = 1800, overtime_multiplier = '0'")
    assert_fails(session, RULES, "hours_divisor is 1800", "overtime multiplier is not positive")


def test_a_deleted_rule_set_fails_while_employees_exist(session, corrupt):
    corrupt("DELETE FROM payroll_rule_sets")
    assert_fails(session, RULES, "rule set UK-ILLUSTRATIVE-2026 is missing")


# --- allocation shares -----------------------------------------


def test_shares_that_do_not_add_up_to_100_fail(session, corrupt):
    corrupt("UPDATE employee_cost_allocations SET share = '99.99' WHERE employee_id = 5")
    assert_fails(session, SHARES, "shares add up to 99.99, expected 100.00")


def test_an_employee_without_an_allocation_fails(session, corrupt):
    corrupt("DELETE FROM employee_cost_allocations WHERE employee_id = 9")
    assert_fails(session, SHARES, "has no allocation")


def test_an_allocation_to_another_companys_cost_centre_or_project_fails(session, corrupt):
    corrupt(
        "UPDATE employee_cost_allocations SET cost_centre_id = (SELECT id FROM cost_centres "
        "WHERE code = 'MPME-OPS-100'), project_id = (SELECT id FROM projects WHERE code = 'DWD') "
        "WHERE employee_id = 1"
    )
    assert_fails(
        session, SHARES, "cost centre belongs to another company", "project belongs to another"
    )


# --- expense categories -----------------------------------------


def test_a_category_on_the_wrong_account_a_changed_limit_or_a_missing_category_fails(
    session, corrupt
):
    corrupt(
        "UPDATE expense_categories SET account_id = (SELECT id FROM chart_of_accounts "
        "WHERE code = '5100') WHERE id = 1",
        "UPDATE expense_categories SET policy_limit_minor = 1, is_illustrative = 0 WHERE id = 2",
        "DELETE FROM expense_categories WHERE id = 18",
    )
    assert_fails(
        session,
        CATEGORIES,
        "is not one of ['6200', '6210', '6220']",
        "policy_limit_minor is 1",
        "is not labelled illustrative",
        "category TOOLS is missing",
    )


def test_a_mileage_rate_on_a_per_item_category_fails(session, corrupt):
    corrupt("UPDATE expense_categories SET mileage_rate_minor = 40 WHERE id = 1")
    assert_fails(session, CATEGORIES, "only a per-mile category has a rate")


# --- employee loans against the ledger -----------------------------------------


def test_a_loan_register_that_differs_from_ledger_1190_fails(session, corrupt):
    corrupt("UPDATE employee_loans SET balance_bf_minor = balance_bf_minor + 1")
    assert_fails(session, LOANS, "MCUK: loan register", "ledger 1190")


def test_a_repayment_missing_from_the_run_membership_fails(session, corrupt):
    corrupt("DELETE FROM payroll_employees")
    assert_fails(session, LOANS, "MCUK: loan register")


def test_a_run_that_is_not_approved_does_not_count_as_a_repayment(session, corrupt):
    corrupt("UPDATE payroll_runs SET status = 'calculated'")
    assert_fails(session, LOANS, "MCUK: loan register")


# --- 2240 against the ledger -----------------------------------------


def test_a_claim_total_that_differs_from_ledger_2240_fails(session, corrupt):
    corrupt(
        "UPDATE expense_reports SET total_minor = total_minor + 1 "
        f"WHERE claim_number = '{CLAIMS[0]}'"
    )
    assert_fails(session, PAYABLE, "approved unpaid claims", "ledger 2240")


def test_an_approved_claim_without_a_journal_fails(session, corrupt):
    corrupt(f"UPDATE expense_reports SET journal_id = NULL WHERE claim_number = '{CLAIMS[0]}'")
    assert_fails(session, PAYABLE, f"claim {CLAIMS[0]}: is approved without a journal")


def test_a_paid_claim_that_is_unpaid_again_fails(session, corrupt):
    corrupt(f"UPDATE expense_reports SET status = 'approved' WHERE claim_number = '{CLAIMS[1]}'")
    assert_fails(session, PAYABLE, "approved unpaid claims")


def test_a_2240_ledger_entry_without_an_employee_fails(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET counterparty_type = NULL, counterparty_code = NULL WHERE "
        "account_id = (SELECT id FROM chart_of_accounts WHERE code = '2240') AND credit_minor > 0"
    )
    assert_fails(session, PAYABLE, "a 2240 entry has no employee counterparty")


# --- payroll run journals -----------------------------------------


def test_a_run_whose_employer_cost_differs_from_its_journal_fails(session, corrupt):
    corrupt("UPDATE payroll_runs SET total_employer_cost_minor = total_employer_cost_minor + 1")
    assert_fails(session, RUN_JOURNALS, "journal debits", "employer cost")


def test_a_run_whose_net_pay_differs_from_its_2230_credit_fails(session, corrupt):
    corrupt("UPDATE payroll_runs SET total_net_pay_minor = total_net_pay_minor + 1")
    assert_fails(session, RUN_JOURNALS, "journal credits 2230", "net pay journal debits 2230")


def test_an_approved_run_without_a_journal_fails(session, corrupt):
    corrupt("UPDATE payroll_runs SET journal_id = NULL")
    assert_fails(session, RUN_JOURNALS, f"run {RUN_NUMBER}: is paid without its journal")


def test_a_paid_run_without_a_net_pay_journal_fails(session, corrupt):
    corrupt("UPDATE payroll_runs SET net_pay_journal_id = NULL, net_pay_mode = NULL")
    assert_fails(session, RUN_JOURNALS, "is paid without a net pay journal")


def test_a_run_journal_that_is_not_posted_fails(session, corrupt):
    corrupt(
        "UPDATE journal_headers SET status = 'draft' WHERE id = "
        "(SELECT journal_id FROM payroll_runs)"
    )
    assert_fails(session, RUN_JOURNALS, "its journal is draft, not posted")


def test_a_run_journal_with_a_dimension_fails(session, corrupt):
    corrupt(
        "UPDATE journal_lines SET project_id = (SELECT id FROM projects WHERE code = 'LCT') "
        "WHERE journal_id = (SELECT journal_id FROM payroll_runs) AND line_number = 1"
    )
    assert_fails(session, RUN_JOURNALS, "its journal has a dimension on line 1")


def test_a_run_journal_of_another_company_fails(session, corrupt):
    corrupt(
        "UPDATE journal_headers SET company_id = (SELECT id FROM companies WHERE code = 'MIEG') "
        "WHERE id = (SELECT journal_id FROM payroll_runs)"
    )
    assert_fails(session, RUN_JOURNALS, "its journal belongs to another company")


# --- journal traceability -----------------------------------------


def test_a_workforce_journal_that_no_record_claims_fails(session, corrupt):
    corrupt("UPDATE payroll_runs SET net_pay_journal_id = NULL, net_pay_mode = NULL")
    assert_fails(session, TRACE, "(payroll) is claimed by 0 records, expected 1")


def test_a_journal_claimed_by_two_records_fails(session, corrupt):
    corrupt(
        "UPDATE expense_reports SET journal_id = (SELECT journal_id FROM payroll_runs) "
        f"WHERE claim_number = '{CLAIMS[1]}'"
    )
    assert_fails(session, TRACE, "(payroll) is claimed by 2 records, expected 1")


def test_a_record_whose_journal_has_the_wrong_source_or_company_fails(session, corrupt):
    corrupt(
        "UPDATE journal_headers SET source = 'expense_claim' "
        "WHERE id = (SELECT journal_id FROM payroll_runs)",
        "UPDATE journal_headers SET company_id = (SELECT id FROM companies WHERE code = 'MIEG') "
        "WHERE id = (SELECT journal_id FROM expense_reimbursement_batches)",
    )
    assert_fails(
        session, TRACE, "source is expense_claim, expected payroll", "is in another company"
    )


def test_a_record_naming_a_missing_journal_fails(session, corrupt):
    corrupt("UPDATE expense_reports SET journal_id = 99999 WHERE claim_number = 'EXP-UK-2026-0002'")
    assert_fails(session, TRACE, "its journal #99999 does not exist")


# --- segregation of duties -----------------------------------------


def test_a_run_approved_or_rejected_by_its_preparer_fails(session, corrupt):
    corrupt(
        "UPDATE payroll_runs SET approved_by_user_id = prepared_by_user_id, "
        "rejected_by_user_id = prepared_by_user_id"
    )
    assert_fails(session, SOD, "approved by its preparer", "rejected by its preparer")


def test_an_approved_run_without_an_approver_fails(session, corrupt):
    corrupt("UPDATE payroll_runs SET approved_by_user_id = NULL")
    assert_fails(session, SOD, "is paid but has no approver")


def test_a_claim_manager_approved_by_the_claimant_fails(session, corrupt):
    corrupt(
        "UPDATE expense_reports SET manager_approved_by_user_id = claimant_user_id "
        f"WHERE claim_number = '{CLAIMS[0]}'"
    )
    assert_fails(session, SOD, f"claim {CLAIMS[0]}: manager approval by the claimant")


def test_a_claim_finance_approved_by_the_claimant_or_the_manager_fails(session, corrupt):
    corrupt(
        "UPDATE expense_reports SET approved_by_user_id = claimant_user_id "
        f"WHERE claim_number = '{CLAIMS[0]}'",
        "UPDATE expense_reports SET approved_by_user_id = manager_approved_by_user_id "
        f"WHERE claim_number = '{CLAIMS[1]}'",
    )
    assert_fails(
        session, SOD, "finance approval by the claimant", "finance approval by the manager approver"
    )


def test_an_approved_claim_missing_an_approval_fails(session, corrupt):
    corrupt(
        f"UPDATE expense_reports SET approved_by_user_id = NULL WHERE claim_number = '{CLAIMS[0]}'"
    )
    assert_fails(session, SOD, "is approved without both approvals")


def test_a_batch_approved_by_its_preparer_fails(session, corrupt):
    corrupt("UPDATE expense_reimbursement_batches SET approved_by_user_id = prepared_by_user_id")
    assert_fails(session, SOD, f"batch {BATCH}: approved by its preparer")


def test_an_approved_batch_without_an_approver_fails(session, corrupt):
    corrupt("UPDATE expense_reimbursement_batches SET approved_by_user_id = NULL")
    assert_fails(session, SOD, "is approved but has no approver")


# --- nothing here posts or changes the seed -----------------------------------------


def test_the_checks_change_nothing(session):
    before = {
        table: session.scalar(text(f"SELECT count(*) FROM {table}"))
        for table in (*DAY7_TABLES, "employees", "journal_headers", "ledger_entries")
    }
    run_data_quality(session)
    run_data_quality(session)
    after = {table: session.scalar(text(f"SELECT count(*) FROM {table}")) for table in before}
    assert before == after and before["payroll_runs"] == 1 and before["expense_reports"] == 2
