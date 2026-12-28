"""Employee loans register (AC5): loan b/f, repayments from payroll, balance, and Σ loans vs 1190.

A loan's repayments are the loan-linked post-tax deduction pay elements (e.g. the season ticket
loan repayment) of every APPROVED or PAID payroll run dated after the loan's b/f date and on or
before the as-at date, for runs of the loan's employee. Σ loan balances is compared with the ledger
balance of account 1190 (posted entries, GL date <= as-at); the difference is shown
(0 for the bar data).
A repayment larger than the outstanding balance is refused at calculation (422 `loan_overpaid`).
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.payroll import inputs as payroll_inputs
from app.models import (
    ChartOfAccount,
    Employee,
    EmployeeLoan,
    LedgerEntry,
    PayrollEmployee,
    PayrollRun,
)

LOAN_ACCOUNT = "1190"
SETTLED_STATUSES = ("approved", "paid")


def ledger_balance(session: Session, company_id: int, account_code: str, as_at: date) -> int:
    """Debit minus credit of the posted ledger entries of an account, GL date <= as_at."""
    debit, credit = session.execute(
        select(
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
            func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
        )
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            LedgerEntry.company_id == company_id,
            ChartOfAccount.code == account_code,
            LedgerEntry.gl_date <= as_at,
        )
    ).one()
    return debit - credit


def run_loan_repayments(session: Session, run: PayrollRun) -> list[dict]:
    """Loan repayments the run makes: one row per (loan, employee), from the pay elements."""
    rows = []
    members = session.scalars(
        select(Employee)
        .join(PayrollEmployee, PayrollEmployee.employee_id == Employee.id)
        .where(PayrollEmployee.run_id == run.id)
        .order_by(Employee.employee_number)
    )
    for employee in members:
        for item in payroll_inputs.pay_elements(
            session, employee, run.pay_period_start, run.pay_period_end
        ):
            if item.kind == "post_tax_deduction" and item.employee_loan_id is not None:
                rows.append(
                    {
                        "loan_id": item.employee_loan_id,
                        "employee_id": employee.id,
                        "employee_number": employee.employee_number,
                        "name": item.name,
                        "amount_minor": item.amount_minor,
                    }
                )
    return rows


def _settled_runs(
    session: Session, company_id: int, after: date, as_at: date | None, exclude_run_id: int | None
) -> list[PayrollRun]:
    query = select(PayrollRun).where(
        PayrollRun.company_id == company_id,
        PayrollRun.status.in_(SETTLED_STATUSES),
        PayrollRun.gl_date > after,
    )
    if as_at is not None:
        query = query.where(PayrollRun.gl_date <= as_at)
    if exclude_run_id is not None:
        query = query.where(PayrollRun.id != exclude_run_id)
    return list(session.scalars(query.order_by(PayrollRun.gl_date, PayrollRun.id)))


def loan_repayments(
    session: Session,
    loan: EmployeeLoan,
    company_id: int,
    as_at: date | None = None,
    exclude_run_id: int | None = None,
) -> list[dict]:
    rows = []
    for run in _settled_runs(session, company_id, loan.bf_date, as_at, exclude_run_id):
        for item in run_loan_repayments(session, run):
            if item["loan_id"] == loan.id:
                rows.append(
                    {
                        "run_id": run.id,
                        "run_number": run.run_number,
                        "gl_date": run.gl_date.isoformat(),
                        "amount_minor": item["amount_minor"],
                    }
                )
    return rows


def loan_balance(
    session: Session,
    loan: EmployeeLoan,
    company_id: int,
    as_at: date | None = None,
    exclude_run_id: int | None = None,
) -> int:
    repaid = sum(
        row["amount_minor"]
        for row in loan_repayments(session, loan, company_id, as_at, exclude_run_id)
    )
    return loan.balance_bf_minor - repaid


def check_repayments_within_balance(session: Session, run: PayrollRun) -> None:
    """Refuse a run that would repay more than a loan's outstanding balance (before this run)."""
    per_loan: dict[int, list[dict]] = {}
    for item in run_loan_repayments(session, run):
        per_loan.setdefault(item["loan_id"], []).append(item)
    for loan_id, items in per_loan.items():
        loan = session.get(EmployeeLoan, loan_id)
        outstanding = loan_balance(session, loan, run.company_id, exclude_run_id=run.id)
        repayment = sum(item["amount_minor"] for item in items)
        if repayment > outstanding:
            number = items[0]["employee_number"]
            raise DocumentError(
                "loan_overpaid",
                f"The repayment for {number} ({repayment}) is more than the outstanding loan "
                f"balance ({outstanding}).",
                422,
                {
                    "employee_number": number,
                    "repayment_minor": repayment,
                    "balance_minor": outstanding,
                },
            )


def loan_register(session: Session, company_id: int, as_at: date) -> dict:
    """Every loan of the company's employees at `as_at`, with Σ and the 1190 ledger balance."""
    rows = session.execute(
        select(EmployeeLoan, Employee)
        .join(Employee, Employee.id == EmployeeLoan.employee_id)
        .where(Employee.company_id == company_id, EmployeeLoan.bf_date <= as_at)
        .order_by(Employee.employee_number, EmployeeLoan.id)
    ).all()
    loans = []
    total = 0
    for loan, employee in rows:
        repayments = loan_repayments(session, loan, company_id, as_at)
        balance = loan.balance_bf_minor - sum(item["amount_minor"] for item in repayments)
        total += balance
        loans.append(
            {
                "loan_id": loan.id,
                "employee_id": employee.id,
                "employee_number": employee.employee_number,
                "description": loan.description,
                "bf_date": loan.bf_date.isoformat(),
                "balance_bf_minor": loan.balance_bf_minor,
                "repayments": repayments,
                "repaid_minor": sum(item["amount_minor"] for item in repayments),
                "balance_minor": balance,
            }
        )
    ledger = ledger_balance(session, company_id, LOAN_ACCOUNT, as_at)
    return {
        "company_id": company_id,
        "as_at": as_at.isoformat(),
        "loans": loans,
        "total_balance_minor": total,
        "ledger_1190_minor": ledger,
        "difference_minor": total - ledger,
    }
