"""Journal workflow rules on temp databases (engine level, no HTTP)."""

import json
from datetime import date

import gl_world
import pytest
from gl_world import (
    balanced_lines,
    journal_input,
    line,
    set_period_status,
)
from sqlalchemy import func, select

from app.engines.ledger import service
from app.engines.ledger.queries import account_ledger, trial_balance
from app.models import AuditLog, ChartOfAccount, JournalHeader, JournalLine, LedgerEntry

world_template = gl_world.world_template
world = gl_world.world

NOV = date(2026, 11, 10)


def draft(world, lines=None, **kwargs):
    return service.create_draft(
        world.session, world.preparer, journal_input(world, lines, **kwargs)
    )


def pending(world, lines=None, **kwargs):
    journal = draft(world, lines, **kwargs)
    return service.submit(world.session, world.preparer, journal.id)


def approved(world, lines=None, **kwargs):
    journal = pending(world, lines, **kwargs)
    return service.approve(world.session, world.approver, journal.id)


def posted(world, lines=None, **kwargs):
    journal = approved(world, lines, **kwargs)
    return service.post(world.session, world.poster, journal.id)


def refused(call, code, status):
    with pytest.raises(service.JournalError) as caught:
        call()
    assert (caught.value.code, caught.value.http_status) == (code, status)
    return caught.value


def audit_actions(world):
    return list(world.session.scalars(select(AuditLog.action).order_by(AuditLog.id)))


# --- create and update ------------------------------------------------------------------


def test_create_draft_caches_totals_and_assigns_no_number(world):
    journal = draft(world)
    assert journal.status == "draft"
    assert journal.journal_number is None
    assert (journal.total_debit_minor, journal.total_credit_minor) == (10_000_000, 10_000_000)
    assert journal.currency_code == "GBP" and journal.source == "manual"
    stored = world.session.scalars(
        select(JournalLine).where(JournalLine.journal_id == journal.id)
    ).all()
    assert [(row.exchange_rate, row.currency_code) for row in stored] == [("1.0000", "GBP")] * 2


@pytest.mark.parametrize(
    ("lines", "code"),
    [
        ([line("9998", "Dr", 100), line("2160", "Cr", 100)], "unknown_account"),
        (
            [line("5100", "Dr", 100, project_code="NOPE"), line("2160", "Cr", 100)],
            "unknown_project",
        ),
        (
            [line("5100", "Dr", 100, cost_centre_code="NOPE"), line("2160", "Cr", 100)],
            "unknown_cost_centre",
        ),
        (
            [line("5100", "Dr", 100, project_code="FLC"), line("2160", "Cr", 100)],
            "dimension_wrong_company",
        ),
        (
            [line("5100", "Dr", 100, cost_centre_code="CC-MIEG"), line("2160", "Cr", 100)],
            "dimension_wrong_company",
        ),
        ([line("5100", "Dr", 0), line("2160", "Cr", 100)], "invalid_amount"),
        ([line("5100", "Dr", -5), line("2160", "Cr", 100)], "invalid_amount"),
        ([line("5100", "Dr", 10**13 + 1), line("2160", "Cr", 100)], "invalid_amount"),
        (
            [line("5100", "Dr", 100), line("2160", "Cr", 100, currency_code="EUR")],
            "foreign_currency_not_supported",
        ),
        ([line("5100", "Debit", 100), line("2160", "Cr", 100)], "invalid_side"),
        ([], "invalid_lines"),
    ],
)
def test_structural_errors_raise_422_and_save_nothing(world, lines, code):
    error = refused(lambda: draft(world, lines), code, 422)
    assert error.state_changed is False
    assert world.session.scalar(select(func.count()).select_from(JournalHeader)) == 0
    assert world.session.scalar(select(func.count()).select_from(JournalLine)) == 0
    assert audit_actions(world) == []


def test_gl_date_outside_every_period_cannot_be_saved(world):
    refused(lambda: draft(world, gl_date=date(2031, 1, 1)), "period_not_found", 422)


def test_reversal_type_cannot_be_created_manually(world):
    refused(lambda: draft(world, journal_type="reversal"), "invalid_journal_type", 422)


def test_update_draft_replaces_lines_and_totals_preparer_only(world):
    journal = draft(world)
    new_lines = [line("5200", "Dr", 500), line("2150", "Cr", 500)]
    updated = service.update_draft(
        world.session,
        world.preparer,
        journal.id,
        journal_input(world, new_lines, description="New"),
    )
    assert updated.description == "New"
    assert (updated.total_debit_minor, updated.total_credit_minor) == (500, 500)
    codes = [
        code
        for (code,) in world.session.execute(
            select(ChartOfAccount.code)
            .join(JournalLine, JournalLine.account_id == ChartOfAccount.id)
            .where(JournalLine.journal_id == journal.id)
            .order_by(JournalLine.line_number)
        )
    ]
    assert codes == ["5200", "2150"]
    refused(
        lambda: service.update_draft(
            world.session, world.approver, journal.id, journal_input(world)
        ),
        "forbidden",
        403,
    )
    assert audit_actions(world) == ["journal.created", "journal.updated"]


def test_update_of_a_non_draft_is_409(world):
    journal = pending(world)
    refused(
        lambda: service.update_draft(
            world.session, world.preparer, journal.id, journal_input(world)
        ),
        "invalid_status",
        409,
    )


def test_missing_journal_is_not_found(world):
    refused(lambda: service.submit(world.session, world.preparer, 999), "not_found", 404)


# --- submit, numbering ------------------------------------------------------------------


def test_only_the_preparer_can_submit(world):
    journal = draft(world)
    refused(lambda: service.submit(world.session, world.approver, journal.id), "forbidden", 403)
    assert journal.status == "draft" and journal.journal_number is None


def test_submit_assigns_the_number_and_status(world):
    journal = pending(world)
    assert journal.status == "pending_approval"
    assert journal.journal_number == "MJ-UK-2026-11-0001"
    assert journal.submitted_at is not None


def test_numbers_are_gapless_per_company_and_calendar_month(world):
    numbers = [pending(world).journal_number for _ in range(3)]
    assert numbers == ["MJ-UK-2026-11-0001", "MJ-UK-2026-11-0002", "MJ-UK-2026-11-0003"]
    october = pending(world, gl_date=date(2026, 10, 20)).journal_number
    assert october == "MJ-UK-2026-10-0001"
    assert pending(world).journal_number == "MJ-UK-2026-11-0004"


def test_numbers_use_the_entity_prefix_and_are_independent_per_company(world):
    session = world.session
    euro = [line("5100", "Dr", 100), line("2160", "Cr", 100)]
    for company, prefix in (("MIEG", "EU"), ("MPME", "ME")):
        journal = service.create_draft(
            session, world.preparer, journal_input(world, euro, company=company)
        )
        service.submit(session, world.preparer, journal.id)
        assert journal.journal_number == f"MJ-{prefix}-2026-11-0001"
        assert journal.currency_code == {"MIEG": "EUR", "MPME": "AED"}[company]
    assert pending(world).journal_number == "MJ-UK-2026-11-0001"


def test_a_rejected_submission_still_consumes_its_number_without_a_gap(world):
    first = pending(world)
    bad = draft(world, [line("5100", "Dr", 100), line("2160", "Cr", 90)])
    refused(lambda: service.submit(world.session, world.preparer, bad.id), "journal_rejected", 422)
    third = pending(world)
    assert [first.journal_number, bad.journal_number, third.journal_number] == [
        "MJ-UK-2026-11-0001",
        "MJ-UK-2026-11-0002",
        "MJ-UK-2026-11-0003",
    ]


def test_submit_rejection_persists_reasons_and_audit(world):
    bad = draft(world, [line("5100", "Dr", 100)])
    error = refused(
        lambda: service.submit(world.session, world.preparer, bad.id), "journal_rejected", 422
    )
    assert error.state_changed is True
    assert [r["code"] for r in error.extra["reasons"]] == ["too_few_lines", "unbalanced"]
    assert bad.status == "rejected" and bad.rejection_source == "validation"
    assert bad.rejected_by_user_id is None and bad.rejected_at is not None
    record = world.session.scalars(
        select(AuditLog).where(AuditLog.action == "journal.rejected")
    ).one()
    assert json.loads(record.detail_json)["reasons"] == error.extra["reasons"]


def test_submit_into_a_closed_period_is_rejected_period_closed(world):
    journal = draft(world, gl_date=date(2026, 9, 15))
    error = refused(
        lambda: service.submit(world.session, world.preparer, journal.id), "journal_rejected", 422
    )
    assert [r["code"] for r in error.extra["reasons"]] == ["period_closed"]
    assert journal.status == "rejected"


def test_submit_into_a_future_period_is_rejected_period_future(world):
    journal = draft(world, gl_date=date(2026, 12, 5))
    error = refused(
        lambda: service.submit(world.session, world.preparer, journal.id), "journal_rejected", 422
    )
    assert [r["code"] for r in error.extra["reasons"]] == ["period_future"]
    assert world.session.scalar(select(func.count()).select_from(LedgerEntry)) == 0


# --- approve, reject --------------------------------------------------------------------


def test_the_preparer_cannot_approve_their_own_journal(world):
    journal = pending(world)
    refused(
        lambda: service.approve(world.session, world.preparer, journal.id),
        "segregation_of_duties",
        403,
    )
    assert journal.status == "pending_approval" and journal.approved_by_user_id is None


def test_the_preparer_cannot_reject_their_own_journal_either(world):
    journal = pending(world)
    refused(
        lambda: service.reject(world.session, world.preparer, journal.id, "I changed my mind"),
        "segregation_of_duties",
        403,
    )


def test_approve_needs_pending_approval(world):
    journal = draft(world)
    refused(
        lambda: service.approve(world.session, world.approver, journal.id), "invalid_status", 409
    )


def test_approve_records_the_approver(world):
    journal = approved(world)
    assert journal.status == "approved"
    assert journal.approved_by_user_id == world.approver and journal.approved_at is not None


def test_approver_rejection_records_reason_and_source(world):
    journal = pending(world)
    service.reject(world.session, world.approver, journal.id, "  Wrong project  ")
    assert journal.status == "rejected" and journal.rejection_source == "approver"
    assert journal.rejected_by_user_id == world.approver
    assert service.parse_reasons(journal) == [
        {"code": "approver_rejected", "message": "Wrong project"}
    ]
    refused(lambda: service.post(world.session, world.poster, journal.id), "invalid_status", 409)


@pytest.mark.parametrize("reason", ["", "no", "x" * 501])
def test_approver_rejection_reason_must_be_3_to_500_characters(world, reason):
    journal = pending(world)
    refused(
        lambda: service.reject(world.session, world.approver, journal.id, reason),
        "invalid_reason",
        422,
    )
    assert journal.status == "pending_approval"


def test_approve_revalidates_and_rejects_when_the_period_closed_meanwhile(world):
    journal = pending(world)
    set_period_status(world, "MCUK", "Nov 2026", "closed")
    error = refused(
        lambda: service.approve(world.session, world.approver, journal.id), "journal_rejected", 422
    )
    assert error.state_changed is True
    assert [r["code"] for r in error.extra["reasons"]] == ["period_closed"]
    assert journal.status == "rejected" and journal.approved_by_user_id is None


# --- post -------------------------------------------------------------------------------


def test_post_creates_one_entry_per_line_and_sets_posted(world):
    journal = posted(world)
    assert journal.status == "posted"
    assert journal.posted_by_user_id == world.poster and journal.posted_at is not None
    entries = world.session.scalars(select(LedgerEntry)).all()
    assert len(entries) == 2
    assert {e.journal_id for e in entries} == {journal.id}
    assert all(e.posted_at == journal.posted_at for e in entries)


def test_the_preparer_may_post_after_someone_else_approved(world):
    journal = approved(world)
    service.post(world.session, world.preparer, journal.id)
    assert journal.status == "posted"


def test_post_needs_approved(world):
    journal = pending(world)
    refused(lambda: service.post(world.session, world.poster, journal.id), "invalid_status", 409)


@pytest.mark.parametrize("status", ["closed", "future"])
def test_period_closed_between_approve_and_post_is_409_and_stays_approved(world, status):
    journal = approved(world)
    world.session.commit()
    set_period_status(world, "MCUK", "Nov 2026", status)
    error = refused(
        lambda: service.post(world.session, world.poster, journal.id), "period_not_open", 409
    )
    assert error.state_changed is False
    world.session.rollback()
    world.session.refresh(journal)
    assert journal.status == "approved" and journal.posted_at is None
    assert world.session.scalar(select(func.count()).select_from(LedgerEntry)) == 0


def test_drafts_pending_and_rejected_journals_never_reach_the_trial_balance(world):
    draft(world)
    pending(world)
    approved(world)
    bad = draft(world, [line("5100", "Dr", 100), line("2160", "Cr", 90)])
    with pytest.raises(service.JournalError):
        service.submit(world.session, world.preparer, bad.id)
    assert trial_balance(world.session, world.mcuk, NOV).rows == []


# --- reversal ---------------------------------------------------------------------------


def test_reversal_swaps_sides_and_goes_to_pending_approval(world):
    original = posted(world)
    reversal = service.create_reversal(
        world.session, world.preparer, original.id, date(2026, 11, 12), "Wrong supplier"
    )
    assert reversal.status == "pending_approval" and reversal.journal_type == "reversal"
    assert reversal.reverses_journal_id == original.id
    assert reversal.reversal_reason == "Wrong supplier"
    assert reversal.journal_number == "MJ-UK-2026-11-0002"
    assert reversal.gl_date == date(2026, 11, 12)
    assert (reversal.total_debit_minor, reversal.total_credit_minor) == (10_000_000, 10_000_000)
    rows = world.session.scalars(
        select(JournalLine)
        .where(JournalLine.journal_id.in_([original.id, reversal.id]))
        .order_by(JournalLine.journal_id, JournalLine.line_number)
    ).all()
    original_lines, reversal_lines = rows[:2], rows[2:]
    for before, after in zip(original_lines, reversal_lines, strict=True):
        assert after.side != before.side
        assert (
            after.account_id,
            after.functional_amount_minor,
            after.project_id,
            after.reference,
        ) == (
            before.account_id,
            before.functional_amount_minor,
            before.project_id,
            before.reference,
        )
    assert "journal.reversal_created" in audit_actions(world)


def test_the_trial_balance_nets_to_zero_after_the_reversal_is_posted(world):
    original = posted(world)
    assert len(trial_balance(world.session, world.mcuk, NOV).rows) == 2
    reversal = service.create_reversal(
        world.session, world.preparer, original.id, NOV, "Raised in error"
    )
    service.approve(world.session, world.approver, reversal.id)
    service.post(world.session, world.poster, reversal.id)
    tb = trial_balance(world.session, world.mcuk, NOV)
    assert tb.rows == [] and tb.total_debit_minor == tb.total_credit_minor == 0
    full = trial_balance(world.session, world.mcuk, NOV, include_zero=True)
    assert len(full.rows) == 33 and full.is_balanced
    ledger = account_ledger(
        world.session,
        world.mcuk,
        world.session.scalar(select(ChartOfAccount.id).where(ChartOfAccount.code == "5100")),
        None,
        None,
    )
    assert [e.debit_minor for e in ledger.entries] == [10_000_000, 0]
    assert [e.running_balance_minor for e in ledger.entries] == [10_000_000, 0]
    assert ledger.closing_balance_minor == 0


def test_the_reversal_preparer_cannot_approve_it(world):
    original = posted(world)
    reversal = service.create_reversal(
        world.session, world.poster, original.id, NOV, "Raised in error"
    )
    refused(
        lambda: service.approve(world.session, world.poster, reversal.id),
        "segregation_of_duties",
        403,
    )


def test_a_second_reversal_is_refused(world):
    original = posted(world)
    service.create_reversal(world.session, world.preparer, original.id, NOV, "First reversal")
    error = refused(
        lambda: service.create_reversal(world.session, world.preparer, original.id, NOV, "Second"),
        "already_reversed",
        409,
    )
    assert "MJ-UK-2026-11-0002" in error.message


def test_a_rejected_reversal_can_be_replaced(world):
    original = posted(world)
    first = service.create_reversal(
        world.session, world.preparer, original.id, NOV, "First reversal"
    )
    service.reject(world.session, world.approver, first.id, "Wrong date")
    second = service.create_reversal(world.session, world.preparer, original.id, NOV, "Second go")
    assert second.reverses_journal_id == original.id and second.status == "pending_approval"


def test_a_reversal_cannot_be_reversed(world):
    original = posted(world)
    reversal = service.create_reversal(
        world.session, world.preparer, original.id, NOV, "Raised in error"
    )
    service.approve(world.session, world.approver, reversal.id)
    service.post(world.session, world.poster, reversal.id)
    refused(
        lambda: service.create_reversal(
            world.session, world.preparer, reversal.id, NOV, "Undo undo"
        ),
        "cannot_reverse_reversal",
        409,
    )


def test_only_a_posted_journal_can_be_reversed(world):
    journal = approved(world)
    refused(
        lambda: service.create_reversal(
            world.session, world.preparer, journal.id, NOV, "Too early"
        ),
        "invalid_status",
        409,
    )


def test_reversal_into_a_closed_period_is_refused_and_saves_nothing(world):
    original = posted(world)
    world.session.commit()
    headers = world.session.scalar(select(func.count()).select_from(JournalHeader))
    error = refused(
        lambda: service.create_reversal(
            world.session, world.preparer, original.id, date(2026, 9, 15), "Back date"
        ),
        "journal_rejected",
        422,
    )
    assert error.state_changed is False
    assert [r["code"] for r in error.extra["reasons"]] == ["period_closed"]
    assert world.session.scalar(select(func.count()).select_from(JournalHeader)) == headers
    # the next attempt in an open period still works and takes the next number
    ok = service.create_reversal(world.session, world.preparer, original.id, NOV, "Proper date")
    assert ok.journal_number == "MJ-UK-2026-11-0002"


def test_reversal_needs_a_reason(world):
    original = posted(world)
    refused(
        lambda: service.create_reversal(world.session, world.preparer, original.id, NOV, " "),
        "invalid_reason",
        422,
    )


# --- control accounts, audit ------------------------------------------------------------


def test_control_account_without_counterparty_is_rejected(world):
    journal = draft(world, [line("1100", "Dr", 500), line("4000", "Cr", 500)])
    error = refused(
        lambda: service.submit(world.session, world.preparer, journal.id), "journal_rejected", 422
    )
    assert [r["code"] for r in error.extra["reasons"]] == ["counterparty_required"]


def test_control_account_with_the_right_counterparty_passes(world):
    lines = [
        line("1100", "Dr", 500, counterparty_type="customer", counterparty_code="CUS-UK-TEST"),
        line("2100", "Cr", 500, counterparty_type="supplier", counterparty_code="SUP-UK-TEST"),
    ]
    assert pending(world, lines).status == "pending_approval"


def test_control_account_with_the_wrong_counterparty_type_is_rejected(world):
    lines = [
        line("1100", "Dr", 500, counterparty_type="supplier", counterparty_code="SUP-UK-TEST"),
        line("4000", "Cr", 500),
    ]
    journal = draft(world, lines)
    error = refused(
        lambda: service.submit(world.session, world.preparer, journal.id), "journal_rejected", 422
    )
    assert [r["code"] for r in error.extra["reasons"]] == ["counterparty_type_mismatch"]


def test_inactive_account_is_rejected_at_submit(world):
    account = world.session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == "5100")
    ).one()
    account.is_active = False
    world.session.flush()
    journal = draft(world)
    error = refused(
        lambda: service.submit(world.session, world.preparer, journal.id), "journal_rejected", 422
    )
    assert [r["code"] for r in error.extra["reasons"]] == ["account_inactive"]


def test_every_workflow_step_writes_an_audit_row(world):
    original = posted(world)
    reversal = service.create_reversal(
        world.session, world.preparer, original.id, NOV, "Raised in error"
    )
    service.reject(world.session, world.approver, reversal.id, "Not needed after all")
    bad = draft(world, [line("5100", "Dr", 100), line("2160", "Cr", 90)])
    with pytest.raises(service.JournalError):
        service.submit(world.session, world.preparer, bad.id)
    service.update_draft(world.session, world.preparer, draft(world).id, journal_input(world))
    actions = audit_actions(world)
    for expected in (
        "journal.created",
        "journal.updated",
        "journal.submitted",
        "journal.rejected",
        "journal.approved",
        "journal.posted",
        "journal.reversal_created",
    ):
        assert expected in actions
    rows = world.session.scalars(select(AuditLog).where(AuditLog.action == "journal.posted")).all()
    assert rows[0].entity_type == "journal" and rows[0].entity_id == str(original.id)
    assert rows[0].actor_user_id == world.poster and rows[0].company_id == world.mcuk
    detail = json.loads(rows[0].detail_json)
    assert detail["journal_number"] == original.journal_number
    assert detail["total_debit_minor"] == 10_000_000


def test_the_service_never_commits(world):
    journal = draft(world)
    world.session.rollback()
    assert world.session.get(JournalHeader, journal.id) is None


def test_account_ledger_opening_running_and_closing_balances(world):
    posted(world, [line("5100", "Dr", 1_000), line("2160", "Cr", 1_000)], gl_date=date(2026, 10, 5))
    posted(world, [line("5100", "Dr", 400), line("2160", "Cr", 400)], gl_date=date(2026, 11, 3))
    posted(world, [line("2160", "Dr", 150), line("5100", "Cr", 150)], gl_date=date(2026, 11, 9))
    account_id = world.session.scalar(
        select(ChartOfAccount.id).where(ChartOfAccount.code == "5100")
    )
    ledger = account_ledger(
        world.session, world.mcuk, account_id, date(2026, 11, 1), date(2026, 11, 30)
    )
    assert ledger.opening_balance_minor == 1_000
    assert [e.running_balance_minor for e in ledger.entries] == [1_400, 1_250]
    assert (ledger.total_debit_minor, ledger.total_credit_minor) == (400, 150)
    assert ledger.closing_balance_minor == 1_250
    assert ledger.entries[0].journal_number == "MJ-UK-2026-11-0001"
    assert trial_balance(world.session, world.mcuk, date(2026, 10, 31)).total_debit_minor == 1_000
    refused(lambda: account_ledger(world.session, world.mcuk, 9999, None, None), "not_found", 404)


def test_balanced_lines_helper_matches_the_bar_shape():
    first, second = balanced_lines(123)
    assert (first.side, second.side, first.amount_minor) == ("Dr", "Cr", 123)
