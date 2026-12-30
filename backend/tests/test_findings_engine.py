"""Day 9 P3: audit findings - status flow, actions, evidence, segregation of duties, overdue."""

from datetime import date

import gl_world
import pytest
import test_evidence_support as support
from sqlalchemy import select, text
from test_evidence_support import (
    audit_actions,
    make_control,
    period_for,
    raises,
    upload,
)

from app.engines.assurance import findings as fd
from app.engines.controls import tests as ct
from app.models import AuditEvidence, PeriodCloseAttempt, SystemSetting

world = gl_world.world
world_template = gl_world.world_template
evidence_dir = support.evidence_dir

DEMO = date(2026, 11, 16)


@pytest.fixture
def setup(world, evidence_dir):
    return world


def auditor(world):
    return world.user_ids["oliver.grant"]


def owner(world):
    return world.user_ids["hannah.doyle"]


def other_owner(world):
    return world.user_ids["james.holloway"]


def raise_one(world, **kwargs):
    values = {
        "title": "Access reviews are late",
        "severity": "medium",
        "description": "The Q3 access review was signed off 40 days late.",
        "recommendation": "Schedule the review in the close calendar.",
        "owner_user_id": owner(world),
    }
    values.update(kwargs)
    return fd.raise_finding(world.session, auditor(world), world.mcuk, **values)


def with_action(world, finding, due=date(2026, 12, 15), who=None):
    return fd.add_action(
        world.session,
        world.approver,
        finding.id,
        description="Add the review to the close checklist",
        owner_user_id=who or owner(world),
        due_date=due,
    )


def test_raise_numbers_per_company_and_year(setup):
    world = setup
    first = raise_one(world)
    second = raise_one(world, title="Second")
    assert first.reference == "AF-UK-2026-001"
    assert second.reference == "AF-UK-2026-002"
    eu = fd.raise_finding(
        world.session,
        auditor(world),
        world.company_ids["MIEG"],
        title="EU",
        severity="low",
        description="d",
        recommendation="r",
        owner_user_id=owner(world),
    )
    assert eu.reference == "AF-EU-2026-001"
    assert first.status == "open" and first.raised_by == auditor(world)
    assert audit_actions(world, "audit_finding", first.id) == ["audit_finding.raised"]


def test_numbering_follows_the_demo_year(setup):
    world = setup
    world.session.merge(SystemSetting(key="demo.date", value="2027-02-01"))
    world.session.flush()
    assert raise_one(world).reference == "AF-UK-2027-001"


def test_full_flow_to_closed(setup, evidence_dir):
    world = setup
    finding = raise_one(world)
    action = with_action(world, finding)
    second = with_action(world, finding, due=date(2027, 1, 31), who=other_owner(world))
    fd.respond(world.session, owner(world), finding.id)
    assert finding.status == "responded"
    attachment = upload(world, evidence_dir)
    fd.complete_action(
        world.session,
        owner(world),
        action.id,
        attachment_id=attachment.id,
        note="Checklist updated",
    )
    assert action.status == "done" and action.completed_by == owner(world)
    # an action can still be added while responded; remediation waits for it
    raises("actions_open", 409, fd.mark_remediated, world.session, owner(world), finding.id)
    fd.complete_action(
        world.session, other_owner(world), second.id, note="Done by the action owner"
    )
    fd.mark_remediated(world.session, owner(world), finding.id)
    assert finding.status == "remediated"
    closing = upload(world, evidence_dir, b"%PDF-1.7 closing", name="verify.pdf")
    fd.close_finding(
        world.session,
        auditor(world),
        finding.id,
        comment="Verified the checklist",
        attachment_id=closing.id,
    )
    assert (finding.status, finding.closed_by) == ("closed", auditor(world))
    detail = fd.finding_detail(world.session, finding.id, as_of=DEMO)
    assert detail["closing_comment"] == "Verified the checklist"
    assert [a["completion_note"] for a in detail["actions"]] == [
        "Checklist updated",
        "Done by the action owner",
    ]
    assert len(detail["evidence"]) == 2
    assert {e["attachment"]["sha256"] for e in detail["evidence"]} == {
        attachment.sha256,
        closing.sha256,
    }
    assert audit_actions(world, "audit_finding", finding.id) == [
        "audit_finding.raised",
        "audit_action.added",
        "audit_action.added",
        "audit_finding.responded",
        "audit_finding.remediated",
        "audit_finding.closed",
    ]
    assert audit_actions(world, "audit_action", action.id) == ["audit_action.completed"]


def test_closer_cannot_be_the_owner(setup):
    world = setup
    finding = raise_one(world, owner_user_id=other_owner(world))
    action = with_action(world, finding, who=other_owner(world))
    fd.respond(world.session, other_owner(world), finding.id)
    fd.complete_action(world.session, other_owner(world), action.id, note="done")
    fd.mark_remediated(world.session, other_owner(world), finding.id)
    err = raises(
        "segregation_of_duties",
        403,
        fd.close_finding,
        world.session,
        other_owner(world),
        finding.id,
        comment="self-close",
    )
    assert "owner" in err.message
    assert finding.status == "remediated"
    fd.close_finding(world.session, auditor(world), finding.id, comment="ok")
    assert finding.status == "closed"


def test_the_raising_auditor_cannot_own_the_finding(setup):
    world = setup
    raises("validation_error", 422, raise_one, world, owner_user_id=auditor(world))


def test_respond_needs_an_action_and_the_owner(setup):
    world = setup
    finding = raise_one(world)
    raises("actions_required", 422, fd.respond, world.session, owner(world), finding.id)
    with_action(world, finding)
    raises("forbidden", 403, fd.respond, world.session, other_owner(world), finding.id)
    fd.respond(world.session, owner(world), finding.id)
    raises("invalid_status", 409, fd.respond, world.session, owner(world), finding.id)


def test_status_refusals(setup):
    world = setup
    finding = raise_one(world)
    action = with_action(world, finding)
    raises("invalid_status", 409, fd.mark_remediated, world.session, owner(world), finding.id)
    raises(
        "invalid_status",
        409,
        fd.close_finding,
        world.session,
        auditor(world),
        finding.id,
        comment="too early",
    )
    fd.respond(world.session, owner(world), finding.id)
    raises(
        "invalid_status",
        409,
        fd.close_finding,
        world.session,
        auditor(world),
        finding.id,
        comment="too early",
    )
    raises("actions_open", 409, fd.mark_remediated, world.session, owner(world), finding.id)
    fd.complete_action(world.session, owner(world), action.id, note="done")
    raises(
        "invalid_status",
        409,
        fd.complete_action,
        world.session,
        owner(world),
        action.id,
        note="again",
    )
    raises("forbidden", 403, fd.mark_remediated, world.session, other_owner(world), finding.id)
    fd.mark_remediated(world.session, owner(world), finding.id)
    raises(
        "invalid_status",
        409,
        fd.add_action,
        world.session,
        owner(world),
        finding.id,
        description="late",
        owner_user_id=owner(world),
        due_date=DEMO,
    )
    fd.close_finding(world.session, auditor(world), finding.id, comment="ok")
    raises(
        "invalid_status",
        409,
        fd.close_finding,
        world.session,
        auditor(world),
        finding.id,
        comment="again",
    )
    raises(
        "invalid_status",
        409,
        fd.add_action,
        world.session,
        owner(world),
        finding.id,
        description="late",
        owner_user_id=owner(world),
        due_date=DEMO,
    )


def test_complete_action_identity_and_note(setup):
    world = setup
    finding = raise_one(world)
    action = with_action(world, finding, who=other_owner(world))
    raises("forbidden", 403, fd.complete_action, world.session, world.approver, action.id, note="x")
    raises(
        "validation_error",
        422,
        fd.complete_action,
        world.session,
        other_owner(world),
        action.id,
        note=" ",
    )
    raises("not_found", 404, fd.complete_action, world.session, owner(world), 9999, note="x")
    # the finding owner may complete an action owned by someone else
    fd.complete_action(world.session, owner(world), action.id, note="by finding owner")
    assert action.completed_by == owner(world)


def test_input_validation(setup):
    world = setup
    for field, bad in (
        ("title", " "),
        ("description", ""),
        ("recommendation", None),
        ("severity", "critical"),
    ):
        raises("validation_error", 422, raise_one, world, **{field: bad})
    raises("validation_error", 422, raise_one, world, owner_user_id=9999)
    raises(
        "not_found",
        404,
        fd.raise_finding,
        world.session,
        auditor(world),
        9999,
        title="t",
        severity="low",
        description="d",
        recommendation="r",
        owner_user_id=owner(world),
    )
    finding = raise_one(world)
    raises(
        "validation_error",
        422,
        fd.add_action,
        world.session,
        owner(world),
        finding.id,
        description=" ",
        owner_user_id=owner(world),
        due_date=DEMO,
    )
    raises(
        "validation_error",
        422,
        fd.add_action,
        world.session,
        owner(world),
        finding.id,
        description="d",
        owner_user_id=9999,
        due_date=DEMO,
    )
    raises(
        "validation_error",
        422,
        fd.add_action,
        world.session,
        owner(world),
        finding.id,
        description="d",
        owner_user_id=owner(world),
        due_date="2026-12-01",
    )
    raises(
        "not_found",
        404,
        fd.add_action,
        world.session,
        owner(world),
        9999,
        description="d",
        owner_user_id=owner(world),
        due_date=DEMO,
    )
    raises("not_found", 404, fd.respond, world.session, owner(world), 9999)
    action = with_action(world, finding)
    fd.respond(world.session, owner(world), finding.id)
    fd.complete_action(world.session, owner(world), action.id, note="n")
    fd.mark_remediated(world.session, owner(world), finding.id)
    raises(
        "validation_error",
        422,
        fd.close_finding,
        world.session,
        auditor(world),
        finding.id,
        comment="",
    )
    assert finding.status == "remediated"


def test_links_to_control_test_and_attempt(setup):
    world = setup
    control = make_control(world)
    period = period_for(world)
    test = ct.create_test(
        world.session,
        owner(world),
        control.id,
        period.id,
        sample_description="s",
        steps="t",
        result="deficient",
    )
    attempt = PeriodCloseAttempt(
        company_id=world.mcuk,
        period_id=period.id,
        attempt_number=1,
        result="blocked",
        failing_controls='["CC6"]',
        attempted_by=world.approver,
    )
    world.session.add(attempt)
    world.session.flush()
    finding = raise_one(world, control_test_id=test.id, close_attempt_id=attempt.id)
    assert finding.control_id == control.id  # derived from the test
    assert (finding.control_test_id, finding.close_attempt_id) == (test.id, attempt.id)
    by_control = raise_one(world, control_id=control.id)
    assert by_control.control_test_id is None
    other_control = make_control(world, "KEY-2")
    raises(
        "validation_error",
        422,
        raise_one,
        world,
        control_test_id=test.id,
        control_id=other_control.id,
    )
    summary = fd.finding_detail(world.session, finding.id, as_of=DEMO)
    assert (summary["control_test_id"], summary["close_attempt_id"]) == (test.id, attempt.id)


def test_cross_company_links_and_evidence_refused(setup, evidence_dir):
    world = setup
    mieg = world.company_ids["MIEG"]
    mieg_control = make_control(world, "KEY-EU", "MIEG")
    mieg_test = ct.create_test(
        world.session,
        owner(world),
        mieg_control.id,
        period_for(world, "MIEG").id,
        sample_description="s",
        steps="t",
        result="deficient",
    )
    mieg_attempt = PeriodCloseAttempt(
        company_id=mieg,
        period_id=period_for(world, "MIEG").id,
        attempt_number=1,
        result="blocked",
        failing_controls='["CC6"]',
        attempted_by=world.approver,
    )
    world.session.add(mieg_attempt)
    world.session.flush()
    raises("not_found", 404, raise_one, world, control_id=mieg_control.id)
    raises("not_found", 404, raise_one, world, control_test_id=mieg_test.id)
    raises("not_found", 404, raise_one, world, close_attempt_id=mieg_attempt.id)
    raises("not_found", 404, raise_one, world, control_id=99999)
    finding = raise_one(world)
    foreign = upload(world, evidence_dir, company="MIEG")
    raises(
        "not_found",
        404,
        fd.add_finding_evidence,
        world.session,
        owner(world),
        finding.id,
        attachment_id=foreign.id,
    )
    action = with_action(world, finding)
    raises(
        "not_found",
        404,
        fd.complete_action,
        world.session,
        owner(world),
        action.id,
        attachment_id=foreign.id,
        note="x",
    )
    assert action.status == "open"
    assert world.session.scalars(select(AuditEvidence)).first() is None


def test_evidence_rules(setup, evidence_dir):
    world = setup
    finding = raise_one(world)
    action = with_action(world, finding)
    other = raise_one(world, title="other")
    other_action = with_action(world, other)
    attachment = upload(world, evidence_dir)
    row = fd.add_finding_evidence(
        world.session, owner(world), finding.id, attachment_id=attachment.id, action_id=action.id
    )
    assert (row.finding_id, row.action_id) == (finding.id, action.id)
    raises(
        "not_found",
        404,
        fd.add_finding_evidence,
        world.session,
        owner(world),
        finding.id,
        attachment_id=attachment.id,
        action_id=other_action.id,
    )
    raises(
        "not_found",
        404,
        fd.add_finding_evidence,
        world.session,
        owner(world),
        9999,
        attachment_id=attachment.id,
    )
    raises(
        "not_found",
        404,
        fd.add_finding_evidence,
        world.session,
        owner(world),
        finding.id,
        attachment_id=99999,
    )
    fd.respond(world.session, owner(world), finding.id)
    fd.complete_action(world.session, owner(world), action.id, note="n")
    fd.mark_remediated(world.session, owner(world), finding.id)
    fd.close_finding(world.session, auditor(world), finding.id, comment="ok")
    raises(
        "invalid_status",
        409,
        fd.add_finding_evidence,
        world.session,
        owner(world),
        finding.id,
        attachment_id=attachment.id,
    )
    assert "audit_finding.evidence_added" in audit_actions(world, "audit_finding", finding.id)


def test_overdue_against_a_fixed_demo_date(setup):
    world = setup
    finding = raise_one(world)
    late = with_action(world, finding, due=date(2026, 11, 15))
    today = with_action(world, finding, due=date(2026, 11, 16))
    soon = with_action(world, finding, due=date(2026, 11, 17))
    done = with_action(world, finding, due=date(2026, 1, 1))
    fd.respond(world.session, owner(world), finding.id)
    fd.complete_action(world.session, owner(world), done.id, note="n")
    detail = fd.finding_detail(world.session, finding.id, as_of=DEMO)
    flags = {a["id"]: a["overdue"] for a in detail["actions"]}
    assert flags == {late.id: True, today.id: False, soon.id: False, done.id: False}
    assert (detail["overdue"], detail["overdue_action_count"], detail["open_action_count"]) == (
        True,
        1,
        3,
    )
    assert fd.list_findings(world.session, [world.mcuk], as_of=DEMO)[0]["overdue"] is True
    # a day earlier nothing is overdue; a day later today's action is
    assert (
        fd.finding_detail(world.session, finding.id, as_of=date(2026, 11, 14))["overdue"] is False
    )
    assert (
        fd.finding_detail(world.session, finding.id, as_of=date(2026, 11, 17))[
            "overdue_action_count"
        ]
        == 2
    )
    clean = raise_one(world, title="clean")
    assert fd.list_findings(world.session, [world.mcuk], overdue_only=True, as_of=DEMO) == [
        next(
            r
            for r in fd.list_findings(world.session, [world.mcuk], as_of=DEMO)
            if r["id"] == finding.id
        )
    ]
    assert clean.id not in {
        r["id"] for r in fd.list_findings(world.session, None, overdue_only=True, as_of=DEMO)
    }


def test_overdue_uses_the_app_demo_date_by_default(setup):
    world = setup
    finding = raise_one(world)
    with_action(world, finding, due=date(2026, 11, 15))  # settings default demo date is 2026-11-16
    assert fd.finding_detail(world.session, finding.id)["overdue"] is True
    world.session.merge(SystemSetting(key="demo.date", value="2026-11-15"))
    world.session.flush()
    assert fd.finding_detail(world.session, finding.id)["overdue"] is False


def test_list_filters_and_company_isolation(setup):
    world = setup
    one = raise_one(world)
    two = raise_one(world, title="two", severity="high", owner_user_id=other_owner(world))
    eu = fd.raise_finding(
        world.session,
        auditor(world),
        world.company_ids["MIEG"],
        title="eu",
        severity="low",
        description="d",
        recommendation="r",
        owner_user_id=owner(world),
    )
    ids = lambda rows: [r["id"] for r in rows]  # noqa: E731
    assert ids(fd.list_findings(world.session, [world.mcuk])) == [two.id, one.id]
    assert ids(fd.list_findings(world.session, None)) == [eu.id, two.id, one.id]
    assert ids(fd.list_findings(world.session, [world.mcuk], severity="high")) == [two.id]
    assert ids(fd.list_findings(world.session, [world.mcuk], owner_user_id=owner(world))) == [
        one.id
    ]
    assert ids(fd.list_findings(world.session, [world.mcuk], status="responded")) == []
    assert fd.list_findings(world.session, []) == []
    raises("not_found", 404, fd.finding_detail, world.session, eu.id, [world.mcuk])
    assert fd.finding_company_id(world.session, eu.id) == world.company_ids["MIEG"]
    action = with_action(world, one)
    assert fd.action_finding_id(world.session, action.id) == one.id


def test_database_backstops_remain(setup):
    world = setup
    finding = raise_one(world)
    with pytest.raises(Exception, match="at least one action"):
        world.session.execute(
            text("UPDATE audit_findings SET status = 'responded' WHERE id = :i"), {"i": finding.id}
        )
