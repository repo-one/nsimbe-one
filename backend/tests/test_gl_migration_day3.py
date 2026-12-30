"""Migration 0003 (Day 3 ledger section): a Day 2 database that holds data upgrades and downgrades.

Day 2 data is written with raw SQL exactly as the Day 2 schema allowed. After the upgrade every
row, index and trigger survives, both the Day 2 and the Day 3 rules are enforced, and `alembic
check` reports no drift. The downgrade restores the 0002 schema byte for byte and refuses, changing
nothing, when Day 3 data exists. A failing upgrade rolls back completely.
"""

from datetime import date

import pytest
from alembic import command
from approval_world import install_approval_controls
from gl_world import DEMO_DATE, USERNAMES
from sqlalchemy import bindparam, delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.demo_data import companies, currencies, gl_reference
from app.demo_data import periods as period_data
from app.engines.ledger import service
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    ApprovalMatrix,
    Company,
    Contractor,
    Department,
    FinancialPeriod,
    Supplier,
    User,
)

DAY3_HEAD = "0003_day3_ap_ar_contractors"
LEDGER_TABLES = ("journal_headers", "journal_lines", "ledger_entries")


def _version(database_url):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()


def _table_names(database_url):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            return {
                name
                for (name,) in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'table'")
                )
            }
    finally:
        engine.dispose()


def _seed_day2_database(database_url):
    """A database at 0002 with reference data and journals in every state (raw Day 2 SQL)."""
    engine = create_db_engine(database_url)
    with Session(bind=engine) as session:
        currencies.insert_currencies(session)
        companies.insert_companies(session)
        companies.insert_departments(session)
        period_data.insert_periods(session, DEMO_DATE)
        gl_reference.insert_chart_of_accounts(session)
        # raw SQL: the Project model has the Day 6 columns, the 0002 table does not
        company_ids = dict(session.execute(select(Company.code, Company.id)).all())
        for code, name, company_code, location, project_type, currency in gl_reference.PROJECTS:
            session.execute(
                text(
                    "INSERT INTO projects (code, name, company_id, location, project_type, "
                    "currency_code, status) VALUES (:c, :n, :co, :l, :t, :cur, 'active')"
                ),
                {
                    "c": code,
                    "n": name,
                    "co": company_ids[company_code],
                    "l": location,
                    "t": project_type,
                    "cur": currency,
                },
            )
        company_id = session.scalar(select(Company.id).where(Company.code == "MCUK"))
        department_id = session.scalar(select(Department.id))
        for username in USERNAMES:
            session.add(
                User(
                    username=username,
                    email=f"{username}@marrenby-construction.example",
                    full_name=username.title(),
                    job_title="Test user",
                    home_company_id=company_id,
                    department_id=department_id,
                    password_hash="x",
                )
            )
        session.flush()
        period_id = session.scalar(
            select(FinancialPeriod.id).where(
                FinancialPeriod.company_id == company_id, FinancialPeriod.name == "Nov 2026"
            )
        )
        accounts = dict(session.execute(text("SELECT code, id FROM chart_of_accounts")).all())

        def journal(number, final_status, *, reverses=None):
            header_id = session.execute(
                text(
                    "INSERT INTO journal_headers (company_id, journal_number, journal_type, "
                    "gl_date, period_id, description, currency_code, status, total_debit_minor, "
                    "total_credit_minor, prepared_by_user_id, prepared_at, reverses_journal_id, "
                    "created_at, updated_at) VALUES (:c, :n, 'accrual', '2026-11-10', :p, "
                    "'Day 2 journal', 'GBP', 'draft', 1000, 1000, 1, '2026-11-10', :r, "
                    "'2026-11-10', '2026-11-10')"
                ),
                {"c": company_id, "n": number, "p": period_id, "r": reverses},
            ).lastrowid
            for line_number, side, code in ((1, "Dr", "5100"), (2, "Cr", "2100")):
                session.execute(
                    text(
                        "INSERT INTO journal_lines (journal_id, line_number, account_id, side, "
                        "currency_code, transaction_amount_minor, exchange_rate, "
                        "functional_amount_minor, counterparty_type, counterparty_code) "
                        "VALUES (:j, :n, :a, :s, 'GBP', 1000, '1.0000', 1000, :t, :cc)"
                    ),
                    {
                        "j": header_id,
                        "n": line_number,
                        "a": accounts[code],
                        "s": side,
                        "t": "supplier" if code == "2100" else None,
                        "cc": "SUP-X" if code == "2100" else None,
                    },
                )
            if final_status == "posted":
                session.execute(
                    text(
                        "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, "
                        "account_id, period_id, gl_date, debit_minor, credit_minor, "
                        "currency_code, transaction_currency_code, transaction_amount_minor, "
                        "counterparty_type, counterparty_code, posted_at) "
                        "SELECT :c, :j, l.id, l.account_id, :p, '2026-11-10', "
                        "CASE l.side WHEN 'Dr' THEN 1000 ELSE 0 END, "
                        "CASE l.side WHEN 'Cr' THEN 1000 ELSE 0 END, 'GBP', 'GBP', 1000, "
                        "l.counterparty_type, l.counterparty_code, '2026-11-10' "
                        "FROM journal_lines l WHERE l.journal_id = :j"
                    ),
                    {"c": company_id, "j": header_id, "p": period_id},
                )
            if final_status != "draft":
                posted = final_status == "posted"
                session.execute(
                    text(
                        "UPDATE journal_headers SET status = :s, approved_by_user_id = 2, "
                        "approved_at = '2026-11-10', posted_by_user_id = :post, "
                        "posted_at = :posted WHERE id = :id"
                    ),
                    {
                        "s": final_status,
                        "id": header_id,
                        "post": 3 if posted else None,
                        "posted": "2026-11-10" if posted else None,
                    },
                )
            return header_id

        posted_id = journal("MJ-UK-2026-11-0001", "posted")
        journal("MJ-UK-2026-11-0002", "rejected")
        journal("MJ-UK-2026-11-0003", "draft")
        journal("MJ-UK-2026-11-0004", "pending_approval", reverses=posted_id)
        session.execute(
            text(
                "INSERT INTO journal_sequences (company_id, series, year, month, last_number) "
                "VALUES (:c, 'MJ', 2026, 11, 4)"
            ),
            {"c": company_id},
        )
        session.commit()
    engine.dispose()


def _ledger_dump(database_url):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            return {
                table: [tuple(row) for row in connection.execute(text(f"SELECT * FROM {table}"))]
                for table in LEDGER_TABLES
            }
    finally:
        engine.dispose()


def _ledger_schema(database_url):
    """CREATE statements of the three tables, their indexes and every trigger."""
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            tables = dict(
                connection.execute(
                    text("SELECT name, sql FROM sqlite_master WHERE name IN :names").bindparams(
                        bindparam("names", expanding=True)
                    ),
                    {"names": list(LEDGER_TABLES)},
                ).all()
            )
            indexes = dict(
                connection.execute(
                    text(
                        "SELECT name, sql FROM sqlite_master WHERE type = 'index' "
                        "AND tbl_name IN ('journal_headers', 'journal_lines', 'ledger_entries') "
                        "AND sql IS NOT NULL"
                    )
                ).all()
            )
            triggers = dict(
                connection.execute(
                    text(
                        "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' "
                        "AND (name LIKE 'trg_journal%' OR name LIKE 'trg_ledger%')"
                    )
                ).all()
            )
        return tables, indexes, triggers
    finally:
        engine.dispose()


def test_a_day2_database_with_journals_upgrades_to_0003_with_its_data(database_url, alembic_config):
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    before = _ledger_dump(database_url)
    _, indexes_before, triggers_before = _ledger_schema(database_url)
    assert len(before["journal_headers"]) == 4 and len(before["ledger_entries"]) == 2
    assert len(triggers_before) == 7

    command.upgrade(alembic_config, DAY3_HEAD)
    after = _ledger_dump(database_url)
    tables_after, indexes_after, triggers_after = _ledger_schema(database_url)

    # Every Day 2 row survives, column for column; the new column is NULL.
    for table in ("journal_lines", "ledger_entries"):
        assert after[table] == before[table]
    engine = create_db_engine(database_url)
    with engine.connect() as connection:
        columns = [row[1] for row in connection.execute(text("PRAGMA table_info(journal_headers)"))]
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()
    new_column = columns.index("source_reference")
    assert len(after["journal_headers"]) == 4
    for old_row, new_row in zip(before["journal_headers"], after["journal_headers"], strict=True):
        assert new_row[new_column] is None
        assert new_row[:new_column] + new_row[new_column + 1 :] == old_row

    # Same indexes (the partial unique one with its WHERE), the Day 2 triggers unchanged, 4 more.
    assert set(indexes_after) == set(indexes_before)
    assert (
        "WHERE status <> 'rejected'" in indexes_after["uq_journal_headers_reverses_journal_id_live"]
    )
    assert len(triggers_after) == 11
    for name, sql in triggers_before.items():
        assert triggers_after[name] == sql
    for name in (
        "ck_journal_headers_approved_has_distinct_approver",
        "ck_journal_headers_posted_has_poster",
        "ck_ledger_entries_counterparty_type_values",
    ):
        assert name in "".join(tables_after.values())

    # The upgraded database enforces the Day 2 and the Day 3 rules on the carried-over data.
    engine = create_db_engine(database_url)
    with Session(bind=engine) as session:
        for sql, message in (
            ("UPDATE ledger_entries SET debit_minor = 9", "immutable"),
            ("DELETE FROM journal_headers WHERE status = 'posted'", "only a draft"),
            (
                "UPDATE journal_headers SET description = 'x' WHERE status = 'posted'",
                "cannot be changed",
            ),
            (
                "UPDATE journal_headers SET description = 'x' WHERE status = 'pending_approval'",
                "workflow columns",
            ),
            (
                "UPDATE journal_headers SET status = 'posted' WHERE status = 'draft'",
                "illegal journal status",
            ),
            ("UPDATE journal_lines SET description = 'x' WHERE journal_id = 1", "draft"),
        ):
            with pytest.raises(IntegrityError, match=message):
                session.execute(text(sql))
            session.rollback()
    engine.dispose()


def test_downgrade_to_0002_restores_the_day2_schema_and_keeps_manual_data(
    database_url, alembic_config
):
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    dump_before, schema_before = _ledger_dump(database_url), _ledger_schema(database_url)

    command.upgrade(alembic_config, DAY3_HEAD)
    command.downgrade(alembic_config, "0002_day2_general_ledger")

    assert _ledger_dump(database_url) == dump_before
    assert _ledger_schema(database_url) == schema_before  # tables, indexes and 7 triggers
    assert _version(database_url) == "0002_day2_general_ledger"
    command.upgrade(alembic_config, DAY3_HEAD)  # and it can go up again
    assert _version(database_url) == "0003_day3_ap_ar_contractors"


def _post_day3_data(database_url, *, contractor_manual):
    engine = create_db_engine(database_url)
    with Session(bind=engine) as session:
        company_id = session.scalar(select(Company.id).where(Company.code == "MCUK"))
        # Counterparty codes must exist in master data (Day 3): one party of each kind.
        session.add_all(
            [
                Supplier(
                    company_id=company_id,
                    code="SUP-UK-TEST",
                    name="Test supplier",
                    country_code="GB",
                    currency_code="GBP",
                    payment_terms_days=30,
                    supplier_type="other",
                ),
                Contractor(
                    company_id=company_id,
                    code="CON-UK-TEST",
                    name="Test contractor",
                    engagement_type="sole_trader",
                    currency_code="GBP",
                    payment_terms_days=30,
                ),
            ]
        )
        session.flush()
        if contractor_manual:
            data = service.JournalInput(
                company_id=company_id,
                journal_type="accrual",
                gl_date=date(2026, 11, 12),
                description="Manual contractor accrual",
                lines=[
                    service.LineInput("5200", "Dr", 500, project_code="LCT"),
                    service.LineInput(
                        "2100",
                        "Cr",
                        500,
                        counterparty_type="contractor",
                        counterparty_code="CON-UK-TEST",
                    ),
                ],
            )
            journal = service.create_draft(session, 1, data)
            service.submit(session, 1, journal.id)
            # Day 9: the approve hook fails closed without a band and an approver role. Install
            # them, approve, then drop the bands again (a downgrade refuses Day 9 rows).
            install_approval_controls(session)
            service.approve(session, 2, journal.id)
            session.execute(delete(ApprovalMatrix))
            service.post(session, 3, journal.id)
        else:
            post_subledger_journal(
                session,
                company_id=company_id,
                source="ap_invoice",
                source_reference="RB-1",
                gl_date=date(2026, 11, 12),
                description="Supplier invoice RB-1",
                lines=[
                    SubledgerLine("5100", "Dr", "GBP", 500, "1.0000", project_code="LCT"),
                    SubledgerLine(
                        "2100",
                        "Cr",
                        "GBP",
                        500,
                        "1.0000",
                        counterparty_type="supplier",
                        counterparty_code="SUP-UK-TEST",
                    ),
                ],
                prepared_by_user_id=1,
                approved_by_user_id=2,
                posted_by_user_id=3,
            )
        session.commit()
    engine.dispose()


@pytest.mark.parametrize("contractor_manual", [False, True], ids=["sub-ledger", "contractor-line"])
def test_downgrade_refuses_when_day3_data_exists_and_changes_nothing(
    database_url, alembic_config, contractor_manual
):
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    command.upgrade(alembic_config, "head")
    _post_day3_data(database_url, contractor_manual=contractor_manual)
    command.downgrade(alembic_config, DAY3_HEAD)  # 0004 holds no Day 4 rows, so this is allowed
    dump_before, schema_before = _ledger_dump(database_url), _ledger_schema(database_url)

    with pytest.raises(RuntimeError, match="holds Day 3 data"):
        command.downgrade(alembic_config, "0002_day2_general_ledger")

    assert _version(database_url) == "0003_day3_ap_ar_contractors"
    assert _ledger_dump(database_url) == dump_before
    assert _ledger_schema(database_url) == schema_before


def test_a_failed_upgrade_rolls_back_completely(database_url, alembic_config):
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    # Day 2 allowed a posted journal without a poster; the new CHECK refuses to carry it over.
    engine = create_db_engine(database_url)
    with Session(bind=engine) as session:
        session.execute(text("DROP TRIGGER trg_journal_headers_final_no_update"))
        session.execute(text("UPDATE journal_headers SET posted_by_user_id = NULL WHERE id = 1"))
        session.commit()
    engine.dispose()
    dump_before, schema_before = _ledger_dump(database_url), _ledger_schema(database_url)

    with pytest.raises(IntegrityError, match="posted_has_poster"):
        command.upgrade(alembic_config, DAY3_HEAD)

    assert _version(database_url) == "0002_day2_general_ledger"
    assert _ledger_dump(database_url) == dump_before
    assert _ledger_schema(database_url) == schema_before
    assert not {name for name in _table_names(database_url) if name.startswith("_old_")}
