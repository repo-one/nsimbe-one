"""Day 3 piece P0: ledger hardening (Day 2 backlog B2-P1-1 .. B2-P1-5).

Every database rule is attacked with raw SQL, the way a bug or a person with database access
would, and must be refused by the database itself. The engine rules (B2-P1-1, -2, -4) and the
grants pin (B2-P1-5) have their own tests.
"""

import re
from pathlib import Path

import gl_world  # noqa: E402
import pytest
from gl_world import balanced_lines, journal_input
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.demo_data.gl_access import GL_PERMISSIONS, GL_ROLE_PERMISSIONS
from app.engines.ledger import service
from app.engines.ledger.validation import (
    AccountInfo,
    JournalLineInput,
    PeriodInfo,
    validate_journal,
)

world_template = gl_world.world_template
world = gl_world.world

REPO = Path(__file__).resolve().parents[2]


# --- helpers ------------------------------------------------------------------------------


def _journal(world, state: str) -> int:
    """A manual journal in the given workflow state, committed. Returns its id."""
    session = world.session
    journal = service.create_draft(session, world.preparer, journal_input(world, balanced_lines()))
    if state != "draft":
        service.submit(session, world.preparer, journal.id)
    if state in ("approved", "posted"):
        service.approve(session, world.approver, journal.id)
    if state == "posted":
        service.post(session, world.poster, journal.id)
    session.commit()
    return journal.id


def _refused(world, sql: str, message: str, **params) -> None:
    with pytest.raises(IntegrityError, match=message):
        world.session.execute(text(sql), params)
    world.session.rollback()


def _period_id(world) -> int:
    return world.session.scalar(
        text("SELECT id FROM financial_periods WHERE company_id = :c AND name = 'Nov 2026'"),
        {"c": world.mcuk},
    )


_INSERT_HEADER = (
    "INSERT INTO journal_headers (company_id, journal_type, source, gl_date, period_id, "
    "description, currency_code, status, prepared_by_user_id, prepared_at, approved_by_user_id, "
    "approved_at, posted_by_user_id, posted_at, created_at, updated_at) "
    "VALUES (:c, 'accrual', :source, '2026-11-10', :p, 'raw', 'GBP', :status, :prep, "
    "'2026-11-10', :appr, '2026-11-10', :post, '2026-11-10', '2026-11-10', '2026-11-10')"
)


def _insert_header(world, *, status="draft", source="manual", approver=None, poster=None):
    return world.session.execute(
        text(_INSERT_HEADER),
        {
            "c": world.mcuk,
            "p": _period_id(world),
            "source": source,
            "status": status,
            "prep": world.preparer,
            "appr": approver,
            "post": poster,
        },
    )


# --- B2-P1-2: the two new CHECK constraints and the source CHECK ---------------------------


def test_a_header_with_an_unknown_source_is_refused(world):
    with pytest.raises(IntegrityError, match="ck_journal_headers_source_values"):
        _insert_header(world, source="bank_import")
    world.session.rollback()


@pytest.mark.parametrize(
    "source", ["manual", "ap_invoice", "ap_credit_note", "ap_payment", "ar_invoice", "ar_receipt"]
)
def test_every_documented_source_is_accepted_on_a_draft(world, source):
    _insert_header(world, source=source)
    world.session.rollback()


def test_a_journal_cannot_be_approved_without_an_approver(world):
    journal_id = _journal(world, "pending")
    _refused(
        world,
        "UPDATE journal_headers SET status = 'approved' WHERE id = :id",
        "ck_journal_headers_approved_has_distinct_approver",
        id=journal_id,
    )


def test_a_journal_cannot_be_approved_by_its_preparer(world):
    journal_id = _journal(world, "pending")
    _refused(
        world,
        "UPDATE journal_headers SET status = 'approved', approved_by_user_id = prepared_by_user_id "
        "WHERE id = :id",
        "ck_journal_headers_approver_not_preparer|ck_journal_headers_approved_has_distinct",
        id=journal_id,
    )


def test_a_journal_cannot_be_posted_without_a_poster(world):
    journal_id = _journal(world, "approved")
    _refused(
        world,
        "UPDATE journal_headers SET status = 'posted' WHERE id = :id",
        "ck_journal_headers_posted_has_poster",
        id=journal_id,
    )
    _refused(
        world,
        "UPDATE journal_headers SET status = 'posted', posted_by_user_id = :u WHERE id = :id",
        "ck_journal_headers_posted_has_poster",
        id=journal_id,
        u=world.poster,
    )  # posted_at missing too


def test_a_journal_can_be_posted_by_the_database_only_with_poster_and_time(world):
    # The positive case: entries first (while approved), then the status change with its data.
    journal_id = _journal(world, "approved")
    world.session.execute(
        text(
            "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, "
            "period_id, gl_date, debit_minor, credit_minor, currency_code, "
            "transaction_currency_code, transaction_amount_minor, posted_at) "
            "SELECT h.company_id, h.id, l.id, l.account_id, h.period_id, h.gl_date, "
            "CASE WHEN l.side = 'Dr' THEN l.functional_amount_minor ELSE 0 END, "
            "CASE WHEN l.side = 'Cr' THEN l.functional_amount_minor ELSE 0 END, 'GBP', 'GBP', "
            "l.transaction_amount_minor, '2026-11-10' "
            "FROM journal_headers h JOIN journal_lines l ON l.journal_id = h.id WHERE h.id = :id"
        ),
        {"id": journal_id},
    )
    world.session.execute(
        text(
            "UPDATE journal_headers SET status = 'posted', posted_by_user_id = :u, "
            "posted_at = '2026-11-10' WHERE id = :id"
        ),
        {"id": journal_id, "u": world.poster},
    )
    world.session.commit()
    assert world.session.scalar(text("SELECT count(*) FROM ledger_entries")) == 2


# --- B2-P1-3 (a): headers are only inserted as drafts --------------------------------------


@pytest.mark.parametrize("status", ["pending_approval", "approved", "posted", "rejected"])
def test_a_header_cannot_be_inserted_in_any_status_but_draft(world, status):
    with pytest.raises(IntegrityError, match="can only be inserted as a draft"):
        _insert_header(world, status=status, approver=world.approver, poster=world.poster)
    world.session.rollback()


# --- B2-P1-3 (b): a submitted journal changes only its workflow columns --------------------


@pytest.mark.parametrize("state", ["pending", "approved"])
@pytest.mark.parametrize(
    "assignment",
    [
        "description = 'changed'",
        "gl_date = '2026-11-11'",
        "total_debit_minor = total_debit_minor + 1",
        "total_credit_minor = 0",
        "journal_number = 'MJ-UK-2026-11-9999'",
        "source = 'ap_invoice'",
        "source_reference = 'INV-1'",
        "journal_type = 'correction'",
        "company_id = 2",
        "period_id = period_id + 1",
        "prepared_by_user_id = 4",
        "reference = 'x'",
        "currency_code = 'EUR'",
        "reverses_journal_id = id",
        "submitted_at = '2000-01-01'",
    ],
)
def test_a_submitted_journal_refuses_changes_to_non_workflow_columns(world, state, assignment):
    journal_id = _journal(world, state)
    _refused(
        world,
        f"UPDATE journal_headers SET {assignment} WHERE id = :id",
        "can only change its workflow columns",
        id=journal_id,
    )


def test_a_pending_journal_may_still_change_its_workflow_columns(world):
    journal_id = _journal(world, "pending")
    world.session.execute(
        text("UPDATE journal_headers SET updated_at = '2026-11-11' WHERE id = :id"),
        {"id": journal_id},
    )
    world.session.execute(
        text(
            "UPDATE journal_headers SET status = 'approved', approved_by_user_id = :u, "
            "approved_at = '2026-11-11' WHERE id = :id"
        ),
        {"id": journal_id, "u": world.approver},
    )
    world.session.commit()


# --- B2-P1-3 (c): legal status transitions only --------------------------------------------


@pytest.mark.parametrize(
    ("state", "target"),
    [
        ("draft", "approved"),
        ("draft", "posted"),
        ("pending", "draft"),
        ("pending", "posted"),
        ("approved", "draft"),
        ("approved", "pending_approval"),
        ("approved", "rejected"),
    ],
)
def test_illegal_status_transitions_are_refused(world, state, target):
    journal_id = _journal(world, state)
    _refused(
        world,
        "UPDATE journal_headers SET status = :target, approved_by_user_id = :a, "
        "posted_by_user_id = :a, posted_at = '2026-11-11' WHERE id = :id",
        "illegal journal status transition",
        id=journal_id,
        target=target,
        a=world.approver,
    )


@pytest.mark.parametrize("target", ["draft", "pending_approval", "approved", "rejected"])
def test_a_posted_journal_cannot_change_status_at_all(world, target):
    journal_id = _journal(world, "posted")
    _refused(
        world,
        "UPDATE journal_headers SET status = :target WHERE id = :id",
        "cannot be changed|illegal journal status transition",
        id=journal_id,
        target=target,
    )


def test_the_legal_transitions_work_through_the_engine(world):
    journal_id = _journal(world, "posted")
    assert (
        world.session.scalar(
            text("SELECT status FROM journal_headers WHERE id = :id"), {"id": journal_id}
        )
        == "posted"
    )


# --- B2-P1-3 (d): ledger entries only for an approved journal, equal to their line ---------

_ENTRY_FROM_LINE = (
    "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, period_id, "
    "gl_date, debit_minor, credit_minor, currency_code, transaction_currency_code, "
    "transaction_amount_minor, posted_at) "
    "SELECT h.company_id + {company}, h.id, l.id, l.account_id + {account}, h.period_id, "
    "{gl_date}, "
    "CASE WHEN l.side = '{debit_side}' THEN l.functional_amount_minor + {amount} ELSE 0 END, "
    "CASE WHEN l.side = '{credit_side}' THEN l.functional_amount_minor + {amount} ELSE 0 END, "
    "'GBP', 'GBP', l.transaction_amount_minor, '2026-11-10' "
    "FROM journal_headers h JOIN journal_lines l ON l.journal_id = h.id "
    "WHERE h.id = :id AND l.line_number = 1"
)


def _entry_sql(*, company=0, account=0, amount=0, flip=False, gl_date="h.gl_date"):
    # Line 1 of the test journal is the debit.
    return _ENTRY_FROM_LINE.format(
        company=company,
        account=account,
        amount=amount,
        gl_date=gl_date,
        debit_side="Cr" if flip else "Dr",
        credit_side="Dr" if flip else "Cr",
    )


@pytest.mark.parametrize("state", ["draft", "pending", "posted"])
def test_an_entry_cannot_be_inserted_unless_the_journal_is_approved(world, state):
    journal_id = _journal(world, state)
    _refused(
        world,
        _entry_sql(),
        "a ledger entry must equal a line of an approved journal",
        id=journal_id,
    )


@pytest.mark.parametrize(
    "variant",
    [
        {"amount": 1},  # a different amount
        {"account": 1},  # a different account
        {"company": 1},  # a different company
        {"flip": True},  # the wrong side
        {"gl_date": "'2026-11-11'"},  # a different GL date
    ],
    ids=["amount", "account", "company", "side", "gl_date"],
)
def test_an_entry_must_equal_its_journal_line(world, variant):
    journal_id = _journal(world, "approved")
    _refused(
        world,
        _entry_sql(**variant),
        "a ledger entry must equal a line of an approved journal",
        id=journal_id,
    )


def test_an_entry_cannot_point_at_a_line_of_another_journal(world):
    first = _journal(world, "approved")
    second = _journal(world, "approved")
    _refused(
        world,
        "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, "
        "period_id, gl_date, debit_minor, credit_minor, currency_code, "
        "transaction_currency_code, transaction_amount_minor, posted_at) "
        "SELECT h.company_id, :second, l.id, l.account_id, h.period_id, h.gl_date, "
        "l.functional_amount_minor, 0, 'GBP', 'GBP', l.transaction_amount_minor, '2026-11-10' "
        "FROM journal_headers h JOIN journal_lines l ON l.journal_id = h.id "
        "WHERE h.id = :first AND l.line_number = 1",
        "a ledger entry must equal a line of an approved journal",
        first=first,
        second=second,
    )


def test_the_engine_inserts_entries_while_approved_and_then_posts(world):
    journal_id = _journal(world, "approved")
    posted = service.post(world.session, world.poster, journal_id)
    world.session.commit()
    assert posted.status == "posted"
    assert world.session.scalar(text("SELECT count(*) FROM ledger_entries")) == 2


# --- the seven Day 2 triggers still work after the rebuild ---------------------------------


def test_the_day2_immutability_triggers_still_work(world):
    journal_id = _journal(world, "posted")
    _refused(world, "UPDATE ledger_entries SET debit_minor = 9", "immutable")
    _refused(world, "DELETE FROM ledger_entries", "immutable")
    _refused(world, "UPDATE journal_lines SET functional_amount_minor = 1", "draft")
    _refused(world, "DELETE FROM journal_lines", "draft")
    _refused(
        world,
        "INSERT INTO journal_lines (journal_id, line_number, account_id, side, currency_code, "
        "transaction_amount_minor, exchange_rate, functional_amount_minor) "
        "VALUES (:j, 9, 1, 'Dr', 'GBP', 5, '1.0000', 5)",
        "draft",
        j=journal_id,
    )
    _refused(world, "UPDATE journal_headers SET description = 'x'", "cannot be changed")
    _refused(world, "DELETE FROM journal_headers", "only a draft")


def test_there_are_eleven_ledger_triggers_with_the_documented_names(world):
    # The sub-ledger document triggers (piece P1) are pinned in test_d3_schema.py.
    names = {
        name
        for (name,) in world.session.execute(
            text(
                "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                "AND (name LIKE 'trg_journal%' OR name LIKE 'trg_ledger%')"
            )
        )
    }
    # 11 from migrations 0002-0003 + the four Day 7 2240-rule triggers of migration 0007 + the Day 9
    # closed-period trigger of migration 0009
    assert len(names) == 11 + 4 + 1
    assert {
        "trg_journal_headers_insert_draft_only",
        "trg_journal_headers_workflow_columns_only",
        "trg_journal_headers_status_transitions",
        "trg_ledger_entries_match_line",
        "trg_ledger_entries_period_open",
    } <= names


def test_a_contractor_counterparty_is_accepted_by_the_lines_and_entries_checks(world):
    journal_id = _journal(world, "draft")
    world.session.execute(
        text("UPDATE journal_lines SET counterparty_type = 'contractor' WHERE journal_id = :id"),
        {"id": journal_id},
    )
    with pytest.raises(IntegrityError, match="ck_journal_lines_counterparty_type_values"):
        world.session.execute(
            text("UPDATE journal_lines SET counterparty_type = 'agent' WHERE journal_id = :id"),
            {"id": journal_id},
        )
    world.session.rollback()


# --- B2-P1-1: the revaluation exemption is for foreign-currency lines only -----------------

_ACCOUNTS = {
    "5100": AccountInfo("5100", True),
    "2160": AccountInfo("2160", True),
    "2100": AccountInfo("2100", True, "supplier"),
    "1100": AccountInfo("1100", True, "customer"),
}
_OPEN = PeriodInfo("Nov 2026", "open")


def _line(number, account, side, currency, txn, rate, functional, **extra):
    return JournalLineInput(
        line_number=number,
        account_code=account,
        side=side,
        currency_code=currency,
        transaction_amount_minor=txn,
        exchange_rate=rate,
        functional_amount_minor=functional,
        **extra,
    )


def _validate(lines):
    from datetime import date

    return validate_journal(
        company_id=1,
        functional_currency="GBP",
        gl_date=date(2026, 11, 10),
        period=_OPEN,
        lines=lines,
        accounts=_ACCOUNTS,
    )


def _codes(result):
    return [reason.code for reason in result.reasons]


def test_a_functional_currency_line_with_transaction_zero_fails_zero_amount():
    result = _validate(
        [
            _line(1, "5100", "Dr", "GBP", 0, "1.0000", 500),
            _line(2, "2160", "Cr", "GBP", 500, "1.0000", 500),
        ]
    )
    assert not result.ok and "zero_amount" in _codes(result)
    assert "conversion_mismatch" in _codes(result)  # and it is no revaluation either


def test_a_functional_currency_line_with_zero_everywhere_fails_zero_amount():
    result = _validate(
        [
            _line(1, "5100", "Dr", "GBP", 0, "1.0000", 0),
            _line(2, "2160", "Cr", "GBP", 0, "1.0000", 0),
        ]
    )
    assert _codes(result).count("zero_amount") == 2


def test_a_foreign_currency_revaluation_line_is_still_exempt():
    result = _validate(
        [
            _line(1, "5100", "Dr", "EUR", 0, "0.8650", 500),
            _line(2, "2160", "Cr", "GBP", 500, "1.0000", 500),
        ]
    )
    assert result.ok, result.reasons


def test_a_foreign_currency_line_with_transaction_zero_and_functional_zero_fails():
    result = _validate(
        [
            _line(1, "5100", "Dr", "EUR", 0, "0.8650", 0),
            _line(2, "2160", "Cr", "GBP", 0, "1.0000", 0),
        ]
    )
    assert "zero_amount" in _codes(result)


# --- control account 2100 takes supplier or contractor; 1100 only customer -----------------


def test_2100_accepts_a_supplier_or_a_contractor_but_not_a_customer():
    def with_counterparty(kind):
        return _validate(
            [
                _line(1, "5100", "Dr", "GBP", 100, "1.0000", 100),
                _line(
                    2,
                    "2100",
                    "Cr",
                    "GBP",
                    100,
                    "1.0000",
                    100,
                    counterparty_type=kind,
                    counterparty_code="X-1",
                ),
            ]
        )

    assert with_counterparty("supplier").ok
    assert with_counterparty("contractor").ok
    refused = with_counterparty("customer")
    assert _codes(refused) == ["counterparty_type_mismatch"]
    assert "supplier or contractor" in refused.reasons[0].message


def test_1100_accepts_only_a_customer():
    def with_counterparty(kind):
        return _validate(
            [
                _line(
                    1,
                    "1100",
                    "Dr",
                    "GBP",
                    100,
                    "1.0000",
                    100,
                    counterparty_type=kind,
                    counterparty_code="X-1",
                ),
                _line(2, "2160", "Cr", "GBP", 100, "1.0000", 100),
            ]
        )

    assert with_counterparty("customer").ok
    assert _codes(with_counterparty("contractor")) == ["counterparty_type_mismatch"]
    assert _codes(with_counterparty("supplier")) == ["counterparty_type_mismatch"]


# --- B2-P1-2 (engine): post() asserts an approver other than the preparer ------------------


def test_post_refuses_when_no_approver_is_on_record(world):
    journal_id = _journal(world, "approved")
    journal = world.session.get(service.JournalHeader, journal_id)
    journal.approved_by_user_id = None  # in memory only: the database would refuse this row
    with pytest.raises(service.JournalError) as caught:
        service.post(world.session, world.poster, journal_id)
    assert (caught.value.code, caught.value.http_status) == ("segregation_of_duties", 403)
    world.session.rollback()
    assert world.session.scalar(text("SELECT count(*) FROM ledger_entries")) == 0


def test_post_refuses_when_the_approver_is_the_preparer(world):
    journal_id = _journal(world, "approved")
    journal = world.session.get(service.JournalHeader, journal_id)
    journal.approved_by_user_id = journal.prepared_by_user_id
    with pytest.raises(service.JournalError) as caught:
        service.post(world.session, world.poster, journal_id)
    assert caught.value.code == "segregation_of_duties"
    world.session.rollback()
    assert world.session.scalar(text("SELECT count(*) FROM ledger_entries")) == 0


# --- B2-P1-5: gl_access.py equals the Day 2 plan table -------------------------------------


def _plan_table() -> dict[str, tuple[str, set[str]]]:
    plan = (REPO / "docs" / "architecture" / "day-02-plan.md").read_text(encoding="utf-8")
    section = plan.split("### Permissions added on Day 2", 1)[1].split("\n\n", 1)[0]
    rows = {}
    for row in section.splitlines():
        match = re.match(r"^\|\s*`([a-z_.]+)`[^|]*\|\s*([a-z_]+)\s*\|\s*(.+?)\s*\|\s*$", row)
        if match:
            code, module, roles = match.groups()
            rows[code] = (module, {role.strip() for role in roles.split(",")})
    return rows


def test_the_day2_plan_table_parses_to_seven_permissions():
    assert len(_plan_table()) == 7  # guards the parser, so the pin below cannot pass vacuously


def test_gl_access_grants_equal_the_day2_plan_table():
    seeded: dict[str, tuple[str, set[str]]] = {}
    for permission in GL_PERMISSIONS:
        holders = {
            role for role, codes in GL_ROLE_PERMISSIONS.items() if permission["code"] in codes
        }
        seeded[permission["code"]] = (permission["module"], holders)
    assert seeded == _plan_table()
    for role in ("SYS_ADMIN", "EMPLOYEE"):
        assert role not in GL_ROLE_PERMISSIONS  # "SYS_ADMIN, EMPLOYEE get none"
