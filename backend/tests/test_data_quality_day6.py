"""Day 6 data-quality checks: project master data (PASS on the seed) and the project-finance
integrity checks (NOT APPLICABLE on the seed, never PASS on empty data).

A seeded database is given a small clean Day 6 world (a standard invoice that withholds retention
and a retention release on it, posted through the ledger engine's sub-ledger path; an approved
budget, take-on, variation, forecast and WIP valuation) so that every check is shown to PASS on
clean data, which is also what the e2e database looks like after the bar journeys. Each check is
then shown to FAIL on a hand-made corruption applied the way a damaged database would allow (no
triggers, no foreign keys, no checks). The figures are the test's own, not bar figures.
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
from app.demo_data.project_master import PROJECT_MASTER
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import FAIL, NOT_APPLICABLE, PASS, run_data_quality
from app.demo_data.validation_day6 import DAY6_CHECKS
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    Company,
    Contract,
    Customer,
    CustomerInvoice,
    CustomerInvoiceLine,
    FinancialPeriod,
    Project,
    ProjectBudget,
    ProjectBudgetLine,
    ProjectCost,
    ProjectForecast,
    ProjectForecastLine,
    ProjectRetention,
    ProjectRevenue,
    ProjectTakeOn,
    ProjectVariation,
    User,
    WorkInProgress,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
STAMP = datetime(2026, 11, 2, 9, 0, 0)

MASTER = "Project master data"
ALLOCATION = "Project allocation integrity"
BUDGETS = "Project budget integrity"
TAKE_ONS = "Project take-on integrity"
RELEASES = "Retention release integrity"
WIP = "WIP valuation integrity"
SOD = "Project finance segregation of duties"
INTEGRITY_CHECKS = (ALLOCATION, BUDGETS, TAKE_ONS, RELEASES, WIP, SOD)
DAY6_TABLES = (
    "customer_invoices",
    "customer_invoice_lines",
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

# The test's own figures (GBP minor units).
INVOICE, RELEASE_INVOICE = "INV-UK-9100", "INV-UK-9101"
GROSS, RETENTION, RELEASE = 50_000_000, 2_500_000, 1_250_000


def _drop_triggers(session: Session, only_tables: tuple[str, ...]) -> None:
    rows = session.execute(text("SELECT name, tbl_name FROM sqlite_master WHERE type='trigger'"))
    for name, table in rows.all():
        if table in only_tables:
            session.execute(text(f'DROP TRIGGER "{name}"'))


def _invoice(session, ids, journal_id, number, kind, gross, retention, invoice_date):
    invoice = CustomerInvoice(
        company_id=ids["MCUK"],
        invoice_number=number,
        customer_id=ids["CUS-UK-THAMES"],
        project_id=ids["TIU"],
        invoice_date=invoice_date,
        due_date=invoice_date.replace(day=invoice_date.day + 1),
        currency_code="GBP",
        exchange_rate="1.0000",
        gross_minor=gross,
        retention_rate="5" if retention else "0",
        retention_minor=retention,
        amount_due_minor=gross - retention,
        functional_gross_minor=gross,
        functional_retention_minor=retention,
        functional_amount_due_minor=gross - retention,
        status="approved",
        prepared_by_user_id=ids["emma.whitfield"],
        approved_by_user_id=ids["james.holloway"],
        approved_at=STAMP,
        journal_id=journal_id,
        invoice_kind=kind,
    )
    session.add(invoice)
    session.flush()
    return invoice


def build_day6_world(session: Session) -> None:
    _drop_triggers(session, DAY6_TABLES)  # rows are inserted as decided records
    ids: dict[str, int] = {}
    ids.update(session.execute(select(Company.code, Company.id)).all())
    ids.update(session.execute(select(Project.code, Project.id)).all())
    ids.update(session.execute(select(Customer.code, Customer.id)).all())
    ids.update(session.execute(select(User.username, User.id)).all())
    emma, james = ids["emma.whitfield"], ids["james.holloway"]
    hannah, richard = ids["hannah.doyle"], ids["richard.ashworth"]

    def post(reference, gl_date, lines):
        return post_subledger_journal(
            session,
            company_id=ids["MCUK"],
            source="ar_invoice",
            source_reference=reference,
            gl_date=gl_date,
            description=f"ar_invoice {reference}",
            lines=lines,
            prepared_by_user_id=emma,
            approved_by_user_id=james,
            posted_by_user_id=james,
        )

    customer = {"counterparty_type": "customer", "counterparty_code": "CUS-UK-THAMES"}
    # a standard invoice withholding 5.00 % retention (Dr 1100, Dr 1110, Cr 4000)
    first = post(
        INVOICE,
        date(2026, 11, 2),
        [
            SubledgerLine("1100", "Dr", "GBP", GROSS - RETENTION, "1.0000", project_code="TIU",
                          reference=INVOICE, **customer),
            SubledgerLine("1110", "Dr", "GBP", RETENTION, "1.0000", project_code="TIU",
                          reference=INVOICE, **customer),
            SubledgerLine("4000", "Cr", "GBP", GROSS, "1.0000", project_code="TIU"),
        ],
    )  # fmt: skip
    _invoice(session, ids, first.id, INVOICE, "standard", GROSS, RETENTION, date(2026, 11, 2))
    # a retention release on that retention (Dr 1100 / Cr 1110)
    second = post(
        RELEASE_INVOICE,
        date(2026, 11, 10),
        [
            SubledgerLine("1100", "Dr", "GBP", RELEASE, "1.0000", project_code="TIU",
                          reference=RELEASE_INVOICE, **customer),
            SubledgerLine("1110", "Cr", "GBP", RELEASE, "1.0000", project_code="TIU",
                          reference=RELEASE_INVOICE, **customer),
        ],
    )  # fmt: skip
    release_invoice = _invoice(
        session,
        ids,
        second.id,
        RELEASE_INVOICE,
        "retention_release",
        RELEASE,
        0,
        date(2026, 11, 10),
    )
    session.add(
        CustomerInvoiceLine(
            customer_invoice_id=release_invoice.id,
            line_number=1,
            description="Retention release",
            account_id=session.scalar(text("SELECT id FROM chart_of_accounts WHERE code='1110'")),
            project_id=ids["TIU"],
            amount_minor=RELEASE,
            functional_amount_minor=RELEASE,
        )
    )
    contract = Contract(
        company_id=ids["MCUK"],
        contract_number="CT-UK-2025-904",
        customer_id=ids["CUS-UK-THAMES"],
        project_id=ids["TIU"],
        title="Test contract",
        billing_basis="applications",
        retention_rate="5.00",
        currency_code="GBP",
        contract_value_minor=840_000_000,
        signed_on=date(2025, 3, 3),
        signing_rate="1.0000",
        created_by_user_id=hannah,
    )
    session.add(contract)
    session.flush()
    session.add(
        ProjectRetention(
            contract_id=contract.id,
            project_id=ids["TIU"],
            customer_id=ids["CUS-UK-THAMES"],
            certificate_type="practical_completion",
            certificate_number="PC-TEST-001",
            certificate_date=date(2026, 11, 10),
            held_before_minor=RETENTION,
            release_minor=RELEASE,
            release_invoice_number=RELEASE_INVOICE,
            customer_invoice_id=release_invoice.id,
            status="posted",
            prepared_by_user_id=emma,
            approved_by_user_id=james,
            approved_at=STAMP,
        )
    )
    budget = ProjectBudget(
        project_id=ids["BTH"],
        total_minor=1_000_000,
        status="approved",
        prepared_by_user_id=hannah,
        approved_by_user_id=richard,
        approved_at=STAMP,
    )
    session.add(budget)
    session.flush()
    session.add_all(
        [
            ProjectBudgetLine(budget_id=budget.id, category="materials", amount_minor=600_000),
            ProjectBudgetLine(budget_id=budget.id, category="labour", amount_minor=400_000),
        ]
    )
    take_on = ProjectTakeOn(
        project_id=ids["BTH"],
        take_on_date=date(2026, 9, 30),
        reference="TO-TEST-001",
        status="approved",
        prepared_by_user_id=hannah,
        approved_by_user_id=richard,
        approved_at=STAMP,
    )
    session.add(take_on)
    session.flush()
    session.add_all(
        [
            ProjectCost(
                take_on_id=take_on.id, project_id=ids["BTH"], category="materials", amount_minor=500
            ),
            ProjectRevenue(take_on_id=take_on.id, project_id=ids["BTH"], amount_minor=900),
        ]
    )
    session.add(
        ProjectVariation(
            project_id=ids["BTH"],
            variation_number="VO-BTH-001",
            description="Test variation",
            revenue_change_minor=1_000,
            cost_change_minor=800,
            effective_on=date(2026, 10, 20),
            status="approved",
            prepared_by_user_id=ids["rachel.stanton"],
            approved_by_user_id=james,
            approved_at=STAMP,
        )
    )
    forecast = ProjectForecast(
        project_id=ids["BTH"],
        forecast_date=date(2026, 10, 31),
        status="approved",
        prepared_by_user_id=hannah,
        approved_by_user_id=james,
        approved_at=STAMP,
        actual_minor=500,
        committed_minor=0,
        uncommitted_minor=100,
        eac_minor=600,
        revised_margin_minor=300,
    )
    session.add(forecast)
    session.flush()
    session.add(
        ProjectForecastLine(forecast_id=forecast.id, category="labour", uncommitted_minor=100)
    )
    october = session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == ids["MCUK"],
            FinancialPeriod.end_date == date(2026, 10, 31),
        )
    ).one()
    session.add(
        WorkInProgress(
            project_id=ids["BTH"],
            period_id=october.id,
            valuation_date=date(2026, 10, 31),
            contract_value_minor=1_000,
            actual_minor=500,
            eac_minor=600,
            percent_complete="83.33",
            earned_revenue_minor=833,
            billed_minor=900,
            contract_position_minor=833 - 900,
            onerous_provision_minor=0,
            status="approved",
            prepared_by_user_id=hannah,
            approved_by_user_id=richard,
            approved_at=STAMP,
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
    return _template(tmp_path_factory, "quality_day6_fresh")


@pytest.fixture(scope="module")
def world_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day6_world", build_day6_world)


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


# --- registration and the fresh seed -----------------------------------------


def test_day6_checks_are_registered_once_each():
    assert [check.__name__ for check in DAY6_CHECKS] == [
        "check_project_master_data",
        "check_project_allocation",
        "check_project_budget_integrity",
        "check_project_take_on_integrity",
        "check_retention_release_integrity",
        "check_wip_integrity",
        "check_project_finance_sod",
    ]


def test_master_data_passes_on_the_fresh_seed_and_counts_the_12_projects(fresh):
    result = result_of(fresh, MASTER)
    assert result.status == PASS and result.checked == 12 == len(PROJECT_MASTER)


def test_integrity_checks_are_not_applicable_on_the_fresh_seed_never_pass(fresh):
    report = run_data_quality(fresh)
    results = {r.name: r for r in report.results}
    for name in INTEGRITY_CHECKS:
        assert results[name].status == NOT_APPLICABLE, name
        assert results[name].checked == 0
        assert results[name].note.startswith("no ")
    assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
    assert report.ok


def test_the_old_static_allocation_not_applicable_entry_is_now_a_real_check():
    from app.demo_data.validation import NOT_APPLICABLE_CHECKS

    assert ALLOCATION not in {name for name, _reason in NOT_APPLICABLE_CHECKS}
    assert "check_project_allocation" in {check.__name__ for check in DAY6_CHECKS}


# --- the clean Day 6 world -----------------------------------------


def test_the_clean_world_makes_every_day6_check_applicable_and_pass(session):
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    for name in (MASTER, *INTEGRITY_CHECKS):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results[ALLOCATION].checked == 5  # 3 + 2 ledger lines of the two journals
    assert results[BUDGETS].checked == 1
    assert results[TAKE_ONS].checked == 1
    assert results[RELEASES].checked == 1
    assert results[WIP].checked == 1
    assert results[SOD].checked == 6  # budget, take-on, variation, forecast, WIP, release
    # only the checks that insist the seed itself stored no transactions object to the world
    assert {r.name for r in report.results if r.status == FAIL} == {
        "Record counts against plan",
        "General ledger starts empty",
        "Audit log empty after the seed",  # the bar journeys write audit rows
    }


def test_earlier_checks_accept_a_release_invoice_and_its_1110_credit(session):
    results = {r.name: r for r in run_data_quality(session).results}
    for name in (
        "Retention held to control account 1110",
        "AR sub-ledger to control account 1100",
        "Document and journal traceability",
        "Journal balancing",
    ):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results["Retention held to control account 1110"].checked == 1


# --- every check can fail -----------------------------------------


def test_master_completion_before_start_fails(session, corrupt):
    corrupt("UPDATE projects SET planned_completion_on = '2020-01-01' WHERE code = 'BTH'")
    assert_fails(session, MASTER, "project BTH: planned completion 2020-01-01 is before")


def test_master_client_of_another_company_fails(session, corrupt):
    corrupt(
        "UPDATE projects SET client_customer_id = "
        "(SELECT id FROM customers WHERE code = 'CUS-DE-RHEING') WHERE code = 'LCT'"
    )
    assert_fails(session, MASTER, "project LCT: its client customer is not a customer")


def test_master_manager_of_another_company_or_another_role_fails(session, corrupt):
    corrupt(
        "UPDATE projects SET project_manager_user_id = "
        "(SELECT id FROM users WHERE username = 'melanie.braun') WHERE code = 'LCT'",
        "UPDATE projects SET project_manager_user_id = "
        "(SELECT id FROM users WHERE username = 'hannah.doyle') WHERE code = 'TIU'",
    )
    assert_fails(
        session,
        MASTER,
        "project LCT: its project manager is not a PROJECT_MANAGER",
        "project TIU: its project manager is not a PROJECT_MANAGER",
    )


def test_master_seeded_value_changed_or_cleared_fails(session, corrupt):
    corrupt(
        "UPDATE projects SET description = 'changed' WHERE code = 'MRD'",
        "UPDATE projects SET start_on = NULL WHERE code = 'RIC'",
    )
    assert_fails(session, MASTER, "project MRD: master data is", "project RIC: master data is")


def test_allocation_ledger_entry_in_another_company_fails(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET company_id = (SELECT id FROM companies WHERE code = 'MIEG') "
        "WHERE id = (SELECT min(id) FROM ledger_entries WHERE project_id IS NOT NULL)"
    )
    assert_fails(session, ALLOCATION, "belongs to another company")


def test_allocation_entry_with_a_missing_project_fails(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET project_id = 9999 WHERE id = "
        "(SELECT min(id) FROM ledger_entries WHERE project_id IS NOT NULL)"
    )
    assert_fails(session, ALLOCATION, "project #9999 does not exist")


def test_budget_total_differing_from_its_lines_fails(session, corrupt):
    corrupt("UPDATE project_budgets SET total_minor = total_minor + 1")
    assert_fails(session, BUDGETS, "lines add to 1000000, the total is 1000001")


def test_budget_negative_line_and_a_second_live_budget_fail(session, corrupt):
    corrupt(
        "UPDATE project_budget_lines SET amount_minor = -1 WHERE category = 'labour'",
        "DROP INDEX uq_project_budgets_project_id_budget_type_live",
        "INSERT INTO project_budgets (project_id, budget_type, total_minor, status, "
        "prepared_by_user_id, prepared_at) SELECT project_id, budget_type, 5, 'pending_approval', "
        "prepared_by_user_id, prepared_at FROM project_budgets",
    )
    assert_fails(session, BUDGETS, "a line is negative", "has 2 live original budgets")


def test_take_on_dated_in_an_open_period_fails(session, corrupt):
    corrupt("UPDATE project_take_ons SET take_on_date = '2026-11-05'")
    assert_fails(session, TAKE_ONS, "not in a closed period")


def test_take_on_negative_cost_and_foreign_project_row_fail(session, corrupt):
    corrupt(
        "UPDATE project_costs SET amount_minor = -5",
        "UPDATE project_revenue SET project_id = (SELECT id FROM projects WHERE code = 'LCT')",
    )
    assert_fails(session, TAKE_ONS, "a cost row is negative", "a billed row belongs to another")


def test_retention_release_without_its_invoice_fails(session, corrupt):
    corrupt("UPDATE project_retention SET customer_invoice_id = NULL")
    assert_fails(session, RELEASES, "is posted but has no release invoice")


def test_retention_release_invoice_of_the_wrong_kind_number_or_amount_fails(session, corrupt):
    corrupt(
        "UPDATE customer_invoices SET invoice_kind = 'standard', gross_minor = gross_minor + 1 "
        f"WHERE invoice_number = '{RELEASE_INVOICE}'",
        "UPDATE project_retention SET release_invoice_number = 'INV-UK-0000'",
    )
    assert_fails(
        session,
        RELEASES,
        "is of kind standard, not retention_release",
        "differs from the release invoice number",
        "with no retention",
    )


def test_retention_release_journal_not_moving_1110_by_the_release_fails(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET credit_minor = credit_minor - 1 WHERE credit_minor = "
        f"{RELEASE} AND account_id = (SELECT id FROM chart_of_accounts WHERE code = '1110')"
    )
    assert_fails(session, RELEASES, "moves 1110 by 1249999")


def test_retention_release_1110_entry_without_the_project_fails(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET project_id = NULL WHERE credit_minor = "
        f"{RELEASE} AND account_id = (SELECT id FROM chart_of_accounts WHERE code = '1110')"
    )
    assert_fails(session, RELEASES, "a 1110 entry does not carry the project")


def test_retention_release_journal_not_posted_or_wrong_source_fails(session, corrupt):
    corrupt(
        f"UPDATE journal_headers SET source = 'manual' WHERE source_reference = '{RELEASE_INVOICE}'"
    )
    assert_fails(session, RELEASES, "source is manual")
    corrupt(
        "UPDATE journal_headers SET status = 'pending_approval' WHERE source_reference = "
        f"'{RELEASE_INVOICE}'"
    )
    assert_fails(session, RELEASES, "has no posted journal")


def test_retention_release_above_the_amount_held_fails(session, corrupt):
    corrupt("UPDATE project_retention SET held_before_minor = 1")
    assert_fails(session, RELEASES, "releases more than the 1 held")


def test_wip_with_a_journal_or_a_wrong_position_fails(session, corrupt):
    corrupt(
        "UPDATE work_in_progress SET journal_id = (SELECT min(id) FROM journal_headers), "
        "contract_position_minor = 1"
    )
    assert_fails(
        session, WIP, "Day 6 posts no WIP journal", "position is not earned revenue less billed"
    )


def test_wip_valuation_date_outside_its_period_fails(session, corrupt):
    corrupt("UPDATE work_in_progress SET valuation_date = '2026-11-30'")
    assert_fails(session, WIP, "is outside its period")


def test_approver_equal_to_preparer_fails_on_every_record_kind(session, corrupt):
    statements = [
        f"UPDATE {table} SET approved_by_user_id = prepared_by_user_id"
        for table in (
            "project_budgets",
            "project_take_ons",
            "project_variations",
            "project_forecasts",
            "work_in_progress",
            "project_retention",
        )
    ]
    corrupt(*statements)
    assert_fails(
        session,
        SOD,
        "budget #1 was approved by its preparer",
        "take-on #1 was approved by its preparer",
        "variation #1 was approved by its preparer",
        "forecast #1 was approved by its preparer",
        "WIP valuation #1 was approved by its preparer",
        "retention release #1 was approved by its preparer",
    )


def test_an_approved_record_without_an_approver_and_a_self_rejection_fail(session, corrupt):
    corrupt(
        "UPDATE project_budgets SET approved_by_user_id = NULL",
        "UPDATE project_variations SET status = 'rejected', approved_by_user_id = NULL, "
        "rejected_by_user_id = prepared_by_user_id",
    )
    assert_fails(
        session, SOD, "budget #1 is approved but has no approver", "variation #1 was rejected by"
    )


def test_a_milestone_basis_contract_without_milestones_still_fails_the_day5_check(session, corrupt):
    corrupt("UPDATE contracts SET billing_basis = 'milestones'")
    assert_fails(session, "Contract and milestone integrity", "milestone amounts add to 0")
