"""Day 8 AC4: the project-profitability report's ledger tie-out on projects other than F.

Posted cost and revenue carrying a project are summed from `ledger_entries` by the report itself
and compared with Day 6's figures; take-on amounts are shown apart; the report posts nothing.
"""

from datetime import date

import ap_world
import gl_world
import test_fpa_world as fw
from sqlalchemy import select

from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.engines.reporting import projects as report
from app.models import Project

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

AS_AT = date(2026, 11, 30)


def post(ap, lines, gl_date):
    journal = service.create_draft(
        ap.session,
        ap.u(fw.THIRD),
        JournalInput(
            company_id=ap.mcuk,
            journal_type="accrual",
            gl_date=gl_date,
            description="Project test posting",
            lines=lines,
        ),
    )
    service.submit(ap.session, ap.u(fw.THIRD), journal.id)
    service.approve(ap.session, ap.u(fw.APPROVER), journal.id)
    service.post(ap.session, ap.u(fw.PREPARER), journal.id)


def row_for(result, code):
    return next(r for r in result["items"] if r["project_code"] == code)


def test_posted_cost_and_revenue_with_a_project_tie_to_the_ledger(ap):
    code = ap.session.scalars(
        select(Project.code).where(Project.company_id == ap.mcuk).order_by(Project.code)
    ).first()
    post(
        ap,
        [
            LineInput("5100", "Dr", 700_000, project_code=code),
            LineInput("6300", "Dr", 300_000, project_code=code),
            LineInput("2160", "Cr", 1_000_000),
        ],
        date(2026, 10, 12),
    )
    post(
        ap,
        [LineInput("5100", "Cr", 100_000, project_code=code), LineInput("2160", "Dr", 100_000)],
        date(2026, 11, 3),
    )
    post(
        ap,
        [LineInput("1200", "Dr", 4_000_000), LineInput("4000", "Cr", 4_000_000, project_code=code)],
        date(2026, 10, 20),
    )
    result = report.generate_project_profitability(ap.session, ap.mcuk, AS_AT)
    tie = row_for(result, code)["tie_out"]
    assert tie["posted_actual_cost_minor"] == 700_000 + 300_000 - 100_000  # credit nets the cost
    assert tie["posted_revenue_minor"] == 4_000_000
    assert tie["agrees"] is True
    assert row_for(result, code)["take_on"]["actual_cost_minor"] == 0
    # an earlier as-at date leaves out the later credit
    early = report.generate_project_profitability(ap.session, ap.mcuk, date(2026, 10, 31))
    assert row_for(early, code)["tie_out"]["posted_actual_cost_minor"] == 1_000_000
    assert row_for(early, code)["tie_out"]["agrees"] is True


def test_entries_without_the_project_or_on_other_accounts_are_not_project_cost(ap):
    code = ap.session.scalars(
        select(Project.code).where(Project.company_id == ap.mcuk).order_by(Project.code)
    ).first()
    fw.post_actuals(ap)  # cost and revenue with no project
    result = report.generate_project_profitability(ap.session, ap.mcuk, AS_AT)
    tie = row_for(result, code)["tie_out"]
    assert (tie["posted_actual_cost_minor"], tie["posted_revenue_minor"]) == (0, 0)
    assert result["total"] == len(result["items"]) >= 1
    assert result["currency_code"] == "GBP"
    assert result["labels"]["take_on"].startswith("pre-ledger take-on")
    assert any("illustrative" in note.lower() for note in result["notes"])


def test_the_report_posts_nothing(ap):
    before = fw.journal_count(ap.session)
    report.generate_project_profitability(ap.session, ap.mcuk, AS_AT)
    assert fw.journal_count(ap.session) == before
