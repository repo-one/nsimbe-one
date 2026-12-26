"""Read queries computed from ledger_entries only (drafts, pending and rejected never count)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.engines.ledger.service import JournalError
from app.models import (
    ChartOfAccount,
    Company,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    Project,
)


@dataclass(frozen=True)
class TrialBalanceRow:
    account_id: int
    code: str
    name: str
    account_type: str
    debit_minor: int
    credit_minor: int


@dataclass(frozen=True)
class TrialBalance:
    company_id: int
    currency_code: str
    as_at: date
    rows: list[TrialBalanceRow]
    total_debit_minor: int
    total_credit_minor: int
    is_balanced: bool


@dataclass(frozen=True)
class LedgerLine:
    id: int
    gl_date: date
    journal_id: int
    journal_number: str | None
    line_number: int
    description: str | None
    project_code: str | None
    counterparty_code: str | None
    reference: str | None
    bank_ref: str | None
    debit_minor: int
    credit_minor: int
    running_balance_minor: int  # signed, Dr positive


@dataclass(frozen=True)
class AccountLedger:
    company_id: int
    currency_code: str
    account: ChartOfAccount
    date_from: date | None
    date_to: date | None
    opening_balance_minor: int  # signed, Dr positive
    entries: list[LedgerLine] = field(default_factory=list)
    total_debit_minor: int = 0
    total_credit_minor: int = 0
    closing_balance_minor: int = 0


def _company(session: Session, company_id: int) -> Company:
    company = session.get(Company, company_id)
    if company is None:
        raise JournalError("not_found", "Company not found.", 404)
    return company


def trial_balance(
    session: Session, company_id: int, as_at: date, include_zero: bool = False
) -> TrialBalance:
    """Cumulative balances to `as_at` (Day 2 has no year-end roll-forward; that is Day 9).

    A row's net balance goes in the debit column if debits exceed credits, else the credit column.
    Zero-balance accounts are omitted unless include_zero.
    """
    company = _company(session, company_id)
    totals = {
        account_id: (debit, credit)
        for account_id, debit, credit in session.execute(
            select(
                LedgerEntry.account_id,
                func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
                func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
            )
            .where(LedgerEntry.company_id == company_id, LedgerEntry.gl_date <= as_at)
            .group_by(LedgerEntry.account_id)
        )
    }
    rows: list[TrialBalanceRow] = []
    for account in session.scalars(select(ChartOfAccount).order_by(ChartOfAccount.code)):
        debit, credit = totals.get(account.id, (0, 0))
        net = debit - credit
        if net == 0 and not include_zero:
            continue
        rows.append(
            TrialBalanceRow(
                account_id=account.id,
                code=account.code,
                name=account.name,
                account_type=account.account_type,
                debit_minor=net if net > 0 else 0,
                credit_minor=-net if net < 0 else 0,
            )
        )
    total_debit = sum(row.debit_minor for row in rows)
    total_credit = sum(row.credit_minor for row in rows)
    return TrialBalance(
        company_id=company_id,
        currency_code=company.functional_currency_code,
        as_at=as_at,
        rows=rows,
        total_debit_minor=total_debit,
        total_credit_minor=total_credit,
        is_balanced=total_debit == total_credit,
    )


def account_balance(
    session: Session,
    company_id: int,
    account_code: str,
    as_at: date,
    *,
    transaction_currency: str | None = None,
    exclude_journal_ids: Iterable[int] = (),
) -> int:
    """Signed balance (debit +, credit -, minor units) of one account to `as_at` inclusive.

    Computed from posted ledger entries of the company only. Without `transaction_currency` it is
    the functional balance (`debit_minor - credit_minor`). With it, only entries whose
    transaction currency is that currency count and their TRANSACTION amounts are summed (signed
    by the side of the entry), so a revaluation line (transaction amount 0) adds nothing.
    `exclude_journal_ids` leaves the entries of those journals out (e.g. a reconciliation
    session's own adjustment journals). An unknown account code raises 404 `not_found`.
    """
    account_id = session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == account_code)
    ).first()
    if account_id is None:
        raise JournalError("not_found", "Account not found.", 404)
    if transaction_currency is None:
        amount = LedgerEntry.debit_minor - LedgerEntry.credit_minor
    else:
        amount = case(
            (LedgerEntry.debit_minor > 0, LedgerEntry.transaction_amount_minor),
            else_=-LedgerEntry.transaction_amount_minor,
        )
    query = select(func.coalesce(func.sum(amount), 0)).where(
        LedgerEntry.company_id == company_id,
        LedgerEntry.account_id == account_id,
        LedgerEntry.gl_date <= as_at,
    )
    if transaction_currency is not None:
        query = query.where(LedgerEntry.transaction_currency_code == transaction_currency)
    excluded = list(exclude_journal_ids)
    if excluded:
        query = query.where(LedgerEntry.journal_id.not_in(excluded))
    return int(session.execute(query).scalar_one())


def account_ledger(
    session: Session,
    company_id: int,
    account_id: int,
    date_from: date | None,
    date_to: date | None,
) -> AccountLedger:
    """Entries of one account between the dates (inclusive) with running and closing balance."""
    company = _company(session, company_id)
    account = session.get(ChartOfAccount, account_id)
    if account is None:
        raise JournalError("not_found", "Account not found.", 404)

    opening = 0
    if date_from is not None:
        opening = session.execute(
            select(
                func.coalesce(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor), 0)
            ).where(
                LedgerEntry.company_id == company_id,
                LedgerEntry.account_id == account_id,
                LedgerEntry.gl_date < date_from,
            )
        ).scalar_one()

    query = (
        select(
            LedgerEntry,
            JournalHeader.journal_number,
            JournalLine.line_number,
            JournalLine.description,
            Project.code,
        )
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .join(JournalLine, JournalLine.id == LedgerEntry.journal_line_id)
        .outerjoin(Project, Project.id == LedgerEntry.project_id)
        .where(LedgerEntry.company_id == company_id, LedgerEntry.account_id == account_id)
        .order_by(LedgerEntry.gl_date, LedgerEntry.id)
    )
    if date_from is not None:
        query = query.where(LedgerEntry.gl_date >= date_from)
    if date_to is not None:
        query = query.where(LedgerEntry.gl_date <= date_to)

    entries: list[LedgerLine] = []
    balance = opening
    total_debit = total_credit = 0
    for entry, number, line_number, description, project_code in session.execute(query):
        balance += entry.debit_minor - entry.credit_minor
        total_debit += entry.debit_minor
        total_credit += entry.credit_minor
        entries.append(
            LedgerLine(
                id=entry.id,
                gl_date=entry.gl_date,
                journal_id=entry.journal_id,
                journal_number=number,
                line_number=line_number,
                description=description,
                project_code=project_code,
                counterparty_code=entry.counterparty_code,
                reference=entry.reference,
                bank_ref=entry.bank_ref,
                debit_minor=entry.debit_minor,
                credit_minor=entry.credit_minor,
                running_balance_minor=balance,
            )
        )
    return AccountLedger(
        company_id=company_id,
        currency_code=company.functional_currency_code,
        account=account,
        date_from=date_from,
        date_to=date_to,
        opening_balance_minor=opening,
        entries=entries,
        total_debit_minor=total_debit,
        total_credit_minor=total_credit,
        closing_balance_minor=balance,
    )
