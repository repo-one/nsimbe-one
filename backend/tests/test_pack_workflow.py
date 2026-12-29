"""Day 8 AC9: the management accounts pack (live composition, commentary, draft -> in review ->
issued / returned, SoD, fingerprint and the ledger-change warning, frozen states).

Isolated database: seeded statement definitions, October and November 2026 journals, an approved
budget and an approved forecast version (`test_fpa_world.build_pack_world`).
"""

import json
from contextlib import contextmanager
from datetime import date

import ap_world
import gl_world
import pytest
import test_fpa_world as fw
from sqlalchemy import select, update
from sqlalchemy.exc import DatabaseError

from app.engines.errors import DocumentError
from app.engines.fpa import forecasts, variance
from app.engines.reporting import cash_flow, export, kpis, pack, statements
from app.engines.reporting import projects as projects_report
from app.models import AuditLog, FinancialPeriod, ManagementAccount, ReportRun

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

PREP, APPR, THIRD = fw.PREPARER, fw.APPROVER, fw.THIRD
M = 1_000_000
NOV = (date(2026, 11, 1), date(2026, 11, 30))


@contextmanager
def raises(code: str, status: int | None = None):
    with pytest.raises(DocumentError) as info:
        yield
    assert info.value.code == code, info.value.message
    if status is not None:
        assert info.value.http_status == status


@pytest.fixture
def world(ap):
    budget, version = fw.build_pack_world(ap)
    return ap, budget, version


def new_pack(world, period="2026-11", user=PREP):
    ap, *_ = world
    return pack.create_pack(ap.session, ap.u(user), ap.mcuk, period)


def to_review(world, pack_row):
    ap, *_ = world
    pack.submit_pack(ap.session, ap.u(PREP), pack_row.id)


def issued(world, period="2026-11"):
    ap, *_ = world
    pack_row = new_pack(world, period)
    to_review(world, pack_row)
    pack.issue_pack(ap.session, ap.u(APPR), pack_row.id)
    return pack_row


def test_create_defaults_to_the_approved_budget_and_latest_approved_forecast(world):
    ap, budget, version = world
    pack_row = new_pack(world)
    assert pack_row.status == "draft"
    assert (pack_row.budget_id, pack_row.forecast_version_id) == (budget.id, version.id)
    assert pack_row.prepared_by_user_id == ap.u(PREP)
    assert pack.list_packs(ap.session, ap.mcuk)["total"] == 1


def test_one_live_pack_per_company_and_month_but_a_returned_pack_can_be_replaced(world):
    ap, *_ = world
    first = new_pack(world)
    with raises("pack_exists", 409):
        new_pack(world)
    to_review(world, first)
    with raises("pack_exists", 409):
        new_pack(world)
    pack.return_pack(ap.session, ap.u(APPR), first.id, "Revenue accrual is missing")
    second = new_pack(world)
    assert second.id != first.id and second.status == "draft"
    assert first.status == "returned"  # the returned pack stays as it was
    assert new_pack(world, "2026-10").status == "draft"  # another month is independent


def test_create_validates_company_period_and_references(world):
    ap, budget, version = world
    with raises("not_found", 404):
        pack.create_pack(ap.session, ap.u(PREP), 99999, "2026-11")
    with raises("not_found", 404):
        pack.create_pack(ap.session, ap.u(PREP), ap.mcuk, "2019-01")
    with raises("validation_error"):
        pack.create_pack(
            ap.session, ap.u(PREP), ap.company_ids["MIEG"], "2026-11", budget_id=budget.id
        )
    other = forecasts.copy_forecast_version(ap.session, ap.u(PREP), version.id, "Draft copy")
    pack_row = pack.create_pack(
        ap.session, ap.u(PREP), ap.mcuk, "2026-10", forecast_version_id=other.id
    )
    assert pack_row.forecast_version_id == other.id


def test_the_pack_is_composed_live_with_every_section_from_the_engines(world):
    ap, budget, version = world
    composed = pack.compose_pack(ap.session, new_pack(world))
    assert composed["section_order"] == list(pack.SECTION_CODES)
    assert set(composed["sections"]) == set(pack.SECTION_CODES)
    session, company = ap.session, ap.mcuk
    assert composed["sections"]["kpis"]["data"] == export.to_plain(
        kpis.generate_kpis(session, company, "2026-11")
    )
    pl = export.to_plain(statements.generate_profit_and_loss(session, company, *NOV))
    got = composed["sections"]["profit_and_loss"]["data"]
    assert [(x["code"], x["amount_minor"], x["comparatives"]) for x in got["lines"]] == [
        (x["code"], x["amount_minor"], x["comparatives"]) for x in pl["lines"]
    ]
    assert composed["sections"]["balance_sheet"]["data"] == export.to_plain(
        statements.generate_balance_sheet(session, company, NOV[1], compare=True)
    )
    assert composed["sections"]["cash_flow"]["data"] == export.to_plain(
        cash_flow.generate_cash_flow(session, company, *NOV)
    )
    assert composed["sections"]["trial_balance"]["data"] == export.to_plain(
        statements.generate_trial_balance_columns(session, company, *NOV)
    )
    assert composed["sections"]["project_profitability"]["data"] == (
        projects_report.generate_project_profitability(session, company, NOV[1])
    )
    expected_variance = variance.generate_budget_variance(session, company, budget.id, *NOV)
    expected_variance["company_code"] = "MCUK"
    assert composed["sections"]["budget_variance"]["data"] == expected_variance
    outturn = forecasts.forecast_outturn(session, version.id)
    outturn["company_code"] = "MCUK"
    assert composed["sections"]["forecast"]["data"] == outturn
    assert composed["integrity"]["ok"] is True
    assert {c["code"] for c in composed["integrity"]["checks"]} >= {"budget_variance_agrees_pl"}
    assert composed["labels"][0].startswith("Management information — unaudited")
    assert "synthetic demonstration budget" in " ".join(composed["labels"])


def test_the_pl_section_carries_budget_and_variance_columns_per_line(world):
    ap, *_ = world
    composed = pack.compose_pack(ap.session, new_pack(world))
    pl = composed["sections"]["profit_and_loss"]["data"]
    assert pl["budget"]["available"] is True
    gross = pl["budget"]["lines"]["gross_profit"]
    assert gross["month"]["budget_minor"] == 80 * M and gross["month"]["actual_minor"] == 50 * M
    assert gross["month"]["variance_minor"] == -30 * M and gross["month"]["status"] == "adverse"
    assert gross["ytd"]["budget_minor"] == 160 * M and gross["ytd"]["actual_minor"] == 130 * M


def test_a_pack_without_a_budget_or_forecast_says_so(ap):
    fw.seed_definitions(ap)
    fw.post_actuals(ap)
    pack_row = pack.create_pack(ap.session, ap.u(PREP), ap.mcuk, "2026-10")
    composed = pack.compose_pack(ap.session, pack_row)
    assert composed["budget"] is None and composed["forecast_version"] is None
    assert composed["sections"]["budget_variance"]["data"] is None
    assert composed["sections"]["budget_variance"]["note"] == "No budget is attached to this pack."
    assert composed["sections"]["forecast"]["note"].startswith("No approved forecast")
    assert composed["sections"]["profit_and_loss"]["data"]["budget"] == {
        "available": False,
        "lines": {},
    }
    assert composed["integrity"]["ok"] is True


def test_nothing_is_stored_the_pack_follows_the_ledger(world):
    ap, *_ = world
    pack_row = new_pack(world)
    before = pack.open_pack(ap.session, pack_row.id)
    fw.post_journal(ap, "1200", "4000", 9 * M, date(2026, 11, 25), "Extra revenue")
    after = pack.open_pack(ap.session, pack_row.id)
    assert after["sections"]["kpis"]["data"]["kpis"][0]["month"] == (
        before["sections"]["kpis"]["data"]["kpis"][0]["month"] + 9 * M
    )
    # the pack row itself holds no figure: only workflow columns
    columns = {c.name for c in ManagementAccount.__table__.columns}
    assert not [c for c in columns if "amount" in c or c.endswith("_minor")]


def test_commentary_per_section_replace_remove_and_validate(world):
    ap, *_ = world
    pack_row = new_pack(world)
    pack.set_comments(
        ap.session,
        ap.u(PREP),
        pack_row.id,
        [
            {"section": "kpis", "body": "Margins held up."},
            {"section": "profit_and_loss", "line_code": "gross_profit", "body": "Materials low."},
        ],
    )
    sections = pack.open_pack(ap.session, pack_row.id)["sections"]
    assert [c["body"] for c in sections["kpis"]["comments"]] == ["Margins held up."]
    assert sections["profit_and_loss"]["comments"][0]["line_code"] == "gross_profit"
    pack.set_comments(
        ap.session, ap.u(APPR), pack_row.id, [{"section": "kpis", "body": "Revised wording."}]
    )
    pack.set_comments(
        ap.session,
        ap.u(PREP),
        pack_row.id,
        [{"section": "profit_and_loss", "line_code": "gross_profit", "body": "  "}],
    )
    sections = pack.open_pack(ap.session, pack_row.id)["sections"]
    assert [(c["body"], c["author_user_id"]) for c in sections["kpis"]["comments"]] == [
        ("Revised wording.", ap.u(APPR))
    ]
    assert sections["profit_and_loss"]["comments"] == []
    for bad, code in (
        ([{"section": "nope", "body": "x"}], "invalid_section"),
        (["x"], "validation_error"),
        ([{"section": "kpis", "body": "x" * 4001}], "validation_error"),
        ([{"section": "kpis", "line_code": "y" * 61, "body": "x"}], "validation_error"),
    ):
        with raises(code):
            pack.set_comments(ap.session, ap.u(PREP), pack_row.id, bad)
    with raises("validation_error"):
        pack.set_comments(ap.session, ap.u(PREP), pack_row.id, "kpis")


def test_workflow_statuses_and_audit_rows(world):
    ap, *_ = world
    pack_row = new_pack(world)
    with raises("invalid_status", 409):
        pack.issue_pack(ap.session, ap.u(APPR), pack_row.id)  # not submitted yet
    with raises("invalid_status", 409):
        pack.return_pack(ap.session, ap.u(APPR), pack_row.id, "Not submitted yet")
    pack.set_comments(ap.session, ap.u(PREP), pack_row.id, [{"section": "kpis", "body": "ok"}])
    pack.submit_pack(ap.session, ap.u(PREP), pack_row.id)
    assert pack_row.status == "in_review" and pack_row.submitted_by_user_id == ap.u(PREP)
    with raises("invalid_status", 409):
        pack.submit_pack(ap.session, ap.u(PREP), pack_row.id)
    pack.set_comments(ap.session, ap.u(PREP), pack_row.id, [{"section": "cash_flow", "body": "ok"}])
    pack.issue_pack(ap.session, ap.u(APPR), pack_row.id)
    assert pack_row.status == "issued" and pack_row.issued_by_user_id == ap.u(APPR)
    actions = [
        a.action
        for a in ap.session.scalars(
            select(AuditLog).where(
                AuditLog.entity_type == "management_account",
                AuditLog.entity_id == str(pack_row.id),
            )
        )
    ]
    assert actions == [
        "management_account.created",
        "management_account.comments_set",
        "management_account.submitted",
        "management_account.comments_set",
        "management_account.issued",
    ]


def test_the_preparer_cannot_issue_their_own_pack(world):
    ap, *_ = world
    pack_row = new_pack(world)
    to_review(world, pack_row)
    with raises("segregation_of_duties", 403):
        pack.issue_pack(ap.session, ap.u(PREP), pack_row.id)
    assert pack_row.status == "in_review"
    # a different user, even one who only submitted, may issue
    pack.issue_pack(ap.session, ap.u(THIRD), pack_row.id)
    assert pack_row.status == "issued"


def test_issuing_records_the_fingerprint_and_a_report_run(world):
    ap, *_ = world
    pack_row = issued(world)
    expected = export.ledger_fingerprint(ap.session, ap.mcuk, NOV[1])
    assert pack_row.issued_fingerprint == expected
    count, max_id, sum_debit = expected.split(":")
    assert int(count) == len(fw.POSTINGS) * 2
    run = ap.session.scalars(
        select(ReportRun).where(ReportRun.management_account_id == pack_row.id)
    ).one()
    assert (run.kind, run.format, run.ledger_fingerprint) == (
        "management-accounts",
        "screen",
        expected,
    )
    assert run.generated_by_user_id == ap.u(APPR)
    parameters = json.loads(run.parameters)
    assert parameters["pack_id"] == pack_row.id and parameters["period"] == "2026-11"
    assert not [k for k in parameters if "minor" in k or "amount" in k]  # no figure in the log


def test_opening_an_issued_pack_reports_a_changed_ledger(world):
    ap, *_ = world
    pack_row = issued(world)
    clean = pack.open_pack(ap.session, pack_row.id)
    assert clean["ledger_change"] == {"changed": False, "entries_added": 0, "message": None}
    # a journal dated after the pack month is outside its report date: no warning
    december = ap.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == ap.mcuk, FinancialPeriod.start_date == date(2026, 12, 1)
        )
    ).one()
    december.status = "open"
    ap.session.flush()
    fw.post_journal(ap, "1200", "4000", 1 * M, date(2026, 12, 5), "December")
    assert pack.open_pack(ap.session, pack_row.id)["ledger_change"]["changed"] is False
    # a back-dated November journal (two entries) changes the fingerprint
    fw.post_journal(ap, "1200", "4000", 2 * M, date(2026, 11, 27), "Back-dated")
    changed = pack.open_pack(ap.session, pack_row.id)
    assert changed["ledger_change"] == {
        "changed": True,
        "entries_added": 2,
        "message": "the ledger has changed since this pack was issued (2 entries)",
    }
    assert changed["issued_fingerprint"] == pack_row.issued_fingerprint
    assert changed["ledger_fingerprint"] != changed["issued_fingerprint"]
    # figures are recomputed (not frozen): the pack shows the ledger as it is now
    assert changed["sections"]["kpis"]["data"]["kpis"][0]["month"] == 62 * M


def test_return_needs_a_reason_and_a_returned_pack_is_final(world):
    ap, *_ = world
    pack_row = new_pack(world)
    to_review(world, pack_row)
    with raises("invalid_reason"):
        pack.return_pack(ap.session, ap.u(APPR), pack_row.id, "no")
    pack.return_pack(ap.session, ap.u(APPR), pack_row.id, "Accruals incomplete")
    assert (pack_row.status, pack_row.return_reason) == ("returned", "Accruals incomplete")
    assert pack_row.returned_by_user_id == ap.u(APPR)
    for action in (
        lambda: pack.submit_pack(ap.session, ap.u(PREP), pack_row.id),
        lambda: pack.issue_pack(ap.session, ap.u(APPR), pack_row.id),
        lambda: pack.return_pack(ap.session, ap.u(APPR), pack_row.id, "Again please"),
        lambda: pack.set_comments(
            ap.session, ap.u(PREP), pack_row.id, [{"section": "kpis", "body": "x"}]
        ),
        lambda: pack.set_pack_references(
            ap.session, ap.u(PREP), pack_row.id, budget_id=None, forecast_version_id=None
        ),
    ):
        with raises("invalid_status", 409):
            action()
    # and the database agrees: a returned pack cannot be changed behind the engine's back
    ap.session.flush()
    with pytest.raises(DatabaseError):
        ap.session.execute(
            update(ManagementAccount)
            .where(ManagementAccount.id == pack_row.id)
            .values(status="draft")
        )
        ap.session.flush()
    ap.session.rollback()


def test_an_issued_pack_is_frozen_in_the_engine_and_the_database(world):
    ap, *_ = world
    pack_row = issued(world)
    with raises("invalid_status", 409):
        pack.set_comments(
            ap.session, ap.u(PREP), pack_row.id, [{"section": "kpis", "body": "late"}]
        )
    with raises("invalid_status", 409):
        pack.submit_pack(ap.session, ap.u(PREP), pack_row.id)
    with raises("invalid_status", 409):
        pack.return_pack(ap.session, ap.u(APPR), pack_row.id, "Too late to return")
    ap.session.flush()
    with pytest.raises(DatabaseError):
        ap.session.execute(
            update(ManagementAccount)
            .where(ManagementAccount.id == pack_row.id)
            .values(issued_fingerprint="0:0:0")
        )
        ap.session.flush()
    ap.session.rollback()


def test_the_database_refuses_an_issuer_who_is_the_preparer(world):
    ap, *_ = world
    pack_row = new_pack(world)
    to_review(world, pack_row)
    ap.session.flush()
    with pytest.raises(DatabaseError):
        ap.session.execute(
            update(ManagementAccount)
            .where(ManagementAccount.id == pack_row.id)
            .values(
                status="issued",
                issued_by_user_id=pack_row.prepared_by_user_id,
                issued_fingerprint="0:0:0",
                issued_at=pack_row.prepared_at,
            )
        )
        ap.session.flush()
    ap.session.rollback()


def test_references_can_change_only_in_draft_and_must_match_company_and_year(world):
    ap, budget, version = world
    pack_row = new_pack(world)
    pack.set_pack_references(
        ap.session, ap.u(PREP), pack_row.id, budget_id=None, forecast_version_id=None
    )
    assert (pack_row.budget_id, pack_row.forecast_version_id) == (None, None)
    composed = pack.compose_pack(ap.session, pack_row)
    assert composed["sections"]["forecast"]["data"] is None
    pack.set_pack_references(
        ap.session, ap.u(PREP), pack_row.id, budget_id=budget.id, forecast_version_id=version.id
    )
    assert pack_row.budget_id == budget.id
    with raises("not_found", 404):
        pack.set_pack_references(
            ap.session, ap.u(PREP), pack_row.id, budget_id=99999, forecast_version_id=None
        )
    to_review(world, pack_row)
    with raises("invalid_status", 409):
        pack.set_pack_references(
            ap.session, ap.u(PREP), pack_row.id, budget_id=budget.id, forecast_version_id=None
        )


def test_composing_without_statement_definitions_is_refused_not_faked(ap):
    pack_row = pack.create_pack(ap.session, ap.u(PREP), ap.mcuk, "2026-10")
    with raises("report_definition_missing", 409):
        pack.compose_pack(ap.session, pack_row)


def test_no_pack_action_posts_a_journal(world):
    ap, *_ = world
    before = fw.journal_count(ap.session)
    issued(world)
    pack.open_pack(ap.session, 1)
    assert fw.journal_count(ap.session) == before
