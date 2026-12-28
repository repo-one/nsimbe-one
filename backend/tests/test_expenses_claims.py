"""Day 7 P3: the expense claim engine (AC8): lines, mileage, illustrative policy, the approval
chain, segregation of duties, the posted journal and its traceability, project
actuals through the ledger.

Demo choices (decision D4, not bar): MCUK, November 2026, project MRD. Amounts are test values.
"""

from datetime import date

import ap_world
import expenses_world
import gl_world
import pytest
from expenses_world import MANAGER_USER, NOV
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.engines import expenses as eng
from app.engines.errors import DocumentError
from app.engines.expenses.claims import mileage_amount
from app.engines.projects.actuals import calculate_project_actuals
from app.models import (
    AuditLog,
    ChartOfAccount,
    ExpenseApproval,
    ExpenseLine,
    ExpenseReport,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    Project,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
expenses_template = expenses_world.expenses_template
ex = expenses_world.ex


class refused:  # noqa: N801 - reads like pytest.raises
    """`with refused('code', 409):` passes only for a DocumentError with that code (and status)."""

    def __init__(self, code: str, status: int | None = None):
        self.code, self.status = code, status

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        assert kind is DocumentError, f"expected DocumentError {self.code}, got {kind}: {value}"
        assert value.code == self.code, (value.code, value.message)
        if self.status:
            assert value.http_status == self.status
        return True


def audit_actions(ex, entity: str = "expense_claim") -> list[str]:
    return [
        a.action
        for a in ex.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == entity).order_by(AuditLog.id)
        )
    ]


def lines_of(ex, journal_id: int) -> list[JournalLine]:
    return ap_world.journal_lines(ex, journal_id)


# --- draft: lines, mileage, policy -------------------------------------------------------------


def test_create_numbers_the_claim_and_stores_lines_in_company_currency(ex):
    claim = ex.draft([ex.line("TRAVEL", 4200), ex.line("TOOLS", 999)])
    assert claim.claim_number == "EXP-UK-2026-0001"
    assert claim.status == "draft" and claim.total_minor == 4200 + 999
    assert claim.claimant_user_id == ex.u("callum.reid")
    assert claim.employee_id == ex.employee().id
    rows = list(ex.session.scalars(select(ExpenseLine).where(ExpenseLine.report_id == claim.id)))
    assert [r.line_number for r in rows] == [1, 2]
    assert rows[0].cost_centre_id == ex.employee().cost_centre_id  # default: the employee's
    assert (
        rows[0].project_id
        == ex.session.scalars(select(Project.id).where(Project.code == "MRD")).one()
    )
    second = ex.draft([ex.line("TRAVEL", 100)])
    assert second.claim_number == "EXP-UK-2026-0002"
    assert audit_actions(ex) == ["expense_claim.created", "expense_claim.created"]


def test_mileage_is_miles_times_the_illustrative_rate_half_up(ex):
    category = ex.session.scalars(
        select(expenses_world.ExpenseCategory).where(
            expenses_world.ExpenseCategory.code == "MILEAGE"
        )
    ).one()
    rate = category.mileage_rate_minor
    # 1.10 miles x the rate: the exact half is rounded up, never down
    assert mileage_amount(110, 45) == 50 and mileage_amount(110, 45) * 100 == 5000
    assert mileage_amount(2500, rate) == (2500 * rate + 50) // 100
    claim = ex.draft([ex.line("MILEAGE", miles_centi=2500)])
    (line,) = ex.session.scalars(select(ExpenseLine).where(ExpenseLine.report_id == claim.id))
    assert line.miles_centi == 2500 and line.amount_minor == mileage_amount(2500, rate)
    assert claim.total_minor == line.amount_minor


def test_mileage_input_rules(ex):
    with refused("miles_required"):
        ex.draft([{**ex.line("MILEAGE"), "miles_centi": None}])
    with refused("mileage_amount_mismatch"):
        ex.draft([ex.line("MILEAGE", amount_minor=1)])
    with refused("miles_not_allowed"):
        ex.draft([ex.line("TRAVEL", 100, miles_centi=500)])
    with refused("invalid_amount"):
        ex.draft([ex.line("TRAVEL", 0)])
    with refused("invalid_amount"):
        ex.draft([ex.line("TRAVEL", 12.5)])
    with refused("invalid_amount"):
        ex.draft([ex.line("TRAVEL", True)])
    assert ex.session.scalars(select(ExpenseReport.id)).first() is None  # nothing was saved


def test_item_limit_flags_the_line_and_demands_a_justification(ex):
    limit = ex.session.scalars(
        select(expenses_world.ExpenseCategory.policy_limit_minor).where(
            expenses_world.ExpenseCategory.code == "TRAVEL"
        )
    ).one()
    with refused("justification_required", 422):
        ex.draft([ex.line("TRAVEL", limit + 1)])
    assert ex.session.scalars(select(ExpenseReport.id)).first() is None
    claim = ex.draft([ex.line("TRAVEL", limit), ex.line("TRAVEL", limit + 1, justification="Taxi")])
    flags = [r["over_policy"] for r in eng.policy_check(ex.session, claim.id)]
    assert flags == [False, True]  # exactly at the limit is within policy
    assert eng.policy_check(ex.session, claim.id)[1]["justification"] == "Taxi"
    assert "illustrative" in eng.policy_check(ex.session, claim.id)[0]["label"]


def test_day_limit_flags_the_line_that_takes_the_day_over(ex):
    limit = ex.session.scalars(
        select(expenses_world.ExpenseCategory.policy_limit_minor).where(
            expenses_world.ExpenseCategory.code == "MEALS"
        )
    ).one()
    first = limit - 100
    claim = ex.draft(
        [
            ex.line("MEALS", first),
            ex.line("MEALS", 100),  # exactly at the limit
            ex.line("MEALS", 1, justification="Late site meeting"),  # takes the day over
            ex.line("MEALS", 100, expense_date=date(2026, 11, 11)),  # another day: its own limit
        ]
    )
    assert [r["over_policy"] for r in eng.policy_check(ex.session, claim.id)] == [
        False,
        False,
        True,
        False,
    ]
    with refused("justification_required"):
        ex.draft([ex.line("MEALS", first), ex.line("MEALS", 101)])


def test_add_line_reevaluates_policy_and_only_the_draft_can_change(ex):
    claim = ex.draft([ex.line("TRAVEL", 100)])
    eng.add_line(ex.session, claim.claimant_user_id, claim.id, ex.line("TOOLS", 250))
    assert claim.total_minor == 350
    with refused("justification_required"):
        eng.add_line(ex.session, claim.claimant_user_id, claim.id, ex.line("TOOLS", 10**5))
    assert claim.total_minor == 350
    other = ex.u("hannah.doyle")
    with refused("forbidden", 403):
        eng.update_claim(ex.session, other, claim.id, {"purpose": "Hijack"})
    eng.update_claim(
        ex.session, claim.claimant_user_id, claim.id, {"purpose": "Changed", "lines": [ex.line()]}
    )
    assert claim.purpose == "Changed" and claim.total_minor == 4200
    eng.submit_claim(ex.session, claim.claimant_user_id, claim.id)
    with refused("invalid_status", 409):
        eng.update_claim(ex.session, claim.claimant_user_id, claim.id, {"purpose": "Late"})
    with refused("invalid_status", 409):
        eng.add_line(ex.session, claim.claimant_user_id, claim.id, ex.line())


def test_a_line_must_use_this_companys_category_project_and_cost_centre(ex):
    with refused("unknown_category"):
        ex.draft([{**ex.line(), "category_code": "NOPE"}])
    with refused("unknown_project"):
        ex.draft([{**ex.line(), "project_code": "NOPE"}])
    other_company_project = ex.session.scalars(
        select(Project.code).where(Project.company_id != ex.mcuk)
    ).first()
    with refused("project_wrong_company"):
        ex.draft([{**ex.line(), "project_code": other_company_project}])
    with refused("not_found", 404):
        eng.create_claim(
            ex.session, ex.u("callum.reid"), {"employee_number": "EMP-UK-9999", "purpose": "x"}
        )


# --- submit ------------------------------------------------------------------------------------


def test_submit_needs_lines_and_a_manager_with_a_user(ex):
    empty = ex.draft([])
    with refused("empty_document"):
        eng.submit_claim(ex.session, empty.claimant_user_id, empty.id)
    no_manager = ex.draft(number="EMP-UK-0202")
    with refused("no_manager_approver", 422):
        eng.submit_claim(ex.session, no_manager.created_by_user_id, no_manager.id)
    assert no_manager.status == "draft"
    ok = ex.draft()
    with refused("forbidden", 403):
        eng.submit_claim(ex.session, ex.u("hannah.doyle"), ok.id)
    eng.submit_claim(ex.session, ok.claimant_user_id, ok.id)
    assert ok.status == "submitted" and ok.submitted_by_user_id == ok.claimant_user_id
    assert audit_actions(ex)[-1] == "expense_claim.submitted"
    with refused("invalid_status", 409):
        eng.submit_claim(ex.session, ok.claimant_user_id, ok.id)


# --- the approval chain and SoD --------------------------------------------------------------


def test_only_the_line_managers_user_can_manager_approve(ex):
    claim = ex.submitted()
    with refused("segregation_of_duties", 403):
        eng.manager_approve(ex.session, claim.claimant_user_id, claim.id)  # the claimant
    with refused("forbidden", 403):
        eng.manager_approve(ex.session, ex.u("james.holloway"), claim.id)  # not the line manager
    with refused("invalid_status", 409):
        eng.finance_approve(ex.session, ex.u("james.holloway"), claim.id)  # skipped the manager
    eng.manager_approve(ex.session, ex.u(MANAGER_USER), claim.id)
    assert claim.status == "manager_approved"
    assert claim.manager_approved_by_user_id == ex.u(MANAGER_USER)
    with refused("invalid_status", 409):
        eng.manager_approve(ex.session, ex.u(MANAGER_USER), claim.id)
    assert ex.journal_count() == 0  # nothing is posted before finance approval


def test_a_management_loop_never_lets_a_claimant_approve_their_own_claim(ex):
    """0200 (user michael) and 0201 (user callum) manage each other: each approves the other's
    claim at the manager stage, but neither can act on their own claim at any stage."""
    ex.session.execute(
        text("UPDATE employees SET line_manager_employee_id = :c WHERE id = :m"),
        {"c": ex.employee("EMP-UK-0201").id, "m": ex.employee("EMP-UK-0200").id},
    )
    ex.session.flush()
    claim = ex.submitted(number="EMP-UK-0200")  # claimant michael, manager callum
    with refused("segregation_of_duties", 403):
        eng.manager_approve(ex.session, ex.u(MANAGER_USER), claim.id)
    eng.manager_approve(ex.session, ex.u("callum.reid"), claim.id)
    with refused("segregation_of_duties", 403):
        eng.finance_approve(ex.session, ex.u(MANAGER_USER), claim.id)  # the claimant
    with refused("segregation_of_duties", 403):
        eng.finance_approve(ex.session, ex.u("callum.reid"), claim.id)  # the manager approver
    eng.finance_approve(ex.session, ex.u("james.holloway"), claim.id, NOV)
    assert claim.status == "approved"


def test_finance_cannot_be_the_claimant_or_the_manager_approver(ex):
    claim = ex.manager_approved()
    with refused("segregation_of_duties", 403):
        eng.finance_approve(ex.session, claim.claimant_user_id, claim.id)
    with refused("segregation_of_duties", 403):
        eng.finance_approve(ex.session, ex.u(MANAGER_USER), claim.id)
    with refused("segregation_of_duties", 403):
        eng.reject_claim(ex.session, ex.u(MANAGER_USER), claim.id, "finance", "no")
    assert claim.status == "manager_approved" and claim.journal_id is None
    assert ex.journal_count() == 0


def test_database_checks_back_the_engine_sod_rules(ex):
    claim = ex.submitted()
    ex.session.flush()
    # a manager approver equal to the claimant, and a finance approver equal to the manager
    # approver, are refused by the database whatever the engine does
    with pytest.raises(DBAPIError, match="manager_not_claimant"):
        with ex.session.begin_nested():
            ex.session.execute(
                text(
                    "UPDATE expense_reports SET status = 'manager_approved', "
                    "manager_approved_by_user_id = claimant_user_id, "
                    "manager_approved_at = '2026-11-10' WHERE id = :id"
                ),
                {"id": claim.id},
            )
    with pytest.raises(DBAPIError, match="finance_not_manager"):
        with ex.session.begin_nested():
            ex.session.execute(
                text(
                    "UPDATE expense_reports SET status = 'manager_approved', "
                    "manager_approved_by_user_id = :m, manager_approved_at = '2026-11-10', "
                    "approved_by_user_id = :m, approved_at = '2026-11-10' WHERE id = :id"
                ),
                {"m": ex.u(MANAGER_USER), "id": claim.id},
            )
    assert claim.status == "submitted"


def test_finance_approval_posts_dr_expense_per_line_cr_2240_with_the_employee(ex):
    claim = ex.manager_approved(
        [
            ex.line("TRAVEL", 4200),
            ex.line("MILEAGE", miles_centi=2500),
            ex.line("TOOLS", 999, project_code=None, cost_centre_code="CC-MCUK"),
        ]
    )
    before = ex.journal_count()
    finance = ex.u("james.holloway")
    eng.finance_approve(ex.session, finance, claim.id, NOV)
    assert ex.journal_count() == before + 1
    journal = ex.session.get(JournalHeader, claim.journal_id)
    assert claim.status == "approved" and claim.approved_by_user_id == finance
    assert journal.source == "expense_claim" and journal.status == "posted"
    assert journal.source_reference == claim.claim_number
    assert journal.journal_number.startswith("EX-UK-2026-11-")
    assert journal.gl_date == NOV
    assert journal.prepared_by_user_id == ex.u(
        MANAGER_USER
    )  # preparer != approver whoever submitted
    assert journal.approved_by_user_id == finance and journal.posted_by_user_id == finance
    assert journal.total_debit_minor == journal.total_credit_minor == claim.total_minor
    accounts = {a.id: a.code for a in ex.session.scalars(select(ChartOfAccount))}
    lines = lines_of(ex, journal.id)
    assert [(accounts[ln.account_id], ln.side) for ln in lines] == [
        ("6200", "Dr"),
        ("6210", "Dr"),
        ("6220", "Dr"),
        ("2240", "Cr"),
    ]
    assert [ln.functional_amount_minor for ln in lines] == [
        4200,
        claim.total_minor - 4200 - 999,
        999,
        claim.total_minor,
    ]
    assert all(ln.exchange_rate == "1.0000" and ln.currency_code == "GBP" for ln in lines)
    projects = dict(ex.session.execute(select(Project.id, Project.code)).all())
    assert [projects.get(ln.project_id) for ln in lines] == ["MRD", "MRD", None, None]
    assert all(ln.cost_centre_id == ex.employee().cost_centre_id for ln in lines[:2])
    assert lines[2].cost_centre_id == ex.employee().cost_centre_id
    credit = lines[-1]
    assert (credit.counterparty_type, credit.counterparty_code) == ("employee", "EMP-UK-0201")
    assert all(ln.counterparty_type is None for ln in lines[:-1])
    # approvals are insert-only records of both stages, audit rows for every step
    stages = [
        (a.stage, a.decision)
        for a in ex.session.scalars(select(ExpenseApproval).order_by(ExpenseApproval.id))
    ]
    assert stages == [("manager", "approved"), ("finance", "approved")]
    assert audit_actions(ex) == [
        "expense_claim.created",
        "expense_claim.submitted",
        "expense_claim.manager_approved",
        "expense_claim.finance_approved",
    ]
    ledger = list(
        ex.session.scalars(select(LedgerEntry).where(LedgerEntry.journal_id == journal.id))
    )
    assert len(ledger) == 4


def test_traceability_claim_to_journal_and_back_and_to_project_actuals(ex):
    claim = ex.approved([ex.line("TRAVEL", 4200), ex.line("TOOLS", 999, project_code=None)])
    trace = eng.claim_trace(ex.session, claim.id)
    assert trace.journal_id == claim.journal_id and trace.journal_number.startswith("EX-UK")
    assert eng.claim_for_journal(ex.session, trace.journal_id).id == claim.id
    assert eng.claim_for_journal(ex.session, 10**6) is None
    assert [(ln["account_code"], ln["side"]) for ln in trace.journal_lines][-1] == ("2240", "Cr")
    # only the project line reaches Day 6 project actuals, from the account (other), via the ledger
    (actual,) = trace.project_actual_lines
    assert actual["project_code"] == "MRD" and actual["amount_minor"] == 4200
    assert actual["account_code"] == "6200" and actual["category"] == "other"
    assert actual["journal_number"] == trace.journal_number
    project_id = ex.session.scalars(select(Project.id).where(Project.code == "MRD")).one()
    day6 = calculate_project_actuals(ex.session, project_id, NOV)
    assert day6["total_minor"] == 4200 and day6["by_category"]["other"] == 4200
    assert any(ln["journal_id"] == claim.journal_id for ln in day6["lines"])
    draft = ex.draft()
    nothing = eng.claim_trace(ex.session, draft.id)
    assert nothing.journal_id is None and nothing.project_actual_lines == []


def test_finance_approval_in_a_closed_period_changes_nothing(ex):
    claim = ex.manager_approved()
    gl_world.set_period_status(ex, "MCUK", "Nov 2026", "closed")
    before = ex.journal_count()
    with refused("period_not_open", 409):
        eng.finance_approve(ex.session, ex.u("james.holloway"), claim.id, NOV)
    assert claim.status == "manager_approved" and claim.journal_id is None
    assert ex.journal_count() == before
    assert [a.stage for a in ex.session.scalars(select(ExpenseApproval))] == ["manager"]


def test_default_gl_date_is_the_latest_line_date(ex):
    claim = ex.manager_approved(
        [ex.line("TRAVEL", 100), ex.line("TRAVEL", 100, expense_date=date(2026, 11, 12))]
    )
    eng.finance_approve(ex.session, ex.u("james.holloway"), claim.id)
    assert ex.session.get(JournalHeader, claim.journal_id).gl_date == date(2026, 11, 12)


# --- reject and reopen ------------------------------------------------------------------------


def test_reject_at_either_stage_needs_a_reason_and_posts_nothing(ex):
    first = ex.submitted()
    with refused("invalid_text"):
        eng.reject_claim(ex.session, ex.u(MANAGER_USER), first.id, "manager", " ")
    with refused("invalid_stage"):
        eng.reject_claim(ex.session, ex.u(MANAGER_USER), first.id, "audit", "x")
    with refused("invalid_status", 409):
        eng.reject_claim(ex.session, ex.u("james.holloway"), first.id, "finance", "too early")
    with refused("forbidden", 403):
        eng.reject_claim(ex.session, ex.u("james.holloway"), first.id, "manager", "not mine")
    eng.reject_claim(ex.session, ex.u(MANAGER_USER), first.id, "manager", "No receipts")
    assert first.status == "rejected" and first.rejection_reason == "No receipts"
    second = ex.manager_approved()
    eng.reject_claim(ex.session, ex.u("james.holloway"), second.id, "finance", "Wrong project")
    assert second.status == "rejected" and second.rejected_by_user_id == ex.u("james.holloway")
    assert ex.journal_count() == 0
    decisions = [
        (a.stage, a.decision, a.reason) for a in ex.session.scalars(select(ExpenseApproval))
    ]
    assert ("manager", "rejected", "No receipts") in decisions
    assert ("finance", "rejected", "Wrong project") in decisions
    assert "expense_claim.rejected" in audit_actions(ex)


def test_a_rejected_claim_can_be_reopened_corrected_and_resubmitted(ex):
    claim = ex.submitted()
    eng.reject_claim(ex.session, ex.u(MANAGER_USER), claim.id, "manager", "Wrong amount")
    with refused("forbidden", 403):
        eng.reopen_claim(ex.session, ex.u("hannah.doyle"), claim.id)
    eng.reopen_claim(ex.session, claim.claimant_user_id, claim.id)
    assert claim.status == "draft" and claim.rejection_reason is None
    eng.update_claim(
        ex.session, claim.claimant_user_id, claim.id, {"lines": [ex.line("TRAVEL", 3000)]}
    )
    eng.submit_claim(ex.session, claim.claimant_user_id, claim.id)
    eng.manager_approve(ex.session, ex.u(MANAGER_USER), claim.id)
    eng.finance_approve(ex.session, ex.u("james.holloway"), claim.id, NOV)
    assert claim.status == "approved" and claim.total_minor == 3000


def test_every_refusal_leaves_the_session_usable_and_unchanged(ex):
    claim = ex.submitted()
    snapshot = (claim.status, claim.total_minor, ex.journal_count())
    for call in (
        lambda: eng.manager_approve(ex.session, claim.claimant_user_id, claim.id),
        lambda: eng.finance_approve(ex.session, ex.u("james.holloway"), claim.id),
        lambda: eng.manager_approve(ex.session, 10**6, claim.id),
        lambda: eng.manager_approve(ex.session, ex.u(MANAGER_USER), 10**6),
    ):
        with pytest.raises(DocumentError):
            call()
    assert (claim.status, claim.total_minor, ex.journal_count()) == snapshot
    ex.session.flush()
