"""Day 9: the audit engine (`engines/audit/log.py`): `record_audit_event`, the filtered query,
the entity trail and the CSV export, in a seeded database (no transactions needed)."""

import csv
import io
import json
from datetime import date, datetime, timedelta

import api_factories
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.engines.audit.log import (
    CSV_COLUMNS,
    entity_trail,
    export_csv,
    query_audit_log,
    record_audit_event,
)
from app.models import AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env


@pytest.fixture
def db(d3_env):
    with d3_env.session() as session:
        session.users = d3_env.user_ids
        session.companies = d3_env.company_ids
        yield session


def add(db, **kw):
    values = {
        "actor_user_id": db.users["richard.ashworth"],
        "company_id": db.companies["MCUK"],
        "action": "test.done",
        "entity_type": "widget",
        "entity_id": 1,
        "detail": None,
    }
    values.update(kw)
    return record_audit_event(db, **values)


def test_an_event_is_added_and_flushed_but_never_committed(db):
    row = add(db, detail={"b": 2, "a": [1, 2]}, entity_id=42, action="period_close.attempted")
    assert row.id is not None, "flushed"
    assert row.entity_id == "42" and row.action == "period_close.attempted"
    assert json.loads(row.detail_json) == {"a": [1, 2], "b": 2}
    assert row.detail_json == '{"a": [1, 2], "b": 2}', "keys sorted"
    db.rollback()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "period_close.attempted")) is None


def test_an_event_without_detail_or_entity_id_or_actor_is_allowed(db):
    row = add(db, detail=None, entity_id=None, actor_user_id=None, company_id=None)
    assert row.detail_json is None and row.entity_id is None
    assert add(db, detail={}).detail_json is None, "an empty detail stores nothing"
    assert add(db, entity_id="ABC-1").entity_id == "ABC-1"


def test_dates_in_a_detail_are_serialised_as_text(db):
    row = add(db, detail={"on": date(2026, 10, 31)})
    assert json.loads(row.detail_json) == {"on": "2026-10-31"}


def test_the_query_filters_by_company_user_action_entity_and_dates(db):
    mcuk, mieg = db.companies["MCUK"], db.companies["MIEG"]
    richard, alison = db.users["richard.ashworth"], db.users["alison.crowther"]
    a = add(db, action="one.done", entity_type="x", entity_id=1)
    b = add(db, action="two.done", entity_type="y", entity_id=2, actor_user_id=alison)
    c = add(db, action="one.done", entity_type="x", entity_id=3, company_id=mieg)
    login = add(db, action="auth.login.succeeded", company_id=None, entity_type="user")
    db.flush()

    def ids(**kw):
        rows, total = query_audit_log(db, limit=100, offset=0, **kw)
        assert total == len(rows)
        return [r.id for r in rows]

    assert ids(company_ids=[mcuk], action="one.done") == [a.id]
    assert ids(company_ids=[mieg]) == [c.id]
    assert set(ids(company_ids=[mcuk, mieg], action="one.done")) == {a.id, c.id}
    assert ids(company_ids=[mcuk], user_id=alison) == [b.id]
    assert ids(company_ids=[mcuk], entity_type="y", entity_id=2) == [b.id]
    assert ids(company_ids=[mcuk], entity_type="x", entity_id="1") == [a.id]
    assert login.id not in ids(company_ids=[mcuk, mieg]), "unscoped rows are hidden by default"
    assert login.id in ids(company_ids=[mcuk], include_unscoped=True)
    assert login.id in ids(company_ids=None), "no company restriction at all"
    assert ids(company_ids=[]) == []
    assert richard != alison


def test_the_query_orders_newest_first_pages_and_reports_the_total(db):
    rows = [add(db, action="page.done", entity_id=n) for n in range(5)]
    db.flush()
    page, total = query_audit_log(db, company_ids=None, action="page.done", limit=2, offset=0)
    assert total == 5 and [r.id for r in page] == [rows[4].id, rows[3].id]
    page, total = query_audit_log(db, company_ids=None, action="page.done", limit=2, offset=4)
    assert total == 5 and [r.id for r in page] == [rows[0].id]
    page, total = query_audit_log(db, company_ids=None, action="page.done", limit=0, offset=0)
    assert page == [] and total == 5


def test_the_date_range_is_inclusive_of_both_days(db):
    row = add(db)
    db.flush()
    day = row.occurred_at.date()
    assert query_audit_log(db, company_ids=None, date_from=day, date_to=day, limit=500, offset=0)[1]
    ids = [
        r.id
        for r in query_audit_log(
            db, company_ids=None, date_from=day + timedelta(days=1), limit=500, offset=0
        )[0]
    ]
    assert row.id not in ids
    ids = [
        r.id
        for r in query_audit_log(
            db, company_ids=None, date_to=day - timedelta(days=1), limit=500, offset=0
        )[0]
    ]
    assert row.id not in ids
    assert isinstance(row.occurred_at, datetime)


def test_the_entity_trail_is_every_row_of_one_entity_in_order(db):
    first = add(db, entity_type="journal", entity_id=7, action="journal.created")
    add(db, entity_type="journal", entity_id=8, action="journal.created")
    second = add(db, entity_type="journal", entity_id=7, action="journal.approved")
    third = add(db, entity_type="journal", entity_id=7, action="journal.posted")
    add(db, entity_type="other", entity_id=7, action="other.done")
    db.flush()
    trail = entity_trail(db, "journal", 7)
    assert [r.id for r in trail] == [first.id, second.id, third.id]
    assert [r.action for r in trail] == ["journal.created", "journal.approved", "journal.posted"]
    assert entity_trail(db, "journal", "7") == trail
    assert entity_trail(db, "journal", 999) == []


def test_the_csv_export_has_a_header_quotes_cells_and_neutralises_formulas(db):
    nasty = add(db, action="=cmd|' /C calc'!A0", detail={"note": 'say "hi", then\nleave'})
    plain = add(db, entity_id=5, company_id=None, actor_user_id=None)
    db.flush()
    text_out = export_csv([nasty, plain])
    rows = list(csv.reader(io.StringIO(text_out)))
    assert tuple(rows[0]) == CSV_COLUMNS
    assert rows[1][0] == str(nasty.id) and rows[1][4].startswith("'=cmd")
    assert json.loads(rows[1][7]) == {"note": 'say "hi", then\nleave'}
    assert rows[2][2] == "" and rows[2][3] == "" and rows[2][6] == "5"
    assert len(rows) == 3
    assert export_csv([]).splitlines() == [",".join(CSV_COLUMNS)]


def test_audit_rows_are_insert_only(db):
    row = add(db)
    db.commit()
    with pytest.raises(DBAPIError) as error:
        db.execute(text("UPDATE audit_logs SET action = 'x' WHERE id = :i"), {"i": row.id})
    db.rollback()
    assert "insert-only" in str(error.value)
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_logs WHERE id = :i"), {"i": row.id})
    db.rollback()
