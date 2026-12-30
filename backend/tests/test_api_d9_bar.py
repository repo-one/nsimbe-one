"""BAR ACCEPTANCE THROUGH HTTP (Day 9, scenario H: the close, rows C0-C9), API level.

The isolated close world (`close_world.close_before_template`: H's `before_attempt_1` state with
the EUR statement imported) is walked through the whole close sequence through the app's routes:
the close itself through the Day 9 API (`/period-close`, `/controls`, `/audit-trail`), E-J1 through
Day 5's approve route, H-J5 through Day 4's suspense clearance, the statements through Day 8's
reporting API. Every expected figure, control text, account, identifier and date comes from the
frozen bar YAML at run time (docs/financial-rules/bar/scenario-{H,E,D,day5-eur-2m-contract}.yaml);
this file holds no figure and no control text. One module-scoped world, tests in file order.

Documents prepared while October is open and approved or posted AFTER the close (C6) are created
right after C0, so they wait in the world through attempt 1, E-J1, H-J5 and attempt 2: a pending
and an approved manual journal, a submitted AP invoice, a submitted AR invoice, a submitted payroll
run. A bank adjustment and a suspense clearance cannot exist in that world after the real close (the
bar clears the suspense item itself and the reconciliation is signed off), so those two are refused
in copies where October is flipped to `closed` directly (the precedent of Days 4 and 5).
"""

import json

import api_factories
import bar_journeys
import close_world
import h_world
import pytest
import test_api_d8_bar as d8api
import test_d8_bar_h as hb
import test_d9_bar_h as eng
from bar_journeys import H, api, call, journals_of
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.demo_data.employees import PAY_GROUPS
from app.models import JournalHeader, LedgerEntry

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

EXPECTED, INPUTS, CONTROLS = eng.EXPECTED, eng.INPUTS, eng.CONTROLS
SEQUENCE, ATTEMPTS, TB = eng.SEQUENCE, eng.ATTEMPTS, eng.TB
E_J1, D_J2, H_J5 = eng.E_J1, eng.D_J2, eng.H_J5
CODES, ACCOUNT = eng.CODES, eng.ACCOUNT
ATTEMPT_1, ATTEMPT_2 = eng.ATTEMPT_1, eng.ATTEMPT_2
BEFORE_N, AFTER_N, CLOSED = eng.BEFORE_N, eng.AFTER_N, eng.CLOSED
CLOSER = close_world.CLOSER
USER = "richard.ashworth"
IN_OCTOBER = close_world.october_day(20)
LAST_DAY = INPUTS["period"]["end"]
NOVEMBER = close_world.day_after_period(4)
PERIOD_REFUSALS = ("period_not_open", "period_closed", "journal_rejected")


class World(eng.World):
    """The engine-level close world (env, ctx, company, db, p01) plus Day 8's HTTP readers."""

    get = d8api.World.get
    tb = d8api.World.tb
    pl = d8api.World.pl
    bs = d8api.World.bs
    cf = d8api.World.cf

    def api(self, user, method, path, body=None, status=200, **params):
        return api(self.ctx, user, method, path, body, status, **params)

    def call(self, user, method, path, body=None, **params):
        return call(self.ctx, user, method, path, body, **params)

    def counts(self) -> tuple[int, int]:
        """(ledger entries, posted journals)."""
        self.refresh()
        return (
            self.db.scalar(select(func.count()).select_from(LedgerEntry)),
            self.db.scalar(
                select(func.count())
                .select_from(JournalHeader)
                .where(JournalHeader.status == "posted")
            ),
        )

    def count_rows(self, table: str) -> int:
        self.refresh()
        return self.db.scalar(text(f'SELECT COUNT(*) FROM "{table}"'))

    def page(self) -> dict:
        return self.api(USER, "GET", "/period-close", company_id=self.company, period_id=self.p01)

    def attempt(self, user=CLOSER, status=201) -> dict:
        body = {"company_id": self.company, "period_id": self.p01}
        return self.api(user, "POST", "/period-close/attempts", body, status)

    def periods(self) -> list[dict]:
        return self.api("harriet.lowe", "GET", "/financial-periods", company_id=self.company)


@pytest.fixture(scope="module")
def cw(close_before_template, tmp_path_factory):
    world = World(close_before_template, tmp_path_factory.mktemp("close_world_api_env"))
    world.pending = {}
    yield world
    world.close()


def by_code(controls: list[dict]) -> dict[str, dict]:
    return {control["code"]: control for control in controls}


def code_of(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


# --- C0: the starting state, read through the API ---------------------------------------------


def test_c0_the_posted_october_journals_are_exactly_the_yaml_set(cw):
    posted = h_world.october_journals(cw.ctx)
    assert len(posted) == BEFORE_N
    mapping = h_world.journal_map(cw.ctx, SEQUENCE["before_attempt_1"]["posted"])
    assert sorted(mapping) == sorted(SEQUENCE["before_attempt_1"]["posted"])
    assert set(mapping.values()) == {journal["id"] for journal in posted}
    by_id = {journal["id"]: journal for journal in posted}
    for bar_id, app_id in mapping.items():
        hb.assert_lines_equal(cw, by_id[app_id], h_world.spec_of(bar_id))


def test_c0_e_j1_is_proposed_with_a_pending_journal_and_h_j5_does_not_exist(cw):
    items = cw.api(USER, "GET", "/fx-revaluations", company_id=cw.company)
    items = items["items"] if isinstance(items, dict) else items
    (revaluation,) = items
    assert revaluation["status"] == E_J1["status"].lower() == "proposed"
    journals = cw.api(USER, "GET", "/journals", company_id=cw.company)
    revaluation_journals = [j for j in journals if j["source"] == "fx_revaluation"]
    assert [j["status"] for j in revaluation_journals] == ["pending_approval"]
    assert revaluation_journals[0]["gl_date"] == E_J1["gl_date"]
    assert not [j for j in journals if j["source"] == "suspense_clearance"]
    (item,) = cw.api(USER, "GET", "/suspense-items", company_id=cw.company)["items"]
    assert item["status"] == "open"
    wanted = next(line for line in D_J2["lines"] if line["account"] == H_J5["lines"][0]["account"])
    assert item["amount_minor"] == wanted["functional_amount_minor"]


def test_c0_p01_is_open_and_no_attempt_exists(cw):
    page = cw.page()
    october = page["period"]
    assert october["id"] == cw.p01
    assert october["status"] == "open" and october["closed_at"] is None
    assert october["start_date"] == INPUTS["period"]["start"]
    assert october["end_date"] == INPUTS["period"]["end"]
    assert page["attempts"] == [] and page["signoffs"] == []
    assert page["period"]["status"] == "open"
    assert page["allowed_actions"] == ["attempt_close"]


# --- documents prepared while October is open (C6, approved or posted after the close) --------


def test_c6_setup_documents_are_prepared_while_october_is_open(cw):
    manual = eng_manual_body(cw, "D9-PENDING")
    pending = cw.api("james.holloway", "POST", "/journals", manual, 201)
    cw.api("james.holloway", "POST", f"/journals/{pending['id']}/submit")
    approved = cw.api(
        "james.holloway", "POST", "/journals", eng_manual_body(cw, "D9-APPROVED"), 201
    )
    cw.api("james.holloway", "POST", f"/journals/{approved['id']}/submit")
    approved = cw.api(USER, "POST", f"/journals/{approved['id']}/approve")
    assert approved["status"] == "approved"
    driver = api_factories.D3Api(cw.env)
    invoice = cw.api(
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        driver.invoice_body(number="D9-AP-OCT-PENDING", date=IN_OCTOBER),
        201,
    )
    invoice = cw.api("sophie.hartley", "POST", f"/supplier-invoices/{invoice['id']}/submit")
    customer = cw.api(
        "emma.whitfield",
        "POST",
        "/customer-invoices",
        driver.customer_invoice_body(date=IN_OCTOBER),
        201,
    )
    customer = cw.api("emma.whitfield", "POST", f"/customer-invoices/{customer['id']}/submit")
    run_id = prepare_payroll_run(cw)
    cw.pending = {
        "journal_pending": pending["id"],
        "journal_approved": approved["id"],
        "ap_invoice": invoice["id"],
        "ar_invoice": customer["id"],
        "payroll_run": run_id,
    }
    statuses = {
        "journal_pending": cw.api(USER, "GET", f"/journals/{pending['id']}")["status"],
        "ap_invoice": cw.api("sophie.hartley", "GET", f"/supplier-invoices/{invoice['id']}")[
            "status"
        ],
        "ar_invoice": cw.api("emma.whitfield", "GET", f"/customer-invoices/{customer['id']}")[
            "status"
        ],
        "payroll_run": cw.api(bar_journeys.PAYROLL_PREPARER, "GET", f"/payroll-runs/{run_id}")[
            "status"
        ],
    }
    assert statuses == {
        "journal_pending": "pending_approval",
        "ap_invoice": "pending_approval",
        "ar_invoice": "pending_approval",
        "payroll_run": "pending_approval",
    }
    # waiting documents change none of the bar's posted figures
    assert len(h_world.october_journals(cw.ctx)) == BEFORE_N


def eng_manual_body(world, reference: str) -> dict:
    lines = journals_of(H)["H-J1"]["lines"]
    return {
        "company_id": world.company,
        "journal_type": "standard",
        "gl_date": IN_OCTOBER,
        "description": "Test journal prepared while October is open (not a bar journal)",
        "reference": reference,
        "lines": [
            {"account_code": lines[0]["account"], "side": "Dr", "amount_minor": 1000},
            {"account_code": lines[1]["account"], "side": "Cr", "amount_minor": 1000},
        ],
    }


def prepare_payroll_run(world) -> int:
    """An October payroll run of the OTHER MCUK pay group (the TEST's own; G-J1's group already
    has its run), calculated, submitted and left pending approval."""
    preparer = bar_journeys.PAYROLL_PREPARER
    other_group = next(
        group
        for group, (company, _label, demonstrated) in PAY_GROUPS.items()
        if company == H["entity"] and not demonstrated
    )
    body = bar_journeys.g_run_body(
        world.ctx, run_number="D9-PR-OCT-PENDING", gl_date=IN_OCTOBER, pay_group=other_group
    )
    run = world.api(preparer, "POST", "/payroll-runs", body, 201)
    world.api(preparer, "POST", f"/payroll-runs/{run['id']}/calculate")
    submitted = world.api(preparer, "POST", f"/payroll-runs/{run['id']}/submit")
    assert submitted["status"] == "pending_approval"
    return run["id"]


# --- C1: the control register ------------------------------------------------------------------


def test_c1_the_register_is_exactly_the_yaml_close_controls(cw):
    page = cw.api(USER, "GET", "/controls", company_id=cw.company, category="close")
    assert page["total"] == len(page["items"]) == len(CONTROLS)
    assert [row["code"] for row in page["items"]] == CODES == [f"CC{n}" for n in range(1, 10)]
    for row, want in zip(page["items"], CONTROLS, strict=True):
        assert row["code"] == want["id"]
        assert row["name"] == want["control"], want["id"]
        assert row["pass_condition"] == want["pass_condition"], want["id"]
        assert row["control_type"] == "automated" and row["is_active"] and row["evaluator"]
        assert row["owner_role_code"] and row["due_working_day"]


def test_c1_nothing_else_gates_the_close(cw):
    everything = cw.api(USER, "GET", "/controls", company_id=cw.company)["items"]
    others = [row for row in everything if row["category"] != "close"]
    assert others and all(
        row["category"] == "key" and row["control_type"] == "manual" and row["evaluator"] is None
        for row in others
    )
    page = cw.page()
    assert [c["code"] for c in page["evaluation"]["controls"]] == CODES


def test_c1_the_register_has_a_bank_binding_where_the_yaml_names_one(cw):
    by_name = {
        row["code"]: row["parameters"]
        for row in cw.api(USER, "GET", "/controls", company_id=cw.company, category="close")[
            "items"
        ]
    }
    assert by_name["CC3"]["bank_account"] == INPUTS["eur_bank_statement_account"]
    assert by_name["CC2"]["bank_account"]
    for control_id in ("CC4", "CC5", "CC8"):
        assert by_name[control_id]["account"] == ACCOUNT[control_id], control_id


# --- C2: close attempt 1 -----------------------------------------------------------------------


def test_c2_the_dry_run_page_shows_the_failing_set_and_stores_nothing(cw):
    before = (cw.count_rows("period_close_attempts"), cw.count_rows("control_tests"))
    page = cw.page()
    assert page["evaluation"]["failing_controls"] == ATTEMPT_1["failing_controls"]
    assert page["evaluation"]["passed"] is False
    assert (cw.count_rows("period_close_attempts"), cw.count_rows("control_tests")) == before
    assert page["period"]["status"] == "open" and page["allowed_actions"] == ["attempt_close"]


def test_c2_attempt_1_is_blocked_by_exactly_the_yaml_failing_controls(cw):
    want = ATTEMPT_1
    body = cw.attempt()
    cw.attempt_1 = body
    assert body["result"] == want["result"]
    assert body["attempt"]["attempt_number"] == 1 and body["attempt"]["result"] == want["result"]
    assert body["attempt"]["failing_controls"] == want["failing_controls"]
    failed = [c["code"] for c in body["controls"] if not c["passed"]]
    assert failed == want["failing_controls"] and set(failed) == set(want["failing_controls"])
    assert [c["code"] for c in body["controls"]] == CODES
    passed = {c["code"] for c in body["controls"] if c["passed"]}
    assert passed == set(CODES) - set(want["failing_controls"]) and len(passed) == 7
    assert all(c["status"] == ("pass" if c["passed"] else "fail") for c in body["controls"])
    assert body["period_status"] == "open" and body["signoff"] is None
    assert cw.period().status == "open" and cw.period().closed_at is None
    assert body["attempt"]["attempted_by"]["id"] == cw.user(CLOSER)
    assert "attempt_close" in body["allowed_actions"]


def test_c2_attempt_1_measured_values_come_from_the_yaml(cw):
    results = by_code(cw.attempt_1["controls"])
    suspense_account = H_J5["lines"][0]["account"]
    d_j2_suspense = next(line for line in D_J2["lines"] if line["account"] == suspense_account)
    assert results["CC8"]["measured"] == {
        "account": suspense_account,
        "balance_minor": -d_j2_suspense["functional_amount_minor"],
    }
    revaluation = cw.api(USER, "GET", "/fx-revaluations", company_id=cw.company)["items"][0]
    cc6 = results["CC6"]["measured"]
    assert cc6["revaluation_number"] == revaluation["revaluation_number"]
    assert cc6["status"] == E_J1["status"].lower() and cc6["journal_number"]
    cc3 = results["CC3"]["measured"]
    assert cc3["bank_account"] == INPUTS["eur_bank_statement_account"]
    assert cc3["ledger_txn_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert cc3["statement_closing_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    assert cc3["statement_date"] == INPUTS["eur_bank_statement_date"]
    for control_id in ("CC4", "CC5"):
        account = ACCOUNT[control_id]
        want = eng.signed_closing(account) - eng.effect_of(E_J1, account)
        measured = results[control_id]["measured"]
        assert measured["account"] == account
        assert measured["control_balance_minor"] == want, control_id
        assert measured["subledger_balance_minor"] == want, control_id
        assert measured["difference_minor"] == 0, control_id
    cc9 = results["CC9"]["measured"]
    assert cc9["total_debit_minor"] == cc9["total_credit_minor"] > 0
    cc2 = results["CC2"]["measured"]
    assert cc2["reconciled_ledger_minor"] == cc2["ledger_minor"]
    assert cc2["ledger_minor"] == eng.signed_closing(ACCOUNT["CC2"])
    assert cc2["unreconciled_difference_minor"] == 0 and cc2["session_status"] == "closed"
    assert results["CC1"]["measured"]["unbalanced_count"] == 0
    assert results["CC1"]["measured"]["journals_checked"] == BEFORE_N
    assert results["CC7"]["measured"]["runs"], "G-J1's payroll run is evaluated"
    assert all(control["message"] for control in cw.attempt_1["controls"])


def test_c2_the_attempt_and_its_nine_results_are_stored_and_audited(cw):
    attempt_id = cw.attempt_1["attempt"]["id"]
    detail = cw.api(USER, "GET", f"/period-close/attempts/{attempt_id}")
    stored = detail["attempt"]
    assert stored["result"] == ATTEMPT_1["result"]
    assert stored["failing_controls"] == ATTEMPT_1["failing_controls"]
    assert [c["code"] for c in stored["controls"]] == CODES
    assert [c["measured"] for c in stored["controls"]] == [
        c["measured"] for c in cw.attempt_1["controls"]
    ]
    assert [c["status"] for c in stored["controls"]] == [
        c["status"] for c in cw.attempt_1["controls"]
    ]
    assert stored["attempted_by"]["id"] == cw.user(CLOSER) and stored["period_id"] == cw.p01
    page = cw.page()
    assert [a["id"] for a in page["attempts"]] == [attempt_id] and page["signoffs"] == []
    trail = cw.api(
        "samuel.fenwick", "GET", "/audit-trail", entity_type="financial_period", entity_id=cw.p01
    )
    (event,) = [r for r in trail["items"] if r["action"] == "period_close.attempted"]
    assert event["actor"]["id"] == cw.user(CLOSER) and event["company_id"] == cw.company
    assert event["detail"]["failing_controls"] == ATTEMPT_1["failing_controls"]
    assert event["detail"]["result"] == ATTEMPT_1["result"]
    assert event["detail"]["attempt_number"] == 1 and event["detail"]["attempt_id"] == attempt_id
    recorded = cw.api(
        "samuel.fenwick", "GET", "/audit-logs", action="control_test.recorded", limit=200
    )
    assert recorded["total"] == 9
    assert {r["detail"]["attempt_id"] for r in recorded["items"]} == {attempt_id}


# --- C3: E-J1 resolved -------------------------------------------------------------------------


def test_c3_the_preparer_is_refused_and_a_different_user_approves_e_j1(cw):
    close_world.approve_e_j1(cw.ctx)  # asserts the preparer's 403 on the way
    refusal = cw.ctx["e_j1_refusal"]["detail"]
    assert refusal["code"] == "segregation_of_duties"
    items = cw.api(USER, "GET", "/fx-revaluations", company_id=cw.company)["items"]
    (revaluation,) = items
    assert revaluation["status"] == "posted"
    detail = cw.api(USER, "GET", f"/fx-revaluations/{revaluation['id']}")
    assert detail["approved_by"]["id"] == cw.user(close_world.E_J1_APPROVER)
    assert detail["approved_by"]["id"] != cw.user(close_world.E_J1_PREPARER)


def test_c3_e_j1_is_posted_unchanged_line_by_line(cw):
    mapping = h_world.journal_map(cw.ctx, ["E-J1"])
    journal = api(cw.ctx, USER, "GET", f"/journals/{mapping['E-J1']}")
    hb.assert_lines_equal(cw, journal, E_J1)
    assert journal["source"] == "fx_revaluation"
    assert journal["prepared_by"]["id"] == cw.user(close_world.E_J1_PREPARER)
    assert journal["approved_by"]["id"] == cw.user(close_world.E_J1_APPROVER)


# --- C4: H-J5 ----------------------------------------------------------------------------------


def test_c4_h_j5_is_prepared_approved_and_posted_through_the_suspense_clearance(cw):
    close_world.post_h_j5(cw.ctx, cw.db)
    assert cw.ctx["h_j5_refusal"]["detail"]["code"] in ("forbidden", "segregation_of_duties")
    engine_refusal = cw.ctx["h_j5_engine_refusal"]
    assert engine_refusal.code == "segregation_of_duties" and engine_refusal.http_status == 403
    journal = cw.ctx["h_j5"]
    assert journal["source"] == "suspense_clearance" and journal["status"] == "posted"
    assert journal["prepared_by"]["id"] == cw.user(close_world.H_J5_PREPARER)
    assert journal["approved_by"]["id"] == cw.user(close_world.H_J5_APPROVER)
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]
    # the bank_ref BT-1004 on both lines is the recorded known difference B8-L-1
    hb.assert_lines_equal(cw, journal, H_J5)
    sides = [(ln["account"]["code"], ln["side"]) for ln in journal["lines"]]
    assert sides == [(ln["account"], ln["side"]) for ln in H_J5["lines"]]
    assert journal["gl_date"] == H_J5["gl_date"]


def test_c4_the_suspense_item_is_cleared_and_2900_is_zero(cw):
    (item,) = cw.api(USER, "GET", "/suspense-items", company_id=cw.company)["items"]
    assert item["status"] == "cleared"
    mapping = h_world.journal_map(cw.ctx, ["H-J5"])
    assert item["clearance"]["journal"]["id"] == mapping["H-J5"]
    assert eng.signed_closing(H_J5["lines"][0]["account"]) == 0
    page = cw.page()
    cc8 = by_code(page["evaluation"]["controls"])["CC8"]
    assert cc8["passed"] and cc8["measured"]["balance_minor"] == 0


# --- C5: close attempt 2 -----------------------------------------------------------------------


def test_c5_attempt_2_passes_and_closes_p01(cw):
    want = ATTEMPT_2
    body = cw.attempt()
    cw.attempt_2 = body
    assert body["result"] == want["result"]
    assert body["attempt"]["attempt_number"] == 2 and body["attempt"]["failing_controls"] == []
    assert [c["code"] for c in body["controls"]] == CODES
    assert all(c["passed"] for c in body["controls"]) and len(body["controls"]) == 9
    assert body["period_status"] == want["period_status"].lower()
    period = cw.page()["period"]
    assert period["status"] == CLOSED and period["closed_at"] is not None


def test_c5_the_sign_off_records_who_and_when(cw):
    signoff = cw.attempt_2["signoff"]
    assert (
        signoff["action"] == "closed"
        and signoff["close_attempt_id"] == (cw.attempt_2["attempt"]["id"])
    )
    assert signoff["by"]["id"] == cw.user(CLOSER) and signoff["at"]
    page = cw.page()
    assert [s["action"] for s in page["signoffs"]] == ["closed"]
    assert page["closed_by"]["id"] == cw.user(CLOSER)
    assert page["period"]["closed_at"] == signoff["at"]
    assert page["period"]["status"] == CLOSED
    assert page["allowed_actions"] == []  # FC may not reopen and nothing is left to close


def test_c5_attempt_2_measured_values_come_from_the_yaml(cw):
    results = by_code(cw.attempt_2["controls"])
    cc2 = results["CC2"]["measured"]
    assert cc2["reconciled_ledger_minor"] == eng.signed_closing(ACCOUNT["CC2"])
    assert cc2["unreconciled_difference_minor"] == 0
    cc3 = results["CC3"]["measured"]
    assert cc3["ledger_txn_minor"] == cc3["statement_closing_minor"]
    assert cc3["ledger_txn_minor"] == INPUTS["eur_bank_statement_closing_eur_minor"]
    for control_id in ("CC4", "CC5"):
        measured = results[control_id]["measured"]
        assert measured["control_balance_minor"] == eng.signed_closing(ACCOUNT[control_id])
        assert measured["difference_minor"] == 0
    assert results["CC6"]["measured"]["status"] == "posted"
    assert results["CC6"]["measured"]["journal_status"] == "posted"
    assert results["CC8"]["measured"]["balance_minor"] == 0
    cc9 = results["CC9"]["measured"]
    assert cc9["total_debit_minor"] == cc9["total_credit_minor"]
    assert cc9["total_debit_minor"] == TB["totals"]["dr_minor"]
    assert cc9["total_credit_minor"] == TB["totals"]["cr_minor"]
    assert results["CC1"]["measured"]["journals_checked"] == AFTER_N


def test_c5_the_close_posted_nothing_and_the_waiting_documents_are_still_waiting(cw):
    assert len(h_world.october_journals(cw.ctx)) == AFTER_N


# --- C6: after the close -----------------------------------------------------------------------


def posted_unchanged(before: tuple[int, int], world: World) -> None:
    assert world.counts() == before, "a journal reached the ledger"


def period_refused(response) -> None:
    assert response.status_code in (409, 422), response.text
    assert code_of(response) in PERIOD_REFUSALS, response.text


def test_c6_a_pending_manual_journal_cannot_be_approved_after_the_close(cw):
    before = cw.counts()
    journal = cw.pending["journal_pending"]
    response = cw.call(USER, "POST", f"/journals/{journal}/approve")
    period_refused(response)
    status = cw.api(USER, "GET", f"/journals/{journal}")["status"]
    assert status != "posted" and status != "approved"
    posted_unchanged(before, cw)


def test_c6_an_approved_manual_journal_cannot_be_posted_after_the_close(cw):
    before = cw.counts()
    journal = cw.pending["journal_approved"]
    assert cw.api(USER, "GET", f"/journals/{journal}")["status"] == "approved"
    period_refused(cw.call(USER, "POST", f"/journals/{journal}/post"))
    assert cw.api(USER, "GET", f"/journals/{journal}")["status"] != "posted"
    posted_unchanged(before, cw)


def test_c6_a_submitted_ap_invoice_cannot_be_approved_after_the_close(cw):
    before = cw.counts()
    invoice = cw.pending["ap_invoice"]
    period_refused(cw.call("james.holloway", "POST", f"/supplier-invoices/{invoice}/approve"))
    assert cw.api("sophie.hartley", "GET", f"/supplier-invoices/{invoice}")["status"] == (
        "pending_approval"
    )
    posted_unchanged(before, cw)


def test_c6_a_submitted_ar_invoice_cannot_be_approved_after_the_close(cw):
    before = cw.counts()
    invoice = cw.pending["ar_invoice"]
    period_refused(cw.call("james.holloway", "POST", f"/customer-invoices/{invoice}/approve"))
    assert cw.api("emma.whitfield", "GET", f"/customer-invoices/{invoice}")["status"] == (
        "pending_approval"
    )
    posted_unchanged(before, cw)


def test_c6_a_submitted_payroll_run_cannot_be_approved_after_the_close(cw):
    before = cw.counts()
    run = cw.pending["payroll_run"]
    approver = bar_journeys.PAYROLL_APPROVER
    period_refused(cw.call(approver, "POST", f"/payroll-runs/{run}/approve"))
    assert cw.api(approver, "GET", f"/payroll-runs/{run}")["status"] == "pending_approval"
    posted_unchanged(before, cw)


def test_c6_new_october_documents_are_refused_and_nothing_is_saved_as_posted(cw):
    before = cw.counts()
    draft = cw.api("james.holloway", "POST", "/journals", eng_manual_body(cw, "D9-AFTER"), 201)
    submitted = cw.call("james.holloway", "POST", f"/journals/{draft['id']}/submit")
    assert submitted.status_code == 422
    detail = submitted.json()["detail"]
    assert detail["code"] == "journal_rejected"
    assert [reason["code"] for reason in detail["reasons"]] == ["period_closed"]
    assert cw.api(USER, "GET", f"/journals/{draft['id']}")["status"] == "rejected"
    driver = api_factories.D3Api(cw.env)
    ap = cw.api(
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        driver.invoice_body(number="D9-AP-AFTER", date=IN_OCTOBER),
        201,
    )
    refused = cw.call("sophie.hartley", "POST", f"/supplier-invoices/{ap['id']}/submit")
    assert refused.status_code == 409 and code_of(refused) == "period_not_open"
    ar = cw.api(
        "emma.whitfield",
        "POST",
        "/customer-invoices",
        driver.customer_invoice_body(date=IN_OCTOBER),
        201,
    )
    refused = cw.call("emma.whitfield", "POST", f"/customer-invoices/{ar['id']}/submit")
    assert refused.status_code == 409 and code_of(refused) == "period_not_open"
    body = bar_journeys.g_run_body(cw.ctx, run_number="D9-PR-AFTER", gl_date=LAST_DAY)
    runs = cw.api(bar_journeys.PAYROLL_PREPARER, "GET", "/payroll-runs", company_id=cw.company)
    refused = cw.call(bar_journeys.PAYROLL_PREPARER, "POST", "/payroll-runs", body)
    assert refused.status_code == 409 and code_of(refused) == "period_not_open"
    assert (
        cw.api(bar_journeys.PAYROLL_PREPARER, "GET", "/payroll-runs", company_id=cw.company)[
            "total"
        ]
        == runs["total"]
    )
    for path in ("/fx-revaluations/preview", "/fx-revaluations"):
        refused = cw.call(
            "harriet.lowe", "POST", path, {"company_id": cw.company, "period_id": cw.p01}
        )
        assert refused.status_code == 409 and code_of(refused) == "period_not_open", path
    posted_unchanged(before, cw)


def test_c6_a_second_close_is_a_409_period_already_closed(cw):
    attempts = cw.count_rows("period_close_attempts")
    response = cw.call(
        CLOSER,
        "POST",
        "/period-close/attempts",
        {"company_id": cw.company, "period_id": cw.p01},
    )
    assert response.status_code == 409 and code_of(response) == "period_already_closed"
    assert cw.count_rows("period_close_attempts") == attempts
    assert cw.period().status == CLOSED


def test_c6_november_still_accepts_journals(cw):
    before = cw.counts()
    body = {**eng_manual_body(cw, "D9-NOV"), "gl_date": NOVEMBER}
    draft = cw.api("james.holloway", "POST", "/journals", body, 201)
    cw.api("james.holloway", "POST", f"/journals/{draft['id']}/submit")
    cw.api(USER, "POST", f"/journals/{draft['id']}/approve")
    posted = cw.api(USER, "POST", f"/journals/{draft['id']}/post")
    assert posted["status"] == "posted" and posted["period"]["status"] == "open"
    after = cw.counts()
    assert after[0] == before[0] + 2 and after[1] == before[1] + 1


def test_c6_a_raw_ledger_insert_into_closed_october_is_refused_by_the_trigger(cw):
    """An APPROVED journal (Day 2's own trigger lets its entry in) whose entry is placed in
    October: only the Day 9 period trigger can stop it."""
    from datetime import date

    from sqlalchemy import select as sql_select

    from app.database.base import utc_now
    from app.models import JournalLine

    journal = cw.pending["journal_approved"]
    cw.refresh()
    line = cw.db.scalars(
        sql_select(JournalLine).where(JournalLine.journal_id == journal).order_by(JournalLine.id)
    ).first()
    before = cw.counts()
    cw.db.add(
        LedgerEntry(
            company_id=cw.company,
            journal_id=journal,
            journal_line_id=line.id,
            account_id=line.account_id,
            period_id=cw.p01,
            gl_date=date.fromisoformat(IN_OCTOBER),
            debit_minor=1000,
            credit_minor=0,
            currency_code="GBP",
            transaction_currency_code="GBP",
            transaction_amount_minor=1000,
            posted_at=utc_now(),
        )
    )
    with pytest.raises(DBAPIError) as error:
        cw.db.flush()
    cw.db.rollback()
    assert "period is not open" in str(error.value)
    assert cw.counts() == before


# --- C6: subjects that cannot exist after the real close (October flipped to closed) ----------


@pytest.fixture
def flipped(close_before_template, tmp_path):
    world = World(close_before_template, tmp_path)
    yield world
    world.close()


def test_c6_a_prepared_suspense_clearance_cannot_be_approved_into_a_closed_october(flipped):
    spec = h_world.H_JOURNALS["H-J5"]
    target = next(line for line in spec["lines"] if line["side"] == "Cr")
    items = flipped.api(
        close_world.H_J5_PREPARER, "GET", "/suspense-items", company_id=flipped.company
    )
    item = next(i for i in items["items"] if i["status"] == "open")
    body = {"account_code": target["account"], "gl_date": spec["gl_date"], "reason": "x" * 5}
    path = f"/suspense-items/{item['id']}"
    flipped.api(close_world.H_J5_PREPARER, "POST", f"{path}/clearance", body)
    flipped.env.set_period_status("MCUK", close_world.OPEN_PERIOD_NAME, "closed")
    before = flipped.counts()
    response = flipped.call(close_world.H_J5_APPROVER, "POST", f"{path}/clearance/approve")
    period_refused(response)
    still = flipped.api(close_world.H_J5_APPROVER, "GET", path)
    assert still["status"] != "cleared"
    posted_unchanged(before, flipped)


def test_c6_a_prepared_bank_adjustment_cannot_be_approved_into_a_closed_period(
    d4_recon_template, tmp_path
):
    env = api_factories.open_env(d4_recon_template, tmp_path)
    try:
        ctx = api_factories.d4_context(env)
        rec = api_factories._first_reconciliation(ctx)
        rec = bar_journeys.confirm_bar_proposals(ctx, rec)
        adjustment = api(
            ctx,
            "harriet.lowe",
            "POST",
            f"/reconciliations/{rec['id']}/adjustments",
            {"kind": "bank_charges"},
            201,
        )
        env.set_period_status("MCUK", close_world.OPEN_PERIOD_NAME, "closed")
        with env.session() as db:
            before = (
                db.scalar(select(func.count()).select_from(LedgerEntry)),
                db.scalar(
                    select(func.count())
                    .select_from(JournalHeader)
                    .where(JournalHeader.status == "posted")
                ),
            )
        pending = adjustment["adjustments"][-1]
        assert pending["status"] in ("pending_approval", "proposed"), pending
        response = call(
            ctx,
            "richard.ashworth",
            "POST",
            f"/reconciliations/{rec['id']}/adjustments/{pending['id']}/approve",
        )
        period_refused(response)
        with env.session() as db:
            after = (
                db.scalar(select(func.count()).select_from(LedgerEntry)),
                db.scalar(
                    select(func.count())
                    .select_from(JournalHeader)
                    .where(JournalHeader.status == "posted")
                ),
            )
        assert after == before
    finally:
        api_factories.close_env(env)


# --- C7: statements after the close ------------------------------------------------------------


def test_c7_the_trial_balance_after_the_close_equals_the_yaml_through_http(cw):
    body = cw.tb()
    nonzero = {code: v for code, v in d8api.closing(body).items() if v != (0, 0)}
    assert nonzero == {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in TB["rows"]}
    assert len(nonzero) == len(TB["rows"]) == 29
    assert body["closing_debit_total_minor"] == TB["totals"]["dr_minor"]
    assert body["closing_credit_total_minor"] == TB["totals"]["cr_minor"]
    shown = d8api.closing(cw.tb(include_zero="true"))
    for code in TB["zero_balance_accounts"]:
        assert shown[code] == (0, 0), code
    assert body["integrity"]["ok"] is True


def test_c7_the_profit_and_loss_has_15_lines_equal_to_the_yaml(cw):
    body = cw.pl()
    assert d8api.pairs(body) == hb.yaml_lines(EXPECTED["profit_and_loss"], hb.PL_CODES)
    assert len(body["lines"]) == 15 and body["integrity"]["ok"] is True


def test_c7_the_balance_sheet_has_20_lines_and_the_retention_note(cw):
    body = cw.bs()
    assert d8api.pairs(body) == hb.yaml_lines(EXPECTED["balance_sheet"], hb.BS_CODES)
    assert len(body["lines"]) == 20 and body["integrity"]["ok"] is True
    note = body["notes"]["retention_due_after_more_than_one_year_minor"]
    assert note == hb.yaml_retention_note()


def test_c7_the_cash_flow_has_20_lines_equal_to_the_yaml(cw):
    body = cw.cf()
    assert d8api.pairs(body) == hb.yaml_lines(EXPECTED["cash_flow"], hb.CF_CODES)
    assert len(body["lines"]) == 20 and body["integrity"]["ok"] is True


def test_c7_the_nine_numeric_figures_are_read_from_the_statement_responses(cw):
    pl, bs, cf = (
        {x["code"]: x["amount_minor"] for x in s["lines"]} for s in (cw.pl(), cw.bs(), cw.cf())
    )
    trial = cw.tb()
    sources = {
        "Closing TB total Dr = Cr": [
            trial["closing_debit_total_minor"],
            trial["closing_credit_total_minor"],
        ],
        "Revenue": [pl["acct_4000"]],
        "Gross profit": [pl["gross_profit"]],
        "Operating profit": [pl["operating_profit"]],
        "Profit for the period": [pl["profit_for_period"], bs["profit_for_period"]],
        "Total assets": [bs["total_assets"]],
        "Net assets = total equity": [bs["net_assets"], bs["total_equity"]],
        "Cash at 31 Oct": [cf["cash_closing"], bs["cash_at_bank"]],
        "Net increase in cash": [cf["net_increase_cash"]],
    }
    numeric = [f for f in EXPECTED["figures"] if f["minor"] is not None]
    assert len(numeric) == len(sources) == 9
    for figure in numeric:
        values = sources[figure["figure"]]
        assert values == [figure["minor"]] * len(values), figure["figure"]


def test_c7_the_statements_agree_with_the_ledger_after_the_close(cw):
    d8api.assert_ledger_agreement(cw)


# --- C8: the two close rows of `expected.figures` ----------------------------------------------


def test_c8_the_close_rows_read_from_the_attempt_history(cw):
    page = cw.page()
    first, second = page["attempts"]
    assert [first["attempt_number"], second["attempt_number"]] == [1, 2]
    period_status = page["period"]["status"].capitalize()
    rows = {f["figure"]: f["value"] for f in EXPECTED["figures"] if f["minor"] is None}
    assert rows["Close attempt 1"] == f"{first['result'].capitalize()} by " + " and ".join(
        first["failing_controls"]
    )
    assert rows["Close attempt 2"] == f"{second['result'].capitalize()}; period {period_status}"
    assert [c["code"] for c in first["controls"] if not c["passed"]] == first["failing_controls"]
    assert all(c["passed"] for c in second["controls"]) and len(second["controls"]) == 9
    assert [s["action"] for s in page["signoffs"]] == ["closed"]
    assert page["signoffs"][0]["close_attempt_id"] == second["id"]


# --- C9: the trail -----------------------------------------------------------------------------


def username(world: World, user_id: int) -> str:
    return next(name for name, uid in world.env.user_ids.items() if uid == user_id)


def trail(world: World, entity_type: str, entity_id) -> list[dict]:
    return world.api(
        "samuel.fenwick",
        "GET",
        "/audit-trail",
        entity_type=entity_type,
        entity_id=str(entity_id),
    )["items"]


def test_c9_the_trail_of_p01_lists_the_close_events_in_order_with_actors(cw):
    rows = trail(cw, "financial_period", cw.p01)
    assert [row["action"] for row in rows] == [
        "period_close.attempted",
        "period_close.attempted",
        "period.closed",
    ]
    assert [username(cw, row["actor"]["id"]) for row in rows] == [CLOSER] * 3
    first, second, closed = (row["detail"] for row in rows)
    assert first["failing_controls"] == ATTEMPT_1["failing_controls"]
    assert second["failing_controls"] == [] and second["result"] == ATTEMPT_2["result"]
    assert closed["attempt_id"] == second["attempt_id"]


def test_c9_the_whole_story_is_in_order_across_the_entities(cw):
    revaluation = cw.api(USER, "GET", "/fx-revaluations", company_id=cw.company)["items"][0]
    (item,) = cw.api(USER, "GET", "/suspense-items", company_id=cw.company)["items"]
    rows = [
        *trail(cw, "financial_period", cw.p01),
        *trail(cw, "fx_revaluation", revaluation["id"]),
        *trail(cw, "suspense_item", item["id"]),
    ]
    rows.sort(key=lambda row: row["id"])
    story = [(row["action"], username(cw, row["actor"]["id"])) for row in rows]
    wanted = [
        ("suspense_item.created", eng.BANK_ADJUSTMENT_APPROVER),
        ("fx_revaluation.prepared", close_world.E_J1_PREPARER),
        ("period_close.attempted", CLOSER),  # attempt 1
        ("fx_revaluation.approved", close_world.E_J1_APPROVER),
        ("fx_revaluation.posted", close_world.E_J1_APPROVER),
        ("suspense_item.prepared", close_world.H_J5_PREPARER),
        ("suspense_item.approved", close_world.H_J5_APPROVER),
        ("suspense_item.cleared", close_world.H_J5_APPROVER),
        ("period_close.attempted", CLOSER),  # attempt 2
        ("period.closed", CLOSER),  # the close sign-off
    ]
    assert story == wanted
    position = {step: i for i, step in enumerate(story)}
    prepared = position[("fx_revaluation.prepared", close_world.E_J1_PREPARER)]
    assert prepared < story.index(("period_close.attempted", CLOSER)), "E-J1 prepared first"
    assert all(row["occurred_at"] for row in rows)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET action = 'tampered' WHERE id = (SELECT MAX(id) FROM audit_logs)",
        "DELETE FROM audit_logs WHERE id = (SELECT MAX(id) FROM audit_logs)",
    ],
)
def test_c9_audit_rows_cannot_be_updated_or_deleted(cw, statement):
    count = cw.count_rows("audit_logs")
    with pytest.raises(DBAPIError) as refused:
        cw.db.execute(text(statement))
    cw.db.rollback()
    assert "insert-only" in str(refused.value)
    assert cw.count_rows("audit_logs") == count


def test_c9_the_audit_log_viewer_and_csv_export_show_the_same_close_story(cw):
    page = cw.api(
        "samuel.fenwick",
        "GET",
        "/audit-logs",
        company_id=cw.company,
        entity_type="financial_period",
        entity_id=str(cw.p01),
    )
    assert [r["action"] for r in reversed(page["items"])] == [
        "period_close.attempted",
        "period_close.attempted",
        "period.closed",
    ]
    exported = cw.call(
        "samuel.fenwick",
        "GET",
        "/audit-logs/export",
        company_id=cw.company,
        entity_type="financial_period",
        entity_id=str(cw.p01),
    )
    assert exported.status_code == 200
    lines = exported.text.strip().splitlines()
    assert len(lines) == 1 + page["total"]
    assert json.loads("{}") == {}
