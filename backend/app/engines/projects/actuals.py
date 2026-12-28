"""Actual cost to date of a project (Day 6 AC5, lead decision D1).

`calculate_project_actuals(session, project_id, as_at)` = the approved take-on cost (take-on date
<= as_at) + POSTED ledger entries carrying the project on an account of type `cost_of_sales` or
`expense` with GL date <= as_at. Each ledger entry is signed (debit - credit) so a reversal nets
the original; accounts of type `finance` (FX gains and losses) are never project cost. Every line
is traceable: a take-on line names the take-on record, a ledger line names the journal (id, number),
its line number, account, GL date, counterparty and reference.

Returned: `total_minor`, `by_category` (all five cost categories), `take_on_minor`, `ledger_minor`,
`lines` (traceable, ordered take-on first, then by GL date and journal number), `take_on` (the
record's id and label or None). Reads only.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects._common import load_project
from app.engines.projects.categories import COST_CATEGORIES, category_for_account
from app.engines.projects.take_on import LABEL as TAKE_ON_LABEL
from app.models import (
    ChartOfAccount,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    ProjectCost,
    ProjectTakeOn,
)

COST_ACCOUNT_TYPES = ("cost_of_sales", "expense")


def approved_take_on(session: Session, project_id: int, as_at: date) -> ProjectTakeOn | None:
    return session.scalars(
        select(ProjectTakeOn).where(
            ProjectTakeOn.project_id == project_id,
            ProjectTakeOn.status == "approved",
            ProjectTakeOn.take_on_date <= as_at,
        )
    ).first()


def calculate_project_actuals(session: Session, project_id: int, as_at: date) -> dict:
    project = load_project(session, project_id)
    by_category = {category: 0 for category in COST_CATEGORIES}
    lines: list[dict] = []
    take_on_total = 0
    take_on = approved_take_on(session, project.id, as_at)
    if take_on is not None:
        for cost in session.scalars(
            select(ProjectCost).where(ProjectCost.take_on_id == take_on.id).order_by(ProjectCost.id)
        ):
            if cost.amount_minor == 0:
                continue
            by_category[cost.category] += cost.amount_minor
            take_on_total += cost.amount_minor
            lines.append(
                {
                    "source": "take_on",
                    "take_on_id": take_on.id,
                    "journal_id": None,
                    "journal_number": None,
                    "line_number": None,
                    "account_code": None,
                    "gl_date": take_on.take_on_date,
                    "category": cost.category,
                    "counterparty_code": None,
                    "reference": take_on.reference,
                    "description": TAKE_ON_LABEL,
                    "amount_minor": cost.amount_minor,
                }
            )
    ledger_total = 0
    rows = session.execute(
        select(LedgerEntry, ChartOfAccount, JournalHeader, JournalLine.line_number)
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .join(JournalLine, JournalLine.id == LedgerEntry.journal_line_id)
        .where(
            LedgerEntry.project_id == project.id,
            LedgerEntry.company_id == project.company_id,
            LedgerEntry.gl_date <= as_at,
            ChartOfAccount.account_type.in_(COST_ACCOUNT_TYPES),
            JournalHeader.status == "posted",
        )
        .order_by(LedgerEntry.gl_date, JournalHeader.journal_number, JournalLine.line_number)
    ).all()
    for entry, account, journal, line_number in rows:
        amount = entry.debit_minor - entry.credit_minor
        category = category_for_account(account.code)
        by_category[category] += amount
        ledger_total += amount
        lines.append(
            {
                "source": "ledger",
                "take_on_id": None,
                "journal_id": journal.id,
                "journal_number": journal.journal_number,
                "line_number": line_number,
                "account_code": account.code,
                "gl_date": entry.gl_date,
                "category": category,
                "counterparty_code": entry.counterparty_code,
                "reference": entry.reference,
                "description": journal.description,
                "amount_minor": amount,
            }
        )
    return {
        "project_id": project.id,
        "project_code": project.code,
        "as_at": as_at,
        "total_minor": take_on_total + ledger_total,
        "by_category": by_category,
        "take_on_minor": take_on_total,
        "ledger_minor": ledger_total,
        "take_on": (
            {"take_on_id": take_on.id, "reference": take_on.reference, "label": TAKE_ON_LABEL}
            if take_on
            else None
        ),
        "lines": lines,
    }
