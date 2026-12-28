"""Cash position (Day 5 AC12): bank balances per account, per company and for the group.

Per bank account at an as-at date (read-only, from POSTED ledger entries with GL date <= as_at on
the account's GL account in the account's currency; an entry in another currency is not part of
the account):

- `balance_minor`: the balance in the account currency, signed Dr +, EXCLUDING revaluation lines
  (journals of source `fx_revaluation`; they carry transaction 0 and only move the carrying amount);
- `carrying_minor`: the carrying amount in the company's functional currency, revaluation lines
  INCLUDED;
- the latest imported statement with period end <= as_at (closing balance and period end) and the
  last CLOSED reconciliation session's period end (<= as_at).

Per company: the sum of the carrying amounts (functional). Group: each company in its functional
currency, plus a group total in `group_currency` (default GBP) at the as-at rates ONLY when every
needed rate exists (company currency -> group currency, exact date, `rate_for`); otherwise the
total is None and `missing_rates` lists the pairs ("AEDGBP on 2026-10-31"). A company in the group
currency needs no rate (1.0000); a company with a zero total needs none either (group value 0).

Assumptions: bank accounts sharing one GL account (and currency) of a company each show that GL
account's ledger balance (the seed gives every account its own GL account). Inactive accounts are
listed only while they still hold a balance. Permissions per company are the API's job: pass only
the companies the caller may see.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.fx_rates import SAME_CURRENCY_RATE, rate_for
from app.engines.ledger.money import convert_half_up
from app.models import (
    BankAccount,
    BankStatement,
    ChartOfAccount,
    Company,
    JournalHeader,
    LedgerEntry,
    ReconciliationSession,
)

REVALUATION_SOURCE = "fx_revaluation"
GROUP_CURRENCY = "GBP"


def bank_balances(session: Session, bank: BankAccount, as_at: date) -> tuple[int, int]:
    """`(balance in the account currency excl. revaluation lines, carrying in functional)`, both
    signed Dr +, from the ledger up to and including `as_at`."""
    signed_transaction = case(
        (LedgerEntry.debit_minor > 0, LedgerEntry.transaction_amount_minor),
        else_=-LedgerEntry.transaction_amount_minor,
    )
    balance, carrying = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case((JournalHeader.source != REVALUATION_SOURCE, signed_transaction), else_=0)
                ),
                0,
            ),
            func.coalesce(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor), 0),
        )
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .where(
            LedgerEntry.company_id == bank.company_id,
            LedgerEntry.account_id == bank.gl_account_id,
            LedgerEntry.transaction_currency_code == bank.currency_code,
            LedgerEntry.gl_date <= as_at,
            JournalHeader.status == "posted",
        )
    ).one()
    return int(balance), int(carrying)


@dataclass(frozen=True)
class CashAccount:
    bank_account_id: int
    code: str
    name: str
    currency_code: str
    gl_account_code: str
    is_active: bool
    balance_minor: int
    carrying_minor: int
    latest_statement_closing_minor: int | None
    latest_statement_date: date | None
    last_reconciled_period_end: date | None


@dataclass
class CashCompany:
    company_id: int
    code: str
    short_name: str
    functional_currency: str
    accounts: list[CashAccount]
    total_functional_minor: int
    rate_to_group: str | None
    total_group_minor: int | None


@dataclass
class CashPositionReport:
    as_at: date
    group_currency: str
    companies: list[CashCompany] = field(default_factory=list)
    group_total_minor: int | None = None
    missing_rates: list[str] = field(default_factory=list)


def _account(session: Session, bank: BankAccount, as_at: date, gl_code: str) -> CashAccount:
    balance, carrying = bank_balances(session, bank, as_at)
    statement = session.execute(
        select(BankStatement.closing_balance_minor, BankStatement.period_end)
        .where(BankStatement.bank_account_id == bank.id, BankStatement.period_end <= as_at)
        .order_by(BankStatement.period_end.desc(), BankStatement.id.desc())
    ).first()
    reconciled = session.scalar(
        select(func.max(ReconciliationSession.period_end)).where(
            ReconciliationSession.bank_account_id == bank.id,
            ReconciliationSession.status == "closed",
            ReconciliationSession.period_end <= as_at,
        )
    )
    return CashAccount(
        bank_account_id=bank.id,
        code=bank.code,
        name=bank.name,
        currency_code=bank.currency_code,
        gl_account_code=gl_code,
        is_active=bool(bank.is_active),
        balance_minor=balance,
        carrying_minor=carrying,
        latest_statement_closing_minor=int(statement[0]) if statement else None,
        latest_statement_date=statement[1] if statement else None,
        last_reconciled_period_end=reconciled,
    )


def cash_position(
    session: Session,
    company_ids: Sequence[int],
    as_at: date,
    *,
    group_currency: str = GROUP_CURRENCY,
) -> CashPositionReport:
    """The cash position of the given companies at `as_at` (see the module docstring)."""
    if not isinstance(as_at, date) or hasattr(as_at, "hour"):
        raise DocumentError("invalid_date", "as_at must be a date (YYYY-MM-DD).", 422)
    companies = list(
        session.scalars(
            select(Company).where(Company.id.in_(list(company_ids))).order_by(Company.id)
        )
    )
    if len(companies) != len(set(company_ids)):
        raise DocumentError("not_found", "Company not found.", 404)
    codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    report = CashPositionReport(as_at=as_at, group_currency=group_currency)
    group_total = 0
    for company in companies:
        banks = list(
            session.scalars(
                select(BankAccount)
                .where(BankAccount.company_id == company.id)
                .order_by(BankAccount.code)
            )
        )
        accounts = []
        for bank in banks:
            account = _account(session, bank, as_at, codes[bank.gl_account_id])
            if bank.is_active or account.balance_minor or account.carrying_minor:
                accounts.append(account)
        total = sum(account.carrying_minor for account in accounts)
        functional = company.functional_currency_code
        rate: str | None
        group_value: int | None
        if functional == group_currency:
            rate, group_value = SAME_CURRENCY_RATE, total
        elif total == 0:
            rate, group_value = None, 0
        else:
            try:
                rate = rate_for(session, functional, group_currency, as_at)
                group_value = convert_half_up(total, rate)
            except DocumentError:
                rate, group_value = None, None
                report.missing_rates.append(f"{functional}{group_currency} on {as_at.isoformat()}")
        if group_value is not None:
            group_total += group_value
        report.companies.append(
            CashCompany(
                company_id=company.id,
                code=company.code,
                short_name=company.short_name,
                functional_currency=functional,
                accounts=accounts,
                total_functional_minor=total,
                rate_to_group=rate,
                total_group_minor=group_value,
            )
        )
    report.group_total_minor = None if report.missing_rates else group_total
    return report
