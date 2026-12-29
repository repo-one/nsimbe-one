"""Day 8 AC7: forecast versions (outturn = live ledger actuals + stored forecast months, workflow,
copy, SoD, immutability, no stored actual months)."""

from contextlib import contextmanager
from datetime import date

import ap_world
import gl_world
import pytest
import test_fpa_world as fw
from sqlalchemy import select
from sqlalchemy.exc import DatabaseError

from app.engines.errors import DocumentError
from app.engines.fpa import budgets, forecasts
from app.models import AuditLog, ChartOfAccount, FinancialPeriod, ForecastLine

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

PREP = fw.PREPARER
APPR = fw.APPROVER


@contextmanager
def raises(code: str, status: int | None = None):
    with pytest.raises(DocumentError) as info:
        yield
    assert info.value.code == code, info.value.message
    if status is not None:
        assert info.value.http_status == status


@pytest.fixture
def world(ap):
    fw.post_actuals(ap)
    budget = fw.small_budget(ap, approve=True)
    return ap, budget


def make(world, through="2026-11", name="F1"):
    ap, budget = world
    return forecasts.create_forecast_version(
        ap.session, ap.u(PREP), ap.mcuk, name, budget.id, through
    )


def acct(outturn, code):
    return next(a for a in outturn["accounts"] if a["account_code"] == code)


def stored(ap, version):
    return ap.session.scalars(
        select(ForecastLine).where(ForecastLine.version_id == version.id)
    ).all()


def approve(world, version):
    ap, _ = world
    forecasts.submit_forecast(ap.session, ap.u(PREP), version.id)
    forecasts.approve_forecast(ap.session, ap.u(APPR), version.id)


def test_a_forecast_needs_an_approved_base_budget(ap):
    draft = fw.small_budget(ap)
    with raises("budget_not_approved", 409):
        forecasts.create_forecast_version(ap.session, ap.u(PREP), ap.mcuk, "F", draft.id, "2026-10")


def test_create_from_budget_copies_only_months_after_the_actuals_month(world):
    ap, budget = world
    version = make(world)
    assert version.status == "draft"
    assert version.code == f"FC-MCUK-{fw.FISCAL_YEAR}-01"
    assert version.base_budget_id == budget.id
    lines = stored(ap, version)
    assert len(lines) == 3 * 10  # three accounts, Dec 2026 to Sep 2027
    periods = {p.id: p for p in ap.session.scalars(select(FinancialPeriod))}
    assert min(periods[line.period_id].start_date for line in lines) == date(2026, 12, 1)
    through = periods[version.actuals_through_period_id]
    assert through.start_date == date(2026, 11, 1)


def test_actual_months_are_never_stored_and_cannot_be_edited(world):
    ap, _ = world
    version = make(world)
    with raises("period_is_actual"):
        forecasts.set_forecast_lines(
            ap.session, ap.u(PREP), version.id, [fw.line("4000", "2026-11", 1)]
        )
    with raises("period_is_actual"):
        forecasts.set_forecast_lines(
            ap.session, ap.u(PREP), version.id, [fw.line("4000", "2026-10", 1)]
        )
    # the database refuses it too (trigger), bypassing the engine
    revenue = ap.session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == "4000")
    ).one()
    october = ap.session.scalars(
        select(FinancialPeriod.id).where(
            FinancialPeriod.company_id == ap.mcuk, FinancialPeriod.start_date == date(2026, 10, 1)
        )
    ).one()
    ap.session.add(
        ForecastLine(version_id=version.id, account_id=revenue, period_id=october, amount_minor=5)
    )
    with pytest.raises(DatabaseError):
        ap.session.flush()
    ap.session.rollback()


def test_outturn_is_live_actuals_through_the_month_plus_stored_forecast(world):
    ap, _ = world
    version = make(world, through="2026-11")
    result = forecasts.forecast_outturn(ap.session, version.id)
    revenue = acct(result, "4000")
    assert [m["source"] for m in revenue["months"]] == ["actual"] * 2 + ["forecast"] * 10
    assert [m["amount_minor"] for m in revenue["months"][:2]] == [100_000_000, 60_000_000]
    assert all(m["amount_minor"] == 100_000_000 for m in revenue["months"][2:])
    assert revenue["outturn_minor"] == 100_000_000 + 60_000_000 + 10 * 100_000_000
    assert revenue["actual_to_date_minor"] == 160_000_000
    assert revenue["forecast_remaining_minor"] == 10 * 100_000_000
    # full-year outturn against the base budget
    assert revenue["budget_minor"] == 12 * 100_000_000
    assert revenue["variance_minor"] == -40_000_000
    assert revenue["variance_pct"] == "-3.33"
    assert revenue["status"] == "adverse"
    # a cost that came in under budget is favourable; an unbudgeted cost is adverse with no pct
    assert acct(result, "5100")["variance_minor"] == (20 + 10 - 40) * 1_000_000
    assert acct(result, "5100")["status"] == "favourable"
    utilities = acct(result, "6300")
    assert (utilities["budget_minor"], utilities["outturn_minor"]) == (0, 1_000_000)
    assert utilities["variance_pct"] is None and utilities["status"] == "adverse"
    assert result["months"][0] == {"period": "2026-10", "source": "actual"}
    assert result["months"][2] == {"period": "2026-12", "source": "forecast"}


def test_profit_outturn_vs_budget_uses_presentation_signs(world):
    ap, _ = world
    result = forecasts.forecast_outturn(ap.session, make(world).id)
    revenue = acct(result, "4000")["outturn_minor"]
    materials = acct(result, "5100")["outturn_minor"]
    payroll = acct(result, "6000")["outturn_minor"]
    utilities = acct(result, "6300")["outturn_minor"]
    assert result["profit"]["outturn_minor"] == revenue - materials - payroll - utilities
    assert result["profit"]["budget_minor"] == 12 * (100_000_000 - 20_000_000 - 5_000_000)
    assert result["profit"]["actual_to_date_minor"] == (
        160_000_000 - 30_000_000 - 5_000_000 - 1_000_000
    )


def test_an_approved_forecasts_actual_months_move_with_the_ledger_not_its_lines(world):
    ap, _ = world
    version = make(world)
    approve(world, version)
    lines_before = sorted((x.account_id, x.period_id, x.amount_minor) for x in stored(ap, version))
    before = acct(forecasts.forecast_outturn(ap.session, version.id), "4000")["outturn_minor"]
    fw.post_journal(ap, "1200", "4000", 3_000_000, date(2026, 11, 20), "Late November revenue")
    after = acct(forecasts.forecast_outturn(ap.session, version.id), "4000")["outturn_minor"]
    assert after == before + 3_000_000
    assert (
        sorted((x.account_id, x.period_id, x.amount_minor) for x in stored(ap, version))
        == lines_before
    )


def test_edit_forecast_months_then_outturn_follows(world):
    ap, _ = world
    version = make(world)
    forecasts.set_forecast_lines(
        ap.session,
        ap.u(PREP),
        version.id,
        [fw.line("4000", "2026-12", 150_000_000), fw.line("6300", "2026-12", 450_000)],
    )
    result = forecasts.forecast_outturn(ap.session, version.id)
    december = acct(result, "4000")["months"][2]
    assert december == {"period": "2026-12", "amount_minor": 150_000_000, "source": "forecast"}
    assert acct(result, "6300")["months"][2]["amount_minor"] == 450_000
    forecasts.set_forecast_lines(
        ap.session, ap.u(PREP), version.id, [fw.line("4000", "2026-12", None)]
    )
    assert (
        acct(forecasts.forecast_outturn(ap.session, version.id), "4000")["months"][2][
            "amount_minor"
        ]
        == 0
    )


def test_line_validation(world):
    ap, _ = world
    version = make(world)
    for bad, code in (
        ([fw.line("9999", "2026-12", 1)], "unknown_account"),
        ([fw.line("1100", "2026-12", 1)], "not_pl_account"),
        ([fw.line("4000", "2028-01", 1)], "period_not_in_year"),
        ([fw.line("4000", "2026-12", "1")], "bad_amount"),
        ([fw.line("4000", "2026-12", 1), fw.line("4000", "2026-12", 2)], "duplicate_row"),
    ):
        with raises(code):
            forecasts.set_forecast_lines(ap.session, ap.u(PREP), version.id, bad)


def test_workflow_sod_reject_reopen_and_immutability(world):
    ap, _ = world
    version = make(world)
    forecasts.submit_forecast(ap.session, ap.u(PREP), version.id)
    with raises("segregation_of_duties", 403):
        forecasts.approve_forecast(ap.session, ap.u(PREP), version.id)
    with raises("segregation_of_duties", 403):
        forecasts.reject_forecast(ap.session, ap.u(PREP), version.id, "my own work")
    with raises("invalid_reason"):
        forecasts.reject_forecast(ap.session, ap.u(APPR), version.id, "no")
    forecasts.reject_forecast(ap.session, ap.u(APPR), version.id, "Revenue looks too high")
    assert version.status == "rejected" and version.reject_reason == "Revenue looks too high"
    with raises("invalid_status", 409):
        forecasts.set_forecast_lines(
            ap.session, ap.u(PREP), version.id, [fw.line("4000", "2026-12", 1)]
        )
    forecasts.reopen_forecast(ap.session, ap.u(PREP), version.id)
    forecasts.submit_forecast(ap.session, ap.u(PREP), version.id)
    forecasts.approve_forecast(ap.session, ap.u(APPR), version.id)
    assert version.status == "approved"
    with raises("invalid_status", 409):
        forecasts.set_forecast_lines(
            ap.session, ap.u(PREP), version.id, [fw.line("4000", "2026-12", 1)]
        )
    with raises("invalid_status", 409):
        forecasts.submit_forecast(ap.session, ap.u(PREP), version.id)
    actions = [
        a.action
        for a in ap.session.scalars(
            select(AuditLog).where(
                AuditLog.entity_type == "forecast_version", AuditLog.entity_id == str(version.id)
            )
        )
    ]
    assert actions == [
        "forecast_version.created",
        "forecast_version.submitted",
        "forecast_version.rejected",
        "forecast_version.reopened",
        "forecast_version.submitted",
        "forecast_version.approved",
    ]
    ap.session.flush()
    line = stored(ap, version)[0]
    line.amount_minor += 1
    with pytest.raises(DatabaseError):
        ap.session.flush()
    ap.session.rollback()


def test_copy_is_a_draft_with_the_same_lines_and_a_new_code(world):
    ap, _ = world
    version = make(world)
    forecasts.set_forecast_lines(
        ap.session, ap.u(PREP), version.id, [fw.line("4000", "2026-12", 7)]
    )
    approve(world, version)
    copy = forecasts.copy_forecast_version(ap.session, ap.u(APPR), version.id, "F1 copy")
    assert copy.status == "draft"
    assert copy.copied_from_id == version.id
    assert copy.code != version.code
    assert copy.prepared_by_user_id == ap.u(APPR)
    assert sorted((x.account_id, x.period_id, x.amount_minor) for x in stored(ap, copy)) == sorted(
        (x.account_id, x.period_id, x.amount_minor) for x in stored(ap, version)
    )
    forecasts.set_forecast_lines(ap.session, ap.u(APPR), copy.id, [fw.line("4000", "2026-12", 9)])
    assert (
        acct(forecasts.forecast_outturn(ap.session, version.id), "4000")["months"][2][
            "amount_minor"
        ]
        == 7
    )


def test_copy_with_a_different_actuals_month(world):
    ap, budget = world
    version = make(world, through="2026-11")
    later = forecasts.copy_forecast_version(
        ap.session, ap.u(PREP), version.id, "Later", actuals_through="2026-12"
    )
    assert len(stored(ap, later)) == 3 * 9  # December is now an actual month
    earlier = forecasts.copy_forecast_version(
        ap.session, ap.u(PREP), version.id, "Earlier", actuals_through="2026-10"
    )
    lines = stored(ap, earlier)
    assert len(lines) == 3 * 11  # November returns to forecast, from the base budget
    november = ap.session.scalars(
        select(FinancialPeriod.id).where(
            FinancialPeriod.company_id == ap.mcuk, FinancialPeriod.start_date == date(2026, 11, 1)
        )
    ).one()
    budget_nov = {
        (a, p): v
        for (a, p), v in budgets.budget_amounts(ap.session, budget.id).items()
        if p == november
    }
    assert {
        (x.account_id, x.period_id): x.amount_minor for x in lines if x.period_id == november
    } == budget_nov


def test_latest_approved_and_listing(world):
    ap, _ = world
    first = make(world, name="A")
    assert forecasts.latest_approved_forecast(ap.session, ap.mcuk, fw.FISCAL_YEAR) is None
    approve(world, first)
    second = forecasts.copy_forecast_version(ap.session, ap.u(PREP), first.id, "B")
    approve(world, second)
    assert forecasts.latest_approved_forecast(ap.session, ap.mcuk, fw.FISCAL_YEAR).id == second.id
    listing = forecasts.list_forecast_versions(ap.session, ap.mcuk)
    assert listing["total"] == 2
    assert listing["items"][0]["actuals_through"] == "2026-11"


def test_bad_inputs_and_no_journal(world):
    ap, budget = world
    before = fw.journal_count(ap.session)
    with raises("period_not_in_year"):
        forecasts.create_forecast_version(
            ap.session, ap.u(PREP), ap.mcuk, "F", budget.id, "2030-01"
        )
    with raises("validation_error"):
        forecasts.create_forecast_version(
            ap.session, ap.u(PREP), ap.mcuk, " ", budget.id, "2026-10"
        )
    with raises("not_found", 404):
        forecasts.forecast_outturn(ap.session, 9999)
    with raises("not_found", 404):
        forecasts.create_forecast_version(
            ap.session, ap.u(PREP), ap.company_ids["MIEG"], "F", budget.id, "2026-10"
        )
    make(world)
    assert fw.journal_count(ap.session) == before
