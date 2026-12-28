"""References shared by the Day 5 FX and treasury services: companies, banks, accounts, periods,
users and the journal lines of the FX journals."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ledger.subledger import SubledgerLine
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Contractor,
    Customer,
    FinancialPeriod,
    JournalHeader,
    JournalLine,
    Supplier,
)
from app.permissions.access import AccessContext
from app.schemas import fx as fx_schemas
from app.schemas import treasury as schemas
from app.schemas.documents import JournalLink
from app.services.documents import Users, journal_link, require_any
from app.services.errors import forbidden, not_found

__all__ = [
    "Refs",
    "journal_totals",
    "require_any_company",
]


class Refs:
    """Id -> reference lookups for one request."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = Users(db)
        self._accounts = {a.id: a for a in db.scalars(select(ChartOfAccount))}
        self._account_by_code = {a.code: a for a in self._accounts.values()}
        self._companies: dict[int, Company] = {}
        self._banks: dict[int, BankAccount] = {}
        self._names: dict[tuple[str, int, str], str | None] = {}

    def account_name(self, code: str) -> str:
        return self._account_by_code[code].name

    def account_code_name(self, account_id: int) -> tuple[str, str]:
        account = self._accounts[account_id]
        return account.code, account.name

    def company(self, company_id: int) -> Company:
        if company_id not in self._companies:
            self._companies[company_id] = self.db.get(Company, company_id)
        return self._companies[company_id]

    def company_ref(self, company_id: int) -> fx_schemas.CompanyCodeRef:
        company = self.company(company_id)
        return fx_schemas.CompanyCodeRef(
            id=company.id, code=company.code, short_name=company.short_name
        )

    def bank_row(self, bank_account_id: int) -> BankAccount:
        if bank_account_id not in self._banks:
            self._banks[bank_account_id] = self.db.get(BankAccount, bank_account_id)
        return self._banks[bank_account_id]

    def bank(self, bank_account_id: int) -> schemas.TreasuryBankRef:
        bank = self.bank_row(bank_account_id)
        return schemas.TreasuryBankRef(
            id=bank.id, code=bank.code, name=bank.name, currency_code=bank.currency_code
        )

    def counterparty_name(
        self, company_id: int, counterparty_type: str | None, code: str | None
    ) -> str | None:
        """The name of a customer, supplier or contractor of the company by code."""
        if not counterparty_type or not code:
            return None
        key = (counterparty_type, company_id, code)
        if key not in self._names:
            model = {"customer": Customer, "supplier": Supplier, "contractor": Contractor}.get(
                counterparty_type
            )
            self._names[key] = (
                self.db.scalar(
                    select(model.name).where(model.company_id == company_id, model.code == code)
                )
                if model is not None
                else None
            )
        return self._names[key]

    def journal(self, journal_id: int | None) -> JournalLink | None:
        return journal_link(self.db, journal_id)

    def line_from_engine(self, number: int, line: SubledgerLine) -> fx_schemas.TreasuryJournalLine:
        """A planned journal line (nothing saved yet): amounts are as the ledger will hold them."""
        functional = line.functional_amount_minor
        assert functional is not None
        return fx_schemas.TreasuryJournalLine(
            line_number=number,
            account_code=line.account_code,
            account_name=self.account_name(line.account_code),
            side=line.side,
            currency_code=line.currency_code,
            transaction_amount_minor=line.transaction_amount_minor,
            exchange_rate=line.exchange_rate,
            functional_amount_minor=functional,
            counterparty_type=line.counterparty_type,
            counterparty_code=line.counterparty_code,
            reference=line.reference,
        )

    def lines_from_engine(
        self, lines: Iterable[SubledgerLine]
    ) -> list[fx_schemas.TreasuryJournalLine]:
        return [self.line_from_engine(n, line) for n, line in enumerate(lines, start=1)]

    def lines_of_journal(self, journal_id: int) -> list[fx_schemas.TreasuryJournalLine]:
        """The stored lines of a journal (pending or posted)."""
        rows = self.db.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
        result = []
        for line in rows:
            code, name = self.account_code_name(line.account_id)
            result.append(
                fx_schemas.TreasuryJournalLine(
                    line_number=line.line_number,
                    account_code=code,
                    account_name=name,
                    side=line.side,
                    currency_code=line.currency_code,
                    transaction_amount_minor=line.transaction_amount_minor,
                    exchange_rate=line.exchange_rate,
                    functional_amount_minor=line.functional_amount_minor,
                    counterparty_type=line.counterparty_type,
                    counterparty_code=line.counterparty_code,
                    reference=line.reference,
                )
            )
        return result


def journal_totals(lines: Iterable[fx_schemas.TreasuryJournalLine]) -> tuple[int, int]:
    """`(total debit, total credit)` in the functional currency."""
    lines = list(lines)
    return (
        sum(line.functional_amount_minor for line in lines if line.side == "Dr"),
        sum(line.functional_amount_minor for line in lines if line.side == "Cr"),
    )


def period_ref(period: FinancialPeriod) -> fx_schemas.PeriodRef:
    return fx_schemas.PeriodRef(
        id=period.id,
        name=period.name,
        start_date=period.start_date,
        end_date=period.end_date,
        status=period.status,
    )


def require_any_company(access: AccessContext, company_ids: Iterable[int], *codes: str) -> None:
    """404 when the caller can access none of the companies; 403 unless they hold one of `codes`
    in at least one company they can access."""
    accessible = [c for c in company_ids if access.can_access(c)]
    if not accessible:
        raise not_found()
    if not any(code in access.permissions_for(c) for c in accessible for code in codes):
        raise forbidden()


def journal_row(db: Session, journal_id: int) -> JournalHeader:
    return db.get(JournalHeader, journal_id)


# Re-exported for the services.
__all__ += ["journal_row", "period_ref", "require_any"]
