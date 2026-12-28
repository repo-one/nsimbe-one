"""Payroll journals (PART 6 `prepare_payroll_journal`): the run journal (G-J1) and net pay (G-J2).

The run journal is aggregated by account with NO dimensions (no project, cost centre or
counterparty: cost allocation is a memo, `allocation.py`). Line order: expense debits (salaries
6000, overtime 6010, allowances 6020, employer NIC 6100, employer pension 6110), then credits
(PAYE and NIC payable 2210, pension payable 2220, post-tax deduction accounts by code, net wages
payable 2230). Zero lines are omitted. Total Dr = total employer cost = total Cr.

The account mapping is posting configuration, not a payroll rule; the rule percentages and
thresholds come from the stored rule set in `calculator.py`. Deductions are split by the account of
the pay element that produced them (1190 for a loan repayment); if the elements no longer add up to
the stored total (changed after the run was calculated) the journal is refused: recalculate.

Lines are returned in the YAML shape (`line`, `account`, `side`, `txn_currency`,
`txn_amount_minor`, `rate`, `functional_amount_minor`, `dimensions`) and as `SubledgerLine`s.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.subledger import SubledgerLine
from app.engines.payroll import inputs as payroll_inputs
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Employee,
    PayrollComponent,
    PayrollEmployee,
    PayrollRun,
)

SALARY_ACCOUNT = "6000"
OVERTIME_ACCOUNT = "6010"
ALLOWANCES_ACCOUNT = "6020"
EMPLOYER_NIC_ACCOUNT = "6100"
EMPLOYER_PENSION_ACCOUNT = "6110"
PAYE_NIC_ACCOUNT = "2210"
PENSION_ACCOUNT = "2220"
NET_WAGES_ACCOUNT = "2230"
RATE = "1.0000"


def component_totals(session: Session, run_id: int) -> dict[str, int]:
    """Σ of every payslip component of the run, by key."""
    return {
        component: total
        for component, total in session.execute(
            select(PayrollComponent.component, func.sum(PayrollComponent.amount_minor))
            .where(PayrollComponent.run_id == run_id)
            .group_by(PayrollComponent.component)
        )
    }


def deduction_split(session: Session, run: PayrollRun) -> dict[str, int]:
    """Σ post-tax deductions of the run by GL account code, from the pay elements in force."""
    split: dict[str, int] = {}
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
            if item.kind == "post_tax_deduction":
                split[item.account_code] = split.get(item.account_code, 0) + item.amount_minor
    return split


def _shaped(lines: list[tuple[str, str, int]], currency: str) -> list[dict]:
    return [
        {
            "line": number,
            "account": account,
            "side": side,
            "txn_currency": currency,
            "txn_amount_minor": amount,
            "rate": RATE,
            "functional_amount_minor": amount,
            "dimensions": {},
        }
        for number, (account, side, amount) in enumerate(lines, start=1)
    ]


def _currency(session: Session, run: PayrollRun) -> str:
    return session.get(Company, run.company_id).functional_currency_code


def prepare_payroll_journal(session: Session, run: PayrollRun | int) -> dict:
    """The run journal (G-J1 shape) from the run's stored payslip components."""
    if isinstance(run, int):
        run = session.get(PayrollRun, run)
        if run is None:
            raise DocumentError("not_found", "Payroll run not found.", 404)
    totals = component_totals(session, run.id)
    if not totals:
        raise DocumentError(
            "run_not_calculated", f"Payroll run {run.run_number} has no payslips yet.", 409
        )
    split = deduction_split(session, run)
    other = totals.get("other_deductions_minor", 0)
    if sum(split.values()) != other:
        raise DocumentError(
            "deductions_changed",
            "The employees' post-tax deductions no longer add up to the calculated run; "
            "recalculate the run.",
            409,
            {"calculated_minor": other, "current_minor": sum(split.values())},
        )
    paye_nic = (
        totals["income_tax_minor"] + totals["employee_nic_minor"] + totals["employer_nic_minor"]
    )
    pensions = totals["employee_pension_minor"] + totals["employer_pension_minor"]
    wanted: list[tuple[str, str, int]] = [
        (SALARY_ACCOUNT, "Dr", totals["salary_minor"]),
        (OVERTIME_ACCOUNT, "Dr", totals["overtime_minor"]),
        (ALLOWANCES_ACCOUNT, "Dr", totals["allowances_minor"]),
        (EMPLOYER_NIC_ACCOUNT, "Dr", totals["employer_nic_minor"]),
        (EMPLOYER_PENSION_ACCOUNT, "Dr", totals["employer_pension_minor"]),
        (PAYE_NIC_ACCOUNT, "Cr", paye_nic),
        (PENSION_ACCOUNT, "Cr", pensions),
        *((account, "Cr", split[account]) for account in sorted(split)),
        (NET_WAGES_ACCOUNT, "Cr", totals["net_pay_minor"]),
    ]
    present = [line for line in wanted if line[2] > 0]
    currency = _currency(session, run)
    shaped = _shaped(present, currency)
    debits = sum(line["functional_amount_minor"] for line in shaped if line["side"] == "Dr")
    credits = sum(line["functional_amount_minor"] for line in shaped if line["side"] == "Cr")
    if debits != credits or debits != totals["employer_cost_minor"]:
        raise DocumentError(
            "journal_unbalanced",
            "The payroll journal does not balance to the employer cost.",
            500,
            {"debit_minor": debits, "credit_minor": credits},
        )
    return {
        "run_number": run.run_number,
        "company_id": run.company_id,
        "gl_date": run.gl_date.isoformat(),
        "description": f"Payroll {run.run_number}",
        "source": "payroll",
        "lines": shaped,
        "totals": {"dr_functional_minor": debits, "cr_functional_minor": credits},
    }


def bank_gl_code(session: Session, run: PayrollRun) -> str:
    return session.scalars(
        select(ChartOfAccount.code)
        .join(BankAccount, BankAccount.gl_account_id == ChartOfAccount.id)
        .where(BankAccount.id == run.bank_account_id)
    ).one()


def prepare_net_pay_journal(session: Session, run: PayrollRun) -> dict:
    """Net pay (G-J2 shape): Dr 2230 net wages payable / Cr the run's bank account GL, dated the
    pay date. No dimensions: a bank reference arrives only from a bank match."""
    net = run.total_net_pay_minor
    if net <= 0:
        raise DocumentError("nothing_to_pay", f"Run {run.run_number} has no net pay.", 409)
    shaped = _shaped(
        [(NET_WAGES_ACCOUNT, "Dr", net), (bank_gl_code(session, run), "Cr", net)],
        _currency(session, run),
    )
    return {
        "run_number": run.run_number,
        "company_id": run.company_id,
        "gl_date": run.pay_date.isoformat(),
        "description": f"Net pay {run.run_number}",
        "source": "payroll",
        "lines": shaped,
        "totals": {"dr_functional_minor": net, "cr_functional_minor": net},
    }


def to_subledger_lines(prepared: dict) -> list[SubledgerLine]:
    return [
        SubledgerLine(
            account_code=line["account"],
            side=line["side"],
            currency_code=line["txn_currency"],
            transaction_amount_minor=line["txn_amount_minor"],
            exchange_rate=line["rate"],
            functional_amount_minor=line["functional_amount_minor"],
        )
        for line in prepared["lines"]
    ]
