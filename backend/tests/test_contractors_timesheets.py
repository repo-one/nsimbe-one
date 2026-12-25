"""Day 3 P3: contractors, assignments, timesheet rules, self-bill rules, SoD and audit rows."""

from datetime import date

import ar_world
import pytest
from sqlalchemy import select

from app.engines.contractors import (
    approve_timesheet,
    calculate_approved_payable,
    create_assignment,
    create_contractor,
    create_self_bill,
    record_timesheet,
    reject_timesheet,
    update_assignment,
    update_contractor,
    value_of_hours,
)
from app.engines.errors import DocumentError
from app.models import AuditLog, SupplierInvoice, TimesheetLine

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

RECORDER, APPROVER, OTHER = "hannah.doyle", "michael.brennan", "sophie.hartley"
ADMIN = "priya.shah"


def _error(call) -> DocumentError:
    with pytest.raises(DocumentError) as info:
        call()
    return info.value


def _assignment(aw, **override):
    data = {
        "company_id": aw.mcuk,
        "contractor_code": "CON-UK-TEST",
        "project_code": "LCT",
        "description": "Site engineering",
        "start_date": "2026-09-01",
        "end_date": "2026-12-18",
        "hourly_rate_minor": 6250,
        "approver_user_id": aw.uid(APPROVER),
    }
    data.update(override)
    assignment = create_assignment(aw.session, aw.uid(ADMIN), data)
    aw.session.commit()
    return assignment


def _timesheet(aw, assignment, **override):
    data = {
        "assignment_id": assignment.id,
        "period_start": "2026-10-05",
        "period_end": "2026-10-16",
        "submitted_date": "2026-10-16",
        "lines": [
            {"week_start": "2026-10-05", "hours_centi": 4000},
            {"week_start": "2026-10-12", "hours_centi": 4000},
        ],
    }
    data.update(override)
    timesheet = record_timesheet(aw.session, aw.uid(RECORDER), data)
    aw.session.commit()
    return timesheet


def _decision(aw, timesheet, hours):
    rows = aw.session.scalars(
        select(TimesheetLine)
        .where(TimesheetLine.timesheet_id == timesheet.id)
        .order_by(TimesheetLine.week_start)
    )
    return [
        {"line_id": row.id, "hours_approved_centi": value}
        for row, value in zip(rows, hours, strict=True)
    ]


def _approved(aw, hours=(4000, 2000), reason="Not on site sign-in sheet"):
    assignment = _assignment(aw)
    timesheet = _timesheet(aw, assignment)
    approve_timesheet(
        aw.session, aw.uid(APPROVER), timesheet.id, _decision(aw, timesheet, hours), reason
    )
    aw.session.commit()
    return assignment, timesheet


def test_value_of_hours_is_half_up():
    assert value_of_hours(14_000, 6250) == 875_000
    assert value_of_hours(25, 6250) == 1_563  # 0.25 h x 62.50 = 15.625 -> 15.63
    assert value_of_hours(1, 50) == 1  # 0.5 minor units rounds up


def test_timesheet_numbering_and_fixed_format(aw):
    assignment = _assignment(aw)
    first = _timesheet(aw, assignment)
    assert first.timesheet_number == "TS-UK-2026-0001"
    second = _timesheet(
        aw,
        assignment,
        period_start="2026-10-19",
        period_end="2026-10-30",
        lines=[{"week_start": "2026-10-19", "hours": "37.5"}],
        number="TS-UK-2026-0457",
    )
    assert second.hours_submitted_centi == 3750
    assert second.timesheet_number == "TS-UK-2026-0457"
    third = _timesheet(
        aw,
        assignment,
        period_start="2026-11-02",
        period_end="2026-11-06",
        lines=[{"week_start": "2026-11-02", "hours_centi": 100}],
    )
    assert third.timesheet_number == "TS-UK-2026-0458"
    bad = {
        "period_start": "2026-11-09",
        "period_end": "2026-11-13",
        "lines": [{"week_start": "2026-11-09", "hours_centi": 100}],
        "number": "TS-UK-26-1",
    }
    assert _error(lambda: _timesheet(aw, assignment, **bad)).code == "invalid_number"


def test_hours_outside_the_assignment_or_period_are_refused(aw):
    assignment = _assignment(aw)
    early = {"period_start": "2026-08-24", "period_end": "2026-09-04"}
    assert _error(lambda: _timesheet(aw, assignment, **early)).code == "outside_assignment"
    late = {"period_start": "2026-12-14", "period_end": "2026-12-23"}
    assert _error(lambda: _timesheet(aw, assignment, **late)).code == "outside_assignment"
    stray = {"lines": [{"week_start": "2026-10-26", "hours_centi": 4000}]}
    assert _error(lambda: _timesheet(aw, assignment, **stray)).code == "outside_assignment"


def test_timesheet_validation_refusals(aw):
    assignment = _assignment(aw)
    for lines, code in (
        ([], "invalid_lines"),
        ([{"week_start": "2026-10-05", "hours_centi": 0}], "invalid_hours"),
        ([{"week_start": "2026-10-05", "hours_centi": 16801}], "invalid_hours"),
        ([{"week_start": "2026-10-05", "hours": 40.5}], "invalid_hours"),
        ([{"week_start": "2026-10-05", "hours": "40.125"}], "invalid_hours"),
        (
            [
                {"week_start": "2026-10-05", "hours_centi": 100},
                {"week_start": "2026-10-05", "hours_centi": 100},
            ],
            "duplicate_week",
        ),
    ):
        assert _error(lambda lines=lines: _timesheet(aw, assignment, lines=lines)).code == code
    _timesheet(aw, assignment)
    overlap = {
        "period_start": "2026-10-12",
        "period_end": "2026-10-23",
        "lines": [{"week_start": "2026-10-19", "hours_centi": 100}],
    }
    assert _error(lambda: _timesheet(aw, assignment, **overlap)).code == "overlapping_timesheet"


def test_only_the_named_approver_can_decide(aw):
    timesheet = _timesheet(aw, _assignment(aw))
    decision = _decision(aw, timesheet, (4000, 4000))
    error = _error(lambda: approve_timesheet(aw.session, aw.uid(OTHER), timesheet.id, decision))
    assert error.code == "not_named_approver" and error.http_status == 403
    assert timesheet.status == "submitted"
    error = _error(lambda: reject_timesheet(aw.session, aw.uid(OTHER), timesheet.id, "No work"))
    assert error.code == "not_named_approver"


def test_recorder_cannot_approve_even_if_named(aw):
    assignment = _assignment(aw, approver_user_id=aw.uid(APPROVER))
    timesheet = _timesheet(aw, assignment)
    update_assignment(
        aw.session, aw.uid(ADMIN), assignment.id, {"approver_user_id": aw.uid(APPROVER)}
    )
    # recorded by the named approver: refused as segregation of duties, not as "not named"
    own = record_timesheet(
        aw.session,
        aw.uid(APPROVER),
        {
            "assignment_id": assignment.id,
            "period_start": "2026-10-19",
            "period_end": "2026-10-23",
            "submitted_date": "2026-10-23",
            "lines": [{"week_start": "2026-10-19", "hours_centi": 4000}],
        },
    )
    error = _error(
        lambda: approve_timesheet(aw.session, aw.uid(APPROVER), own.id, _decision(aw, own, (4000,)))
    )
    assert error.code == "segregation_of_duties" and error.http_status == 403
    assert timesheet.status == "submitted" and own.status == "submitted"


def test_dispute_reason_is_required_and_bounded_when_hours_are_disputed(aw):
    timesheet = _timesheet(aw, _assignment(aw))
    decision = _decision(aw, timesheet, (4000, 3000))
    for reason, code in (
        (None, "dispute_reason_required"),
        ("   ", "dispute_reason_required"),
        ("abcd", "invalid_text"),
        ("x" * 501, "invalid_text"),
    ):
        error = _error(
            lambda reason=reason: approve_timesheet(
                aw.session, aw.uid(APPROVER), timesheet.id, decision, reason
            )
        )
        assert error.code == code
    assert timesheet.status == "submitted"
    assert all(
        row.hours_approved_centi is None for row in aw.session.scalars(select(TimesheetLine))
    )


def test_full_approval_needs_no_reason_and_sets_status_approved(aw):
    timesheet = _timesheet(aw, _assignment(aw))
    approve_timesheet(
        aw.session, aw.uid(APPROVER), timesheet.id, _decision(aw, timesheet, (4000, 4000))
    )
    assert timesheet.status == "approved"
    assert (timesheet.hours_approved_centi, timesheet.hours_disputed_centi) == (8000, 0)
    assert timesheet.dispute_reason is None
    payable = calculate_approved_payable(timesheet)
    assert payable.approved_payable_minor == payable.submitted_value_minor == 500_000
    assert payable.disputed_value_minor == 0
    assert (
        _error(lambda: approve_timesheet(aw.session, aw.uid(APPROVER), timesheet.id, [])).code
        == "invalid_status"
    )


def test_approved_hours_bounds_and_completeness(aw):
    timesheet = _timesheet(aw, _assignment(aw))
    session, user = aw.session, aw.uid(APPROVER)
    over = _decision(aw, timesheet, (4001, 0))
    assert _error(
        lambda: approve_timesheet(session, user, timesheet.id, over, "reason x")
    ).code == ("invalid_hours")
    negative = _decision(aw, timesheet, (-1, 0))
    assert _error(
        lambda: approve_timesheet(session, user, timesheet.id, negative, "reason x")
    ).code == ("invalid_hours")
    partial = _decision(aw, timesheet, (4000, 4000))[:1]
    assert _error(lambda: approve_timesheet(session, user, timesheet.id, partial)).code == (
        "lines_missing"
    )
    unknown = [{"line_id": 99999, "hours_approved_centi": 0}]
    assert _error(lambda: approve_timesheet(session, user, timesheet.id, unknown)).code == (
        "unknown_line"
    )
    none = _decision(aw, timesheet, (0, 0))
    assert _error(
        lambda: approve_timesheet(session, user, timesheet.id, none, "reason x")
    ).code == ("nothing_approved")


def test_reject_timesheet_disputes_every_hour(aw):
    timesheet = _timesheet(aw, _assignment(aw))
    assert _error(
        lambda: reject_timesheet(aw.session, aw.uid(APPROVER), timesheet.id, "no")
    ).code == ("invalid_text")
    reject_timesheet(aw.session, aw.uid(APPROVER), timesheet.id, "Contractor was not on site")
    assert timesheet.status == "rejected"
    assert (timesheet.hours_approved_centi, timesheet.hours_disputed_centi) == (0, 8000)
    payable = calculate_approved_payable(timesheet)
    assert payable.approved_payable_minor == 0 and payable.disputed_value_minor == 500_000
    assert _error(
        lambda: create_self_bill(aw.session, aw.uid(OTHER), timesheet.id, "2026-10-26")
    ).code == ("invalid_status")


def test_self_bill_covers_approved_hours_only_once_and_not_by_the_approver(aw):
    assignment, timesheet = _approved(aw)
    session = aw.session
    assert _error(
        lambda: create_self_bill(session, aw.uid(APPROVER), timesheet.id, "2026-10-26")
    ).code == ("segregation_of_duties")
    assert session.scalars(select(SupplierInvoice)).first() is None
    invoice = create_self_bill(session, aw.uid(OTHER), timesheet.id, "2026-10-26")
    assert invoice.supplier_invoice_number == "SB-UK-2026-0001"
    assert invoice.total_minor == value_of_hours(6000, 6250) == 375_000
    assert invoice.counterparty_code == "CON-UK-TEST"
    again = _error(lambda: create_self_bill(session, aw.uid(OTHER), timesheet.id, "2026-10-27"))
    assert again.code == "self_bill_exists" and again.http_status == 409
    actions = [
        row.action
        for row in session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "timesheet").order_by(AuditLog.id)
        )
    ]
    assert actions == ["timesheet.created", "timesheet.approved", "timesheet.self_billed"]
    assert (
        _error(lambda: create_self_bill(session, aw.uid(OTHER), 99999, "2026-10-26")).code
        == "not_found"
    )


def test_self_bill_needs_an_approved_timesheet(aw):
    timesheet = _timesheet(aw, _assignment(aw))
    error = _error(lambda: create_self_bill(aw.session, aw.uid(OTHER), timesheet.id, "2026-10-26"))
    assert error.code == "invalid_status" and error.http_status == 409


def test_self_bill_number_follows_the_timesheet_digits_or_the_user_entry(aw):
    assignment = _assignment(aw)
    timesheet = _timesheet(aw, assignment, number="TS-UK-2026-0457")
    approve_timesheet(
        aw.session, aw.uid(APPROVER), timesheet.id, _decision(aw, timesheet, (4000, 4000))
    )
    invoice = create_self_bill(aw.session, aw.uid(OTHER), timesheet.id, date(2026, 10, 26))
    assert invoice.supplier_invoice_number == "SB-UK-2026-0457"
    second = _timesheet(
        aw,
        assignment,
        period_start="2026-10-19",
        period_end="2026-10-23",
        lines=[{"week_start": "2026-10-19", "hours_centi": 1000}],
    )
    approve_timesheet(aw.session, aw.uid(APPROVER), second.id, _decision(aw, second, (1000,)))
    custom = create_self_bill(
        aw.session, aw.uid(OTHER), second.id, "2026-10-26", number="SB-UK-2026-0900"
    )
    assert custom.supplier_invoice_number == "SB-UK-2026-0900"


def test_assignment_rules(aw):
    session = aw.session
    admin = aw.uid(ADMIN)
    cases = (
        ({"hourly_rate_minor": 0}, "invalid_amount"),
        ({"end_date": "2026-08-31"}, "invalid_dates"),
        ({"project_code": "NOPE"}, "unknown_project"),
        ({"contractor_code": "CON-UK-NOPE"}, "unknown_contractor"),
        ({"approver_user_id": aw.uid(OTHER)}, "approver_lacks_permission"),
        ({"approver_user_id": 9999}, "unknown_approver"),
        ({"assignment_number": "ASG-UK-2026-1"}, "invalid_number"),
        ({"currency_code": "EUR"}, "currency_mismatch"),
    )
    for patch, code in cases:
        assert _error(lambda patch=patch: _assignment(aw, **patch)).code == code, patch
    other_company = {"project_code": "LCT", "company_id": aw.world.company_ids["MIEG"]}
    assert _error(lambda: _assignment(aw, **other_company)).code in (
        "unknown_contractor",
        "unknown_project",
    )
    assignment = _assignment(aw)
    assert assignment.assignment_number == "ASG-UK-2026-001"
    assert _assignment(aw).assignment_number == "ASG-UK-2026-002"
    update_assignment(
        session, admin, assignment.id, {"description": "New scope", "hourly_rate_minor": 7000}
    )
    assert assignment.hourly_rate_minor == 7000
    _timesheet(aw, assignment)
    locked = _error(
        lambda: update_assignment(session, admin, assignment.id, {"hourly_rate_minor": 8000})
    )
    assert locked.code == "assignment_in_use"
    update_assignment(
        session, admin, assignment.id, {"description": "Still fine", "status": "ended"}
    )
    ended = _error(
        lambda: _timesheet(
            aw,
            assignment,
            period_start="2026-11-02",
            period_end="2026-11-06",
            lines=[{"week_start": "2026-11-02", "hours_centi": 100}],
        )
    )
    assert ended.code == "assignment_ended"


def test_contractor_master_data_and_audit(aw):
    session, user = aw.session, aw.uid(ADMIN)
    contractor = create_contractor(
        session,
        user,
        {
            "company_id": aw.mcuk,
            "code": "CON-UK-NEWCO",
            "name": "Newco Services Ltd",
            "engagement_type": "limited_company",
            "currency_code": "GBP",
            "payment_terms_days": 14,
        },
    )
    base = {
        "company_id": aw.mcuk,
        "name": "Other",
        "engagement_type": "umbrella",
        "currency_code": "GBP",
        "payment_terms_days": 30,
    }
    for patch, code in (
        ({"code": "CON-UK-NEWCO"}, "code_in_use"),
        ({"code": "SUP-UK-NEWCO"}, "invalid_party_code"),
        ({"code": "CON-UK-OTHER", "engagement_type": "agency"}, "invalid_engagement_type"),
    ):
        assert (
            _error(lambda patch=patch: create_contractor(session, user, {**base, **patch})).code
            == code
        )
    update_contractor(session, user, contractor.id, {"payment_terms_days": 45, "is_active": False})
    assert contractor.payment_terms_days == 45 and not contractor.is_active
    assert (
        _error(lambda: _assignment(aw, contractor_code="CON-UK-NEWCO")).code
        == "contractor_inactive"
    )
    actions = [
        row.action
        for row in session.scalars(select(AuditLog).where(AuditLog.entity_type == "contractor"))
    ]
    assert actions == ["contractor.created", "contractor.updated"]


@pytest.mark.parametrize("hours", ["sNaN", "NaN", "Infinity", "1_0", "1e2", "", "abc", "--1"])
def test_odd_hours_text_is_a_422_not_a_crash(aw, hours):
    assignment = _assignment(aw)
    lines = [{"week_start": "2026-10-05", "hours": hours}]
    error = _error(lambda: _timesheet(aw, assignment, lines=lines))
    assert error.code == "invalid_hours" and error.http_status == 422
