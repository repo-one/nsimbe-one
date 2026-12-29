"""Integrity block carried by every statement response (plan AC1) and its ledger-side queries.

Every check reads `ledger_entries` (or the statement lines built from them), never a stored figure:
- `ledger_balanced`: total debits = total credits of the company's ledger entries to the date;
- `no_unmapped_accounts`: no chart account outside the statement definition has a balance or
  movement (such an account is shown as "Unmapped accounts", never dropped);
- `profit_agrees`: the statement's profit equals the sum of every income, cost and finance account
  of the ledger for the same range (mapped or not), so the P&L, the balance sheet and the cash
  flow agree and an unmapped account cannot hide;
- `balance_sheet_balances`: net assets = total equity (balance sheet);
- `cash_reconciled`: balance sheet cash covers every bank GL account and equals the ledger; on the
  cash flow, opening cash + net increase = ledger cash at the end (no "Unclassified movement");
- `trial_balance_matches_ledger`: the closing column equals Day 2's trial balance engine.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.reporting.definitions import PL_TYPES, UnmappedAccount
from app.models import ChartOfAccount, LedgerEntry


@dataclass(frozen=True)
class IntegrityCheck:
    code: str
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class Integrity:
    ok: bool
    checks: list[IntegrityCheck]
    unmapped_accounts: list[UnmappedAccount] = field(default_factory=list)

    def check(self, code: str) -> IntegrityCheck | None:
        return next((c for c in self.checks if c.code == code), None)


def build_integrity(
    checks: list[IntegrityCheck], unmapped: list[UnmappedAccount] | None = None
) -> Integrity:
    return Integrity(ok=all(c.ok for c in checks), checks=checks, unmapped_accounts=unmapped or [])


def merge_integrity(*blocks: Integrity) -> Integrity:
    """One block from several (a pack): each check code once, failing if any block failed it."""
    checks: dict[str, IntegrityCheck] = {}
    unmapped: dict[str, UnmappedAccount] = {}
    for block in blocks:
        for item in block.checks:
            seen = checks.get(item.code)
            if seen is None or (seen.ok and not item.ok):
                checks[item.code] = item
        for account in block.unmapped_accounts:
            unmapped.setdefault(account.code, account)
    return build_integrity(list(checks.values()), list(unmapped.values()))


def ledger_balanced(session: Session, company_id: int, as_at: date) -> IntegrityCheck:
    debit, credit = session.execute(
        select(
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
            func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
        ).where(LedgerEntry.company_id == company_id, LedgerEntry.gl_date <= as_at)
    ).one()
    return IntegrityCheck(
        "ledger_balanced",
        debit == credit,
        "Total debits equal total credits."
        if debit == credit
        else f"Total debits {debit} differ from total credits {credit} (minor units).",
    )


def ledger_profit(session: Session, company_id: int, date_from: date | None, date_to: date) -> int:
    """Credits minus debits on every income, cost-of-sales, expense and finance account of the
    company in the range: the profit the ledger itself shows, whatever the statement mapping."""
    query = (
        select(func.coalesce(func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor), 0))
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            LedgerEntry.company_id == company_id,
            LedgerEntry.gl_date <= date_to,
            ChartOfAccount.account_type.in_(PL_TYPES),
        )
    )
    if date_from is not None:
        query = query.where(LedgerEntry.gl_date >= date_from)
    return int(session.execute(query).scalar_one())


def agreement_check(code: str, label: str, left: int, right: int) -> IntegrityCheck:
    ok = left == right
    return IntegrityCheck(
        code,
        ok,
        f"{label} agree." if ok else f"{label} differ: {left} and {right} (minor units).",
    )
