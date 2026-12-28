"""FX position (Day 5 AC5): the foreign-currency monetary items of a company at a date.

An item is read from POSTED ledger entries with GL date <= the as-at date (revaluation lines
included, so a carrying amount already includes earlier revaluations):

- bank item: one per bank account whose currency differs from the company's functional currency,
  the entries on its GL account in the account's currency. An entry on that GL account in any
  other currency is excluded and reported as an anomaly (it cannot be revalued as the account);
- other item: for the GL accounts in `MONETARY_ACCOUNT_CODES`, one per (account, transaction
  currency other than functional, counterparty type, counterparty code, line reference).

Only items with a non-zero transaction balance or a non-zero functional (carrying) balance are
returned. Amounts are signed, Dr positive: a debtor or a bank balance is positive, a creditor is
negative. Items are ordered by account code, counterparty code, reference, currency.

No HTTP, no permissions (the API checks them); read-only.
"""

from dataclasses import dataclass, field, replace
from datetime import date

from sqlalchemy import and_, case, func, not_, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Customer,
    CustomerInvoice,
    JournalHeader,
    LedgerEntry,
    SupplierCreditNote,
    SupplierInvoice,
)

# Accounts that can hold a foreign-currency monetary item besides every bank account's GL account
# (CONVENTIONS section 5; 1110 and 1150 contract assets, 2150 accruals, 2160 GRNI, 2300 / 1300
# intercompany, 2900 suspense). Nothing else is revalued.
MONETARY_ACCOUNT_CODES = ("1100", "1110", "1150", "1300", "2100", "2150", "2160", "2300", "2900")

KIND_BANK = "bank"
KIND_DEBTOR = "debtor"
KIND_CREDITOR = "creditor"
KIND_INTERCOMPANY = "intercompany"
KIND_OTHER = "other"
_KIND_BY_ACCOUNT = {
    "1100": KIND_DEBTOR,
    "1110": KIND_DEBTOR,
    "2100": KIND_CREDITOR,
    "1300": KIND_INTERCOMPANY,
    "2300": KIND_INTERCOMPANY,
}
REVALUATION_SOURCE = "fx_revaluation"


@dataclass(frozen=True)
class MonetaryItem:
    """One foreign-currency monetary item. Balances are signed (Dr +, Cr -).

    `reference` is the line reference of the item; for a bank item it is the bank account code.
    """

    item_kind: str
    account_id: int
    account_code: str
    currency_code: str
    transaction_balance_minor: int
    carrying_minor: int
    bank_account_id: int | None = None
    bank_account_code: str | None = None
    counterparty_type: str | None = None
    counterparty_code: str | None = None
    reference: str | None = None
    customer_invoice_id: int | None = None
    supplier_invoice_id: int | None = None
    supplier_credit_note_id: int | None = None
    document_number: str | None = None

    @property
    def side(self) -> str:
        """`asset` for a debit balance (or a zero transaction balance with a debit carrying
        amount), `liability` for a credit balance."""
        value = self.transaction_balance_minor or self.carrying_minor
        return "liability" if value < 0 else "asset"

    @property
    def sort_key(self) -> tuple[str, str, str, str]:
        return (
            self.account_code,
            self.counterparty_code or "",
            self.reference or "",
            self.currency_code,
        )


@dataclass(frozen=True)
class ItemAnomaly:
    """Ledger entries on a bank account's GL account in a currency other than the account's: left
    out of the bank item (and so of the revaluation) and reported here."""

    account_code: str
    bank_account_code: str
    bank_account_currency: str
    currency_code: str
    transaction_balance_minor: int
    carrying_minor: int
    entries: int
    message: str


@dataclass
class ItemScan:
    items: list[MonetaryItem]
    anomalies: list[ItemAnomaly] = field(default_factory=list)


@dataclass(frozen=True)
class CurrencyPosition:
    """Per transaction currency. `liabilities_minor` is a magnitude; `net_minor` = assets -
    liabilities (signed). The `*_value_minor` fields are in the functional currency at `rate`
    (None, with `note`, when no rate exists for the as-at date)."""

    currency_code: str
    items: int
    assets_minor: int
    liabilities_minor: int
    net_minor: int
    carrying_net_minor: int
    rate: str | None
    assets_value_minor: int | None
    liabilities_value_minor: int | None
    net_value_minor: int | None
    note: str | None


@dataclass
class FxPosition:
    company_id: int
    as_at: date
    functional_currency: str
    items: list[MonetaryItem]
    currencies: list[CurrencyPosition]
    anomalies: list[ItemAnomaly]


def _company(session: Session, company_id: int) -> Company:
    company = session.get(Company, company_id)
    if company is None:
        raise DocumentError("not_found", "Company not found.", 404)
    return company


def _link_document(session: Session, company_id: int, item: MonetaryItem) -> MonetaryItem:
    """Attach the approved sub-ledger document of the item's counterparty whose number is the
    item's reference (a customer invoice, a supplier invoice or a supplier credit note)."""
    if not item.counterparty_type or not item.counterparty_code or not item.reference:
        return item
    fields: dict = {}
    if item.counterparty_type == "customer":
        found = session.execute(
            select(CustomerInvoice.id, CustomerInvoice.invoice_number)
            .join(Customer, Customer.id == CustomerInvoice.customer_id)
            .where(
                CustomerInvoice.company_id == company_id,
                Customer.code == item.counterparty_code,
                CustomerInvoice.invoice_number == item.reference,
                CustomerInvoice.status == "approved",
            )
        ).first()
        if found:
            fields = {"customer_invoice_id": found[0], "document_number": found[1]}
    else:
        invoice = session.execute(
            select(SupplierInvoice.id, SupplierInvoice.supplier_invoice_number).where(
                SupplierInvoice.company_id == company_id,
                SupplierInvoice.counterparty_code == item.counterparty_code,
                SupplierInvoice.supplier_invoice_number == item.reference,
                SupplierInvoice.status == "approved",
            )
        ).first()
        if invoice:
            fields = {"supplier_invoice_id": invoice[0], "document_number": invoice[1]}
        else:
            note = session.execute(
                select(SupplierCreditNote.id, SupplierCreditNote.credit_note_number).where(
                    SupplierCreditNote.company_id == company_id,
                    SupplierCreditNote.counterparty_code == item.counterparty_code,
                    SupplierCreditNote.credit_note_number == item.reference,
                    SupplierCreditNote.status == "approved",
                )
            ).first()
            if note:
                fields = {"supplier_credit_note_id": note[0], "document_number": note[1]}
    if not fields:
        return item
    return replace(item, **fields)


def _grouped_entries(
    session: Session,
    company_id: int,
    as_at: date,
    account_ids: list[int],
    exclude_revaluation_dated: date | None,
):
    signed_transaction = case(
        (LedgerEntry.debit_minor > 0, LedgerEntry.transaction_amount_minor),
        else_=-LedgerEntry.transaction_amount_minor,
    )
    query = (
        select(
            LedgerEntry.account_id,
            LedgerEntry.transaction_currency_code,
            LedgerEntry.counterparty_type,
            LedgerEntry.counterparty_code,
            LedgerEntry.reference,
            func.sum(signed_transaction),
            func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor),
            func.count(),
        )
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .where(
            LedgerEntry.company_id == company_id,
            LedgerEntry.gl_date <= as_at,
            LedgerEntry.account_id.in_(account_ids),
            JournalHeader.status == "posted",
        )
        .group_by(
            LedgerEntry.account_id,
            LedgerEntry.transaction_currency_code,
            LedgerEntry.counterparty_type,
            LedgerEntry.counterparty_code,
            LedgerEntry.reference,
        )
    )
    if exclude_revaluation_dated is not None:
        query = query.where(
            not_(
                and_(
                    JournalHeader.source == REVALUATION_SOURCE,
                    JournalHeader.gl_date == exclude_revaluation_dated,
                )
            )
        )
    return session.execute(query).all()


def scan_monetary_items(
    session: Session,
    company_id: int,
    as_at: date,
    *,
    exclude_revaluation_dated: date | None = None,
) -> ItemScan:
    """The ordered monetary items of a company at `as_at` and the anomalies found on the way.

    `exclude_revaluation_dated`: leave out the lines of `fx_revaluation` journals dated that day
    (to see the carrying amounts as they were before that revaluation).
    """
    company = _company(session, company_id)
    functional = company.functional_currency_code
    codes = {
        account_id: code
        for account_id, code in session.execute(select(ChartOfAccount.id, ChartOfAccount.code))
    }
    ids_by_code = {code: account_id for account_id, code in codes.items()}
    banks = list(
        session.scalars(
            select(BankAccount)
            .where(BankAccount.company_id == company_id)
            .order_by(BankAccount.code)
        )
    )
    bank_by_gl = {bank.gl_account_id: bank for bank in banks}
    other_ids = [ids_by_code[code] for code in MONETARY_ACCOUNT_CODES if code in ids_by_code]
    other_ids = [account_id for account_id in other_ids if account_id not in bank_by_gl]
    rows = _grouped_entries(
        session, company_id, as_at, [*bank_by_gl, *other_ids], exclude_revaluation_dated
    )

    items: list[MonetaryItem] = []
    anomalies: list[ItemAnomaly] = []
    bank_totals: dict[int, list[int]] = {}
    foreign_other: dict[tuple, list[int]] = {}
    for (
        account_id,
        currency,
        counterparty_type,
        counterparty_code,
        reference,
        transaction,
        carrying,
        count,
    ) in rows:
        bank = bank_by_gl.get(account_id)
        if bank is not None:
            if currency == bank.currency_code:
                totals = bank_totals.setdefault(account_id, [0, 0])
                totals[0] += int(transaction)
                totals[1] += int(carrying)
            else:
                anomalies.append(
                    ItemAnomaly(
                        account_code=codes[account_id],
                        bank_account_code=bank.code,
                        bank_account_currency=bank.currency_code,
                        currency_code=currency,
                        transaction_balance_minor=int(transaction),
                        carrying_minor=int(carrying),
                        entries=int(count),
                        message=(
                            f"{count} ledger entries on {codes[account_id]} are in {currency} but "
                            f"bank account {bank.code} is in {bank.currency_code}; excluded from "
                            "its balance and not revalued."
                        ),
                    )
                )
        elif currency != functional:
            key = (account_id, currency, counterparty_type, counterparty_code, reference)
            totals = foreign_other.setdefault(key, [0, 0])
            totals[0] += int(transaction)
            totals[1] += int(carrying)

    for bank in banks:
        if bank.currency_code == functional:
            continue
        transaction, carrying = bank_totals.get(bank.gl_account_id, [0, 0])
        if transaction or carrying:
            items.append(
                MonetaryItem(
                    item_kind=KIND_BANK,
                    account_id=bank.gl_account_id,
                    account_code=codes[bank.gl_account_id],
                    currency_code=bank.currency_code,
                    transaction_balance_minor=transaction,
                    carrying_minor=carrying,
                    bank_account_id=bank.id,
                    bank_account_code=bank.code,
                    reference=bank.code,
                )
            )
    for (account_id, currency, ctype, ccode, reference), (
        transaction,
        carrying,
    ) in foreign_other.items():
        if not (transaction or carrying):
            continue
        code = codes[account_id]
        item = MonetaryItem(
            item_kind=_KIND_BY_ACCOUNT.get(code, KIND_OTHER),
            account_id=account_id,
            account_code=code,
            currency_code=currency,
            transaction_balance_minor=transaction,
            carrying_minor=carrying,
            counterparty_type=ctype,
            counterparty_code=ccode,
            reference=reference,
        )
        items.append(_link_document(session, company_id, item))
    items.sort(key=lambda item: item.sort_key)
    anomalies.sort(key=lambda a: (a.account_code, a.currency_code))
    return ItemScan(items, anomalies)


def monetary_items(
    session: Session,
    company_id: int,
    as_at: date,
    *,
    exclude_revaluation_dated: date | None = None,
) -> list[MonetaryItem]:
    """The ordered foreign-currency monetary items (see the module docstring)."""
    return scan_monetary_items(
        session, company_id, as_at, exclude_revaluation_dated=exclude_revaluation_dated
    ).items


def calculate_fx_position(session: Session, company_id: int, as_at: date) -> FxPosition:
    """Items plus per-currency totals and their value at the as-at rate where one exists."""
    company = _company(session, company_id)
    functional = company.functional_currency_code
    scan = scan_monetary_items(session, company_id, as_at)
    currencies: list[CurrencyPosition] = []
    for currency in sorted({item.currency_code for item in scan.items}):
        group = [item for item in scan.items if item.currency_code == currency]
        assets = sum(item.transaction_balance_minor for item in group if item.side == "asset")
        liabilities = -sum(
            item.transaction_balance_minor for item in group if item.side == "liability"
        )
        net = assets - liabilities
        try:
            rate = rate_for(session, currency, functional, as_at)
        except DocumentError:
            rate = None
        currencies.append(
            CurrencyPosition(
                currency_code=currency,
                items=len(group),
                assets_minor=assets,
                liabilities_minor=liabilities,
                net_minor=net,
                carrying_net_minor=sum(item.carrying_minor for item in group),
                rate=rate,
                assets_value_minor=convert_half_up(assets, rate) if rate else None,
                liabilities_value_minor=convert_half_up(liabilities, rate) if rate else None,
                net_value_minor=convert_half_up(net, rate) if rate else None,
                note=None
                if rate
                else f"no rate for {currency} to {functional} on {as_at.isoformat()}",
            )
        )
    return FxPosition(
        company_id=company_id,
        as_at=as_at,
        functional_currency=functional,
        items=scan.items,
        currencies=currencies,
        anomalies=scan.anomalies,
    )
