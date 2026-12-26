"""Migration 0004 (Day 4 ledger section): new sources, bank_ref, opening-balance index, triggers.

A populated Day 3 database upgrades with every row, index and trigger kept; the database itself
refuses a ledger entry whose bank_ref differs from its line (NULL-safe) and a second live
opening-balance journal; the downgrade restores the 0003 schema byte for byte when no Day 4 row
exists and refuses, changing nothing, when one does.
"""

from datetime import date

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_gl_migration_day3 import (
    DAY3_HEAD,
    _ledger_dump,
    _ledger_schema,
    _seed_day2_database,
    _version,
)

from app.database.session import create_db_engine
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import Company

HEAD = "0004_day4_banking_reconciliation"
NEW_SOURCES = ("opening_balance", "bank_charges", "bank_suspense", "suspense_clearance")


def _raw_day3_journal(database_url, source, number):
    """A posted journal with a sub-ledger source, inserted with raw SQL at the 0003 schema."""
    engine = create_db_engine(database_url)
    with Session(bind=engine) as session:
        company_id = session.scalar(select(Company.id).where(Company.code == "MCUK"))
        period_id = session.scalar(text("SELECT id FROM financial_periods WHERE name = 'Nov 2026'"))
        header_id = session.execute(
            text(
                "INSERT INTO journal_headers (company_id, journal_number, source, "
                "source_reference, journal_type, gl_date, period_id, description, currency_code, "
                "status, total_debit_minor, total_credit_minor, prepared_by_user_id, prepared_at, "
                "created_at, updated_at) VALUES (:c, :n, :s, 'DOC-1', 'standard', '2026-11-11', "
                ":p, 'Day 3 sub-ledger journal', 'GBP', 'draft', 700, 700, 1, '2026-11-11', "
                "'2026-11-11', '2026-11-11')"
            ),
            {"c": company_id, "n": number, "s": source, "p": period_id},
        ).lastrowid
        accounts = dict(session.execute(text("SELECT code, id FROM chart_of_accounts")).all())
        for line_number, side, code in ((1, "Dr", "1010"), (2, "Cr", "4000")):
            session.execute(
                text(
                    "INSERT INTO journal_lines (journal_id, line_number, account_id, side, "
                    "currency_code, transaction_amount_minor, exchange_rate, "
                    "functional_amount_minor) VALUES (:j, :n, :a, :s, 'GBP', 700, '1.0000', 700)"
                ),
                {"j": header_id, "n": line_number, "a": accounts[code], "s": side},
            )
        session.execute(
            text("UPDATE journal_headers SET status = 'pending_approval' WHERE id = :id"),
            {"id": header_id},
        )
        session.execute(
            text(
                "UPDATE journal_headers SET status = 'approved', approved_by_user_id = 2, "
                "approved_at = '2026-11-11' WHERE id = :id"
            ),
            {"id": header_id},
        )
        session.execute(
            text(
                "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, "
                "period_id, gl_date, debit_minor, credit_minor, currency_code, "
                "transaction_currency_code, transaction_amount_minor, posted_at) "
                "SELECT :c, :j, l.id, l.account_id, :p, '2026-11-11', "
                "CASE l.side WHEN 'Dr' THEN 700 ELSE 0 END, "
                "CASE l.side WHEN 'Cr' THEN 700 ELSE 0 END, 'GBP', 'GBP', 700, '2026-11-11' "
                "FROM journal_lines l WHERE l.journal_id = :j"
            ),
            {"c": company_id, "j": header_id, "p": period_id},
        )
        session.execute(
            text(
                "UPDATE journal_headers SET status = 'posted', posted_by_user_id = 3, "
                "posted_at = '2026-11-11' WHERE id = :id"
            ),
            {"id": header_id},
        )
        session.commit()
    engine.dispose()
    return header_id


@pytest.fixture
def day3_database(database_url, alembic_config):
    """A database at 0003 holding Day 2 journals in every state and one Day 3 AR journal."""
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    command.upgrade(alembic_config, DAY3_HEAD)
    _raw_day3_journal(database_url, "ar_receipt", "AR-UK-RAW-0001")
    return database_url


def _scalar(database_url, sql, **params):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            return connection.execute(text(sql), params).scalar()
    finally:
        engine.dispose()


def _refused(session, sql, message, **params):
    with pytest.raises(IntegrityError, match=message):
        session.execute(text(sql), params)
    session.rollback()


def test_a_populated_day3_database_upgrades_keeping_data_indexes_and_triggers(
    day3_database, alembic_config
):
    before = _ledger_dump(day3_database)
    tables_before, indexes_before, triggers_before = _ledger_schema(day3_database)
    assert len(before["journal_headers"]) == 5 and len(before["ledger_entries"]) == 4
    assert len(triggers_before) == 11

    command.upgrade(alembic_config, "head")
    after = _ledger_dump(day3_database)
    tables_after, indexes_after, triggers_after = _ledger_schema(day3_database)

    assert _version(day3_database) == HEAD
    assert after["journal_headers"] == before["journal_headers"]  # same columns, same rows
    for table in ("journal_lines", "ledger_entries"):
        assert len(after[table]) == len(before[table])
        for old_row, new_row in zip(before[table], after[table], strict=True):
            assert new_row[:-1] == old_row and new_row[-1] is None  # bank_ref appended, NULL
    assert _scalar(day3_database, "SELECT count(*) FROM pragma_foreign_key_check") == 0

    assert set(indexes_after) == set(indexes_before) | {"uq_journal_headers_opening_balance_live"}
    assert (
        "WHERE source = 'opening_balance' AND status <> 'rejected'"
        in (indexes_after["uq_journal_headers_opening_balance_live"])
    )
    for name in indexes_before:
        assert indexes_after[name] == indexes_before[name]
    assert set(triggers_after) == set(triggers_before)
    for name, sql in triggers_before.items():
        if name == "trg_ledger_entries_match_line":
            assert "NEW.bank_ref IS l.bank_ref" in triggers_after[name]
            assert "bank_ref" not in sql
        else:
            assert triggers_after[name] == sql, name
    for source in NEW_SOURCES:
        assert f"'{source}'" in tables_after["journal_headers"]
    command.check(alembic_config)  # models and migrated schema agree


def test_the_upgraded_database_still_enforces_the_day2_and_day3_rules(
    day3_database, alembic_config
):
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(day3_database)
    with Session(bind=engine) as session:
        for sql, message in (
            ("UPDATE ledger_entries SET debit_minor = 9", "immutable"),
            ("DELETE FROM ledger_entries", "immutable"),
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
            (
                "INSERT INTO journal_headers (company_id, journal_type, gl_date, period_id, "
                "description, currency_code, status, prepared_by_user_id, prepared_at, "
                "created_at, updated_at) VALUES (1, 'standard', '2026-11-11', 1, 'x', 'GBP', "
                "'posted', 1, '2026-11-11', '2026-11-11', '2026-11-11')",
                "inserted as a draft",
            ),
        ):
            _refused(session, sql, message)
    engine.dispose()


def test_the_new_sources_are_accepted_and_unknown_ones_still_refused(day3_database, alembic_config):
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(day3_database)
    insert = (
        "INSERT INTO journal_headers (company_id, journal_number, source, journal_type, gl_date, "
        "period_id, description, currency_code, status, prepared_by_user_id, prepared_at, "
        "created_at, updated_at) VALUES (1, :n, :s, 'standard', '2026-11-11', 1, 'x', 'GBP', "
        "'draft', 1, '2026-11-11', '2026-11-11', '2026-11-11')"
    )
    with Session(bind=engine) as session:
        for number, source in enumerate(("bank_charges", "bank_suspense", "suspense_clearance")):
            session.execute(text(insert), {"n": f"BK-{number}", "s": source})
        session.commit()
        _refused(session, insert, "ck_journal_headers_source_values", n="X-1", s="bank_import")
    engine.dispose()


def test_two_live_opening_balance_journals_for_a_company_are_refused(day3_database, alembic_config):
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(day3_database)
    insert = (
        "INSERT INTO journal_headers (company_id, source, journal_type, gl_date, period_id, "
        "description, currency_code, status, prepared_by_user_id, prepared_at, created_at, "
        "updated_at) VALUES (:c, 'opening_balance', 'standard', '2026-09-30', "
        "(SELECT id FROM financial_periods WHERE company_id = :c AND name = 'Sep 2026'), "
        "'Opening balances', 'GBP', 'draft', 1, '2026-11-11', '2026-11-11', '2026-11-11')"
    )
    with Session(bind=engine) as session:
        mcuk = session.scalar(select(Company.id).where(Company.code == "MCUK"))
        mieg = session.scalar(select(Company.id).where(Company.code == "MIEG"))
        session.execute(text(insert), {"c": mcuk})
        session.commit()
        _refused(session, insert, "uq_journal_headers_opening_balance_live|UNIQUE", c=mcuk)
        session.execute(text(insert), {"c": mieg})  # another company may have its own
        session.commit()
        # A rejected one no longer counts: the live one is rejected, then a new one is allowed.
        session.execute(
            text(
                "UPDATE journal_headers SET status = 'rejected', rejection_source = 'approver' "
                "WHERE company_id = :c AND source = 'opening_balance'"
            ),
            {"c": mcuk},
        )
        session.execute(text(insert), {"c": mcuk})
        session.commit()
        assert (
            session.scalar(
                text(
                    "SELECT count(*) FROM journal_headers WHERE company_id = :c "
                    "AND source = 'opening_balance'"
                ),
                {"c": mcuk},
            )
            == 2
        )
    engine.dispose()


def _approved_manual_journal_with_bank_ref(session, line_bank_ref):
    """A raw approved journal (accounts 5100/2160) whose line 1 carries `line_bank_ref`."""
    company_id = session.scalar(select(Company.id).where(Company.code == "MCUK"))
    period_id = session.scalar(text("SELECT id FROM financial_periods WHERE name = 'Nov 2026'"))
    accounts = dict(session.execute(text("SELECT code, id FROM chart_of_accounts")).all())
    header_id = session.execute(
        text(
            "INSERT INTO journal_headers (company_id, source, source_reference, journal_type, "
            "gl_date, period_id, description, currency_code, status, total_debit_minor, "
            "total_credit_minor, prepared_by_user_id, prepared_at, created_at, updated_at) "
            "VALUES (:c, 'bank_charges', 'ADJ-1', 'standard', '2026-11-11', :p, 'x', 'GBP', "
            "'draft', 50, 50, 1, '2026-11-11', '2026-11-11', '2026-11-11')"
        ),
        {"c": company_id, "p": period_id},
    ).lastrowid
    for line_number, side, code, bank_ref in (
        (1, "Dr", "6500", line_bank_ref),
        (2, "Cr", "1010", None),
    ):
        session.execute(
            text(
                "INSERT INTO journal_lines (journal_id, line_number, account_id, side, "
                "currency_code, transaction_amount_minor, exchange_rate, functional_amount_minor, "
                "bank_ref) VALUES (:j, :n, :a, :s, 'GBP', 50, '1.0000', 50, :b)"
            ),
            {"j": header_id, "n": line_number, "a": accounts[code], "s": side, "b": bank_ref},
        )
    for status in ("pending_approval", "approved"):
        session.execute(
            text("UPDATE journal_headers SET status = :s, approved_by_user_id = 2 WHERE id = :id"),
            {"s": status, "id": header_id},
        )
    return header_id, company_id, period_id


_ENTRY = (
    "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, period_id, "
    "gl_date, debit_minor, credit_minor, currency_code, transaction_currency_code, "
    "transaction_amount_minor, bank_ref, posted_at) "
    "SELECT :c, :j, l.id, l.account_id, :p, '2026-11-11', 50, 0, 'GBP', 'GBP', 50, :b, "
    "'2026-11-11' FROM journal_lines l WHERE l.journal_id = :j AND l.line_number = 1"
)


@pytest.mark.parametrize(
    ("line_bank_ref", "entry_bank_ref", "accepted"),
    [
        ("BT-1006", "BT-1006", True),
        ("BT-1006", "BT-9999", False),  # a different bank_ref
        ("BT-1006", None, False),  # the entry lost it
        (None, "BT-1006", False),  # the entry invented one
        (None, None, True),  # NULL ties to NULL (Day 2/3 behaviour)
    ],
    ids=["equal", "different", "entry-null", "line-null", "both-null"],
)
def test_a_ledger_entry_must_carry_exactly_the_bank_ref_of_its_line(
    day3_database, alembic_config, line_bank_ref, entry_bank_ref, accepted
):
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(day3_database)
    with Session(bind=engine) as session:
        journal_id, company_id, period_id = _approved_manual_journal_with_bank_ref(
            session, line_bank_ref
        )
        params = {"c": company_id, "j": journal_id, "p": period_id, "b": entry_bank_ref}
        if accepted:
            session.execute(text(_ENTRY), params)
            stored = session.scalar(
                text("SELECT bank_ref FROM ledger_entries WHERE journal_id = :j"), {"j": journal_id}
            )
            assert stored == entry_bank_ref
        else:
            _refused(
                session,
                _ENTRY,
                "a ledger entry must equal a line of an approved journal",
                **params,
            )
    engine.dispose()


def test_downgrade_restores_the_0003_schema_byte_for_byte(day3_database, alembic_config):
    dump_before, schema_before = _ledger_dump(day3_database), _ledger_schema(day3_database)

    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, DAY3_HEAD)

    assert _version(day3_database) == DAY3_HEAD
    assert _ledger_dump(day3_database) == dump_before
    assert _ledger_schema(day3_database) == schema_before  # tables, indexes and 11 triggers
    command.upgrade(alembic_config, "head")  # and it can go up again
    assert _version(day3_database) == HEAD


def test_downgrade_works_after_day4_code_posted_nothing_new_but_rows_exist(
    day3_database, alembic_config
):
    """Day 3 journals created while at 0004 (no new source, no bank_ref) do not block it."""
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(day3_database)
    with Session(bind=engine) as session:
        company_id = session.scalar(select(Company.id).where(Company.code == "MCUK"))
        post_subledger_journal(
            session,
            company_id=company_id,
            source="ar_invoice",
            source_reference="INV-1",
            gl_date=date(2026, 11, 12),
            description="Customer invoice",
            lines=[
                SubledgerLine("1010", "Dr", "GBP", 900, "1.0000"),
                SubledgerLine("4000", "Cr", "GBP", 900, "1.0000"),
            ],
            prepared_by_user_id=1,
            approved_by_user_id=2,
            posted_by_user_id=3,
        )
        session.commit()
    engine.dispose()
    command.downgrade(alembic_config, DAY3_HEAD)
    assert _version(day3_database) == DAY3_HEAD
    assert _scalar(day3_database, "SELECT count(*) FROM journal_headers") == 6


@pytest.mark.parametrize("what", ["opening_balance", "bank_charges", "bank_ref_only"])
def test_downgrade_refuses_when_day4_ledger_data_exists_and_changes_nothing(
    day3_database, alembic_config, what
):
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(day3_database)
    with Session(bind=engine) as session:
        if what == "bank_ref_only":
            # a bank_ref on a line of an ordinary draft journal is Day 4 data too
            session.execute(text("UPDATE journal_lines SET bank_ref = 'BT-1' WHERE journal_id = 3"))
        else:
            session.execute(
                text(
                    "INSERT INTO journal_headers (company_id, source, journal_type, gl_date, "
                    "period_id, description, currency_code, status, prepared_by_user_id, "
                    "prepared_at, created_at, updated_at) VALUES (1, :s, 'standard', "
                    "'2026-09-30', 1, 'x', 'GBP', 'draft', 1, '2026-11-11', '2026-11-11', "
                    "'2026-11-11')"
                ),
                {"s": what},
            )
        session.commit()
    engine.dispose()
    dump_before, schema_before = _ledger_dump(day3_database), _ledger_schema(day3_database)

    with pytest.raises(RuntimeError, match="holds Day 4 ledger data"):
        command.downgrade(alembic_config, DAY3_HEAD)

    assert _version(day3_database) == HEAD
    assert _ledger_dump(day3_database) == dump_before
    assert _ledger_schema(day3_database) == schema_before


def test_downgrade_to_base_still_works_from_head(database_url, alembic_config):
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    assert _version_or_none(database_url) is None


def _version_or_none(database_url):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text("SELECT version_num FROM alembic_version")).all()
            return rows[0][0] if rows else None
    finally:
        engine.dispose()
