"""Day 9 P3: manual control tests - workflow, sign-off, segregation of duties, evidence."""

import json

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

from app.engines.controls import tests as ct
from app.models import ControlSignoff, ControlTest

world = gl_world.world
world_template = gl_world.world_template
evidence_dir = support.evidence_dir

SAMPLE = "Five joiners and leavers sampled."
STEPS = "Re-performed the access removal checks."


@pytest.fixture
def setup(world, evidence_dir):
    control = make_control(world)
    period = period_for(world)
    return world, control, period


def draft(world, control, period, *, result="effective", user="hannah.doyle", **kwargs):
    kwargs.setdefault("sample_description", SAMPLE)
    kwargs.setdefault("steps", STEPS)
    return ct.create_test(
        world.session, world.user_ids[user], control.id, period.id, result=result, **kwargs
    )


def submitted(world, control, period, *, result="effective", user="hannah.doyle"):
    test = draft(world, control, period, result=result, user=user)
    ct.add_test_evidence(world.session, world.user_ids[user], test.id, description="Screenshot")
    return ct.submit_test(world.session, world.user_ids[user], test.id)


def test_create_draft_and_audit(setup):
    world, control, period = setup
    test = draft(world, control, period)
    assert (test.kind, test.status, test.result) == ("manual", "draft", "effective")
    assert test.tested_by == world.preparer
    assert test.measured is None and test.close_attempt_id is None and test.submitted_at is None
    assert audit_actions(world, "control_test", test.id) == ["control_test.created"]


def test_full_path_accept(setup, evidence_dir):
    world, control, period = setup
    test = draft(world, control, period, result="deficient")
    attachment = upload(world, evidence_dir)
    ct.add_test_evidence(
        world.session, world.preparer, test.id, attachment_id=attachment.id, description="Report"
    )
    ct.update_test(world.session, world.preparer, test.id, steps="Updated steps")
    assert test.steps == "Updated steps"
    ct.submit_test(world.session, world.preparer, test.id)
    assert test.status == "submitted" and test.submitted_at is not None
    ct.sign_off_test(world.session, world.approver, test.id, decision="accepted", comment=None)
    assert test.status == "signed_off"
    signoff = world.session.scalars(select(ControlSignoff)).one()
    assert (signoff.decision, signoff.signed_by) == ("accepted", world.approver)
    detail = ct.test_detail(world.session, test.id)
    assert detail["can_raise_finding"] is True
    assert detail["evidence"][0]["attachment"]["sha256"] == attachment.sha256
    assert detail["signoffs"][0]["signed_by"] == world.approver
    assert audit_actions(world, "control_test", test.id) == [
        "control_test.created",
        "control_test.evidence_added",
        "control_test.updated",
        "control_test.submitted",
        "control_test.signed_off",
    ]


def test_effective_signed_off_does_not_offer_a_finding(setup):
    world, control, period = setup
    test = submitted(world, control, period, result="effective")
    ct.sign_off_test(world.session, world.approver, test.id, decision="accepted", comment="ok")
    assert ct.test_detail(world.session, test.id)["can_raise_finding"] is False


def test_deficient_not_signed_off_does_not_offer_a_finding(setup):
    world, control, period = setup
    test = submitted(world, control, period, result="deficient")
    assert ct.test_detail(world.session, test.id)["can_raise_finding"] is False


def test_return_then_resubmit_then_accept(setup):
    world, control, period = setup
    test = submitted(world, control, period)
    raises(
        "validation_error",
        422,
        ct.sign_off_test,
        world.session,
        world.approver,
        test.id,
        decision="returned",
        comment="  ",
    )
    assert test.status == "submitted"
    ct.sign_off_test(
        world.session, world.approver, test.id, decision="returned", comment="Sample too small"
    )
    assert test.status == "returned"
    ct.update_test(world.session, world.preparer, test.id, sample_description="Ten sampled")
    ct.add_test_evidence(world.session, world.preparer, test.id, description="More evidence")
    ct.submit_test(world.session, world.preparer, test.id)
    ct.sign_off_test(world.session, world.approver, test.id, decision="accepted", comment=None)
    assert test.status == "signed_off"
    detail = ct.test_detail(world.session, test.id)
    assert [s["decision"] for s in detail["signoffs"]] == ["returned", "accepted"]
    assert "control_test.returned" in audit_actions(world, "control_test", test.id)


def test_sign_off_by_the_tester_is_refused_before_the_trigger(setup):
    world, control, period = setup
    test = submitted(world, control, period)
    err = raises(
        "segregation_of_duties",
        403,
        ct.sign_off_test,
        world.session,
        world.preparer,
        test.id,
        decision="accepted",
        comment=None,
    )
    assert "cannot sign" in err.message
    raises(
        "segregation_of_duties",
        403,
        ct.sign_off_test,
        world.session,
        world.preparer,
        test.id,
        decision="returned",
        comment="x",
    )
    assert test.status == "submitted"
    assert world.session.scalars(select(ControlSignoff)).first() is None


def test_status_refusals(setup):
    world, control, period = setup
    test = draft(world, control, period)
    # cannot sign off a draft
    raises(
        "invalid_status",
        409,
        ct.sign_off_test,
        world.session,
        world.approver,
        test.id,
        decision="accepted",
        comment=None,
    )
    ct.add_test_evidence(world.session, world.preparer, test.id, description="E")
    ct.submit_test(world.session, world.preparer, test.id)
    # submitted: no edit, no evidence, no second submit
    raises("invalid_status", 409, ct.update_test, world.session, world.preparer, test.id, steps="x")
    raises(
        "invalid_status",
        409,
        ct.add_test_evidence,
        world.session,
        world.preparer,
        test.id,
        description="late",
    )
    raises("invalid_status", 409, ct.submit_test, world.session, world.preparer, test.id)
    ct.sign_off_test(world.session, world.approver, test.id, decision="accepted", comment=None)
    # signed off: frozen, cannot be signed off again
    raises(
        "invalid_status",
        409,
        ct.sign_off_test,
        world.session,
        world.poster,
        test.id,
        decision="accepted",
        comment=None,
    )
    raises("invalid_status", 409, ct.update_test, world.session, world.preparer, test.id, steps="x")
    raises("invalid_status", 409, ct.submit_test, world.session, world.preparer, test.id)


def test_only_the_tester_edits_evidences_and_submits(setup):
    world, control, period = setup
    test = draft(world, control, period)
    for call, kwargs in (
        (ct.update_test, {"steps": "x"}),
        (ct.add_test_evidence, {"description": "x"}),
        (ct.submit_test, {}),
    ):
        raises("forbidden", 403, call, world.session, world.approver, test.id, **kwargs)


def test_submit_needs_sample_steps_and_evidence(setup):
    world, control, period = setup
    test = draft(world, control, period, sample_description=None, steps=None)
    ct.add_test_evidence(world.session, world.preparer, test.id, description="E")
    raises("validation_error", 422, ct.submit_test, world.session, world.preparer, test.id)
    ct.update_test(world.session, world.preparer, test.id, sample_description=SAMPLE)
    raises("validation_error", 422, ct.submit_test, world.session, world.preparer, test.id)
    ct.update_test(world.session, world.preparer, test.id, steps=STEPS)
    ct.submit_test(world.session, world.preparer, test.id)

    bare = draft(world, control, period)
    err = raises("evidence_required", 422, ct.submit_test, world.session, world.preparer, bare.id)
    assert "evidence" in err.message
    assert bare.status == "draft"


def test_snapshot_evidence_is_stored_as_a_hashed_text_attachment(setup, evidence_dir):
    world, control, period = setup
    test = draft(world, control, period)
    snapshot = {"conflicts": [{"user": "x", "rule": "R1"}], "as_of": "2026-11-16", "total": 1}
    evidence = ct.add_test_evidence(
        world.session, world.preparer, test.id, description="Access report", snapshot=snapshot
    )
    detail = ct.test_detail(world.session, test.id)
    attachment = detail["evidence"][0]["attachment"]
    assert evidence.attachment_id == attachment["id"]
    assert attachment["content_type"] == "text/plain" and attachment["filename"].endswith(".txt")
    from app.engines.controls.evidence import open_attachment

    _row, content = open_attachment(world.session, attachment["id"])
    assert json.loads(content) == snapshot
    row = world.session.scalars(
        text("SELECT detail_json FROM audit_logs WHERE action = 'control_test.evidence_added'")
    ).one()
    assert '"snapshot": true' in row


def test_evidence_input_checks(setup, evidence_dir):
    world, control, period = setup
    test = draft(world, control, period)
    attachment = upload(world, evidence_dir)
    raises(
        "validation_error",
        422,
        ct.add_test_evidence,
        world.session,
        world.preparer,
        test.id,
        description="both",
        attachment_id=attachment.id,
        snapshot={"a": 1},
    )
    raises(
        "validation_error",
        422,
        ct.add_test_evidence,
        world.session,
        world.preparer,
        test.id,
        description="  ",
    )
    raises(
        "validation_error",
        422,
        ct.add_test_evidence,
        world.session,
        world.preparer,
        test.id,
        description="bad snapshot",
        snapshot=[1],
    )
    raises(
        "not_found",
        404,
        ct.add_test_evidence,
        world.session,
        world.preparer,
        test.id,
        description="missing",
        attachment_id=99999,
    )


def test_cross_company_attachment_is_refused(setup, evidence_dir):
    world, control, period = setup
    test = draft(world, control, period)
    other = upload(world, evidence_dir, company="MIEG")
    raises(
        "not_found",
        404,
        ct.add_test_evidence,
        world.session,
        world.preparer,
        test.id,
        description="other company file",
        attachment_id=other.id,
    )


def test_cross_company_control_and_period_refused(setup):
    world, control, period = setup
    other_period = period_for(world, "MIEG")
    raises(
        "not_found",
        404,
        ct.create_test,
        world.session,
        world.preparer,
        control.id,
        other_period.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )
    raises(
        "not_found",
        404,
        ct.create_test,
        world.session,
        world.preparer,
        9999,
        period.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )
    raises(
        "not_found",
        404,
        ct.create_test,
        world.session,
        world.preparer,
        control.id,
        9999,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )


def test_only_manual_key_controls_can_be_tested(setup):
    world, _control, period = setup
    automated = make_control(world, "CC-X", manual=False, category="close")
    raises(
        "control_not_manual",
        409,
        ct.create_test,
        world.session,
        world.preparer,
        automated.id,
        period.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )
    manual_close = make_control(world, "KEY-C", category="close")
    raises(
        "control_not_manual",
        409,
        ct.create_test,
        world.session,
        world.preparer,
        manual_close.id,
        period.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )
    inactive = make_control(world, "KEY-OFF", is_active=False)
    raises(
        "control_inactive",
        409,
        ct.create_test,
        world.session,
        world.preparer,
        inactive.id,
        period.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )
    assert world.session.scalars(select(ControlTest)).first() is None


def test_future_period_and_bad_result(setup):
    world, control, period = setup
    future = period_for(world, year=2027, month=6)
    assert future.status == "future"
    raises(
        "period_not_testable",
        409,
        ct.create_test,
        world.session,
        world.preparer,
        control.id,
        future.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="effective",
    )
    raises(
        "validation_error",
        422,
        ct.create_test,
        world.session,
        world.preparer,
        control.id,
        period.id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="pass",
    )
    test = draft(world, control, period)
    raises(
        "validation_error",
        422,
        ct.update_test,
        world.session,
        world.preparer,
        test.id,
        result="fail",
    )


def test_closed_period_can_be_tested(setup):
    world, control, _period = setup
    closed = period_for(world, year=2026, month=9)
    assert closed.status == "closed"
    assert draft(world, control, closed).status == "draft"


def test_bad_decision_and_unknown_test(setup):
    world, control, period = setup
    test = submitted(world, control, period)
    raises(
        "validation_error",
        422,
        ct.sign_off_test,
        world.session,
        world.approver,
        test.id,
        decision="approved",
        comment=None,
    )
    raises(
        "not_found",
        404,
        ct.sign_off_test,
        world.session,
        world.approver,
        9999,
        decision="accepted",
        comment=None,
    )
    raises("not_found", 404, ct.submit_test, world.session, world.preparer, 9999)


def test_automated_rows_are_never_reachable_here(setup):
    world, _control, period = setup
    automated = make_control(world, "CC-A", manual=False, category="close")
    world.session.execute(
        text(
            "INSERT INTO control_tests (control_id, period_id, kind, result, measured, status, "
            "tested_by, tested_at) VALUES (:c, :p, 'automated', 'pass', '{}', 'recorded', :u, "
            "'2026-11-10 09:00:00')"
        ),
        {"c": automated.id, "p": period.id, "u": world.approver},
    )
    row_id = world.session.scalars(text("SELECT max(id) FROM control_tests")).one()
    raises("not_found", 404, ct.submit_test, world.session, world.approver, row_id)
    raises(
        "not_found",
        404,
        ct.sign_off_test,
        world.session,
        world.preparer,
        row_id,
        decision="accepted",
        comment=None,
    )
    raises("not_found", 404, ct.test_detail, world.session, row_id)
    assert ct.list_tests(world.session, None) == []


def test_list_filters_and_company_isolation(setup):
    world, control, period = setup
    first = draft(world, control, period)
    second = submitted(world, control, period, user="james.holloway")
    other_control = make_control(world, "KEY-9", "MIEG")
    other = ct.create_test(
        world.session,
        world.preparer,
        other_control.id,
        period_for(world, "MIEG").id,
        sample_description=SAMPLE,
        steps=STEPS,
        result="deficient",
    )
    mcuk = [world.mcuk]
    assert [t["id"] for t in ct.list_tests(world.session, mcuk)] == [second.id, first.id]
    assert [t["id"] for t in ct.list_tests(world.session, [world.company_ids["MIEG"]])] == [
        other.id
    ]
    assert len(ct.list_tests(world.session, None)) == 3
    assert [t["id"] for t in ct.list_tests(world.session, mcuk, status="submitted")] == [second.id]
    assert [t["id"] for t in ct.list_tests(world.session, mcuk, tested_by=world.preparer)] == [
        first.id
    ]
    assert len(ct.list_tests(world.session, mcuk, control_id=control.id, period_id=period.id)) == 2
    assert ct.list_tests(world.session, []) == []
    assert ct.test_detail(world.session, first.id, mcuk)["company_code"] == "MCUK"
    raises("not_found", 404, ct.test_detail, world.session, other.id, mcuk)
    assert ct.test_company_id(world.session, other.id) == world.company_ids["MIEG"]


def test_two_users_can_test_different_periods_independently(setup):
    world, control, _period = setup
    nov = draft(world, control, period_for(world, month=11))
    oct_ = draft(world, control, period_for(world, month=10), user="james.holloway")
    assert nov.id != oct_.id


def test_database_still_enforces_what_the_engine_checks(setup):
    """The triggers are the backstop: a sign-off row for the tester is refused by the database."""
    world, control, period = setup
    test = submitted(world, control, period)
    with pytest.raises(Exception, match="differ from the tester"):
        world.session.add(
            ControlSignoff(control_test_id=test.id, decision="accepted", signed_by=world.preparer)
        )
        world.session.flush()
