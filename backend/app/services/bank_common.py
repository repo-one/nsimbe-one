"""References shared by the Day 4 banking services: GL accounts, bank accounts, users, rules."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.banking.accounts import get_reconciliation_rules
from app.models import BankAccount, ChartOfAccount, ReconciliationSession
from app.schemas import bank as schemas
from app.schemas.documents import JournalLink
from app.services.documents import Users, journal_link

# Ledger balances of a bank account are "now": every posted entry counts.
MAX_DATE = date(2100, 12, 31)


class Refs:
    """Id -> reference lookups for one request (chart, bank accounts, users)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = Users(db)
        self._chart = {a.id: a for a in db.scalars(select(ChartOfAccount))}
        self._banks: dict[int, BankAccount] = {}

    def gl(self, account_id: int) -> schemas.GlAccountRef:
        account = self._chart[account_id]
        return schemas.GlAccountRef(id=account.id, code=account.code, name=account.name)

    def gl_by_code(self, code: str) -> schemas.GlAccountRef:
        account = next(a for a in self._chart.values() if a.code == code)
        return schemas.GlAccountRef(id=account.id, code=account.code, name=account.name)

    def gl_code(self, account_id: int) -> str:
        return self._chart[account_id].code

    def gl_type(self, account_id: int) -> str:
        return self._chart[account_id].account_type

    def bank_row(self, bank_account_id: int) -> BankAccount:
        if bank_account_id not in self._banks:
            self._banks[bank_account_id] = self.db.get(BankAccount, bank_account_id)
        return self._banks[bank_account_id]

    def bank(self, bank_account_id: int) -> schemas.BankAccountRef:
        row = self.bank_row(bank_account_id)
        return schemas.BankAccountRef(
            id=row.id,
            code=row.code,
            name=row.name,
            currency_code=row.currency_code,
            gl_account=self.gl(row.gl_account_id),
        )

    def journal(self, journal_id: int | None) -> JournalLink | None:
        return journal_link(self.db, journal_id)


def rules_of(db: Session, refs: Refs, bank_account_id: int) -> schemas.ReconciliationRules:
    rules = get_reconciliation_rules(db, bank_account_id)
    return schemas.ReconciliationRules(
        date_tolerance_days=rules.date_tolerance_days,
        fee_keywords=rules.fee_keywords,
        fee_account=refs.gl(rules.fee_account_id),
        suspense_account=refs.gl(rules.suspense_account_id),
    )


def reconciliation_of_statement(db: Session, statement_id: int) -> ReconciliationSession | None:
    return db.scalars(
        select(ReconciliationSession).where(ReconciliationSession.statement_id == statement_id)
    ).first()
