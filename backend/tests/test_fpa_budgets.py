"""Day 8 AC5: budgets (create, CSV import with row errors, lines, workflow, SoD, immutability).

Engine level, in an isolated database (no HTTP). The demo CSV is P4's fixture, read only.
"""

from contextlib import contextmanager
from datetime import date
from decimal import Decimal

import ap_world
import gl_world
import pytest
import test_fpa_world as fw
from sqlalchemy import select
from sqlalchemy.exc import DatabaseError

from app.engines.errors import DocumentError
from app.engines.fpa import budgets
from app.models import AuditLog, Budget, BudgetLine, ChartOfAccount

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

HEADER = "account_code,period,amount\n"


@contextmanager
def raises(code: str, status: int | None = None):
    with pytest.raises(DocumentError) as info:
        yield
    assert info.value.code == code, info.value.message
    if status is not None:
        assert info.value.http_status == status


def new_draft(ap, name="B1"):
    return budgets.create_budget(ap.session, ap.u(fw.PREPARER), ap.mcuk, fw.FISCAL_YEAR, name)


def import_errors(ap, text: str) -> list[dict]:
    draft = new_draft(ap)
    with pytest.raises(DocumentError) as info:
        budgets.import_budget_csv(ap.session, ap.u(fw.PREPARER), draft.id, text)
    assert info.value.code == "validation_error"
    assert info.value.http_status == 422
    return info.value.extra["errors"]


def line_count(ap, budget_id) -> int:
    return len(
        ap.session.scalars(select(BudgetLine.id).where(BudgetLine.budget_id == budget_id)).all()
    )


def test_create_is_a_draft_with_a_generated_code_and_an_audit_row(ap):
    budget = new_draft(ap)
    assert budget.status == "draft"
    assert budget.code == f"BUD-MCUK-{fw.FISCAL_YEAR}-01"
    assert new_draft(ap, "B2").code.endswith("-02")
    audit = ap.session.scalars(select(AuditLog).where(AuditLog.action == "budget.created")).all()
    assert len(audit) == 2


def test_create_refuses_a_year_without_periods_and_a_blank_name(ap):
    with raises("validation_error"):
        budgets.create_budget(ap.session, ap.u(fw.PREPARER), ap.mcuk, 1999, "x")
    with raises("validation_error"):
        budgets.create_budget(ap.session, ap.u(fw.PREPARER), ap.mcuk, fw.FISCAL_YEAR, "  ")
    with raises("not_found", 404):
        budgets.create_budget(ap.session, ap.u(fw.PREPARER), 99999, fw.FISCAL_YEAR, "x")


def test_demo_csv_imports_and_totals_equal_the_file(ap):
    rows = fw.csv_rows()
    assert rows, "the P4 demo CSV is empty"
    draft = new_draft(ap)
    result = budgets.import_budget_csv(
        ap.session, ap.u(fw.PREPARER), draft.id, fw.BUDGET_CSV.read_text(encoding="utf-8")
    )
    assert result["imported"] == len(rows)
    assert line_count(ap, draft.id) == len(rows)
    expected: dict[str, int] = {}
    for row in rows:
        expected[row["account_code"]] = expected.get(row["account_code"], 0) + int(
            Decimal(row["amount"]) * 100
        )
    detail = budgets.budget_detail(ap.session, draft.id)
    assert detail["totals_by_account"] == expected
    assert all(len(line["period"]) == 7 for line in detail["lines"])


def test_import_replaces_the_existing_lines_and_accepts_bom_bytes_and_blank_lines(ap):
    draft = new_draft(ap)
    budgets.import_budget_csv(
        ap.session, ap.u(fw.PREPARER), draft.id, HEADER + "4000,2026-10,10.00\n4000,2026-11,20.00\n"
    )
    assert line_count(ap, draft.id) == 2
    budgets.import_budget_csv(
        ap.session,
        ap.u(fw.PREPARER),
        draft.id,
        "﻿".encode() + (HEADER + "\n5100,2026-10,-5.50\n\n").encode(),
    )
    detail = budgets.budget_detail(ap.session, draft.id)
    assert [(x["account_code"], x["amount_minor"]) for x in detail["lines"]] == [("5100", -550)]


def test_every_row_error_has_its_row_number_and_code(ap):
    text = HEADER + "\n".join(
        [
            "9999,2026-10,1.00",  # row 2 unknown_account
            "1100,2026-10,1.00",  # row 3 not_pl_account (a balance sheet account)
            "4000,2025-10,1.00",  # row 4 period_not_in_year (previous year)
            "4000,2026-13,1.00",  # row 5 malformed period
            "4000,2026-10,1.5",  # row 6 bad_amount (one decimal)
            "4000,2026-10,1,000.00",  # row 7 bad row (4 columns)
            "4000,2026-11,12.00",  # row 8 fine
            "4000,2026-11,13.00",  # row 9 duplicate_row of row 8
            "4000,2026-12,abc",  # row 10 bad_amount
            "5100,2026-12,",  # row 11 bad_amount (empty)
        ]
    )
    errors = import_errors(ap, text)
    by_row = {e["row"]: e["code"] for e in errors}
    assert by_row == {
        2: "unknown_account",
        3: "not_pl_account",
        4: "period_not_in_year",
        5: "period_not_in_year",
        6: "bad_amount",
        7: "bad_row",
        9: "duplicate_row",
        10: "bad_amount",
        11: "bad_amount",
    }
    assert next(e for e in errors if e["row"] == 9)["first_row"] == 8


@pytest.mark.parametrize(
    "amount", ["1", "1.5", "1.234", ".50", "1,000.00", "+5.00", "1e3", " ", "--1.00", "£5.00"]
)
def test_amount_must_be_major_units_with_exactly_two_decimals(ap, amount):
    errors = import_errors(ap, HEADER + f'4000,2026-10,"{amount}"\n')
    assert [(e["row"], e["code"]) for e in errors] == [(2, "bad_amount")]


def test_a_bad_header_or_an_empty_file_is_refused_and_nothing_is_written(ap):
    for text, code in (
        ("account,period,amount\n4000,2026-10,1.00\n", "bad_header"),
        ("", "bad_header"),
        (HEADER, "bad_row"),
    ):
        errors = import_errors(ap, text)
        assert errors[0]["code"] == code
        assert errors[0]["row"] == 1


def test_a_file_with_any_error_writes_nothing(ap):
    draft = new_draft(ap)
    budgets.import_budget_csv(
        ap.session, ap.u(fw.PREPARER), draft.id, HEADER + "4000,2026-10,1.00\n"
    )
    with pytest.raises(DocumentError):
        budgets.import_budget_csv(
            ap.session,
            ap.u(fw.PREPARER),
            draft.id,
            HEADER + "5100,2026-10,2.00\n9999,2026-10,1.00\n",
        )
    assert [x["account_code"] for x in budgets.budget_detail(ap.session, draft.id)["lines"]] == [
        "4000"
    ]


def test_validate_does_not_write(ap):
    result = budgets.validate_budget_csv(
        ap.session, ap.mcuk, fw.FISCAL_YEAR, HEADER + "4000,2026-10,1.00\n"
    )
    assert result["errors"] == []
    assert result["lines"][0]["amount_minor"] == 100
    assert ap.session.scalars(select(BudgetLine.id)).first() is None


def test_edit_lines_in_draft_insert_update_remove_and_validate(ap):
    draft = new_draft(ap)
    uid = ap.u(fw.PREPARER)
    budgets.set_budget_lines(
        ap.session, uid, draft.id, [fw.line("4000", "2026-10", 100), fw.line("5100", "2026-10", 50)]
    )
    budgets.set_budget_lines(
        ap.session,
        uid,
        draft.id,
        [fw.line("4000", "2026-10", 150), fw.line("5100", "2026-10", None)],
    )
    detail = budgets.budget_detail(ap.session, draft.id)
    assert [(x["account_code"], x["amount_minor"]) for x in detail["lines"]] == [("4000", 150)]
    budgets.set_budget_lines(
        ap.session, uid, draft.id, [fw.line("6000", "2026-11", 7)], replace=True
    )
    assert budgets.budget_detail(ap.session, draft.id)["totals_by_account"] == {"6000": 7}
    for bad, code in (
        ([fw.line("9999", "2026-10", 1)], "unknown_account"),
        ([fw.line("1100", "2026-10", 1)], "not_pl_account"),
        ([fw.line("4000", "2027-10", 1)], "period_not_in_year"),
        ([fw.line("4000", "2026-10", 1.5)], "bad_amount"),
        ([fw.line("4000", "2026-10", True)], "bad_amount"),
        (
            [fw.line("4000", "2026-10", 1), fw.line("4000", "2026-10", 2)],
            "duplicate_row",
        ),
    ):
        with raises(code):
            budgets.set_budget_lines(ap.session, uid, draft.id, bad)


def test_workflow_submit_approve_and_the_audit_trail(ap):
    budget = fw.small_budget(ap)
    with raises("no_lines"):
        budgets.submit_budget(ap.session, ap.u(fw.PREPARER), new_draft(ap, "empty").id)
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    assert budget.status == "submitted"
    budgets.approve_budget(ap.session, ap.u(fw.APPROVER), budget.id)
    assert budget.status == "approved"
    assert budget.approved_by_user_id == ap.u(fw.APPROVER)
    actions = [
        a.action
        for a in ap.session.scalars(
            select(AuditLog).where(
                AuditLog.entity_type == "budget", AuditLog.entity_id == str(budget.id)
            )
        )
    ]
    assert actions == [
        "budget.created",
        "budget.lines_set",
        "budget.submitted",
        "budget.approved",
    ]


def test_the_preparer_cannot_approve_or_reject_their_own_budget(ap):
    budget = fw.small_budget(ap)
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    with raises("segregation_of_duties", 403):
        budgets.approve_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    with raises("segregation_of_duties", 403):
        budgets.reject_budget(ap.session, ap.u(fw.PREPARER), budget.id, "I do not like it")
    assert budget.status == "submitted"


def test_reject_needs_a_reason_then_the_budget_reopens_to_draft(ap):
    budget = fw.small_budget(ap)
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    with raises("invalid_reason"):
        budgets.reject_budget(ap.session, ap.u(fw.APPROVER), budget.id, "no")
    budgets.reject_budget(ap.session, ap.u(fw.APPROVER), budget.id, "Payroll line is too low")
    assert budget.status == "rejected"
    assert budget.reject_reason == "Payroll line is too low"
    with raises("invalid_status", 409):
        budgets.set_budget_lines(
            ap.session, ap.u(fw.PREPARER), budget.id, [fw.line("4000", "2026-10", 1)]
        )
    budgets.reopen_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    budgets.set_budget_lines(
        ap.session, ap.u(fw.PREPARER), budget.id, [fw.line("4000", "2026-10", 1)]
    )
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    budgets.approve_budget(ap.session, ap.u(fw.APPROVER), budget.id)
    assert budget.status == "approved"


def test_statuses_are_enforced_in_order(ap):
    budget = fw.small_budget(ap)
    with raises("invalid_status", 409):
        budgets.approve_budget(ap.session, ap.u(fw.APPROVER), budget.id)  # not submitted yet
    with raises("invalid_status", 409):
        budgets.reject_budget(ap.session, ap.u(fw.APPROVER), budget.id, "not submitted")
    with raises("invalid_status", 409):
        budgets.reopen_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    with raises("invalid_status", 409):
        budgets.submit_budget(ap.session, ap.u(fw.PREPARER), budget.id)
    with raises("invalid_status", 409):  # a submitted budget is not editable
        budgets.import_budget_csv(
            ap.session, ap.u(fw.PREPARER), budget.id, HEADER + "4000,2026-10,1.00\n"
        )


def test_one_approved_budget_per_company_and_year_and_approved_is_immutable(ap):
    first = fw.small_budget(ap, approve=True)
    second = fw.small_budget(ap)
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), second.id)
    with raises("budget_exists", 409):
        budgets.approve_budget(ap.session, ap.u(fw.APPROVER), second.id)
    assert second.status == "submitted"
    # the engine refuses edits to the approved budget...
    with raises("invalid_status", 409):
        budgets.set_budget_lines(
            ap.session, ap.u(fw.PREPARER), first.id, [fw.line("4000", "2026-10", 1)]
        )
    with raises("invalid_status", 409):
        budgets.import_budget_csv(
            ap.session, ap.u(fw.PREPARER), first.id, HEADER + "4000,2026-10,1.00\n"
        )
    # ...and so do the database triggers, whoever tries.
    ap.session.flush()
    line = ap.session.scalars(select(BudgetLine).where(BudgetLine.budget_id == first.id)).first()
    line.amount_minor = 1
    with pytest.raises(DatabaseError):
        ap.session.flush()
    ap.session.rollback()


def test_a_second_year_or_company_can_have_its_own_approved_budget(ap):
    fw.small_budget(ap, approve=True)
    other = budgets.create_budget(
        ap.session, ap.u(fw.PREPARER), ap.mcuk, fw.FISCAL_YEAR + 1, "Next year"
    )
    budgets.set_budget_lines(
        ap.session, ap.u(fw.PREPARER), other.id, [fw.line("4000", "2027-10", 5)]
    )
    budgets.submit_budget(ap.session, ap.u(fw.PREPARER), other.id)
    budgets.approve_budget(ap.session, ap.u(fw.APPROVER), other.id)
    assert budgets.approved_budget(ap.session, ap.mcuk, fw.FISCAL_YEAR + 1).id == other.id
    assert budgets.list_budgets(ap.session, ap.mcuk)["total"] == 2


def test_budget_for_range_sums_whole_months_and_refuses_part_months(ap):
    budget = fw.small_budget(ap)
    revenue = ap.session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == "4000")
    ).one()
    result = budgets.budget_for_range(ap.session, budget.id, date(2026, 10, 1), date(2026, 12, 31))
    assert result[revenue] == 3 * 100_000_000
    with raises("range_not_period_aligned"):
        budgets.budget_for_range(ap.session, budget.id, date(2026, 10, 2), date(2026, 10, 31))
    with raises("range_not_period_aligned"):
        budgets.budget_for_range(ap.session, budget.id, date(2026, 10, 1), date(2026, 10, 30))


def test_no_budget_action_posts_a_journal_or_touches_the_ledger(ap):
    before = fw.journal_count(ap.session)
    budget = fw.small_budget(ap, approve=True)
    assert budget.status == "approved"
    assert fw.journal_count(ap.session) == before
    assert ap.session.scalars(select(Budget.id)).all() == [budget.id]
