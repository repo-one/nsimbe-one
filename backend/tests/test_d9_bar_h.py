"""BAR ACCEPTANCE (Day 9, scenario H: the close, rows C0-C9), engine level.

The isolated close world (`close_world.close_before_template`: H's `before_attempt_1` state with
the EUR statement of BA-UK-EUR-01 imported through Day 4's import route) is walked through the whole
close sequence by the engine (`engines/close/period_close.py`) and the app's existing routes:
attempt 1, E-J1 approved, H-J5 cleared, attempt 2, then the statements and the audit trail. Every
expected figure, control text, account, identifier and date comes from the frozen bar YAML at run
time (docs/financial-rules/bar/scenario-{H,E,D,day5-eur-2m-contract}.yaml); this file holds no
figure. The tests run in file order against ONE module-scoped world (each step is the state the
next one needs).

- C0 starting state, C1 control register, C2 attempt 1 (blocked), C3 E-J1, C4 H-J5, C5 attempt 2
- C6 after the close: the second close is asserted here; the refusal of every journal-producing
  route, the raw ledger insert and November are in test_close_after.py (closed world)
- C7 statements after the close (through Day 8's engines and its YAML label -> line code map)
- C8 the two close rows of `expected.figures` from the attempt history, C9 the audit trail
"""

import json

import api_factories
import bar_journeys
import close_world
import h_world
import pytest
import test_d8_bar_h as d8
from bar_journeys import D, E, H, api, journals_of
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.engines.audit.log import entity_trail
from app.engines.close import period_close
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    BankStatement,
    ControlRegister,
    ControlTest,
    FinancialPeriod,
    FxRevaluation,
    JournalHeader,
    LedgerEntry,
    PeriodCloseAttempt,
    PeriodCloseSignoff,
    SuspenseItem,
)

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
close_before_template = close_world.close_before_template

EXPECTED = H["expected"]
INPUTS = H["inputs"]
CONTROLS = INPUTS["close_controls"]
SEQUENCE = INPUTS["close_sequence"]
ATTEMPTS = EXPECTED["close_attempts"]
TB = EXPECTED["closing_trial_balance"]
CLOSING = {row["account"]: row for row in TB["rows"]}
E_J1 = journals_of(E)["E-J1"]
D_J2 = journals_of(D)["D-J2"]
H_J5 = h_world.H_JOURNALS["H-J5"]
CODES = [control["id"] for control in CONTROLS]
BANK_ADJUSTMENT_APPROVER = "richard.ashworth"  # approves the Day 4 adjustment that creates the item
ATTEMPT_1, ATTEMPT_2 = ATTEMPTS["attempt_1"], ATTEMPTS["attempt_2"]
BEFORE_N = len(SEQUENCE["before_attempt_1"]["posted"])
AFTER_N = (
    BEFORE_N
    + len(SEQUENCE["before_attempt_1"]["proposed_not_posted"])
    + len(SEQUENCE["before_attempt_1"]["not_yet_created"])
)
CLOSED = ATTEMPT_2["period_status"].lower()
ACCOUNT = {
    cid: close_world.control_account(cid)
    for cid in CODES
    if cid in ("CC2", "CC3", "CC4", "CC5", "CC8")
}


class World(d8.World):
    """Day 8's world (env, ctx, company, db) plus the October period id."""

    def __init__(self, template, directory):
        super().__init__(template, directory)
        self.p01 = close_world.october_period_id(self.ctx)

    def refresh(self) -> None:
        self.db.commit()
        self.db.expire_all()

    def user(self, name: str) -> int:
        return self.env.user_ids[name]

    def period(self) -> FinancialPeriod:
        self.refresh()
        return self.db.get(FinancialPeriod, self.p01)

    def count(self, model) -> int:
        self.refresh()
        return self.db.scalar(select(func.count()).select_from(model))


@pytest.fixture(scope="module")
def cw(close_before_template, tmp_path_factory):
    world = World(close_before_template, tmp_path_factory.mktemp("close_world_env"))
    yield world
    world.close()


def signed_closing(code: str) -> int:
    """The YAML closing trial balance balance of an account, debit positive."""
    row = CLOSING.get(code)
    return 0 if row is None else row["dr_minor"] - row["cr_minor"]


def effect_of(spec: dict, code: str) -> int:
    """What a YAML journal does to an account (functional, debit positive)."""
    return sum(
        line["functional_amount_minor"] * (1 if line["side"] == "Dr" else -1)
        for line in spec["lines"]
        if line["account"] == code
    )


def by_code(attempt) -> dict:
    return {result.code: result for result in attempt.results}


def audit_rows(world: World, action: str, entity_id) -> list[AuditLog]:
    world.refresh()
    return list(
        world.db.scalars(
            select(AuditLog)
            .where(AuditLog.action == action, AuditLog.entity_id == str(entity_id))
            .order_by(AuditLog.id)
        )
    )


# --- C0: the starting state -------------------------------------------------------------------


def test_c0_the_yaml_describes_the_state_the_world_must_reproduce():
    assert BEFORE_N == len(set(SEQUENCE["before_attempt_1"]["posted"]))
    assert SEQUENCE["before_attempt_1"]["proposed_not_posted"] == ["E-J1"]
    assert SEQUENCE["before_attempt_1"]["not_yet_created"] == ["H-J5"]


def test_c0_the_posted_october_journals_are_exactly_the_yaml_set(cw):
    posted = h_world.october_journals(cw.ctx)
    assert len(posted) == BEFORE_N
    mapping = h_world.journal_map(cw.ctx, SEQUENCE["before_attempt_1"]["posted"])
    assert sorted(mapping) == sorted(SEQUENCE["before_attempt_1"]["posted"])
    assert set(mapping.values()) == {journal["id"] for journal in posted}
    by_id = {journal["id"]: journal for journal in posted}
    for bar_id, app_id in mapping.items():
        d8.assert_lines_equal(cw, by_id[app_id], h_world.spec_of(bar_id))


def test_c0_e_j1_is_proposed_and_not_posted(cw):
    cw.refresh()
    revaluation = cw.db.scalars(
        select(FxRevaluation).where(FxRevaluation.company_id == cw.company)
    ).one()
    journal = cw.db.get(JournalHeader, revaluation.journal_id)
    assert revaluation.status == E_J1["status"].lower() == "proposed"
    assert journal.status == "pending_approval"
    assert revaluation.revaluation_date.isoformat() == E_J1["gl_date"]
    entries = cw.db.scalar(
        select(func.count()).select_from(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
    )
    assert entries == 0


def test_c0_h_j5_does_not_exist_and_the_suspense_item_is_open(cw):
    cw.refresh()
    clearances = cw.db.scalar(
        select(func.count())
        .select_from(JournalHeader)
        .where(JournalHeader.source == "suspense_clearance")
    )
    assert clearances == 0
    (item,) = cw.db.scalars(select(SuspenseItem).where(SuspenseItem.company_id == cw.company))
    assert item.status == "open"
    wanted = next(line for line in D_J2["lines"] if line["account"] == H_J5["lines"][0]["account"])
    assert item.amount_minor == wanted["functional_amount_minor"]


def test_c0_p01_is_open_and_the_eur_statement_is_imported(cw):
    period = cw.period()
    assert period.status == "open" and period.closed_at is None
    assert period.start_date.isoformat() == INPUTS["period"]["start"]
    assert period.end_date.isoformat() == INPUTS["period"]["end"]
    statement = cw.db.scalars(
        select(BankStatement).where(
            BankStatement.statement_reference == close_world.STATEMENT_REFERENCE
        )
    ).one()
    assert statement.closing_balance_minor == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert statement.period_end.isoformat() == INPUTS["eur_bank_statement_date"]
    assert cw.count(PeriodCloseAttempt) == 0


# --- C1: the control register -----------------------------------------------------------------


def test_c1_the_register_is_exactly_the_yaml_close_controls(cw):
    cw.refresh()
    rows = list(
        cw.db.scalars(
            select(ControlRegister)
            .where(ControlRegister.company_id == cw.company, ControlRegister.category == "close")
            .order_by(ControlRegister.sort_order, ControlRegister.id)
        )
    )
    assert [row.code for row in rows] == CODES == [f"CC{n}" for n in range(1, 10)]
    for row, want in zip(rows, CONTROLS, strict=True):
        assert row.code == want["id"]
        assert row.name == want["control"], want["id"]
        assert row.pass_condition == want["pass_condition"], want["id"]
        assert row.control_type == "automated" and row.is_active and row.evaluator
        assert row.owner_role_code and row.due_working_day


def test_c1_nothing_else_gates_the_close(cw):
    gates = period_close.close_controls(cw.db, cw.company)
    assert [control.code for control in gates] == CODES
    cw.refresh()
    others = list(
        cw.db.scalars(
            select(ControlRegister).where(
                ControlRegister.company_id == cw.company, ControlRegister.category != "close"
            )
        )
    )
    assert others, "the manual key controls exist"
    for control in others:
        assert control.category == "key" and control.control_type == "manual"
        assert control.evaluator is None and "ynthetic" in control.description
    evaluation = period_close.evaluate_period_close(cw.db, cw.company, cw.p01)
    assert [result.code for result in evaluation.results] == CODES


def test_c1_the_register_has_a_bank_binding_where_the_yaml_names_one(cw):
    by_name = {
        c.code: json.loads(c.parameters) for c in period_close.close_controls(cw.db, cw.company)
    }
    assert by_name["CC3"]["bank_account"] == INPUTS["eur_bank_statement_account"]
    assert by_name["CC2"]["bank_account"]
    for cid in ("CC4", "CC5", "CC8"):
        assert by_name[cid]["account"] == ACCOUNT[cid], cid
    assert ACCOUNT["CC8"] == H_J5["lines"][0]["account"]


# --- C2: close attempt 1 ----------------------------------------------------------------------


def test_c2_the_dry_run_stores_nothing(cw):
    before = (
        cw.count(PeriodCloseAttempt),
        cw.count(ControlTest),
        cw.count(AuditLog),
        cw.count(PeriodCloseSignoff),
    )
    evaluation = period_close.evaluate_period_close(cw.db, cw.company, cw.p01)
    assert not evaluation.passed
    assert evaluation.failing_controls == ATTEMPTS["attempt_1"]["failing_controls"]
    after = (
        cw.count(PeriodCloseAttempt),
        cw.count(ControlTest),
        cw.count(AuditLog),
        cw.count(PeriodCloseSignoff),
    )
    assert before == after
    assert cw.period().status == "open"


def test_c2_attempt_1_is_blocked_by_exactly_the_yaml_failing_controls(cw):
    want = ATTEMPTS["attempt_1"]
    attempt = close_world.attempt_close(cw.ctx, cw.db)
    cw.attempt_1 = attempt
    assert attempt.attempt_number == 1
    assert attempt.result == want["result"]
    assert attempt.failing_controls == want["failing_controls"]
    failed = [result.code for result in attempt.results if not result.passed]
    assert failed == want["failing_controls"] and set(failed) == set(want["failing_controls"])
    assert [result.code for result in attempt.results] == CODES
    passed = {result.code for result in attempt.results if result.passed}
    assert passed == set(CODES) - set(want["failing_controls"]) and len(passed) == 7
    assert cw.period().status == "open" and cw.period().closed_at is None
    assert attempt.signoff is None and cw.count(PeriodCloseSignoff) == 0


def test_c2_attempt_1_measured_values_come_from_the_yaml(cw):
    results = by_code(cw.attempt_1)
    suspense_account = H_J5["lines"][0]["account"]
    d_j2_suspense = next(line for line in D_J2["lines"] if line["account"] == suspense_account)
    assert results["CC8"].measured == {
        "account": suspense_account,
        "balance_minor": -d_j2_suspense["functional_amount_minor"],
    }
    revaluation = cw.db.scalars(
        select(FxRevaluation).where(FxRevaluation.company_id == cw.company)
    ).one()
    assert results["CC6"].measured["revaluation_number"] == revaluation.revaluation_number
    assert results["CC6"].measured["status"] == E_J1["status"].lower()
    assert results["CC6"].measured["journal_number"]
    cc3 = results["CC3"].measured
    assert cc3["bank_account"] == INPUTS["eur_bank_statement_account"]
    assert cc3["ledger_txn_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert cc3["statement_closing_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert cc3["statement_date"] == INPUTS["eur_bank_statement_date"] and cc3["statement_reference"]
    for code in ("CC4", "CC5"):
        account = ACCOUNT[code]
        want = signed_closing(account) - effect_of(E_J1, account)
        measured = results[code].measured
        assert measured["account"] == account
        assert measured["control_balance_minor"] == want, code
        assert measured["subledger_balance_minor"] == want, code
        assert measured["difference_minor"] == 0, code
    cc9 = results["CC9"].measured
    assert cc9["total_debit_minor"] == cc9["total_credit_minor"] > 0
    cc2 = results["CC2"].measured
    assert cc2["reconciled_ledger_minor"] == cc2["ledger_minor"] == signed_closing(ACCOUNT["CC2"])
    assert cc2["unreconciled_difference_minor"] == 0 and cc2["session_status"] == "closed"
    assert results["CC1"].measured["unbalanced_count"] == 0
    assert results["CC1"].measured["journals_checked"] == BEFORE_N
    assert results["CC7"].measured["runs"], "G-J1's payroll run is evaluated"
    for result in cw.attempt_1.results:
        assert result.message


def test_c2_the_attempt_and_its_nine_results_are_stored_and_audited(cw):
    cw.refresh()
    attempt = cw.attempt_1
    row = cw.db.get(PeriodCloseAttempt, attempt.id)
    assert row.result == ATTEMPT_1["result"]
    assert json.loads(row.failing_controls) == ATTEMPT_1["failing_controls"]
    assert row.attempted_by == cw.user(close_world.CLOSER) and row.period_id == cw.p01
    tests = list(
        cw.db.execute(
            select(ControlTest, ControlRegister)
            .join(ControlRegister, ControlRegister.id == ControlTest.control_id)
            .where(ControlTest.close_attempt_id == row.id)
            .order_by(ControlRegister.sort_order)
        )
    )
    assert [control.code for _, control in tests] == CODES
    for (test, _control), result in zip(tests, attempt.results, strict=True):
        assert test.kind == "automated" and test.status == "recorded"
        assert test.result == ("pass" if result.passed else "fail") and test.period_id == cw.p01
        assert json.loads(test.measured) == result.measured and test.tested_by == row.attempted_by
    (event,) = audit_rows(cw, "period_close.attempted", cw.p01)
    detail = json.loads(event.detail_json)
    assert event.actor_user_id == row.attempted_by and event.company_id == cw.company
    assert detail["failing_controls"] == ATTEMPT_1["failing_controls"]
    assert detail["result"] == ATTEMPT_1["result"]
    assert detail["attempt_number"] == 1 and detail["attempt_id"] == row.id
    recorded = list(
        cw.db.scalars(select(AuditLog).where(AuditLog.action == "control_test.recorded"))
    )
    assert len(recorded) == 9
    assert {json.loads(r.detail_json)["attempt_id"] for r in recorded} == {row.id}


# --- C3: E-J1 resolved ------------------------------------------------------------------------


def test_c3_the_preparer_is_refused_and_a_different_user_approves_e_j1(cw):
    close_world.approve_e_j1(cw.ctx)  # asserts the preparer's 403 on the way
    refusal = cw.ctx["e_j1_refusal"]["detail"]
    assert refusal["code"] == "segregation_of_duties"
    cw.refresh()
    revaluation = cw.db.scalars(
        select(FxRevaluation).where(FxRevaluation.company_id == cw.company)
    ).one()
    assert revaluation.status == "posted"
    assert revaluation.approved_by_user_id == cw.user(close_world.E_J1_APPROVER)
    assert revaluation.prepared_by_user_id == cw.user(close_world.E_J1_PREPARER)
    assert revaluation.approved_by_user_id != revaluation.prepared_by_user_id


def test_c3_e_j1_is_posted_unchanged_line_by_line(cw):
    mapping = h_world.journal_map(cw.ctx, ["E-J1"])
    journal = api(cw.ctx, d8.APPROVER, "GET", f"/journals/{mapping['E-J1']}")
    d8.assert_lines_equal(cw, journal, E_J1)
    assert journal["source"] == "fx_revaluation"
    assert journal["prepared_by"]["id"] == cw.user(close_world.E_J1_PREPARER)
    assert journal["approved_by"]["id"] == cw.user(close_world.E_J1_APPROVER)


# --- C4: H-J5 ---------------------------------------------------------------------------------


def test_c4_h_j5_is_prepared_approved_and_posted_through_the_suspense_clearance(cw):
    close_world.post_h_j5(cw.ctx, cw.db)  # asserts the preparer's refusals on the way
    # the API refuses the FM preparer (403: the role cannot approve); the engine refuses on SoD
    assert cw.ctx["h_j5_refusal"]["detail"]["code"] in ("forbidden", "segregation_of_duties")
    engine_refusal = cw.ctx["h_j5_engine_refusal"]
    assert engine_refusal.code == "segregation_of_duties" and engine_refusal.http_status == 403
    journal = cw.ctx["h_j5"]
    assert journal["source"] == "suspense_clearance" and journal["status"] == "posted"
    assert journal["prepared_by"]["id"] == cw.user(close_world.H_J5_PREPARER)
    assert journal["approved_by"]["id"] == cw.user(close_world.H_J5_APPROVER)
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]
    # Dr 2900 / Cr 1210, GBP, rate, functional amounts and GL date equal the YAML lines; the
    # bank_ref BT-1004 on both lines is the recorded known difference B8-L-1 (assert_lines_equal)
    d8.assert_lines_equal(cw, journal, H_J5)
    sides = [(ln["account"]["code"], ln["side"]) for ln in journal["lines"]]
    assert sides == [(ln["account"], ln["side"]) for ln in H_J5["lines"]]
    assert journal["gl_date"] == H_J5["gl_date"]


def test_c4_the_suspense_item_is_cleared_and_2900_is_zero(cw):
    cw.refresh()
    (item,) = cw.db.scalars(select(SuspenseItem).where(SuspenseItem.company_id == cw.company))
    assert item.status == "cleared"
    assert item.clearing_gl_date.isoformat() == H_J5["gl_date"]
    assert item.clearance_prepared_by_user_id != item.clearance_approved_by_user_id
    mapping = h_world.journal_map(cw.ctx, ["H-J5"])
    assert item.clearing_journal_id == mapping["H-J5"]
    assert signed_closing(H_J5["lines"][0]["account"]) == 0


# --- C5: close attempt 2 ----------------------------------------------------------------------


def test_c5_attempt_2_passes_and_closes_p01(cw):
    want = ATTEMPTS["attempt_2"]
    attempt = close_world.attempt_close(cw.ctx, cw.db)
    cw.attempt_2 = attempt
    assert attempt.attempt_number == 2
    assert attempt.result == want["result"]
    assert attempt.failing_controls == []
    assert [result.code for result in attempt.results] == CODES
    assert all(result.passed for result in attempt.results) and len(attempt.results) == 9
    assert attempt.period_status == want["period_status"].lower()
    period = cw.period()
    assert period.status == CLOSED
    assert period.closed_at is not None


def test_c5_the_sign_off_records_who_and_when(cw):
    cw.refresh()
    signoffs = list(
        cw.db.scalars(select(PeriodCloseSignoff).where(PeriodCloseSignoff.period_id == cw.p01))
    )
    assert len(signoffs) == 1
    (signoff,) = signoffs
    assert signoff.action == "closed" and signoff.close_attempt_id == cw.attempt_2.id
    assert signoff.by_user_id == cw.user(close_world.CLOSER) and signoff.at is not None
    assert signoff.company_id == cw.company
    assert cw.period().closed_at == signoff.at


def test_c5_attempt_2_measured_values_come_from_the_yaml(cw):
    results = by_code(cw.attempt_2)
    cc2 = results["CC2"].measured
    assert cc2["reconciled_ledger_minor"] == signed_closing(ACCOUNT["CC2"])
    assert cc2["unreconciled_difference_minor"] == 0
    cc3 = results["CC3"].measured
    assert cc3["ledger_txn_minor"] == cc3["statement_closing_minor"]
    assert cc3["ledger_txn_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert results["CC4"].measured["control_balance_minor"] == signed_closing(ACCOUNT["CC4"])
    assert results["CC4"].measured["difference_minor"] == 0
    assert results["CC5"].measured["control_balance_minor"] == signed_closing(ACCOUNT["CC5"])
    assert results["CC5"].measured["difference_minor"] == 0
    assert results["CC6"].measured["status"] == "posted"
    assert results["CC6"].measured["journal_status"] == "posted"
    assert results["CC8"].measured["balance_minor"] == 0
    cc9 = results["CC9"].measured
    assert cc9["total_debit_minor"] == cc9["total_credit_minor"]
    assert cc9["total_debit_minor"] == TB["totals"]["dr_minor"]
    assert cc9["total_credit_minor"] == TB["totals"]["cr_minor"]
    assert results["CC1"].measured["journals_checked"] == AFTER_N


def test_c5_the_close_posted_nothing(cw):
    cw.refresh()
    posted = h_world.october_journals(cw.ctx)
    assert len(posted) == AFTER_N


# --- C6 (engine level, no extra state) --------------------------------------------------------


def test_c6_a_second_close_is_refused_with_period_already_closed(cw):
    attempts = cw.count(PeriodCloseAttempt)
    with pytest.raises(DocumentError) as refused:
        period_close.attempt_close(cw.db, cw.user(close_world.CLOSER), cw.company, cw.p01)
    assert refused.value.code == "period_already_closed" and refused.value.http_status == 409
    cw.db.rollback()
    assert cw.count(PeriodCloseAttempt) == attempts
    assert cw.period().status == CLOSED


# --- C7: statements after the close -----------------------------------------------------------


def test_c7_the_trial_balance_after_the_close_equals_the_yaml(cw):
    result = d8.generate_trial_balance_columns(cw.db, cw.company, d8.START, d8.END)
    nonzero = {code: v for code, v in d8.tb_rows(result).items() if v != (0, 0)}
    assert nonzero == {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in TB["rows"]}
    assert len(nonzero) == 29
    assert result.closing_debit_total_minor == TB["totals"]["dr_minor"]
    assert result.closing_credit_total_minor == TB["totals"]["cr_minor"]
    shown = d8.tb_rows(
        d8.generate_trial_balance_columns(cw.db, cw.company, d8.START, d8.END, include_zero=True)
    )
    for code in TB["zero_balance_accounts"]:
        assert shown[code] == (0, 0), code
    assert result.integrity.ok, result.integrity


def test_c7_the_profit_and_loss_has_15_lines_equal_to_the_yaml(cw):
    result = d8.pl(cw)
    got = [(line.code, line.amount_minor) for line in result.lines]
    assert got == d8.yaml_lines(EXPECTED["profit_and_loss"], d8.PL_CODES)
    assert len(got) == 15 and result.integrity.ok


def test_c7_the_balance_sheet_has_20_lines_and_the_retention_note(cw):
    result = d8.bs(cw)
    got = [(line.code, line.amount_minor) for line in result.lines]
    assert got == d8.yaml_lines(EXPECTED["balance_sheet"], d8.BS_CODES)
    assert len(got) == 20 and result.integrity.ok
    note = result.notes["retention_due_after_more_than_one_year_minor"]
    assert note == d8.yaml_retention_note()


def test_c7_the_cash_flow_has_20_lines_equal_to_the_yaml(cw):
    result = d8.cf(cw)
    got = [(line.code, line.amount_minor) for line in result.lines]
    assert got == d8.yaml_lines(EXPECTED["cash_flow"], d8.CF_CODES)
    assert len(got) == 20 and result.integrity.ok


def test_c7_the_nine_numeric_figures_are_read_from_the_statements(cw):
    sources = d8.figure_sources(cw)
    numeric = [f for f in EXPECTED["figures"] if f["minor"] is not None]
    assert len(numeric) == len(sources) == 9
    for figure in numeric:
        values = sources[figure["figure"]]
        assert values == [figure["minor"]] * len(values), figure["figure"]


def test_c7_the_statements_agree_with_the_ledger_after_the_close(cw):
    d8.assert_ledger_agreement(cw)


# --- C8: the two close rows of `expected.figures` ---------------------------------------------


def test_c8_the_close_rows_read_from_the_attempt_history(cw):
    history = period_close.close_history(cw.db, cw.company, cw.p01)
    assert [a.attempt.attempt_number for a in history.attempts] == [1, 2]
    first, second = history.attempts
    period_status = cw.period().status.capitalize()
    rows = {f["figure"]: f["value"] for f in EXPECTED["figures"] if f["minor"] is None}
    assert rows["Close attempt 1"] == f"{first.attempt.result.capitalize()} by " + " and ".join(
        first.failing_controls
    )
    assert (
        rows["Close attempt 2"] == f"{second.attempt.result.capitalize()}; period {period_status}"
    )
    assert [r.code for r in first.results if not r.passed] == first.failing_controls
    assert all(r.passed for r in second.results) and len(second.results) == 9
    assert [s.action for s in history.signoffs] == ["closed"]
    assert history.signoffs[0].close_attempt_id == second.attempt.id


# --- C9: the trail ----------------------------------------------------------------------------


def username(world: World, user_id: int) -> str:
    return next(name for name, uid in world.env.user_ids.items() if uid == user_id)


def test_c9_the_trail_of_p01_lists_the_close_events_in_order_with_actors(cw):
    cw.refresh()
    trail = entity_trail(cw.db, "financial_period", cw.p01)
    assert [row.action for row in trail] == [
        "period_close.attempted",
        "period_close.attempted",
        "period.closed",
    ]
    assert [username(cw, row.actor_user_id) for row in trail] == [close_world.CLOSER] * 3
    first, second, closed = (json.loads(row.detail_json) for row in trail)
    assert first["failing_controls"] == ATTEMPTS["attempt_1"]["failing_controls"]
    assert second["failing_controls"] == [] and second["result"] == ATTEMPT_2["result"]
    assert closed["attempt_id"] == second["attempt_id"]


def test_c9_the_whole_story_is_in_order_across_the_entities(cw):
    cw.refresh()
    revaluation = cw.db.scalars(
        select(FxRevaluation).where(FxRevaluation.company_id == cw.company)
    ).one()
    (item,) = cw.db.scalars(select(SuspenseItem).where(SuspenseItem.company_id == cw.company))
    rows = [
        *entity_trail(cw.db, "financial_period", cw.p01),
        *entity_trail(cw.db, "fx_revaluation", revaluation.id),
        *entity_trail(cw.db, "suspense_item", item.id),
    ]
    rows.sort(key=lambda row: row.id)
    story = [(row.action, username(cw, row.actor_user_id)) for row in rows]
    # the WHOLE story of the close, in order, with actors; the suspense item arises in the Day 4
    # adjustments (approved by the FC) and E-J1 is prepared before attempt 1
    wanted = [
        ("suspense_item.created", BANK_ADJUSTMENT_APPROVER),
        ("fx_revaluation.prepared", close_world.E_J1_PREPARER),
        ("period_close.attempted", close_world.CLOSER),  # attempt 1
        ("fx_revaluation.approved", close_world.E_J1_APPROVER),
        ("fx_revaluation.posted", close_world.E_J1_APPROVER),
        ("suspense_item.prepared", close_world.H_J5_PREPARER),
        ("suspense_item.approved", close_world.H_J5_APPROVER),
        ("suspense_item.cleared", close_world.H_J5_APPROVER),
        ("period_close.attempted", close_world.CLOSER),  # attempt 2
        ("period.closed", close_world.CLOSER),  # the close sign-off
    ]
    assert story == wanted
    position = {step: i for i, step in enumerate(story)}
    prepared = position[("fx_revaluation.prepared", close_world.E_J1_PREPARER)]
    first_attempt = story.index(("period_close.attempted", close_world.CLOSER))
    assert prepared < first_attempt, "E-J1 was prepared before attempt 1"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET action = 'tampered' WHERE id = (SELECT MAX(id) FROM audit_logs)",
        "DELETE FROM audit_logs WHERE id = (SELECT MAX(id) FROM audit_logs)",
    ],
)
def test_c9_audit_rows_cannot_be_updated_or_deleted(cw, statement):
    count = cw.count(AuditLog)
    with pytest.raises(DBAPIError) as refused:
        cw.db.execute(text(statement))
    cw.db.rollback()
    assert "insert-only" in str(refused.value)
    assert cw.count(AuditLog) == count


def test_c9_attempts_and_signoffs_and_automated_results_are_insert_only(cw):
    for table in ("period_close_attempts", "period_close_signoffs", "control_tests"):
        for statement in (f"DELETE FROM {table}",):
            with pytest.raises(DBAPIError):
                cw.db.execute(text(statement))
            cw.db.rollback()
    with pytest.raises(DBAPIError):
        cw.db.execute(text("UPDATE period_close_attempts SET result = 'passed'"))
    cw.db.rollback()
    assert cw.count(PeriodCloseAttempt) == 2 and cw.count(PeriodCloseSignoff) == 1
    assert bar_journeys is not None
