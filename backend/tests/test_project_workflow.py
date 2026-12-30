"""Project finance workflows: budgets, take-on, variations, forecasts, WIP (Day 6 AC3-AC14).

Segregation of duties, validation, immutability (database triggers), audit rows and snapshots.
"""

from datetime import date

import ap_world
import gl_world
import project_world as pw_
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DatabaseError

from app.engines.errors import DocumentError
from app.engines.projects import budgets, forecasts, margin, take_on, variations, wip
from app.models import (
    AuditLog,
    FinancialPeriod,
    Project,
    ProjectForecast,
    ProjectForecastLine,
    ProjectTakeOn,
    WorkInProgress,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

PREPARER, APPROVER, OTHER = "hannah.doyle", "richard.ashworth", "james.holloway"


@pytest.fixture
def pw(ap):
    return pw_.make_pw(ap)


def refused(code: str, status: int | None = None):
    class _Ctx:
        def __enter__(self):
            self.cm = pytest.raises(DocumentError)
            self.info = self.cm.__enter__()
            return self

        def __exit__(self, *exc):
            result = self.cm.__exit__(*exc)
            if result:
                assert self.info.value.code == code
                if status is not None:
                    assert self.info.value.http_status == status
            return result

    return _Ctx()


def audit_actions(pw, entity_type: str) -> list[str]:
    return [
        a
        for (a,) in pw.session.execute(
            select(AuditLog.action).where(AuditLog.entity_type == entity_type).order_by(AuditLog.id)
        )
    ]


def attempt_update(pw, sql: str) -> None:
    """A direct UPDATE must be refused by a trigger (the engine is not the only guard)."""
    pw.session.commit()
    with pytest.raises(DatabaseError):
        pw.session.execute(text(sql))
    pw.session.rollback()


# --- budgets -------------------------------------------------------------------------------------


def test_budget_prepare_approve_and_audit(pw):
    budget = pw_.create_budget(pw, approve=False)
    assert budget.status == "pending_approval"
    assert budget.total_minor == pw_.f_inputs()["original_cost_budget_minor"]
    assert (
        budgets.calculate_project_budget(pw.session, pw.project_id(), date(2026, 10, 31))[
            "original_minor"
        ]
        == 0
    )  # a pending budget is not the budget
    budgets.approve_budget(pw.session, pw.u(APPROVER), budget.id)
    calc = budgets.calculate_project_budget(pw.session, pw.project_id(), date(2026, 10, 31))
    assert calc["original_minor"] == budget.total_minor == calc["current_minor"]
    assert (
        calc["original_by_category"]["contingency"]
        == pw_.demo()["bth"]["budget_lines"]["contingency"]
    )
    assert audit_actions(pw, "project_budget") == [
        "project_budget.prepared",
        "project_budget.approved",
    ]


def test_budget_sod_on_approve_and_reject(pw):
    budget = pw_.create_budget(pw, approve=False)
    with refused("segregation_of_duties", 403):
        budgets.approve_budget(pw.session, pw.u(PREPARER), budget.id)
    with refused("segregation_of_duties", 403):
        budgets.reject_budget(pw.session, pw.u(PREPARER), budget.id, "not good enough")
    assert budget.status == "pending_approval"


def test_budget_validation_one_live_and_reject_frees_it(pw):
    first = pw_.create_budget(pw, approve=False)
    with refused("budget_exists", 409):
        pw_.create_budget(pw, approve=False)
    with refused("invalid_reason"):
        budgets.reject_budget(pw.session, pw.u(APPROVER), first.id, "no")
    budgets.reject_budget(pw.session, pw.u(APPROVER), first.id, "Wrong contingency")
    second = pw_.create_budget(pw)
    assert second.status == "approved"
    with refused("invalid_status", 409):
        budgets.approve_budget(pw.session, pw.u(APPROVER), second.id)


def test_budget_input_validation(pw):
    pid = pw.project_id("TIU")
    for lines, code in (
        ({"materials": 0}, "invalid_amount"),
        ({"cement": 100}, "invalid_category"),
        ({"materials": -1}, "invalid_amount"),
        ({"materials": 1.5}, "invalid_amount"),
        ({}, "invalid_lines"),
        ("x", "invalid_lines"),
    ):
        with refused(code):
            budgets.create_original_budget(
                pw.session, pw.u(PREPARER), {"project_id": pid, "lines": lines}
            )
    with refused("not_found", 404):
        budgets.create_original_budget(
            pw.session, pw.u(PREPARER), {"project_id": 99999, "lines": {"materials": 5}}
        )
    ok = budgets.create_original_budget(
        pw.session,
        pw.u(PREPARER),
        {"project_id": pid, "lines": [{"category": "materials", "amount_minor": 5}]},
    )
    assert ok.total_minor == 5


def test_approved_budget_is_immutable(pw):
    budget = pw_.create_budget(pw)
    attempt_update(
        pw, f"UPDATE project_budgets SET total_minor = total_minor + 1 WHERE id = {budget.id}"
    )
    attempt_update(
        pw, f"UPDATE project_budget_lines SET amount_minor = 1 WHERE budget_id = {budget.id}"
    )
    attempt_update(pw, f"DELETE FROM project_budgets WHERE id = {budget.id}")


# --- take-on -------------------------------------------------------------------------------------


def test_take_on_workflow_and_label(pw):
    record = pw_.create_take_on(pw, approve=False)
    pid = pw.project_id()
    assert (
        pw_.actuals.calculate_project_actuals(pw.session, pid, date(2026, 10, 31))["total_minor"]
        == 0
    )
    with refused("segregation_of_duties", 403):
        take_on.approve_take_on(pw.session, pw.u(PREPARER), record.id)
    take_on.approve_take_on(pw.session, pw.u(APPROVER), record.id)
    result = pw_.actuals.calculate_project_actuals(pw.session, pid, date(2026, 10, 31))
    assert result["total_minor"] == pw_.f_inputs()["actual_cost_to_date_minor"]
    assert "not posted to this ledger" in result["take_on"]["label"]
    # dated 30 Sep 2026: not part of an as-at before the take-on date
    assert (
        pw_.actuals.calculate_project_actuals(pw.session, pid, date(2026, 9, 29))["total_minor"]
        == 0
    )
    assert audit_actions(pw, "project_take_on") == [
        "project_take_on.prepared",
        "project_take_on.approved",
    ]


def test_take_on_validation(pw):
    pid = pw.project_id()
    base = {
        "project_id": pid,
        "take_on_date": "2026-09-30",
        "reference": "T-1",
        "costs": {"materials": 100},
    }
    with refused("take_on_period_not_closed", 422):
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base | {"take_on_date": "2026-10-15"})
    with refused("take_on_period_not_closed", 422):  # go-live is the first open date
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base | {"take_on_date": "2026-10-01"})
    with refused("take_on_period_not_closed", 422):  # before go-live but in no closed period
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base | {"take_on_date": "2001-01-01"})
    with refused("contingency_not_allowed"):
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base | {"costs": {"contingency": 5}})
    with refused("empty_take_on"):
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base | {"costs": {"materials": 0}})
    with refused("invalid_amount"):
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base | {"billed_minor": -1})
    live = take_on.prepare_take_on(pw.session, pw.u(PREPARER), base)
    with refused("take_on_exists", 409):
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), base)
    take_on.reject_take_on(pw.session, pw.u(APPROVER), live.id, "Wrong cut-off date")
    again = take_on.prepare_take_on(pw.session, pw.u(PREPARER), base)
    assert again.id != live.id


def test_take_on_in_a_period_closed_after_go_live_is_refused(pw):
    """B6-P1-3: once Day 9 closes October 2026 an October take-on must still be refused."""
    period = pw.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.name == "Oct 2026",
            FinancialPeriod.company_id == pw.session.get(Project, pw.project_id()).company_id,
        )
    ).one()
    period.status = "closed"
    pw.session.flush()
    data = {
        "project_id": pw.project_id(),
        "take_on_date": "2026-10-15",
        "reference": "T-OCT",
        "costs": {"materials": 100},
    }
    with refused("take_on_period_not_closed", 422):
        take_on.prepare_take_on(pw.session, pw.u(PREPARER), data)
    assert pw.session.scalar(select(func.count()).select_from(ProjectTakeOn)) == 0
    # the pre-go-live date still works
    take_on.prepare_take_on(pw.session, pw.u(PREPARER), data | {"take_on_date": "2026-09-30"})


def test_approved_take_on_is_immutable(pw):
    record = pw_.create_take_on(pw)
    attempt_update(pw, f"UPDATE project_costs SET amount_minor = 1 WHERE take_on_id = {record.id}")
    attempt_update(pw, f"UPDATE project_take_ons SET reference = 'x' WHERE id = {record.id}")


def test_take_on_date_must_be_closed_period_in_database(pw):
    record = pw_.create_take_on(pw, approve=False)
    pw.session.commit()
    pid = pw.project_id()
    with pytest.raises(DatabaseError):
        pw.session.execute(
            text(
                "INSERT INTO project_take_ons (project_id, take_on_date, reference, status, "
                "prepared_by_user_id, prepared_at) VALUES (:p, '2026-11-05', 'bad', 'rejected', 1, "
                "'2026-11-05')"
            ),
            {"p": pid},
        )
    pw.session.rollback()
    assert record.id


# --- variations ----------------------------------------------------------------------------------


def _variation(pw, **over):
    data = {
        "project_id": pw.project_id(),
        "description": "Extra works",
        "revenue_change_minor": 1_000_000,
        "cost_change_minor": 400_000,
        "effective_on": "2026-10-20",
    }
    return variations.prepare_variation(pw.session, pw.u("rachel.stanton"), data | over)


def test_variation_numbering_validation_sod(pw):
    one, two = _variation(pw), _variation(pw, revenue_change_minor=0, cost_change_minor=-5)
    other = variations.prepare_variation(
        pw.session,
        pw.u("rachel.stanton"),
        {
            "project_id": pw.project_id("TIU"),
            "description": "x",
            "revenue_change_minor": 5,
            "cost_change_minor": 0,
            "effective_on": "2026-10-20",
        },
    )
    assert (one.variation_number, two.variation_number) == ("VO-BTH-001", "VO-BTH-002")
    assert other.variation_number == "VO-TIU-001"
    with refused("variation_empty"):
        _variation(pw, revenue_change_minor=0, cost_change_minor=0)
    with refused("invalid_amount"):
        _variation(pw, revenue_change_minor=1.5)
    with refused("invalid_date"):
        _variation(pw, effective_on="soon")
    with refused("segregation_of_duties", 403):
        variations.approve_variation(pw.session, pw.u("rachel.stanton"), one.id)
    with refused("segregation_of_duties", 403):
        variations.reject_variation(pw.session, pw.u("rachel.stanton"), one.id, "not agreed")
    variations.approve_variation(pw.session, pw.u(OTHER), one.id)
    variations.reject_variation(pw.session, pw.u(OTHER), two.id, "Not agreed with client")
    assert two.status == "rejected"
    assert audit_actions(pw, "project_variation").count("project_variation.prepared") == 3


def test_variation_impact_and_budget_effect(pw):
    pw_.create_budget(pw)
    pw_.register_bth_contract(pw)
    v = _variation(pw)
    pid = pw.project_id()
    before = variations.calculate_variation_impact(pw.session, pid, date(2026, 10, 31))
    assert before["pending_revenue_change_minor"] == 1_000_000
    assert before["impact"]["contract_value_change_minor"] == 0
    variations.approve_variation(pw.session, pw.u(OTHER), v.id)
    after = variations.calculate_variation_impact(pw.session, pid, date(2026, 10, 31))
    assert after["impact"] == {
        "contract_value_change_minor": 1_000_000,
        "budget_change_minor": 400_000,
        "forecast_margin_change_minor": 1_000_000,
    }
    budget = budgets.calculate_project_budget(pw.session, pid, date(2026, 10, 31))
    assert budget["current_minor"] == budget["original_minor"] + 400_000
    early = budgets.calculate_project_budget(pw.session, pid, date(2026, 10, 19))
    assert early["current_minor"] == early["original_minor"]


def test_approved_variation_is_immutable(pw):
    v = _variation(pw)
    variations.approve_variation(pw.session, pw.u(OTHER), v.id)
    attempt_update(pw, f"UPDATE project_variations SET revenue_change_minor = 9 WHERE id = {v.id}")


# --- forecasts -----------------------------------------------------------------------------------


def test_forecast_latest_approved_and_none_means_zero(pw):
    pid = pw.project_id()
    none = forecasts.forecast_uncommitted(pw.session, pid, date(2026, 10, 31))
    assert none["total_minor"] == 0 and none["forecast_id"] is None and none["note"]
    pending = pw_.create_forecast(pw, approve=False)
    assert forecasts.latest_forecast(pw.session, pid, date(2026, 10, 31)) is None
    with refused("segregation_of_duties", 403):
        forecasts.approve_forecast(pw.session, pw.u(PREPARER), pending.id)
    forecasts.approve_forecast(pw.session, pw.u(OTHER), pending.id)
    later = forecasts.prepare_forecast(
        pw.session,
        pw.u("rachel.stanton"),
        {"project_id": pid, "forecast_date": "2026-11-10", "lines": {"labour": 99}},
    )
    forecasts.approve_forecast(pw.session, pw.u(OTHER), later.id)
    assert forecasts.latest_forecast(pw.session, pid, date(2026, 10, 31)).id == pending.id
    assert forecasts.latest_forecast(pw.session, pid, date(2026, 11, 10)).id == later.id
    assert forecasts.forecast_uncommitted(pw.session, pid, date(2026, 11, 12))["total_minor"] == 99
    assert forecasts.latest_forecast(pw.session, pid, date(2026, 10, 30)) is None


def test_forecast_snapshot_on_approval_and_immutable(pw):
    pw_.build_f_take_on_path(pw)
    forecast = pw.session.scalars(select(ProjectForecast)).one()
    figures = pw_.f_figures()
    assert forecast.actual_minor == figures["actual_cost_to_date_minor"]
    assert forecast.committed_minor == figures["open_commitments_minor"]
    assert forecast.uncommitted_minor == figures["uncommitted_estimate_to_complete_minor"]
    assert forecast.eac_minor == figures["revised_estimated_total_cost_eac_minor"]
    assert forecast.revised_margin_minor == figures["revised_forecast_margin_minor"]
    line = pw.session.scalars(select(ProjectForecastLine)).first()
    attempt_update(
        pw, f"UPDATE project_forecast_lines SET uncommitted_minor = 1 WHERE id = {line.id}"
    )
    attempt_update(pw, f"UPDATE project_forecasts SET eac_minor = 1 WHERE id = {forecast.id}")


def test_forecast_validation(pw):
    base = {"project_id": pw.project_id(), "forecast_date": "2026-10-31", "lines": {"labour": 5}}
    with refused("invalid_lines"):
        forecasts.prepare_forecast(pw.session, pw.u(PREPARER), base | {"lines": {}})
    with refused("invalid_category"):
        forecasts.prepare_forecast(pw.session, pw.u(PREPARER), base | {"lines": {"x": 5}})
    with refused("invalid_date"):
        forecasts.prepare_forecast(pw.session, pw.u(PREPARER), base | {"forecast_date": None})
    rejected = forecasts.prepare_forecast(pw.session, pw.u(PREPARER), base)
    forecasts.reject_forecast(pw.session, pw.u(OTHER), rejected.id, "Needs review")
    assert forecasts.latest_forecast(pw.session, pw.project_id(), date(2026, 12, 31)) is None
    assert "project_forecast.rejected" in audit_actions(pw, "project_forecast")


# --- WIP -----------------------------------------------------------------------------------------


def _period(pw, end: date) -> FinancialPeriod:
    return pw.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == pw.mcuk, FinancialPeriod.end_date == end
        )
    ).one()


def test_wip_snapshot_equals_summary_and_posts_nothing(pw):
    pw_.build_f_take_on_path(pw)
    journals = pw_.journal_count(pw.session)
    period = _period(pw, date(2026, 10, 31))
    record = wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id(), period.id)
    summary = margin.project_finance_summary(pw.session, pw.project_id(), period.end_date)
    figures = summary["figures"]
    assert record.valuation_date == period.end_date
    assert record.contract_value_minor == summary["contract_value_revised_minor"]
    assert record.actual_minor == figures["actual_cost_to_date_minor"]
    assert record.eac_minor == figures["revised_estimated_total_cost_eac_minor"]
    assert record.percent_complete == figures["percent_complete_cost_to_cost_pct"]
    assert record.earned_revenue_minor == figures["earned_revenue_to_date_minor"]
    assert record.billed_minor == figures["billed_to_date_minor"]
    assert record.contract_position_minor == figures["contract_asset_under_billed_minor"]
    assert record.onerous_provision_minor == figures["onerous_contract_provision_minor"]
    assert record.journal_id is None
    with refused("segregation_of_duties", 403):
        wip.approve_wip(pw.session, pw.u(PREPARER), record.id)
    wip.approve_wip(pw.session, pw.u(APPROVER), record.id)
    assert pw_.journal_count(pw.session) == journals
    assert record.status == "approved"
    assert audit_actions(pw, "work_in_progress") == [
        "work_in_progress.prepared",
        "work_in_progress.approved",
    ]
    with refused("wip_exists", 409):
        wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id(), period.id)


def test_wip_closed_period_ok_future_refused_and_immutable(pw):
    pw_.build_f_take_on_path(pw)
    closed = _period(pw, date(2026, 9, 30))
    record = wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id(), closed.id)
    assert record.actual_minor == pw_.f_inputs()["actual_cost_to_date_minor"]  # take-on 30 Sep
    assert record.billed_minor == pw_.f_inputs()["billed_to_date_minor"]
    future = pw.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == pw.mcuk, FinancialPeriod.status == "future"
        )
    ).first()
    with refused("period_not_valued", 409):
        wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id(), future.id)
    other_company_period = pw.session.scalars(
        select(FinancialPeriod).where(FinancialPeriod.company_id != pw.mcuk)
    ).first()
    with refused("unknown_period"):
        wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id(), other_company_period.id)
    wip.reject_wip(pw.session, pw.u(APPROVER), record.id, "Wrong period chosen")
    again = wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id(), closed.id)
    wip.approve_wip(pw.session, pw.u(APPROVER), again.id)
    attempt_update(
        pw, f"UPDATE work_in_progress SET earned_revenue_minor = 1 WHERE id = {again.id}"
    )


def test_wip_not_computable_when_eac_is_zero(pw):
    period = _period(pw, date(2026, 10, 31))
    with refused("wip_not_computable"):
        wip.prepare_wip(pw.session, pw.u(PREPARER), pw.project_id("TIU"), period.id)
    assert pw.session.scalars(select(WorkInProgress.id)).first() is None
