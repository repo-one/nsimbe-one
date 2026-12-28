"""Day 7 bar G (payroll) at engine level: every expected value is read from scenario-G.yaml at run
time (nothing copied): the 36 per-employee values, the 12 totals, the 11 figures, every G-J1 line,
G-J2 on BOTH paths (isolated database: the run posts it; a database holding Day 4's L5 stand-in:
adopted, never re-posted), the exact-half and chaining cases and the scope warning.
"""

from decimal import ROUND_HALF_UP, Decimal

import bank_world
import gl_world
import payroll_world
import pytest
from payroll_world import DEMO, EXPECTED, G_INPUTS, RUN, journal_spec
from sqlalchemy import func, select

from app.engines import payroll
from app.engines.banking import matching
from app.engines.errors import DocumentError
from app.models import ChartOfAccount as Account
from app.models import (
    JournalHeader,
    JournalLine,
    LedgerEntry,
    PayrollComponent,
    PayrollRuleSet,
)

world_template = gl_world.world_template
pay_template = payroll_world.pay_template
pw = payroll_world.pw
ap_template = bank_world.ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

FIGURE_ENGINE_KEYS = {
    "paye_and_nic_payable_at_31_oct_minor": "paye_and_nic_payable_minor",
    "pension_payable_at_31_oct_minor": "pension_payable_minor",
    "net_wages_payable_after_payment_minor": "net_wages_payable_after_payment_minor",
}


def employee_number_to_id(session) -> dict[str, int]:
    from app.models import Employee

    return dict(session.execute(select(Employee.employee_number, Employee.id)).all())


def shaped_lines(session, journal_id: int) -> list[dict]:
    rows = session.execute(
        select(JournalLine, Account.code)
        .join(Account, Account.id == JournalLine.account_id)
        .where(JournalLine.journal_id == journal_id)
        .order_by(JournalLine.line_number)
    ).all()
    return [
        {
            "line": line.line_number,
            "account": code,
            "side": line.side,
            "txn_currency": line.currency_code,
            "txn_amount_minor": line.transaction_amount_minor,
            "rate": line.exchange_rate,
            "functional_amount_minor": line.functional_amount_minor,
            "dimensions": {
                key: value
                for key, value in (
                    ("project", line.project_id),
                    ("cost_centre", line.cost_centre_id),
                    ("counterparty_type", line.counterparty_type),
                    ("counterparty_code", line.counterparty_code),
                    ("bank_ref", line.bank_ref),
                )
                if value is not None
            },
        }
        for line, code in rows
    ]


def assert_lines_equal_yaml(actual: list[dict], spec: dict) -> None:
    assert len(actual) == len(spec["lines"])
    for got, want in zip(actual, spec["lines"], strict=True):
        wanted = {key: want[key] for key in got if key != "dimensions"}
        assert {key: got[key] for key in wanted} == wanted
        assert (
            got["dimensions"]
            == {key: value for key, value in want["dimensions"].items() if key == "bank_ref"}
            or got["dimensions"] == {}
        )
    debit = sum(item["functional_amount_minor"] for item in actual if item["side"] == "Dr")
    credit = sum(item["functional_amount_minor"] for item in actual if item["side"] == "Cr")
    assert {"dr_functional_minor": debit, "cr_functional_minor": credit} == spec["totals"]


# --- calculation: per employee, totals, rule set --------------------------------------------


def test_stored_rule_set_equals_the_yaml(pw):
    stored = pw.session.scalars(select(PayrollRuleSet)).one()
    rules = payroll.load_rule_set(pw.session, stored.id)
    yaml_rules = G_INPUTS["illustrative_rules"]
    assert stored.is_illustrative
    assert stored.scope_warning == G_INPUTS["scope_warning"]
    assert str(rules.hours_divisor) in yaml_rules["hourly_rate"]
    assert format(rules.overtime_multiplier, "f") in yaml_rules["overtime"]
    for name, key in (
        ("employee_pension", "employee_pension"),
        ("employer_pension", "employer_pension"),
        ("income_tax", "income_tax"),
        ("employee_nic", "employee_nic"),
        ("employer_nic", "employer_nic"),
    ):
        assert Decimal(getattr(rules, f"{name}_pct")) == Decimal(yaml_rules[key]["rate_pct"])
    for name in ("income_tax", "employee_nic", "employer_nic"):
        assert getattr(rules, f"{name}_threshold_minor") == yaml_rules[name]["threshold_minor"]


def test_run_inputs_equal_the_yaml(pw):
    run = payroll_world.new_run(pw)
    assert run.run_number == RUN["id"]
    assert run.pay_period_start.isoformat() == RUN["pay_period_start"]
    assert run.pay_period_end.isoformat() == RUN["pay_period_end"]
    assert run.pay_date.isoformat() == RUN["pay_date"]
    assert run.gl_date.isoformat() == RUN["gl_date"]
    assert [slip["employee_number"] for slip in payroll.payslips(pw.session, run.id)] == sorted(
        spec["id"] for spec in G_INPUTS["employees"]
    )


def test_every_per_employee_value_equals_the_yaml(pw):
    run = payroll_world.calculated_run(pw)
    numbers = employee_number_to_id(pw.session)
    checked = 0
    for employee, expected in EXPECTED["per_employee"].items():
        slip = payroll.payslip(pw.session, run.id, numbers[employee])
        assert set(slip["components"]) == set(expected)
        for key, value in expected.items():
            assert slip["components"][key] == value, f"{employee} {key}"
            checked += 1
    assert checked == 36


def test_every_total_equals_the_yaml(pw):
    run = payroll_world.calculated_run(pw)
    totals = payroll.run_totals(pw.session, run.id)
    assert totals == EXPECTED["totals"]
    assert len(totals) == 12
    # The run header columns carry the same totals.
    assert run.total_gross_minor == EXPECTED["totals"]["gross_pay_minor"]
    assert run.total_net_pay_minor == EXPECTED["totals"]["net_pay_minor"]
    assert run.total_employer_cost_minor == EXPECTED["totals"]["employer_cost_minor"]


def test_exact_half_and_chaining_cases(pw):
    """EMP-UK-0103: pension 5% of gross is an exact half (HALF_UP rounds up) and income tax uses
    the ROUNDED pension; the unrounded pension would give a different tax."""
    run = payroll_world.calculated_run(pw)
    employee = next(
        spec
        for spec in G_INPUTS["employees"]
        if spec["overtime_hours"] and not spec["allowance"]["monthly_minor"]
    )["id"]
    components = payroll.payslip(pw.session, run.id, employee_number_to_id(pw.session)[employee])[
        "components"
    ]
    rules = G_INPUTS["illustrative_rules"]
    gross = Decimal(components["gross_pay_minor"])
    exact_pension = gross * Decimal(rules["employee_pension"]["rate_pct"]) / 100
    assert exact_pension % 1 == Decimal("0.5")  # the exact-half case
    assert components["employee_pension_minor"] == int(exact_pension.quantize(1, ROUND_HALF_UP))
    threshold = rules["income_tax"]["threshold_minor"]
    pct = Decimal(rules["income_tax"]["rate_pct"]) / 100
    tax_from_rounded = ((gross - components["employee_pension_minor"] - threshold) * pct).quantize(
        1, ROUND_HALF_UP
    )
    tax_from_unrounded = ((gross - exact_pension - threshold) * pct).quantize(1, ROUND_HALF_UP)
    assert components["income_tax_minor"] == tax_from_rounded
    assert tax_from_rounded != tax_from_unrounded  # chaining matters
    assert components["income_tax_minor"] == EXPECTED["per_employee"][employee]["income_tax_minor"]


def test_scope_warning_is_returned_verbatim(pw):
    run = payroll_world.calculated_run(pw)
    view = payroll.run_view(pw.session, run.id)
    assert view["scope_warning"] == G_INPUTS["scope_warning"]
    assert view["rule_set"]["scope_warning"] == G_INPUTS["scope_warning"]
    assert all(slip["scope_warning"] == G_INPUTS["scope_warning"] for slip in view["payslips"])
    one = payroll.payslip(pw.session, run.id, view["payslips"][0]["employee_id"])
    assert one["scope_warning"] == G_INPUTS["scope_warning"]


# --- G-J1 ------------------------------------------------------------------------------------


def test_g_j1_preview_and_posting(pw):
    run = payroll_world.submitted_run(pw)
    spec = journal_spec("G-J1")
    preview = payroll.prepare_payroll_journal(pw.session, run.id)
    assert preview["gl_date"] == spec["gl_date"]
    for got, want in zip(preview["lines"], spec["lines"], strict=True):
        assert got == {key: want[key] for key in got}
    assert preview["totals"] == spec["totals"]

    payroll.approve_run(pw.session, pw.approver, run.id)
    journal = pw.session.get(JournalHeader, run.journal_id)
    assert journal.status == spec["status"].lower()
    assert journal.gl_date.isoformat() == spec["gl_date"]
    assert journal.source == "payroll"
    assert journal.journal_number.startswith("PY-")
    assert journal.prepared_by_user_id == pw.preparer
    assert journal.approved_by_user_id == pw.approver != journal.prepared_by_user_id
    assert journal.posted_by_user_id == pw.approver
    assert run.status == "approved"
    assert run.approved_by_user_id == pw.approver
    actual = shaped_lines(pw.session, journal.id)
    assert_lines_equal_yaml(actual, spec)
    assert all(item["dimensions"] == {} for item in actual)  # no project, no counterparty
    entries = pw.session.scalars(
        select(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
    ).all()
    assert len(entries) == len(spec["lines"])
    assert all(
        entry.project_id is None and entry.counterparty_type is None and entry.bank_ref is None
        for entry in entries
    )


def test_approver_must_differ_from_preparer(pw):
    run = payroll_world.submitted_run(pw)
    with pytest.raises(DocumentError) as raised:
        payroll.approve_run(pw.session, pw.preparer, run.id)
    assert (raised.value.code, raised.value.http_status) == ("segregation_of_duties", 403)
    assert run.status == "pending_approval"
    assert run.journal_id is None


def test_every_figure_equals_the_yaml_after_g_j2_is_posted(pw):
    payroll_world.post_loan_opening(pw)
    run = payroll_world.approved_run(pw)
    figures = payroll.run_figures(pw.session, run.id)
    expected = EXPECTED["figures"]
    assert len(expected) == 11
    # Before net pay: 2230 still holds net pay; after posting G-J2 it is the figure of the YAML.
    assert figures["net_wages_payable_after_payment_minor"] == EXPECTED["totals"]["net_pay_minor"]
    payroll.pay_run(pw.session, pw.approver, run.id)
    figures = payroll.run_figures(pw.session, run.id)
    for key, value in expected.items():
        assert figures[FIGURE_ENGINE_KEYS.get(key, key)] == value, key


# --- G-J2, isolated path: the run posts it ---------------------------------------------------


def test_run_posts_g_j2_when_there_is_no_stand_in(pw):
    run = payroll_world.approved_run(pw)
    assert payroll.net_pay_candidates(pw.session, run.id) == []
    spec = journal_spec("G-J2")
    preview = payroll.run_view(pw.session, run.id)["net_pay_preview"]
    for got, want in zip(preview["lines"], spec["lines"], strict=True):
        assert got == {**{key: want[key] for key in got}, "dimensions": {}}

    payroll.pay_run(pw.session, pw.approver, run.id)
    assert run.status == "paid"
    assert run.net_pay_mode == "posted"
    journal = pw.session.get(JournalHeader, run.net_pay_journal_id)
    assert journal.source == "payroll"
    assert journal.status == "posted"
    assert journal.gl_date.isoformat() == spec["gl_date"]
    lines = shaped_lines(pw.session, journal.id)
    expected_without_ref = {
        **spec,
        "lines": [{**line, "dimensions": {}} for line in spec["lines"]],
    }
    assert_lines_equal_yaml(lines, expected_without_ref)
    # bank_ref comes only from a bank match: absent before matching (the YAML carries it for L5).
    bank_ref = next(
        line["dimensions"]["bank_ref"] for line in spec["lines"] if "bank_ref" in line["dimensions"]
    )
    assert bank_ref and all("bank_ref" not in line["dimensions"] for line in lines)
    assert (
        pw.session.scalar(
            select(func.count(LedgerEntry.id)).where(
                LedgerEntry.journal_id == journal.id, LedgerEntry.bank_ref.is_not(None)
            )
        )
        == 0
    )
    assert net_pay_journal_count(pw.session, pw.mcuk, run) == 1


def net_pay_journal_count(session, company_id: int, run) -> int:
    """Posted journals of the company with a Dr 2230 line of the run's net pay."""
    return session.scalar(
        select(func.count(func.distinct(JournalHeader.id)))
        .join(JournalLine, JournalLine.journal_id == JournalHeader.id)
        .join(Account, Account.id == JournalLine.account_id)
        .where(
            JournalHeader.company_id == company_id,
            JournalHeader.status == "posted",
            Account.code == journal_spec("G-J2")["lines"][0]["account"],
            JournalLine.side == "Dr",
            JournalLine.transaction_amount_minor == run.total_net_pay_minor,
        )
    )


# --- G-J2, stand-in path: Day 4's L5 is adopted, never re-posted -------------------------------


def test_stand_in_l5_is_adopted_and_never_reposted(recon):
    pw = payroll_world.pay_world_from(recon.session)
    session = pw.session
    l5_entry_id = recon.labels["L5"]
    l5_journal_id = session.get(LedgerEntry, l5_entry_id).journal_id
    run = payroll_world.approved_run(pw)  # G-J1 posts on top of Day 4's ledger
    spec = journal_spec("G-J2")

    assert net_pay_journal_count(session, pw.mcuk, run) == 1  # L5, before
    candidates = payroll.net_pay_candidates(session, run.id)
    assert [row["journal_id"] for row in candidates] == [l5_journal_id]
    assert candidates[0]["adoptable"] and candidates[0]["differences"] == []
    assert payroll.run_view(session, run.id)["allowed_actions"] == ["adopt_net_pay"]
    journals_before = session.scalar(select(func.count(JournalHeader.id)))

    # The engine REFUSES to post a second net pay journal.
    with pytest.raises(DocumentError) as raised:
        payroll.pay_run(session, pw.approver, run.id)
    assert (raised.value.code, raised.value.http_status) == ("net_pay_journal_exists", 409)
    assert session.scalar(select(func.count(JournalHeader.id))) == journals_before
    assert run.status == "approved" and run.net_pay_journal_id is None

    payroll.adopt_net_pay_journal(session, pw.approver, run.id, l5_journal_id)
    assert run.status == "paid"
    assert run.net_pay_mode == "adopted"
    assert run.net_pay_journal_id == l5_journal_id
    assert run.adopted_by_user_id == pw.approver
    assert session.scalar(select(func.count(JournalHeader.id))) == journals_before  # no posting
    assert net_pay_journal_count(session, pw.mcuk, run) == 1  # L5, after

    # L5's lines equal G-J2 line by line, including bank_ref from Day 4's match.
    lines = shaped_lines(session, l5_journal_id)
    assert_lines_equal_yaml(
        lines, {**spec, "lines": [{**line, "dimensions": {}} for line in spec["lines"]]}
    )
    bank_ref = matching.resolve_bank_refs(session, [l5_entry_id])
    wanted = {
        line["dimensions"]["bank_ref"] for line in spec["lines"] if "bank_ref" in line["dimensions"]
    }
    assert set(bank_ref.values()) == wanted
    figures = payroll.run_figures(session, run.id)
    assert (
        figures["net_wages_payable_after_payment_minor"]
        == EXPECTED["figures"]["net_wages_payable_after_payment_minor"]
    )
    # Run totals and the full G figures hold on the Day 4 ledger too.
    for key, value in EXPECTED["figures"].items():
        assert figures[FIGURE_ENGINE_KEYS.get(key, key)] == value, key


def test_components_are_stored_with_the_yaml_key_names(pw):
    run = payroll_world.calculated_run(pw)
    keys = set(
        pw.session.scalars(
            select(PayrollComponent.component).where(PayrollComponent.run_id == run.id)
        )
    )
    assert keys == set(next(iter(EXPECTED["per_employee"].values())))
    assert DEMO["pay_group"]
