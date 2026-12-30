"""Automated control evaluators (Day 9, plan D5). One function per evaluator.

Each reads the LIVE ledger and the earlier days' engines when it is asked; nothing here stores a
balance or a pass flag. An evaluator takes `(session, company_id, period, parameters)` and returns
an `Outcome`: whether the control passes, the measured values (JSON-serialisable, integer minor
units, debit positive) and a short message. The pass conditions are the control texts of
scenario H section 1.3 (the register in `app.demo_data.controls` carries them verbatim):

- `journals_balance` (CC1): every posted journal with a GL date in the period has total debits =
  total credits in functional currency, and in transaction currency where the journal is in one
  currency;
- `bank_reconciliation_signed_off` (CC2): the latest reconciliation session of the bank account
  with a statement date in the period is `closed` (signed off) with an unreconciled difference of
  0, and its reconciled (adjusted) ledger balance still equals the current ledger balance of the
  account at the period end (otherwise it is stale);
- `bank_statement_agrees` (CC3): the ledger balance of the bank's GL account in the bank
  account's own currency (Dr - Cr of the transaction amounts, at the statement date) equals the
  closing balance of the latest imported statement of that account that ends in the period; no
  statement fails; no bank account bound (the entity holds no foreign-currency account) passes;
- `ap_subledger_agrees` / `ar_subledger_agrees` (CC4, CC5): Day 4's `subledger_balance` of the
  control account equals the ledger balance of that account at the period end;
- `fx_revaluation_posted` (CC6): the period's FX revaluation exists and is `posted`; a company
  with no foreign-currency monetary item at the period end passes with "nothing to revalue";
- `payroll_journal_posted` (CC7): every approved or paid payroll run with a GL date in the period
  has its payroll journal posted; no such run passes with "no payroll run";
- `suspense_cleared` (CC8): the suspense account balance at the period end is 0;
- `trial_balance_balances` (CC9): the Day 2 trial balance at the period end has total debits =
  total credits.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.engines.banking.balance_sheet import subledger_balance
from app.engines.fx.positions import monetary_items
from app.engines.ledger.queries import account_balance, trial_balance
from app.models import (
    BankAccount,
    BankStatement,
    ChartOfAccount,
    FinancialPeriod,
    FxRevaluation,
    JournalHeader,
    LedgerEntry,
    PayrollRun,
    ReconciliationSession,
)

SUSPENSE_ACCOUNT = "2900"


@dataclass(frozen=True)
class Outcome:
    passed: bool
    measured: dict[str, Any] = field(default_factory=dict)
    message: str = ""


def _money(minor: int) -> str:
    sign = "-" if minor < 0 else ""
    whole, cents = divmod(abs(minor), 100)
    return f"{sign}{whole:,}.{cents:02d}"


def _bank_account(session: Session, company_id: int, code: object) -> BankAccount | None:
    if not isinstance(code, str) or not code:
        return None
    account = session.scalars(select(BankAccount).where(BankAccount.code == code)).first()
    return account if account is not None and account.company_id == company_id else None


def _gl_code(session: Session, bank_account: BankAccount) -> str:
    return session.get(ChartOfAccount, bank_account.gl_account_id).code


def _bad_parameter(name: str, value: object) -> Outcome:
    return Outcome(False, {"parameter": name, "value": value}, f"Parameter {name} is not usable.")


# --- CC1 ------------------------------------------------------------------------------------


def journals_balance(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    debit = func.sum(LedgerEntry.debit_minor)
    credit = func.sum(LedgerEntry.credit_minor)
    transaction_debit = func.sum(
        case((LedgerEntry.debit_minor > 0, LedgerEntry.transaction_amount_minor), else_=0)
    )
    transaction_credit = func.sum(
        case((LedgerEntry.debit_minor > 0, 0), else_=LedgerEntry.transaction_amount_minor)
    )
    rows = session.execute(
        select(
            LedgerEntry.journal_id,
            debit,
            credit,
            func.count(func.distinct(LedgerEntry.transaction_currency_code)),
            transaction_debit,
            transaction_credit,
        )
        .where(
            LedgerEntry.company_id == company_id,
            LedgerEntry.gl_date >= period.start_date,
            LedgerEntry.gl_date <= period.end_date,
        )
        .group_by(LedgerEntry.journal_id)
        .order_by(LedgerEntry.journal_id)
    ).all()
    numbers = {
        journal_id: number
        for journal_id, number in session.execute(
            select(JournalHeader.id, JournalHeader.journal_number).where(
                JournalHeader.id.in_([row[0] for row in rows])
            )
        )
    }
    unbalanced = []
    for journal_id, dr, cr, currencies, txn_dr, txn_cr in rows:
        functional_ok = dr == cr
        transaction_ok = currencies != 1 or txn_dr == txn_cr
        if not (functional_ok and transaction_ok):
            unbalanced.append(
                {
                    "journal_id": journal_id,
                    "journal_number": numbers.get(journal_id),
                    "debit_minor": dr,
                    "credit_minor": cr,
                    "transaction_debit_minor": txn_dr,
                    "transaction_credit_minor": txn_cr,
                }
            )
    measured: dict[str, Any] = {"journals_checked": len(rows), "unbalanced_count": len(unbalanced)}
    if unbalanced:
        measured["unbalanced"] = unbalanced
        return Outcome(False, measured, f"{len(unbalanced)} posted journal(s) do not balance.")
    return Outcome(True, measured, f"All {len(rows)} posted journals of the period balance.")


# --- CC2 ------------------------------------------------------------------------------------


def bank_reconciliation_signed_off(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    bank = _bank_account(session, company_id, parameters.get("bank_account"))
    if bank is None:
        return _bad_parameter("bank_account", parameters.get("bank_account"))
    gl_code = _gl_code(session, bank)
    ledger = account_balance(
        session, company_id, gl_code, period.end_date, transaction_currency=bank.currency_code
    )
    measured: dict[str, Any] = {
        "bank_account": bank.code,
        "gl_account": gl_code,
        "currency": bank.currency_code,
        "ledger_minor": ledger,
        "session_number": None,
        "session_status": None,
        "reconciled_ledger_minor": None,
        "unreconciled_difference_minor": None,
    }
    latest = session.scalars(
        select(ReconciliationSession)
        .where(
            ReconciliationSession.bank_account_id == bank.id,
            ReconciliationSession.period_end >= period.start_date,
            ReconciliationSession.period_end <= period.end_date,
        )
        .order_by(ReconciliationSession.period_end.desc(), ReconciliationSession.id.desc())
    ).first()
    if latest is None:
        return Outcome(False, measured, f"No reconciliation of {bank.code} ends in the period.")
    measured.update(
        session_number=latest.session_number,
        session_status=latest.status,
        reconciled_ledger_minor=latest.adjusted_ledger_minor,
        unreconciled_difference_minor=latest.unreconciled_difference_minor,
    )
    if latest.status != "closed":
        return Outcome(
            False,
            measured,
            f"Reconciliation {latest.session_number} is {latest.status}, not signed off.",
        )
    if latest.unreconciled_difference_minor != 0:
        return Outcome(
            False,
            measured,
            f"Reconciliation {latest.session_number} has an unreconciled difference of "
            f"{_money(latest.unreconciled_difference_minor)}.",
        )
    if latest.adjusted_ledger_minor != ledger:
        return Outcome(
            False,
            measured,
            f"Reconciliation {latest.session_number} is stale: it reconciled a ledger of "
            f"{_money(latest.adjusted_ledger_minor)} but the ledger is now {_money(ledger)}.",
        )
    return Outcome(
        True,
        measured,
        f"Reconciliation {latest.session_number} is signed off with no difference and agrees "
        "with the ledger.",
    )


# --- CC3 ------------------------------------------------------------------------------------


def bank_statement_agrees(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    if not parameters.get("bank_account"):
        return Outcome(
            True,
            {"bank_account": None},
            "No foreign-currency bank account is bound to this control.",
        )
    bank = _bank_account(session, company_id, parameters.get("bank_account"))
    if bank is None:
        return _bad_parameter("bank_account", parameters.get("bank_account"))
    gl_code = _gl_code(session, bank)
    measured: dict[str, Any] = {
        "bank_account": bank.code,
        "gl_account": gl_code,
        "currency": bank.currency_code,
        "ledger_txn_minor": None,
        "statement_closing_minor": None,
        "statement_reference": None,
        "statement_date": None,
    }
    statement = session.scalars(
        select(BankStatement)
        .where(
            BankStatement.bank_account_id == bank.id,
            BankStatement.period_end >= period.start_date,
            BankStatement.period_end <= period.end_date,
        )
        .order_by(BankStatement.period_end.desc(), BankStatement.id.desc())
    ).first()
    if statement is None:
        measured["ledger_txn_minor"] = account_balance(
            session,
            company_id,
            gl_code,
            period.end_date,
            transaction_currency=bank.currency_code,
        )
        return Outcome(
            False, measured, f"No statement of {bank.code} has been imported for the period."
        )
    ledger = account_balance(
        session,
        company_id,
        gl_code,
        statement.period_end,
        transaction_currency=bank.currency_code,
    )
    measured.update(
        ledger_txn_minor=ledger,
        statement_closing_minor=statement.closing_balance_minor,
        statement_reference=statement.statement_reference,
        statement_date=statement.period_end.isoformat(),
    )
    if ledger != statement.closing_balance_minor:
        return Outcome(
            False,
            measured,
            f"Ledger {bank.currency_code} {_money(ledger)} differs from statement "
            f"{statement.statement_reference} {_money(statement.closing_balance_minor)}.",
        )
    return Outcome(
        True,
        measured,
        f"Ledger {bank.currency_code} balance agrees with statement "
        f"{statement.statement_reference}.",
    )


# --- CC4, CC5 -------------------------------------------------------------------------------


def _subledger_agrees(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict, label: str
) -> Outcome:
    account = parameters.get("account")
    if not isinstance(account, str) or not account:
        return _bad_parameter("account", account)
    control = account_balance(session, company_id, account, period.end_date)
    sub = subledger_balance(session, company_id, account, period.end_date)
    difference = control - sub
    measured = {
        "account": account,
        "control_balance_minor": control,
        "subledger_balance_minor": sub,
        "difference_minor": difference,
    }
    if difference != 0:
        return Outcome(
            False,
            measured,
            f"{label} sub-ledger differs from {account} by {_money(difference)}.",
        )
    return Outcome(True, measured, f"{label} sub-ledger equals the {account} control account.")


def ap_subledger_agrees(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    return _subledger_agrees(session, company_id, period, parameters, "AP")


def ar_subledger_agrees(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    return _subledger_agrees(session, company_id, period, parameters, "AR")


# --- CC6 ------------------------------------------------------------------------------------


def fx_revaluation_posted(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    revaluation = session.scalars(
        select(FxRevaluation)
        .where(
            FxRevaluation.company_id == company_id,
            FxRevaluation.period_id == period.id,
            FxRevaluation.status != "rejected",
        )
        .order_by(FxRevaluation.id.desc())
    ).first()
    if revaluation is None:
        items = monetary_items(session, company_id, period.end_date)
        measured = {
            "revaluation_number": None,
            "status": None,
            "journal_number": None,
            "foreign_currency_items": len(items),
        }
        if not items:
            return Outcome(
                True,
                measured,
                "Nothing to revalue: no foreign-currency monetary item at the period end.",
            )
        return Outcome(
            False,
            measured,
            f"No FX revaluation exists for the period; {len(items)} foreign-currency monetary "
            "item(s) are held.",
        )
    journal = session.get(JournalHeader, revaluation.journal_id)
    measured = {
        "revaluation_number": revaluation.revaluation_number,
        "status": revaluation.status,
        "journal_number": journal.journal_number if journal else None,
        "journal_status": journal.status if journal else None,
    }
    if revaluation.status != "posted":
        return Outcome(
            False,
            measured,
            f"Revaluation {revaluation.revaluation_number} is {revaluation.status}, not posted.",
        )
    return Outcome(True, measured, f"Revaluation {revaluation.revaluation_number} is posted.")


# --- CC7 ------------------------------------------------------------------------------------


def payroll_journal_posted(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    runs = session.scalars(
        select(PayrollRun)
        .where(
            PayrollRun.company_id == company_id,
            PayrollRun.gl_date >= period.start_date,
            PayrollRun.gl_date <= period.end_date,
            PayrollRun.status.in_(("approved", "paid")),
        )
        .order_by(PayrollRun.id)
    ).all()
    if not runs:
        return Outcome(True, {"runs": []}, "No payroll run is approved in the period.")
    rows = []
    for run in runs:
        journal = session.get(JournalHeader, run.journal_id) if run.journal_id else None
        rows.append(
            {
                "run_number": run.run_number,
                "run_status": run.status,
                "journal_number": journal.journal_number if journal else None,
                "journal_status": journal.status if journal else None,
            }
        )
    missing = [r["run_number"] for r in rows if r["journal_status"] != "posted"]
    if missing:
        return Outcome(
            False, {"runs": rows}, f"Payroll journal not posted for run(s) {', '.join(missing)}."
        )
    return Outcome(True, {"runs": rows}, f"Payroll journal posted for {len(rows)} run(s).")


# --- CC8 ------------------------------------------------------------------------------------


def suspense_cleared(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    account = parameters.get("account") or SUSPENSE_ACCOUNT
    balance = account_balance(session, company_id, account, period.end_date)
    measured = {"account": account, "balance_minor": balance}
    if balance != 0:
        return Outcome(False, measured, f"Suspense account {account} holds {_money(balance)}.")
    return Outcome(True, measured, f"Suspense account {account} is cleared.")


# --- CC9 ------------------------------------------------------------------------------------


def trial_balance_balances(
    session: Session, company_id: int, period: FinancialPeriod, parameters: dict
) -> Outcome:
    tb = trial_balance(session, company_id, period.end_date)
    measured = {
        "as_at": period.end_date.isoformat(),
        "total_debit_minor": tb.total_debit_minor,
        "total_credit_minor": tb.total_credit_minor,
    }
    if tb.total_debit_minor != tb.total_credit_minor:
        return Outcome(
            False,
            measured,
            f"Trial balance is out by {_money(tb.total_debit_minor - tb.total_credit_minor)}.",
        )
    return Outcome(True, measured, "Trial balance balances.")


Evaluator = Callable[[Session, int, FinancialPeriod, dict], Outcome]

EVALUATORS: dict[str, Evaluator] = {
    "journals_balance": journals_balance,
    "bank_reconciliation_signed_off": bank_reconciliation_signed_off,
    "bank_statement_agrees": bank_statement_agrees,
    "ap_subledger_agrees": ap_subledger_agrees,
    "ar_subledger_agrees": ar_subledger_agrees,
    "fx_revaluation_posted": fx_revaluation_posted,
    "payroll_journal_posted": payroll_journal_posted,
    "suspense_cleared": suspense_cleared,
    "trial_balance_balances": trial_balance_balances,
}
