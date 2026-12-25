"""The database itself refuses to change posted journals, their lines and ledger entries."""

import gl_world  # noqa: E402
import pytest
from gl_world import balanced_lines, journal_input
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.engines.ledger import service

world_template = gl_world.world_template
world = gl_world.world


def _posted(world):
    session = world.session
    journal = service.create_draft(session, world.preparer, journal_input(world, balanced_lines()))
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)
    session.commit()
    return journal.id


def _refused(world, sql, message, **params):
    with pytest.raises(IntegrityError, match=message):
        world.session.execute(text(sql), params)
    world.session.rollback()


def test_ledger_entries_cannot_be_updated_or_deleted(world):
    _posted(world)
    _refused(world, "UPDATE ledger_entries SET debit_minor = debit_minor + 1", "immutable")
    _refused(world, "DELETE FROM ledger_entries", "immutable")
    assert world.session.scalar(text("SELECT count(*) FROM ledger_entries")) == 2


def test_lines_of_a_posted_journal_cannot_be_changed(world):
    journal_id = _posted(world)
    _refused(world, "UPDATE journal_lines SET functional_amount_minor = 1", "draft")
    _refused(world, "DELETE FROM journal_lines", "draft")
    _refused(
        world,
        "INSERT INTO journal_lines (journal_id, line_number, account_id, side, currency_code, "
        "transaction_amount_minor, exchange_rate, functional_amount_minor) "
        "VALUES (:j, 3, 1, 'Dr', 'GBP', 5, '1.0000', 5)",
        "draft",
        j=journal_id,
    )


def test_a_posted_header_cannot_be_updated_or_deleted(world):
    _posted(world)
    _refused(world, "UPDATE journal_headers SET description = 'changed'", "cannot be changed")
    _refused(world, "DELETE FROM journal_headers", "only a draft")


def test_a_rejected_header_cannot_be_updated(world):
    session = world.session
    journal = service.create_draft(
        session, world.preparer, journal_input(world, balanced_lines()[:1])
    )
    with pytest.raises(service.JournalError):
        service.submit(session, world.preparer, journal.id)
    session.commit()
    _refused(world, "UPDATE journal_headers SET description = 'x'", "cannot be changed")
    _refused(world, "DELETE FROM journal_headers", "only a draft")


def test_draft_lines_and_header_stay_editable_and_a_draft_can_be_deleted(world):
    session = world.session
    journal = service.create_draft(session, world.preparer, journal_input(world))
    session.commit()
    session.execute(text("UPDATE journal_lines SET description = 'edited'"))
    session.execute(text("UPDATE journal_headers SET description = 'edited'"))
    session.execute(text("DELETE FROM journal_lines"))
    session.execute(text("DELETE FROM journal_headers WHERE id = :id"), {"id": journal.id})
    session.commit()
    assert session.scalar(text("SELECT count(*) FROM journal_headers")) == 0


def test_database_refuses_approver_equal_to_preparer(world):
    session = world.session
    journal = service.create_draft(session, world.preparer, journal_input(world))
    session.commit()
    with pytest.raises(IntegrityError, match="approver_not_preparer"):
        session.execute(
            text("UPDATE journal_headers SET approved_by_user_id = prepared_by_user_id")
        )
    session.rollback()
    session.execute(
        text("UPDATE journal_headers SET approved_by_user_id = :u WHERE id = :id"),
        {"u": world.approver, "id": journal.id},
    )  # a different user is fine


def test_ledger_entry_must_have_exactly_one_side(world):
    _posted(world)
    # Trigger trg_ledger_entries_match_line (Day 3) refuses such an entry first; drop it (in this
    # throwaway database) to prove the CHECK constraint stands on its own as well.
    world.session.execute(text("DROP TRIGGER trg_ledger_entries_match_line"))
    with pytest.raises(IntegrityError, match="exactly_one_side"):
        world.session.execute(
            text(
                "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, "
                "period_id, gl_date, debit_minor, credit_minor, currency_code, "
                "transaction_currency_code, transaction_amount_minor, posted_at) "
                "SELECT company_id, journal_id, journal_line_id + 100, account_id, period_id, "
                "gl_date, 5, 5, currency_code, transaction_currency_code, 5, posted_at "
                "FROM ledger_entries LIMIT 1"
            )
        )
    world.session.rollback()
