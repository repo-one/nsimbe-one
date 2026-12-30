"""Day 7 payroll engine: calculator edge cases, workflow, segregation of duties, reject, net pay
adoption refusals, placement re-checks at approval, memo allocation, loans, liabilities and audit.
Bar figures are read from scenario-G.yaml / scenario-H.yaml at run time; the numbers used for edge
cases here are derived from the stored rule set or are small synthetic inputs."""

from dataclasses import replace
from datetime import date

import gl_world
import payroll_world
import pytest
from payroll_world import DEMO, EXPECTED, RUN, H, journal_spec
from sqlalchemy import func, select, text

from app.engines import payroll
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    BankAccount,
    Employee,
    EmployeeCostAllocation,
    EmployeeLoan,
    JournalHeader,
    PayrollCostAllocation,
    PayrollRun,
)

world_template = gl_world.world_template
pay_template = payroll_world.pay_template
pw = payroll_world.pw


def refused(code: str, status: int, call, *args, **kwargs) -> DocumentError:
    with pytest.raises(DocumentError) as raised:
        call(*args, **kwargs)
    assert (raised.value.code, raised.value.http_status) == (code, status)
    return raised.value


def rules_of(pw):
    return payroll.find_rule_set(pw.session, pw.mcuk, date.fromisoformat(RUN["pay_period_end"]))


# --- calculator ----------------------------------------------------------------------------


def test_thresholds_floor_at_zero_and_no_negative_tax(pw):
    rules = rules_of(pw)
    low = rules.employer_nic_threshold_minor - 1  # gross below every threshold
    out = payroll.calculate_deductions(low, 0, rules)
    assert out["income_tax_minor"] == 0 and out["employee_nic_minor"] == 0
    assert payroll.calculate_employer_costs(low, rules)["employer_nic_minor"] == 0


def test_net_pay_below_zero_is_refused_naming_the_employee(pw):
    rules = rules_of(pw)
    error = refused(
        "negative_net_pay", 422, payroll.calculate_deductions, 100_000, 10**9, rules, "EMP-UK-9999"
    )
    assert "EMP-UK-9999" in error.message


def test_negative_net_pay_refuses_the_whole_run(pw):
    run = payroll_world.new_run(pw)
    employee = pw.session.scalars(
        select(Employee).where(Employee.employee_number == "EMP-UK-0103")
    ).one()
    payroll_world.add_pay_element(pw.session, employee, "post_tax_deduction", "Big", 10**8, "2230")
    error = refused("negative_net_pay", 422, payroll.calculate_run, pw.session, pw.preparer, run.id)
    assert "EMP-UK-0103" in error.message
    assert run.status == "draft"


def test_calculator_rejects_floats_and_negatives(pw):
    rules = rules_of(pw)
    refused("invalid_amount", 422, payroll.calculate_overtime, 1.5, 100, rules)
    refused("invalid_amount", 422, payroll.calculate_overtime, -1, 100, rules)
    refused("invalid_amount", 422, payroll.calculate_overtime, 100, True, rules)


def test_engine_reads_the_stored_rule_set_not_constants(pw):
    rules = rules_of(pw)
    doubled = replace(rules, hours_divisor=rules.hours_divisor * 2)
    spec = EXPECTED["per_employee"]["EMP-UK-0012"]
    annual = next(e for e in payroll_world.G_INPUTS["employees"] if e["id"] == "EMP-UK-0012")[
        "annual_salary_minor"
    ]
    assert payroll.calculate_overtime(annual, 1200, rules) == spec["overtime_minor"]
    assert payroll.calculate_overtime(annual, 1200, doubled) != spec["overtime_minor"]


# --- workflow ------------------------------------------------------------------------------


def test_status_gates_and_one_live_run(pw):
    run = payroll_world.new_run(pw)
    refused("invalid_status", 409, payroll.submit_run, pw.session, pw.preparer, run.id)
    refused("invalid_status", 409, payroll.approve_run, pw.session, pw.approver, run.id)
    refused("invalid_status", 409, payroll.pay_run, pw.session, pw.approver, run.id)
    refused("run_exists", 409, payroll_world.new_run, pw, run_number="PAYROLL-OTHER")
    refused("run_number_exists", 409, payroll_world.new_run, pw, pay_group="X")


def test_inputs_validation_and_recalculation(pw):
    run = payroll_world.calculated_run(pw)
    refused(
        "invalid_number_value",
        422,
        payroll.set_run_inputs,
        pw.session,
        pw.preparer,
        run.id,
        {"EMP-UK-0012": -1},
    )
    refused(
        "not_in_run",
        422,
        payroll.set_run_inputs,
        pw.session,
        pw.preparer,
        run.id,
        {"EMP-UK-9999": 1},
    )
    payroll.set_run_inputs(pw.session, pw.preparer, run.id, {"EMP-UK-0012": 0})
    assert run.status == "draft"  # changing inputs of a calculated run sends it back
    payroll.calculate_run(pw.session, pw.preparer, run.id)
    totals = payroll.run_totals(pw.session, run.id)
    assert totals["overtime_minor"] != EXPECTED["totals"]["overtime_minor"]
    payroll.calculate_run(pw.session, pw.preparer, run.id)  # recalculation allowed
    assert run.status == "calculated"


def test_reject_returns_to_draft_with_reason_by_and_at(pw):
    run = payroll_world.submitted_run(pw)
    refused(
        "segregation_of_duties",
        403,
        payroll.reject_run,
        pw.session,
        pw.preparer,
        run.id,
        "Not right",
    )
    refused("invalid_reason", 422, payroll.reject_run, pw.session, pw.approver, run.id, "no")
    payroll.reject_run(pw.session, pw.approver, run.id, "Overtime hours look wrong")
    assert run.status == "draft"
    view = payroll.run_view(pw.session, run.id)
    rejection = view["last_rejection"]
    assert rejection["reason"] == "Overtime hours look wrong"
    assert rejection["by_user_id"] == pw.approver and rejection["at"]
    assert run.journal_id is None
    audit = pw.session.scalars(
        select(AuditLog).where(AuditLog.action == "payroll_run.rejected")
    ).one()
    assert "Overtime hours look wrong" in audit.detail_json
    # The run can be corrected, recalculated and approved afterwards.
    payroll.calculate_run(pw.session, pw.preparer, run.id)
    payroll.submit_run(pw.session, pw.preparer, run.id)
    payroll.approve_run(pw.session, pw.approver, run.id)
    assert run.status == "approved"


def test_every_workflow_call_writes_an_audit_row(pw):
    run = payroll_world.approved_run(pw)
    payroll.pay_run(pw.session, pw.approver, run.id)
    actions = set(
        pw.session.scalars(select(AuditLog.action).where(AuditLog.entity_type == "payroll_run"))
    )
    assert actions >= {
        "payroll_run.created",
        "payroll_run.inputs_set",
        "payroll_run.calculated",
        "payroll_run.submitted",
        "payroll_run.approved",
        "payroll_run.net_pay_posted",
    }


def test_pay_by_preparer_is_refused(pw):
    run = payroll_world.approved_run(pw)
    refused("segregation_of_duties", 403, payroll.pay_run, pw.session, pw.preparer, run.id)


# --- placement re-checks at approval -------------------------------------------------------


def test_approval_refuses_a_bank_account_of_another_company(pw):
    run = payroll_world.calculated_run(pw)
    other = pw.session.scalars(
        select(BankAccount.id).where(BankAccount.company_id == pw.company_ids["MIEG"])
    ).first()
    pw.session.execute(
        text("UPDATE payroll_runs SET bank_account_id = :b WHERE id = :r"),
        {"b": other, "r": run.id},
    )
    pw.session.expire_all()
    payroll.submit_run(pw.session, pw.preparer, run.id)
    refused("invalid_bank_account", 409, payroll.approve_run, pw.session, pw.approver, run.id)
    assert run.journal_id is None and run.status == "pending_approval"


def test_approval_refuses_a_gl_date_in_a_closed_period(pw):
    run = payroll_world.submitted_run(pw)
    gl_world.set_period_status(pw, "MCUK", "Oct 2026", "closed")
    refused("period_not_open", 409, payroll.approve_run, pw.session, pw.approver, run.id)
    assert run.journal_id is None


def test_approval_refuses_a_gl_date_outside_the_runs_period(pw):
    run = payroll_world.calculated_run(pw)
    pw.session.execute(
        text("UPDATE payroll_runs SET gl_date = '2026-11-02' WHERE id = :r"), {"r": run.id}
    )
    pw.session.expire_all()
    payroll.submit_run(pw.session, pw.preparer, run.id)
    refused("period_mismatch", 409, payroll.approve_run, pw.session, pw.approver, run.id)
    assert run.journal_id is None


def test_create_refuses_a_closed_period_and_foreign_bank(pw):
    gl_world.set_period_status(pw, "MCUK", "Oct 2026", "closed")
    refused("period_not_open", 409, payroll_world.new_run, pw)
    gl_world.set_period_status(pw, "MCUK", "Oct 2026", "open")
    other = pw.session.scalars(
        select(BankAccount.id).where(BankAccount.company_id == pw.company_ids["MIEG"])
    ).first()
    refused("invalid_bank_account", 422, payroll_world.new_run, pw, bank_account_id=other)


def test_create_refuses_a_pay_date_in_a_closed_period(pw):
    """B7-P2-1: the GL date is open but the pay date is not (a Sep 2026 pay date is closed)."""
    refused("period_not_open", 409, payroll_world.new_run, pw, pay_date="2026-09-30")
    assert pw.session.scalar(select(func.count()).select_from(PayrollRun)) == 0


def test_approval_refuses_a_pay_date_whose_period_closed_meanwhile(pw):
    """B7-P2-1: G-J1 must not post when `pay_run` could never post G-J2 afterwards."""
    gl_world.set_period_status(pw, "MCUK", "Nov 2026", "open")
    run = payroll_world.submitted_run(pw, pay_date="2026-11-03")
    gl_world.set_period_status(pw, "MCUK", "Nov 2026", "closed")
    before = pw.session.scalar(select(func.count()).select_from(JournalHeader))
    refused("period_not_open", 409, payroll.approve_run, pw.session, pw.approver, run.id)
    assert (run.status, run.journal_id) == ("pending_approval", None)
    assert pw.session.scalar(select(func.count()).select_from(JournalHeader)) == before
    gl_world.set_period_status(pw, "MCUK", "Nov 2026", "open")
    payroll.approve_run(pw.session, pw.approver, run.id)
    assert run.status == "approved"


# --- net pay adoption refusals -------------------------------------------------------------


def test_adoption_mismatches_name_the_differing_field(pw):
    run = payroll_world.approved_run(pw)
    wrong_amount = payroll_world.post_stand_in(pw, amount_delta=1)
    error = refused(
        "net_pay_journal_mismatch",
        409,
        payroll.adopt_net_pay_journal,
        pw.session,
        pw.approver,
        run.id,
        wrong_amount.id,
    )
    assert error.extra["field"] == "dr_amount"
    # a differing journal that carries the run reference still blocks a second posting
    refused("net_pay_journal_exists", 409, payroll.pay_run, pw.session, pw.approver, run.id)
    assert run.status == "approved"


def test_adoption_mismatch_other_fields(pw):
    run = payroll_world.approved_run(pw)
    cases = {
        "gl_date": payroll_world.post_stand_in(pw, gl_date="2026-10-29"),
        "reference": payroll_world.post_stand_in(pw, reference="OTHER-REF"),
        "lines": payroll_world.post_stand_in(pw, extra_line=True),
    }
    for field, journal in cases.items():
        error = refused(
            "net_pay_journal_mismatch",
            409,
            payroll.adopt_net_pay_journal,
            pw.session,
            pw.approver,
            run.id,
            journal.id,
        )
        assert error.extra["field"] == field
    refused(
        "not_found", 404, payroll.adopt_net_pay_journal, pw.session, pw.approver, run.id, 999999
    )
    refused(
        "segregation_of_duties",
        403,
        payroll.adopt_net_pay_journal,
        pw.session,
        pw.preparer,
        run.id,
        cases["lines"].id,
    )


def test_a_journal_is_adopted_by_one_run_only(pw):
    run = payroll_world.approved_run(pw)
    stand_in = payroll_world.post_stand_in(pw)
    payroll.adopt_net_pay_journal(pw.session, pw.approver, run.id, stand_in.id)
    refused(
        "invalid_status",
        409,
        payroll.adopt_net_pay_journal,
        pw.session,
        pw.approver,
        run.id,
        stand_in.id,
    )
    other = payroll.net_pay_candidates(pw.session, run.id)
    assert other[0]["differences"][0]["field"] == "already_adopted"


# --- allocation, loans, liabilities --------------------------------------------------------


def test_memo_allocation_ties_and_is_never_posted(pw):
    run = payroll_world.approved_run(pw)
    view = payroll.run_allocation(pw.session, run.id)
    assert view["posted"] is False and view["ties_to_employer_cost"]
    assert view["total_minor"] == EXPECTED["totals"]["employer_cost_minor"]
    assert [row["code"] for row in view["by_project"]] == ["LCT"]
    # Nothing but G-J1 was posted: allocation lines carry no journal.
    assert pw.session.scalar(select(func.count(JournalHeader.id))) == 1


def test_allocation_rounding_residue_goes_to_the_largest_share():
    assert payroll.allocate_amount(100, ["33.33", "33.33", "33.34"]) == [33, 33, 34]
    assert payroll.allocate_amount(101, ["50.00", "50.00"]) == [
        50,
        51,
    ]  # 51 + 51 rounds half-up; the residue -1 goes to the first largest share
    parts = payroll.allocate_amount(639311, ["33.33", "66.67"])
    assert sum(parts) == 639311


def test_allocation_refuses_shares_not_summing_to_100(pw):
    employee = pw.session.scalars(
        select(Employee).where(Employee.employee_number == "EMP-UK-0103")
    ).one()
    pw.session.execute(
        text("DELETE FROM employee_cost_allocations WHERE employee_id = :e"), {"e": employee.id}
    )
    for share in ("60.00", "30.00"):
        pw.session.add(
            EmployeeCostAllocation(
                employee_id=employee.id,
                cost_centre_id=employee.cost_centre_id,
                share=share,
                effective_from=date(2026, 4, 1),
            )
        )
    pw.session.flush()
    run = payroll_world.new_run(pw)
    error = refused(
        "allocation_shares_invalid", 422, payroll.calculate_run, pw.session, pw.preparer, run.id
    )
    assert "EMP-UK-0103" in error.message
    assert pw.session.scalar(select(func.count(PayrollCostAllocation.id))) == 0


def test_loan_register_reconciles_to_1190(pw):
    payroll_world.post_loan_opening(pw)
    opening = next(
        r["dr_minor"]
        for r in H["inputs"]["opening_trial_balance"]["rows"]
        if r["account"] == "1190"
    )
    before = payroll.loan_register(pw.session, pw.mcuk, date(2026, 10, 27))
    assert before["total_balance_minor"] == opening == before["ledger_1190_minor"]
    run = payroll_world.approved_run(pw)
    after = payroll.loan_register(pw.session, pw.mcuk, date.fromisoformat(RUN["pay_period_end"]))
    deduction = EXPECTED["totals"]["other_deductions_minor"]
    assert after["total_balance_minor"] == opening - deduction == after["ledger_1190_minor"]
    assert after["difference_minor"] == 0
    assert after["loans"][0]["repayments"][0]["run_number"] == run.run_number


def test_loan_repayment_larger_than_balance_is_refused(pw):
    loan = pw.session.scalars(select(EmployeeLoan)).one()
    pw.session.execute(
        text("UPDATE employee_loans SET balance_bf_minor = 1 WHERE id = :l"), {"l": loan.id}
    )
    pw.session.expire_all()
    run = payroll_world.new_run(pw)
    error = refused("loan_overpaid", 422, payroll.calculate_run, pw.session, pw.preparer, run.id)
    assert "EMP-UK-0047" in error.message


def test_liabilities_reconcile_to_the_ledger(pw):
    payroll_world.post_loan_opening(pw)
    run = payroll_world.approved_run(pw)
    as_at = date.fromisoformat(RUN["pay_period_end"])
    rows = {
        r["account"]: r for r in payroll.payroll_liabilities(pw.session, pw.mcuk, as_at)["accounts"]
    }
    assert all(r["difference_minor"] == 0 for r in rows.values())
    figures = EXPECTED["figures"]
    assert rows["2210"]["ledger_minor"] == figures["paye_and_nic_payable_at_31_oct_minor"]
    assert rows["2220"]["ledger_minor"] == figures["pension_payable_at_31_oct_minor"]
    assert rows["2230"]["ledger_minor"] == EXPECTED["totals"]["net_pay_minor"]
    payroll.pay_run(pw.session, pw.approver, run.id)
    rows = {
        r["account"]: r for r in payroll.payroll_liabilities(pw.session, pw.mcuk, as_at)["accounts"]
    }
    assert (
        rows["2230"]["ledger_minor"]
        == figures["net_wages_payable_after_payment_minor"]
        == rows["2230"]["subledger_minor"]
    )
    assert journal_spec("G-J1")  # bar journal exists
    assert DEMO["pay_group"]
