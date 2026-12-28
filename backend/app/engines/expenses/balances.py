"""2240 Employee expenses payable: the expense sub-ledger per employee against the ledger (AC11).

Sub-ledger = what the expense documents say is owed to each employee at `as_at`: approved claims
whose journal GL date is on or before `as_at`, less claims whose reimbursement batch journal GL date
is on or before `as_at`. Ledger = POSTED 2240 ledger entries of the company with GL date <=
`as_at`, credit minus debit, per counterparty (employee number). The two are computed
independently, so a difference is a real finding (an entry on 2240 that no claim or batch explains,
or a document without its entry). A positive balance is owed to the employee. Read-only.
"""

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ap._common import err, get_company
from app.models import (
    ChartOfAccount,
    Employee,
    ExpenseReimbursementBatch,
    ExpenseReport,
    JournalHeader,
    LedgerEntry,
)

ACCOUNT = "2240"


def employee_payable_balances(session: Session, company_id: int, as_at: date) -> dict[str, Any]:
    """Per employee `{claimed, reimbursed, subledger, ledger, difference}` and the totals, with
    `ledger_total` over every 2240 entry (including any on a counterparty that is not an
    employee-with-claims) so `difference_total` also catches those. Amounts in minor units."""
    company = get_company(session, company_id)
    account = session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == ACCOUNT)).first()
    if account is None:
        raise err("unknown_account", f"Account {ACCOUNT} does not exist.", 422)
    employees = {
        e.id: e for e in session.scalars(select(Employee).where(Employee.company_id == company.id))
    }
    claimed: dict[str, int] = {}
    reimbursed: dict[str, int] = {}
    for claim, _gl_date in session.execute(
        select(ExpenseReport, JournalHeader.gl_date)
        .join(JournalHeader, JournalHeader.id == ExpenseReport.journal_id)
        .where(
            ExpenseReport.company_id == company.id,
            ExpenseReport.status.in_(("approved", "paid")),
            JournalHeader.gl_date <= as_at,
        )
    ):
        number = employees[claim.employee_id].employee_number
        claimed[number] = claimed.get(number, 0) + claim.total_minor
    for claim, _gl_date in session.execute(
        select(ExpenseReport, JournalHeader.gl_date)
        .join(
            ExpenseReimbursementBatch,
            ExpenseReimbursementBatch.id == ExpenseReport.reimbursement_batch_id,
        )
        .join(JournalHeader, JournalHeader.id == ExpenseReimbursementBatch.journal_id)
        .where(
            ExpenseReport.company_id == company.id,
            ExpenseReport.status == "paid",
            JournalHeader.gl_date <= as_at,
        )
    ):
        number = employees[claim.employee_id].employee_number
        reimbursed[number] = reimbursed.get(number, 0) + claim.total_minor
    ledger: dict[str, int] = {}
    ledger_total = 0
    for entry in session.scalars(
        select(LedgerEntry)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .where(
            LedgerEntry.company_id == company.id,
            LedgerEntry.account_id == account.id,
            LedgerEntry.gl_date <= as_at,
            JournalHeader.status == "posted",
        )
    ):
        signed = entry.credit_minor - entry.debit_minor
        ledger_total += signed
        key = entry.counterparty_code or ""
        ledger[key] = ledger.get(key, 0) + signed
    rows = []
    for number in sorted(set(claimed) | set(reimbursed) | set(ledger)):
        subledger = claimed.get(number, 0) - reimbursed.get(number, 0)
        rows.append(
            {
                "employee_number": number or None,
                "claimed_minor": claimed.get(number, 0),
                "reimbursed_minor": reimbursed.get(number, 0),
                "subledger_minor": subledger,
                "ledger_minor": ledger.get(number, 0),
                "difference_minor": subledger - ledger.get(number, 0),
            }
        )
    subledger_total = sum(row["subledger_minor"] for row in rows)
    return {
        "company_id": company.id,
        "as_at": as_at,
        "account": ACCOUNT,
        "rows": rows,
        "subledger_total_minor": subledger_total,
        "ledger_total_minor": ledger_total,
        "difference_total_minor": subledger_total - ledger_total,
        "note": "Positive = owed to the employee (credit balance). Amounts in company currency.",
    }
