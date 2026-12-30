"""Day 9 P3: the compliance calendar - seeded occurrences, computed status, completion."""

from datetime import date

import gl_world
import pytest
import test_evidence_support as support
from sqlalchemy import func, select, text
from test_evidence_support import (
    audit_actions,
    period_for,
    raises,
    upload,
)

from app.demo_data import compliance as data
from app.engines.assurance import compliance as cal
from app.models import ComplianceCalendar, ComplianceObligation

world = gl_world.world
world_template = gl_world.world_template
evidence_dir = support.evidence_dir

DEMO = date(2026, 11, 16)
FY_START, FY_END = date(2026, 10, 1), date(2027, 9, 30)


@pytest.fixture
def seeded(world, evidence_dir):
    data.seed_compliance(world.session)
    return world


def items(world, company="MCUK", code=None, **kwargs):
    rows = cal.list_calendar(
        world.session,
        [world.company_ids[company]],
        None,
        None,
        as_of=kwargs.pop("as_of", DEMO),
        **kwargs,
    )
    return [r for r in rows if code is None or r["obligation_code"] == code]


def by_label(world, company, code):
    return {r["period_label"]: r for r in items(world, company, code)}


def test_seed_counts_and_labels(seeded):
    world = seeded
    obligations = list(world.session.scalars(select(ComplianceObligation)))
    assert len(obligations) == 11
    assert world.session.scalar(select(func.count()).select_from(ComplianceCalendar)) == 83
    for obligation in obligations:
        assert obligation.note.startswith("Illustrative deadline — not legal advice")
        assert obligation.due_rule and obligation.owner_role_code
    codes = {
        (company, o.code)
        for o in obligations
        for company, cid in world.company_ids.items()
        if cid == o.company_id
    }
    assert codes == {
        ("MCUK", "PAYE_RTI"),
        ("MCUK", "CIS_RETURN"),
        ("MCUK", "VAT_RETURN"),
        ("MCUK", "CH_CONFIRMATION"),
        ("MCUK", "CH_ACCOUNTS"),
        ("MCUK", "CT600"),
        ("MIEG", "USTVA"),
        ("MPME", "UAE_VAT"),
        ("MCUK", "MONTH_END_CLOSE"),
        ("MIEG", "MONTH_END_CLOSE"),
        ("MPME", "MONTH_END_CLOSE"),
    }


def test_seed_is_idempotent_and_keeps_completed_rows(seeded):
    world = seeded
    again = data.seed_compliance(world.session)
    assert again == {"obligations": 0, "occurrences": 0}
    paye = by_label(world, "MCUK", "PAYE_RTI")["2026-09"]
    cal.complete_item(world.session, world.preparer, paye["id"], reference="RTI-REC-1")
    # delete one open occurrence: the next seed restores it, and leaves the completed one alone
    victim = by_label(world, "MCUK", "PAYE_RTI")["2026-10"]
    world.session.execute(
        text("DELETE FROM compliance_calendar WHERE id = :i"), {"i": victim["id"]}
    )
    assert data.seed_compliance(world.session) == {"obligations": 0, "occurrences": 1}
    rows = by_label(world, "MCUK", "PAYE_RTI")
    assert len(rows) == 12
    assert rows["2026-09"]["reference"] == "RTI-REC-1" and rows["2026-09"]["status"] == "completed"


@pytest.mark.parametrize(
    ("company", "code", "expected"),
    [
        (
            "MCUK",
            "PAYE_RTI",
            {
                "2026-09": date(2026, 10, 22),
                "2027-01": date(2027, 2, 22),
                "2027-08": date(2027, 9, 22),
            },
        ),
        ("MCUK", "CIS_RETURN", {"2026-09": date(2026, 10, 19), "2027-08": date(2027, 9, 19)}),
        (
            "MCUK",
            "VAT_RETURN",
            {
                "QE-2026-09": date(2026, 11, 7),
                "QE-2026-12": date(2027, 2, 7),
                "QE-2027-03": date(2027, 5, 7),
                "QE-2027-06": date(2027, 8, 7),
            },
        ),
        ("MCUK", "CH_CONFIRMATION", {"CS-2027": date(2027, 3, 14)}),
        ("MCUK", "CH_ACCOUNTS", {"YE-2026-09": date(2027, 6, 30)}),
        ("MCUK", "CT600", {"YE-2026-09": date(2027, 9, 30)}),
        ("MIEG", "USTVA", {"2026-09": date(2026, 10, 10), "2027-08": date(2027, 9, 10)}),
        (
            "MPME",
            "UAE_VAT",
            {
                "QE-2026-09": date(2026, 10, 28),
                "QE-2026-12": date(2027, 1, 28),
                "QE-2027-03": date(2027, 4, 28),
                "QE-2027-06": date(2027, 7, 28),
            },
        ),
        (
            "MCUK",
            "MONTH_END_CLOSE",
            {
                "2026-10": date(2026, 11, 6),
                "2026-11": date(2026, 12, 7),
                "2027-09": date(2027, 10, 7),
            },
        ),
        ("MIEG", "MONTH_END_CLOSE", {"2026-10": date(2026, 11, 6)}),
    ],
)
def test_due_date_rules(seeded, company, code, expected):
    rows = by_label(seeded, company, code)
    for label, due in expected.items():
        assert rows[label]["due_date"] == due, label


def test_occurrence_counts_per_rule(seeded):
    counts = {
        ("MCUK", "PAYE_RTI"): 12,
        ("MCUK", "CIS_RETURN"): 12,
        ("MCUK", "VAT_RETURN"): 4,
        ("MIEG", "USTVA"): 12,
        ("MPME", "UAE_VAT"): 4,
        ("MCUK", "MONTH_END_CLOSE"): 12,
    }
    for (company, code), expected in counts.items():
        assert len(items(seeded, company, code)) == expected
    # external obligations: every due date falls in FY2026/27
    for company, code in (
        ("MCUK", "PAYE_RTI"),
        ("MCUK", "VAT_RETURN"),
        ("MIEG", "USTVA"),
        ("MPME", "UAE_VAT"),
    ):
        assert all(FY_START <= r["due_date"] <= FY_END for r in items(seeded, company, code))


def test_month_end_close_is_working_day_five():
    assert data.working_day(2026, 11, 5) == date(2026, 11, 6)
    assert data.month_end_close_due(2026, 12) == date(2027, 1, 7)  # Jan 1 Fri, 4, 5, 6, 7
    for year, month in data.FY_MONTHS:
        due = data.month_end_close_due(year, month)
        assert due.weekday() < 5


def test_status_against_the_demo_date(seeded):
    world = seeded
    paye = by_label(world, "MCUK", "PAYE_RTI")
    assert paye["2026-09"]["status"] == "overdue"  # due 22 Oct
    assert paye["2026-10"]["status"] == "due"  # due 22 Nov, 6 days away
    assert paye["2026-11"]["status"] == "upcoming"  # due 22 Dec
    cis = by_label(world, "MCUK", "CIS_RETURN")
    assert cis["2026-10"]["status"] == "due" and cis["2026-10"]["days_until_due"] == 3
    # the 7-day edge: due exactly 7 days out is due, 8 days out is upcoming, yesterday overdue
    for as_of, expected in (
        (date(2026, 11, 15), "due"),
        (date(2026, 11, 14), "upcoming"),
        (date(2026, 11, 22), "due"),
        (date(2026, 11, 23), "overdue"),
    ):
        row = by_label_asof(world, as_of)["2026-10"]
        assert row["status"] == expected, as_of


def by_label_asof(world, as_of):
    return {r["period_label"]: r for r in items(world, "MCUK", "PAYE_RTI", as_of=as_of)}


def test_default_demo_date_comes_from_the_app(seeded):
    world = seeded
    rows = cal.list_calendar(
        world.session, [world.mcuk], None, None
    )  # default demo date 2026-11-16
    paye = {r["period_label"]: r for r in rows if r["obligation_code"] == "PAYE_RTI"}
    assert paye["2026-10"]["status"] == "due"
    world.session.execute(
        text(
            "INSERT INTO system_settings (key, value, updated_at) VALUES ('demo.date', "
            "'2027-03-01', '2026-11-01 00:00:00')"
        )
    )
    rows = cal.list_calendar(world.session, [world.mcuk], None, None)
    paye = {r["period_label"]: r for r in rows if r["obligation_code"] == "PAYE_RTI"}
    assert paye["2026-10"]["status"] == "overdue"


def test_filters_by_status_dates_and_company(seeded):
    world = seeded
    overdue = items(world, status="overdue")
    assert overdue and all(r["status"] == "overdue" and r["due_date"] < DEMO for r in overdue)
    due = items(world, status="due")
    assert {r["obligation_code"] for r in due} == {"PAYE_RTI", "CIS_RETURN"}
    window = cal.list_calendar(
        world.session, [world.mcuk], date(2026, 11, 1), date(2026, 11, 30), as_of=DEMO
    )
    assert window and all(date(2026, 11, 1) <= r["due_date"] <= date(2026, 11, 30) for r in window)
    assert [r["due_date"] for r in window] == sorted(r["due_date"] for r in window)
    assert {
        r["company_code"] for r in cal.list_calendar(world.session, None, None, None, as_of=DEMO)
    } == {"MCUK", "MIEG", "MPME"}
    assert cal.list_calendar(world.session, [], None, None, as_of=DEMO) == []
    only_eu = cal.list_calendar(world.session, [world.company_ids["MIEG"]], None, None, as_of=DEMO)
    assert {r["company_code"] for r in only_eu} == {"MIEG"}
    raises("validation_error", 422, cal.list_calendar, world.session, None, None, None, "soon")
    assert all(r["illustrative"] and "Illustrative deadline" in r["note"] for r in window)


def test_complete_with_reference(seeded):
    world = seeded
    row = by_label(world, "MCUK", "VAT_RETURN")["QE-2026-09"]
    assert row["status"] == "overdue" and row["can_complete"] is True
    done = cal.complete_item(world.session, world.preparer, row["id"], reference="  HMRC-4411  ")
    assert (done.status, done.reference, done.completed_by) == (
        "completed",
        "HMRC-4411",
        world.preparer,
    )
    after = by_label(world, "MCUK", "VAT_RETURN")["QE-2026-09"]
    assert after["status"] == "completed" and after["can_complete"] is False
    assert after["completed_at"] is not None
    assert audit_actions(world, "compliance_item", row["id"]) == ["compliance_item.completed"]
    raises(
        "invalid_status",
        409,
        cal.complete_item,
        world.session,
        world.approver,
        row["id"],
        reference="again",
    )


def test_complete_with_attachment_only(seeded, evidence_dir):
    world = seeded
    row = by_label(world, "MIEG", "USTVA")["2026-09"]
    attachment = upload(world, evidence_dir, company="MIEG")
    done = cal.complete_item(world.session, world.preparer, row["id"], attachment_id=attachment.id)
    assert done.attachment_id == attachment.id and done.reference is None
    assert by_label(world, "MIEG", "USTVA")["2026-09"]["attachment_id"] == attachment.id


def test_complete_refusals(seeded, evidence_dir):
    world = seeded
    row = by_label(world, "MCUK", "CT600")["YE-2026-09"]
    for kwargs in ({}, {"reference": ""}, {"reference": "   "}):
        raises(
            "validation_error",
            422,
            cal.complete_item,
            world.session,
            world.preparer,
            row["id"],
            **kwargs,
        )
    foreign = upload(world, evidence_dir, company="MIEG")
    raises(
        "not_found",
        404,
        cal.complete_item,
        world.session,
        world.preparer,
        row["id"],
        attachment_id=foreign.id,
    )
    raises(
        "not_found",
        404,
        cal.complete_item,
        world.session,
        world.preparer,
        row["id"],
        reference="ok",
        attachment_id=99999,
    )
    raises(
        "not_found", 404, cal.complete_item, world.session, world.preparer, 999999, reference="x"
    )
    assert by_label(world, "MCUK", "CT600")["YE-2026-09"]["status"] != "completed"
    assert audit_actions(world, "compliance_item", row["id"]) == []


def test_month_end_close_follows_the_period_status(seeded):
    world = seeded
    october = period_for(world, year=2026, month=10)
    item = by_label(world, "MCUK", "MONTH_END_CLOSE")["2026-10"]
    assert october.status == "open"
    assert item["status"] == "overdue"  # WD5 was 6 Nov, the period is still open on 16 Nov
    assert item["read_live_from_period"] is True and item["can_complete"] is False
    assert item["period_status"] == "open"
    # closing the period completes the item; nothing was stored on the calendar row
    october.status = "closed"
    world.session.flush()
    live = by_label(world, "MCUK", "MONTH_END_CLOSE")["2026-10"]
    assert live["status"] == "completed" and live["period_status"] == "closed"
    stored = world.session.get(ComplianceCalendar, item["id"])
    assert (stored.status, stored.completed_by, stored.completed_at) == ("open", None, None)
    # reopening makes it overdue again
    october.status = "open"
    world.session.flush()
    assert by_label(world, "MCUK", "MONTH_END_CLOSE")["2026-10"]["status"] == "overdue"
    # a future period's item is upcoming and other companies' periods are independent
    assert by_label(world, "MCUK", "MONTH_END_CLOSE")["2027-03"]["status"] == "upcoming"
    assert by_label(world, "MIEG", "MONTH_END_CLOSE")["2026-10"]["status"] == "overdue"


def test_month_end_close_cannot_be_completed_by_hand(seeded, evidence_dir):
    world = seeded
    item = by_label(world, "MCUK", "MONTH_END_CLOSE")["2026-10"]
    err = raises(
        "completed_by_period_close",
        409,
        cal.complete_item,
        world.session,
        world.preparer,
        item["id"],
        reference="I closed it",
    )
    assert "closing the period" in err.message
    attachment = upload(world, evidence_dir)
    raises(
        "completed_by_period_close",
        409,
        cal.complete_item,
        world.session,
        world.preparer,
        item["id"],
        attachment_id=attachment.id,
    )
    assert world.session.get(ComplianceCalendar, item["id"]).status == "open"
    # a closed period's item is refused too (still not hand-completable)
    period_for(world, year=2026, month=10).status = "closed"
    world.session.flush()
    raises(
        "completed_by_period_close",
        409,
        cal.complete_item,
        world.session,
        world.preparer,
        item["id"],
        reference="x",
    )


def test_item_company_id(seeded):
    world = seeded
    row = by_label(world, "MPME", "UAE_VAT")["QE-2026-12"]
    assert cal.item_company_id(world.session, row["id"]) == world.company_ids["MPME"]
    raises("not_found", 404, cal.item_company_id, world.session, 999999)


def test_database_keeps_completed_items_frozen(seeded):
    world = seeded
    row = by_label(world, "MCUK", "CIS_RETURN")["2026-09"]
    cal.complete_item(world.session, world.preparer, row["id"], reference="R")
    with pytest.raises(Exception, match="cannot be changed"):
        world.session.execute(
            text("UPDATE compliance_calendar SET reference = 'x' WHERE id = :i"), {"i": row["id"]}
        )
