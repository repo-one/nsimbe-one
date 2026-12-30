"""Day 9: the automated control evaluators and `evaluate_control_status` (plan D5), pass and fail
branch of each, and the control register of `app.demo_data.controls`.

Worlds: the close world before attempt 1 (`close_world.close_before_template`: CC6 and CC8 fail, the
other seven pass) with small, labelled changes per test (a copy per test); MIEG in the same
database (no transactions: nothing to revalue, no payroll run, no reconciliation, no statement).
Figures come from the bar YAML or from the world; the bodies of the extra journals are the tests'
own (non-bar) values.
"""

import json
from datetime import date

import api_factories
import close_world
import h_world
import pytest
from bar_journeys import D, H, api, journals_of
from sqlalchemy import func, select, text
from test_d9_bar_h import World, signed_closing

from app.database.base import utc_now
from app.demo_data import controls as register
from app.engines.close import period_close
from app.engines.controls import evaluators
from app.engines.controls.status import evaluate_control_status
from app.engines.errors import DocumentError
from app.models import (
    BankAccount,
    BankStatement,
    ControlRegister,
    FinancialPeriod,
    FxRevaluation,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    PayrollRun,
    ReconciliationSession,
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

INPUTS = H["inputs"]
BEFORE_N = len(INPUTS["close_sequence"]["before_attempt_1"]["posted"])
ACCOUNT = {c: close_world.control_account(c) for c in ("CC4", "CC5", "CC8")}
H_J1_LINES = journals_of(H)["H-J1"]["lines"]  # accounts of the tests' own journals
D_J1_LINES = journals_of(D)["D-J1"]["lines"]  # bank charges: the bank and fee accounts
OCT_NAME = close_world.OPEN_PERIOD_NAME
OCT = INPUTS["period"]["end"]


@pytest.fixture
def w(close_before_template, tmp_path):
    world = World(close_before_template, tmp_path)
    yield world
    world.close()


def control(world: World, code: str, company: str = "MCUK") -> ControlRegister:
    world.refresh()
    return world.db.scalars(
        select(ControlRegister).where(
            ControlRegister.company_id == world.env.company_ids[company],
            ControlRegister.code == code,
        )
    ).one()


def october(world: World, company: str = "MCUK") -> FinancialPeriod:
    world.refresh()
    return world.db.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == world.env.company_ids[company],
            FinancialPeriod.name == OCT_NAME,
        )
    ).one()


def evaluate(world: World, code: str, company: str = "MCUK"):
    return evaluate_control_status(world.db, control(world, code, company), october(world, company))


def unbalance_the_ledger(world: World) -> dict:
    """An approved October journal gets ONE of its ledger entries (a debit): the ledger now holds a
    journal that does not balance and a trial balance that does not either. Returns the journal."""
    body = {
        "company_id": world.company,
        "journal_type": "standard",
        "gl_date": close_world.october_day(20),
        "description": "Test journal (not a bar journal)",
        "reference": "D9-UNB",
        "lines": [
            {"account_code": H_J1_LINES[0]["account"], "side": "Dr", "amount_minor": 1000},
            {"account_code": H_J1_LINES[1]["account"], "side": "Cr", "amount_minor": 1000},
        ],
    }
    draft = api(world.ctx, "james.holloway", "POST", "/journals", body, 201)
    api(world.ctx, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    approved = api(world.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    line = world.db.scalars(
        select(JournalLine).where(JournalLine.journal_id == draft["id"]).order_by(JournalLine.id)
    ).first()
    world.db.add(
        LedgerEntry(
            company_id=world.company,
            journal_id=draft["id"],
            journal_line_id=line.id,
            account_id=line.account_id,
            period_id=world.p01,
            gl_date=date.fromisoformat(body["gl_date"]),
            debit_minor=1000,
            credit_minor=0,
            currency_code="GBP",
            transaction_currency_code="GBP",
            transaction_amount_minor=1000,
            posted_at=utc_now(),
        )
    )
    world.db.commit()
    return approved


# --- the registry and the entry point ---------------------------------------------------------


def test_every_register_evaluator_exists_and_the_registry_has_nine(w):
    controls = period_close.close_controls(w.db, w.company)
    assert [c.evaluator for c in controls] and len(evaluators.EVALUATORS) == 9
    assert {c.evaluator for c in controls} == set(evaluators.EVALUATORS)


def test_a_manual_control_has_no_status(w):
    manual = control(w, "KC1")
    with pytest.raises(DocumentError) as error:
        evaluate_control_status(w.db, manual, october(w))
    assert error.value.code == "control_not_automated"


def test_an_unknown_evaluator_is_refused(w):
    cc1 = control(w, "CC1")
    cc1.evaluator = "no_such_evaluator"
    with pytest.raises(DocumentError) as error:
        evaluate_control_status(w.db, cc1, october(w))
    assert error.value.code == "unknown_evaluator"
    w.db.rollback()


def test_a_control_of_another_company_is_not_evaluated_for_this_period(w):
    with pytest.raises(DocumentError) as error:
        evaluate_control_status(w.db, control(w, "CC1", "MIEG"), october(w))
    assert error.value.code == "not_found" and error.value.http_status == 404


def test_an_evaluator_that_cannot_run_fails_the_control_it_never_passes(w, monkeypatch):
    def broken(session, company_id, period, parameters):
        raise DocumentError("rate_not_found", "No rate for EUR/GBP on 2026-10-31.", 422)

    monkeypatch.setitem(evaluators.EVALUATORS, "suspense_cleared", broken)
    result = evaluate(w, "CC8")
    assert result.passed is False
    assert result.measured == {"error": "rate_not_found"}
    assert "Could not be evaluated" in result.message


def test_an_unusable_parameter_fails_the_control(w):
    cc2 = control(w, "CC2")
    cc2.parameters = json.dumps({"bank_account": "BA-NOT-HERE"})
    result = evaluate_control_status(w.db, cc2, october(w))
    assert not result.passed and result.measured["parameter"] == "bank_account"
    other = control(w, "CC2", "MIEG")
    other.parameters = json.dumps({"bank_account": "BA-UK-GBP-01"})  # another company's account
    assert not evaluate_control_status(w.db, other, october(w, "MIEG")).passed
    w.db.rollback()


# --- CC1 and CC9 ------------------------------------------------------------------------------


def test_cc1_passes_when_every_posted_journal_balances(w):
    result = evaluate(w, "CC1")
    assert result.passed and result.measured == {
        "journals_checked": BEFORE_N,
        "unbalanced_count": 0,
    }


def test_cc1_and_cc9_fail_when_the_ledger_holds_an_unbalanced_journal(w):
    journal = unbalance_the_ledger(w)
    cc1 = evaluate(w, "CC1")
    assert not cc1.passed and cc1.measured["unbalanced_count"] == 1
    (bad,) = cc1.measured["unbalanced"]
    assert bad["journal_id"] == journal["id"]
    assert bad["debit_minor"] - bad["credit_minor"] == 1000
    cc9 = evaluate(w, "CC9")
    assert not cc9.passed
    assert cc9.measured["total_debit_minor"] - cc9.measured["total_credit_minor"] == 1000
    assert "out by" in cc9.message


def test_cc9_passes_when_the_trial_balance_balances(w):
    result = evaluate(w, "CC9")
    assert result.passed
    assert result.measured["total_debit_minor"] == result.measured["total_credit_minor"] > 0
    assert result.measured["as_at"] == OCT


# --- CC2 --------------------------------------------------------------------------------------


def test_cc2_passes_with_a_signed_off_reconciliation_that_agrees_with_the_ledger(w):
    result = evaluate(w, "CC2")
    assert result.passed
    assert result.measured["reconciled_ledger_minor"] == signed_closing(
        close_world.control_account("CC2")
    )
    assert result.measured["unreconciled_difference_minor"] == 0


def test_cc2_fails_stale_when_the_ledger_moved_after_the_sign_off(w):
    body = {
        "company_id": w.company,
        "journal_type": "standard",
        "gl_date": close_world.october_day(28),
        "description": "Test journal (not a bar journal)",
        "reference": "D9-STALE",
        "lines": [
            {
                "account_code": next(x["account"] for x in D_J1_LINES if x["side"] == "Cr"),
                "side": "Dr",
                "amount_minor": 500,
            },
            {
                "account_code": next(x["account"] for x in D_J1_LINES if x["side"] == "Dr"),
                "side": "Cr",
                "amount_minor": 500,
            },
        ],
    }
    draft = api(w.ctx, "james.holloway", "POST", "/journals", body, 201)
    api(w.ctx, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    api(w.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    api(w.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/post")
    result = evaluate(w, "CC2")
    assert not result.passed and "stale" in result.message
    assert result.measured["ledger_minor"] == result.measured["reconciled_ledger_minor"] + 500
    assert result.measured["session_status"] == "closed"


def test_cc2_fails_when_the_account_has_no_reconciliation_for_the_period(w):
    result = evaluate(w, "CC2", "MIEG")
    assert not result.passed and result.measured["session_number"] is None
    assert "No reconciliation" in result.message


def test_cc2_fails_when_the_latest_reconciliation_is_not_signed_off(w):
    statement = w.db.scalars(
        select(BankStatement).where(
            BankStatement.statement_reference == close_world.STATEMENT_REFERENCE
        )
    ).one()
    api(w.ctx, "harriet.lowe", "POST", "/reconciliations", {"statement_id": statement.id}, 201)
    cc2 = control(w, "CC2")
    cc2.parameters = json.dumps({"bank_account": INPUTS["eur_bank_statement_account"]})
    result = evaluate_control_status(w.db, cc2, october(w))
    w.db.rollback()
    assert not result.passed
    assert result.measured["session_status"] in ("in_progress", "pending_signoff")
    assert "not signed off" in result.message


def test_cc2_fails_when_a_closed_reconciliation_has_a_difference(w):
    """The database freezes a closed session (trigger), so the difference is set on the loaded row
    in memory only (the session never flushes: autoflush is off) and then rolled back."""
    cc2, period = control(w, "CC2"), october(w)
    session = w.db.scalars(select(ReconciliationSession)).first()
    assert session.status == "closed"
    session.unreconciled_difference_minor = 5
    result = evaluate_control_status(w.db, cc2, period)
    w.db.rollback()
    assert not result.passed and "unreconciled difference" in result.message
    assert result.measured["unreconciled_difference_minor"] == 5


# --- CC3 --------------------------------------------------------------------------------------


def test_cc3_passes_when_the_ledger_equals_the_statement(w):
    result = evaluate(w, "CC3")
    assert result.passed
    assert result.measured["ledger_txn_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert result.measured["statement_closing_minor"] == result.measured["ledger_txn_minor"]


def test_cc3_fails_when_the_statement_differs_from_the_ledger(w):
    w.db.execute(
        text("UPDATE bank_statements SET closing_balance_minor = closing_balance_minor + 100")
    )
    w.db.commit()
    result = evaluate(w, "CC3")
    assert not result.passed and "differs" in result.message
    assert result.measured["statement_closing_minor"] - result.measured["ledger_txn_minor"] == 100


def test_cc3_fails_with_no_statement(w):
    result = evaluate(w, "CC3", "MIEG")
    assert not result.passed and "No statement" in result.message
    assert result.measured["statement_closing_minor"] is None
    assert result.measured["bank_account"] == "BA-EU-GBP-01"


def test_cc3_passes_when_no_foreign_currency_bank_account_is_bound(w):
    cc3 = control(w, "CC3", "MIEG")
    cc3.parameters = "{}"
    result = evaluate_control_status(w.db, cc3, october(w, "MIEG"))
    w.db.rollback()
    assert result.passed and "No foreign-currency bank account" in result.message


# --- CC4 and CC5 ------------------------------------------------------------------------------


@pytest.mark.parametrize(("code", "account"), [("CC4", ACCOUNT["CC4"]), ("CC5", ACCOUNT["CC5"])])
def test_cc4_and_cc5_pass_when_the_sub_ledger_equals_the_control_account(w, code, account):
    result = evaluate(w, code)
    assert result.passed and result.measured["account"] == account
    assert result.measured["difference_minor"] == 0


@pytest.mark.parametrize(("code", "account"), [("CC4", ACCOUNT["CC4"]), ("CC5", ACCOUNT["CC5"])])
def test_cc4_and_cc5_fail_when_the_sub_ledger_differs(w, monkeypatch, code, account):
    real = evaluators.subledger_balance
    monkeypatch.setattr(
        evaluators,
        "subledger_balance",
        lambda s, company, acct, end: real(s, company, acct, end) + 7,
    )
    result = evaluate(w, code)
    assert not result.passed and result.measured["difference_minor"] == -7
    assert "differs" in result.message


# --- CC6 --------------------------------------------------------------------------------------


def test_cc6_fails_while_the_revaluation_is_proposed_and_passes_once_posted(w):
    proposed = evaluate(w, "CC6")
    assert not proposed.passed and proposed.measured["status"] == "proposed"
    close_world.approve_e_j1(w.ctx)
    posted = evaluate(w, "CC6")
    assert posted.passed and posted.measured["status"] == "posted"
    assert posted.measured["journal_status"] == "posted"


def test_cc6_fails_when_the_revaluation_was_rejected_and_items_are_held(w):
    revaluation = close_world.e_j1_revaluation(w.ctx)
    api(
        w.ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{revaluation['id']}/reject",
        {"reason": "Rejected for the evaluator test"},
    )
    result = evaluate(w, "CC6")
    assert not result.passed and result.measured["revaluation_number"] is None
    assert result.measured["foreign_currency_items"] > 0
    assert "No FX revaluation exists" in result.message
    assert w.db.scalar(select(func.count()).select_from(FxRevaluation)) == 1


def test_cc6_passes_with_nothing_to_revalue_when_no_foreign_currency_item_is_held(w):
    result = evaluate(w, "CC6", "MIEG")
    assert result.passed and "Nothing to revalue" in result.message
    assert result.measured["foreign_currency_items"] == 0


# --- CC7 --------------------------------------------------------------------------------------


def test_cc7_passes_when_the_payroll_journal_is_posted(w):
    result = evaluate(w, "CC7")
    assert result.passed
    (run,) = result.measured["runs"]
    assert run["journal_status"] == "posted" and run["run_status"] in ("approved", "paid")


def test_cc7_passes_with_no_payroll_run(w):
    result = evaluate(w, "CC7", "MIEG")
    assert result.passed and result.measured == {"runs": []}
    assert "No payroll run" in result.message


def test_cc7_fails_when_an_approved_run_has_no_posted_journal(w):
    """The database only lets a run be approved with a posted journal, so the run is pointed at a
    pending journal in memory only (the session never flushes) and then rolled back."""
    pending = w.db.scalars(select(FxRevaluation)).one().journal_id  # a pending_approval journal
    assert w.db.get(JournalHeader, pending).status == "pending_approval"
    cc7, period = control(w, "CC7"), october(w)
    run = w.db.scalars(select(PayrollRun)).first()
    number = run.run_number
    run.journal_id = pending
    result = evaluate_control_status(w.db, cc7, period)
    w.db.rollback()
    assert not result.passed and number in result.message
    assert [r["journal_status"] for r in result.measured["runs"]] == ["pending_approval"]


# --- CC8 --------------------------------------------------------------------------------------


def test_cc8_fails_while_suspense_holds_a_balance_and_passes_once_cleared(w):
    held = evaluate(w, "CC8")
    assert not held.passed and held.measured["balance_minor"] < 0 and "holds" in held.message
    close_world.post_h_j5(w.ctx)
    cleared = evaluate(w, "CC8")
    assert cleared.passed and cleared.measured == {"account": ACCOUNT["CC8"], "balance_minor": 0}


# --- the register -----------------------------------------------------------------------------


def test_the_seed_is_idempotent_and_creates_nine_close_and_five_key_controls_per_company(w):
    assert register.seed_control_register(w.db) == 0
    w.db.commit()
    for company in ("MCUK", "MIEG", "MPME"):
        rows = list(
            w.db.scalars(
                select(ControlRegister)
                .where(ControlRegister.company_id == w.env.company_ids[company])
                .order_by(ControlRegister.sort_order)
            )
        )
        assert [r.code for r in rows[:9]] == [f"CC{n}" for n in range(1, 10)], company
        assert {r.category for r in rows[:9]} == {"close"}
        assert len(rows) == 9 + len(register.KEY_CONTROLS)
        assert {r.category for r in rows[9:]} == {"key"}


def test_the_register_binds_cc2_and_cc3_to_the_companys_own_bank_accounts(w):
    for company in ("MCUK", "MIEG", "MPME"):
        company_id = w.env.company_ids[company]
        for code in ("CC2", "CC3"):
            bound = json.loads(control(w, code, company).parameters)["bank_account"]
            account = w.db.scalars(select(BankAccount).where(BankAccount.code == bound)).one()
            assert account.company_id == company_id, (company, code)
    cc2 = json.loads(control(w, "CC2", "MIEG").parameters)["bank_account"]
    assert w.db.scalars(select(BankAccount).where(BankAccount.code == cc2)).one().purpose == (
        "operating"
    )
    assert control(w, "CC3", "MIEG").name == "GBP bank reconciliation 1010"


def test_an_entity_without_a_foreign_currency_account_gets_cc3_bound_to_nothing(w):
    company = w.db.get(register.Company, w.env.company_ids["MIEG"])
    w.db.execute(
        text(
            "UPDATE bank_accounts SET is_active = 0 WHERE company_id = :c "
            "AND purpose = 'foreign_currency'"
        ),
        {"c": company.id},
    )
    rows = {r["code"]: r for r in register.close_control_rows(w.db, company)}
    assert json.loads(rows["CC3"]["parameters"]) == {}
    assert "passes" in rows["CC3"]["description"]
    w.db.rollback()


def test_the_manual_key_controls_are_labelled_synthetic_and_never_automated(w):
    keys = list(w.db.scalars(select(ControlRegister).where(ControlRegister.category == "key")))
    assert keys and all(k.control_type == "manual" and k.evaluator is None for k in keys)
    assert all(k.description.startswith(register.SYNTHETIC) for k in keys)
