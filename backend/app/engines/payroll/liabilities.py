"""Payroll liabilities at an as-at date, reconciled to the ledger (AC5, AC11).

Per account the workforce sub-ledger is built from the payroll runs (APPROVED or PAID, GL date <=
as-at; the liability exists once the run journal is posted):

- 2210 PAYE and NIC payable = income tax + employee NIC + employer NIC;
- 2220 Pension contributions payable = employee pension + employer pension;
- 2230 Net wages payable = net pay, less net pay journals dated on or before the as-at date;
- 1190 Employee loans = the loans register (`loans.py`).

Liabilities are shown as credit balances (positive = owed), 1190 as a debit balance. The ledger side
is the posted entries of the company with GL date <= as-at, whatever their source, so a settlement
journal (November, not built on Day 7) or a stray manual journal shows as a difference. The
difference is `ledger - sub-ledger` (0 for the bar data).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.payroll import loans
from app.engines.payroll.journal import component_totals
from app.models import JournalHeader, PayrollRun

ACCOUNTS = (
    ("2210", "PAYE and NIC payable"),
    ("2220", "Pension contributions payable"),
    ("2230", "Net wages payable"),
    ("1190", "Employee loans"),
)


def run_liabilities(session: Session, run: PayrollRun) -> dict:
    totals = component_totals(session, run.id)
    paye_nic = (
        totals.get("income_tax_minor", 0)
        + totals.get("employee_nic_minor", 0)
        + totals.get("employer_nic_minor", 0)
    )
    pensions = totals.get("employee_pension_minor", 0) + totals.get("employer_pension_minor", 0)
    return {
        "paye_nic_minor": paye_nic,
        "pension_minor": pensions,
        "net_wages_minor": run.total_net_pay_minor,
    }


def payroll_liabilities(session: Session, company_id: int, as_at: date) -> dict:
    runs = list(
        session.scalars(
            select(PayrollRun)
            .where(
                PayrollRun.company_id == company_id,
                PayrollRun.status.in_(("approved", "paid")),
                PayrollRun.gl_date <= as_at,
            )
            .order_by(PayrollRun.gl_date, PayrollRun.id)
        )
    )
    paye_nic = pension = net_wages = 0
    run_rows = []
    for run in runs:
        amounts = run_liabilities(session, run)
        net_paid = 0
        if run.net_pay_journal_id is not None:
            journal = session.get(JournalHeader, run.net_pay_journal_id)
            if journal.gl_date <= as_at:
                net_paid = amounts["net_wages_minor"]
        paye_nic += amounts["paye_nic_minor"]
        pension += amounts["pension_minor"]
        net_wages += amounts["net_wages_minor"] - net_paid
        run_rows.append(
            {
                "run_id": run.id,
                "run_number": run.run_number,
                "status": run.status,
                "gl_date": run.gl_date.isoformat(),
                **amounts,
                "net_wages_paid_minor": net_paid,
                "net_wages_unpaid_minor": amounts["net_wages_minor"] - net_paid,
            }
        )
    register = loans.loan_register(session, company_id, as_at)
    sub_ledger = {
        "2210": paye_nic,
        "2220": pension,
        "2230": net_wages,
        "1190": register["total_balance_minor"],
    }
    accounts = []
    for code, name in ACCOUNTS:
        balance = loans.ledger_balance(session, company_id, code, as_at)
        ledger = balance if code == "1190" else -balance
        accounts.append(
            {
                "account": code,
                "name": name,
                "ledger_minor": ledger,
                "subledger_minor": sub_ledger[code],
                "difference_minor": ledger - sub_ledger[code],
            }
        )
    return {
        "company_id": company_id,
        "as_at": as_at.isoformat(),
        "accounts": accounts,
        "runs": run_rows,
        "loans": register,
        "note": (
            "Settlement of PAYE/NIC and pension liabilities to HMRC and the pension provider "
            "is not built; the sub-ledger shows the amounts owed per run."
        ),
    }
