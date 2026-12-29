"""Helpers for the Day 8 FP&A, pack and export engine tests (no tests in this module).

Builds on `ap_world` (a migrated temp database: chart, MCUK periods FY2025-FY2027, the demo
actors) and adds posted October and November 2026 journals so there are ledger actuals to compare
with a budget, plus small builders for budgets and forecasts. Test modules re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    ap = ap_world.ap

Users: james.holloway prepares, richard.ashworth approves, hannah.doyle is a third user (all exist
in the AP world).
"""

import csv
from datetime import date
from pathlib import Path

import gl_world
import yaml
from sqlalchemy import select

from app.engines.fpa import budgets, forecasts
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.models import JournalHeader

PREPARER = "james.holloway"
APPROVER = "richard.ashworth"
THIRD = "hannah.doyle"
FISCAL_YEAR = 2026  # FY2026/27: October 2026 to September 2027
DEMO_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "day8_demo.yaml"
BUDGET_CSV = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "demo_data"
    / "fixtures"
    / "budget_mcuk_fy2027.csv"
)

# (account to Dr, account to Cr, amount minor, gl_date, description): non-bar test postings.
POSTINGS = (
    ("1200", "4000", 100_000_000, date(2026, 10, 15), "Revenue October"),
    ("5100", "2160", 20_000_000, date(2026, 10, 16), "Materials October"),
    ("6000", "2160", 5_000_000, date(2026, 10, 20), "Payroll October"),
    ("6300", "2160", 1_000_000, date(2026, 10, 21), "Utilities October"),
    ("1200", "4000", 60_000_000, date(2026, 11, 10), "Revenue November"),
    ("5100", "2160", 10_000_000, date(2026, 11, 11), "Materials November"),
)


def demo() -> dict:
    return yaml.safe_load(DEMO_FIXTURE.read_text(encoding="utf-8"))


def csv_rows(path: Path = BUDGET_CSV) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def post_journal(ap, debit: str, credit: str, amount: int, gl_date: date, description: str):
    journal = service.create_draft(
        ap.session,
        ap.u(THIRD),
        JournalInput(
            company_id=ap.mcuk,
            journal_type="accrual",
            gl_date=gl_date,
            description=description,
            lines=[LineInput(debit, "Dr", amount), LineInput(credit, "Cr", amount)],
        ),
    )
    service.submit(ap.session, ap.u(THIRD), journal.id)
    service.approve(ap.session, ap.u(APPROVER), journal.id)
    service.post(ap.session, ap.u(PREPARER), journal.id)
    return journal


def post_actuals(ap) -> None:
    for debit, credit, amount, gl_date, description in POSTINGS:
        post_journal(ap, debit, credit, amount, gl_date, description)
    ap.session.flush()


def seed_definitions(ap) -> dict:
    """Seed PL-STD, BS-STD and CF-INDIRECT (P2's seed function, read only) into the AP world."""
    from app.demo_data.reporting import seed_report_definitions

    result = seed_report_definitions(ap.session)
    assert result["missing_accounts"] == [] and not any(result["unmapped"].values()), result
    return result


def build_pack_world(ap, *, through: str = "2026-11"):
    """Definitions seeded, October and November actuals posted, an approved budget and an
    approved forecast version. Returns (budget, forecast version)."""
    seed_definitions(ap)
    post_actuals(ap)
    budget = small_budget(ap, approve=True)
    version = forecasts.create_forecast_version(
        ap.session, ap.u(PREPARER), ap.mcuk, "Test forecast", budget.id, through
    )
    forecasts.submit_forecast(ap.session, ap.u(PREPARER), version.id)
    forecasts.approve_forecast(ap.session, ap.u(APPROVER), version.id)
    return budget, version


def journal_count(session) -> int:
    return len(session.scalars(select(JournalHeader.id)).all())


def line(code: str, period: str, amount_minor: int | None) -> dict:
    return {"account_code": code, "period": period, "amount_minor": amount_minor}


def small_budget(ap, *, lines: list[dict] | None = None, approve: bool = False):
    """A draft (or approved) FY2026 MCUK budget with a few lines: 4000 / 5100 / 6000 at fixed
    monthly amounts for the twelve months."""
    budget = budgets.create_budget(ap.session, ap.u(PREPARER), ap.mcuk, FISCAL_YEAR, "Test budget")
    if lines is None:
        lines = []
        for month in range(12):
            year, number = (2026, 10 + month) if month < 3 else (2027, month - 2)
            key = f"{year}-{number:02d}"
            lines += [
                line("4000", key, 100_000_000),
                line("5100", key, 20_000_000),
                line("6000", key, 5_000_000),
            ]
    budgets.set_budget_lines(ap.session, ap.u(PREPARER), budget.id, lines)
    if approve:
        budgets.submit_budget(ap.session, ap.u(PREPARER), budget.id)
        budgets.approve_budget(ap.session, ap.u(APPROVER), budget.id)
    return budget


def approved_forecast(ap, budget, *, through: str = "2026-10"):
    version = forecasts.create_forecast_version(
        ap.session, ap.u(PREPARER), ap.mcuk, "Test forecast", budget.id, through
    )
    return version


__all__ = [
    "APPROVER",
    "BUDGET_CSV",
    "FISCAL_YEAR",
    "POSTINGS",
    "PREPARER",
    "THIRD",
    "approved_forecast",
    "build_pack_world",
    "csv_rows",
    "demo",
    "gl_world",
    "journal_count",
    "line",
    "post_actuals",
    "post_journal",
    "seed_definitions",
    "small_budget",
]
