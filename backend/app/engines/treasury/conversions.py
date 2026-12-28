"""FX transactions: treasury conversions and same-currency transfers (Day 5 AC10).

Between two different, active bank accounts of ONE company: sell `sell_amount` from one, buy
`buy_amount` into the other.

`preview_fx_transaction` / `create_fx_transaction` validate and work out the journal; `create_`
saves the record as `pending_approval` (number `FXT-{UK|EU|ME}-{YYYY}-{NNNN}`, year of the trade
date). Rules: amounts are whole minor units > 0; a same-currency transfer needs equal amounts;
the trade date is in an OPEN period; the rate of the trade date to the functional currency exists
for BOTH legs (`rate_for`, exact date, 422 `rate_not_found`; the functional currency is 1.0000);
the sell account's balance in its own currency at the trade date (ledger, revaluation lines
excluded) is at least the sell amount (422 `insufficient_funds`; unapproved FX transactions are not
reserved).

Journal at approval (source `fx_conversion`, source reference = the number, GL date = trade date;
lines in this order):

    1  Dr buy bank GL    buy currency,  buy amount,  buy rate,  functional HALF_UP(buy x buy rate)
    2  Cr sell bank GL   sell currency, sell amount, sell rate, functional HALF_UP(sell x sell rate)
    3  7100              functional currency, the difference, rate 1.0000: Cr gain / Dr loss;
                         NO line when the difference is zero (and for a transfer)

realised FX = functional bought - functional sold (CONVENTIONS section 5 asset rule, positive =
gain), i.e. `calculate_realised_fx(carrying = HALF_UP(sell x sell rate), settled = HALF_UP(buy x buy
rate), "asset")`, which is exactly what the realised-FX register traces. Assumption: the sell
account is cleared at the trade-date rate, not at its (possibly revalued) carrying rate.

`approve_fx_transaction` (approver != preparer, 403 `segregation_of_duties`) posts the journal
through the ledger engine in the caller's transaction (prepared by the preparer, approved and posted
by the approver); `reject_fx_transaction` (reason 5-500; the preparer cannot reject). Both need
status `pending_approval` (409 `invalid_status`). Audit: fx_transaction.prepared | approved | posted
| rejected. Permissions (`treasury.transactions.*`) are the API's.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.fx.realised import calculate_realised_fx
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.engines.treasury._common import (
    MAX_AMOUNT_MINOR,
    as_date,
    as_int,
    as_text,
    audit,
    clean_reason,
    company_prefix,
    err,
    get_company,
    gl_code,
    next_sequence,
    require_open_period,
    require_user,
)
from app.engines.treasury.cash import bank_balances
from app.models import BankAccount, Company, FxTransaction

REALISED_FX_ACCOUNT = "7100"
UNIT_RATE = "1.0000"
PENDING, POSTED, REJECTED = "pending_approval", "posted", "rejected"


@dataclass
class FxTransactionPreview:
    """What `create_fx_transaction` would save and post. Nothing is written."""

    company_id: int
    trade_date: date
    functional_currency: str
    sell_bank_account_id: int
    buy_bank_account_id: int
    sell_currency: str
    sell_amount_minor: int
    buy_currency: str
    buy_amount_minor: int
    sell_rate: str
    buy_rate: str
    sell_functional_minor: int
    buy_functional_minor: int
    realised_fx_minor: int  # signed, gain +
    sell_balance_minor: int  # of the sell account at the trade date
    lines: list[SubledgerLine] = field(default_factory=list)

    @property
    def is_transfer(self) -> bool:
        return self.sell_currency == self.buy_currency

    @property
    def total_debit_minor(self) -> int:
        return sum(line.functional_amount_minor for line in self.lines if line.side == "Dr")

    @property
    def total_credit_minor(self) -> int:
        return sum(line.functional_amount_minor for line in self.lines if line.side == "Cr")


def _bank(session: Session, company: Company, bank_account_id: object, label: str) -> BankAccount:
    bank = (
        session.get(BankAccount, bank_account_id)
        if isinstance(bank_account_id, int) and not isinstance(bank_account_id, bool)
        else None
    )
    if bank is None or bank.company_id != company.id:
        raise err(
            "unknown_bank_account",
            f"The {label} bank account must be a bank account of {company.code}.",
        )
    if not bank.is_active:
        raise err("bank_account_inactive", f"Bank account {bank.code} is not active.")
    return bank


def build_lines(
    session: Session,
    *,
    functional_currency: str,
    sell_bank: BankAccount,
    buy_bank: BankAccount,
    sell_amount_minor: int,
    buy_amount_minor: int,
    sell_rate: str,
    buy_rate: str,
    reference: str | None,
) -> tuple[list[SubledgerLine], int, int, int]:
    """`(lines, sell functional, buy functional, realised)` in the documented line order."""
    sold = convert_half_up(sell_amount_minor, sell_rate)
    bought = convert_half_up(buy_amount_minor, buy_rate)
    realised = calculate_realised_fx(sold, bought, "asset")
    lines = [
        SubledgerLine(
            account_code=gl_code(session, buy_bank.gl_account_id),
            side="Dr",
            currency_code=buy_bank.currency_code,
            transaction_amount_minor=buy_amount_minor,
            exchange_rate=buy_rate,
            functional_amount_minor=bought,
            description=f"Bought {buy_bank.currency_code} into {buy_bank.code}",
            reference=reference,
        ),
        SubledgerLine(
            account_code=gl_code(session, sell_bank.gl_account_id),
            side="Cr",
            currency_code=sell_bank.currency_code,
            transaction_amount_minor=sell_amount_minor,
            exchange_rate=sell_rate,
            functional_amount_minor=sold,
            description=f"Sold {sell_bank.currency_code} from {sell_bank.code}",
            reference=reference,
        ),
    ]
    if realised:
        lines.append(
            SubledgerLine(
                account_code=REALISED_FX_ACCOUNT,
                side="Cr" if realised > 0 else "Dr",
                currency_code=functional_currency,
                transaction_amount_minor=abs(realised),
                exchange_rate=UNIT_RATE,
                functional_amount_minor=abs(realised),
                description=f"Realised FX {'gain' if realised > 0 else 'loss'} on conversion",
                reference=reference,
            )
        )
    return lines, sold, bought, realised


def preview_fx_transaction(session: Session, data: Mapping) -> FxTransactionPreview:
    """Validate a conversion request and work out its rates, realised FX and journal lines.

    data: company_id, trade_date, sell_bank_account_id, sell_amount_minor, buy_bank_account_id,
    buy_amount_minor (reference is optional and not used here). Raises every refusal of
    `create_fx_transaction` (including `insufficient_funds`).
    """
    company = get_company(session, data)
    trade_date = as_date(data.get("trade_date"), "trade_date")
    sell_bank = _bank(session, company, data.get("sell_bank_account_id"), "sell")
    buy_bank = _bank(session, company, data.get("buy_bank_account_id"), "buy")
    if sell_bank.id == buy_bank.id:
        raise err("same_bank_account", "The sell and buy bank accounts must be different.")
    sell_amount = as_int(data.get("sell_amount_minor"), "sell_amount_minor", 1, MAX_AMOUNT_MINOR)
    buy_amount = as_int(data.get("buy_amount_minor"), "buy_amount_minor", 1, MAX_AMOUNT_MINOR)
    if sell_bank.currency_code == buy_bank.currency_code and sell_amount != buy_amount:
        raise err(
            "transfer_amounts_differ",
            "A transfer between accounts in the same currency needs equal sell and buy amounts.",
            422,
            sell_amount_minor=sell_amount,
            buy_amount_minor=buy_amount,
        )
    require_open_period(session, company.id, trade_date)
    functional = company.functional_currency_code
    sell_rate = rate_for(session, sell_bank.currency_code, functional, trade_date)
    buy_rate = rate_for(session, buy_bank.currency_code, functional, trade_date)
    balance, _ = bank_balances(session, sell_bank, trade_date)
    if balance < sell_amount:
        raise err(
            "insufficient_funds",
            f"Bank account {sell_bank.code} holds {balance} {sell_bank.currency_code} on "
            f"{trade_date.isoformat()}; {sell_amount} is needed.",
            422,
            balance_minor=balance,
            required_minor=sell_amount,
            currency_code=sell_bank.currency_code,
        )
    lines, sold, bought, realised = build_lines(
        session,
        functional_currency=functional,
        sell_bank=sell_bank,
        buy_bank=buy_bank,
        sell_amount_minor=sell_amount,
        buy_amount_minor=buy_amount,
        sell_rate=sell_rate,
        buy_rate=buy_rate,
        reference=None,
    )
    return FxTransactionPreview(
        company_id=company.id,
        trade_date=trade_date,
        functional_currency=functional,
        sell_bank_account_id=sell_bank.id,
        buy_bank_account_id=buy_bank.id,
        sell_currency=sell_bank.currency_code,
        sell_amount_minor=sell_amount,
        buy_currency=buy_bank.currency_code,
        buy_amount_minor=buy_amount,
        sell_rate=sell_rate,
        buy_rate=buy_rate,
        sell_functional_minor=sold,
        buy_functional_minor=bought,
        realised_fx_minor=realised,
        sell_balance_minor=balance,
        lines=lines,
    )


def create_fx_transaction(session: Session, user_id: int, data: Mapping) -> FxTransaction:
    """Save a conversion or transfer as `pending_approval` (see the module docstring).

    `data` as `preview_fx_transaction` plus an optional `reference` (at most 50 characters).
    """
    require_user(session, user_id)
    preview = preview_fx_transaction(session, data)
    reference = as_text(data.get("reference"), "reference", maximum=50, required=False)
    company = session.get(Company, preview.company_id)
    prefix = f"FXT-{company_prefix(company)}-{preview.trade_date.year}-"
    record = FxTransaction(
        company_id=company.id,
        transaction_number=next_sequence(session, FxTransaction.transaction_number, prefix, 4),
        trade_date=preview.trade_date,
        sell_bank_account_id=preview.sell_bank_account_id,
        sell_currency=preview.sell_currency,
        sell_amount_minor=preview.sell_amount_minor,
        buy_bank_account_id=preview.buy_bank_account_id,
        buy_currency=preview.buy_currency,
        buy_amount_minor=preview.buy_amount_minor,
        sell_rate=preview.sell_rate,
        buy_rate=preview.buy_rate,
        realised_fx_minor=preview.realised_fx_minor,
        reference=reference,
        status=PENDING,
        prepared_by_user_id=user_id,
        prepared_at=utc_now(),
    )
    session.add(record)
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "fx_transaction",
        record.id,
        "prepared",
        transaction_number=record.transaction_number,
        sell=f"{record.sell_amount_minor} {record.sell_currency}",
        buy=f"{record.buy_amount_minor} {record.buy_currency}",
        realised_fx_minor=record.realised_fx_minor,
    )
    session.flush()
    return record


def get_fx_transaction(session: Session, fx_transaction_id: int) -> FxTransaction:
    """The record, or 404 `not_found`."""
    record = (
        session.get(FxTransaction, fx_transaction_id)
        if isinstance(fx_transaction_id, int)
        else None
    )
    if record is None:
        raise err("not_found", "FX transaction not found.", 404)
    return record


def list_fx_transactions(
    session: Session,
    company_ids: Iterable[int] | None = None,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[FxTransaction], int]:
    """`(rows, total)`, newest trade date first."""
    query = select(FxTransaction)
    if company_ids is not None:
        query = query.where(FxTransaction.company_id.in_(list(company_ids)))
    if status is not None:
        query = query.where(FxTransaction.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        session.scalars(
            query.order_by(FxTransaction.trade_date.desc(), FxTransaction.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return rows, int(total)


def fx_transaction_lines(
    session: Session, record: FxTransaction
) -> tuple[list[SubledgerLine], str]:
    """The journal lines of a record (as posted, or as they will be) and the functional currency.
    Rebuilt from the stored amounts and rates, which `exchange_rates` (insert-only) keeps true."""
    company = session.get(Company, record.company_id)
    lines, _, _, _ = build_lines(
        session,
        functional_currency=company.functional_currency_code,
        sell_bank=session.get(BankAccount, record.sell_bank_account_id),
        buy_bank=session.get(BankAccount, record.buy_bank_account_id),
        sell_amount_minor=record.sell_amount_minor,
        buy_amount_minor=record.buy_amount_minor,
        sell_rate=record.sell_rate,
        buy_rate=record.buy_rate,
        reference=record.transaction_number,
    )
    return lines, company.functional_currency_code


def _require_pending(record: FxTransaction) -> None:
    if record.status != PENDING:
        raise err(
            "invalid_status",
            f"The FX transaction is {record.status}; this action needs {PENDING}.",
            409,
            status=record.status,
        )


def approve_fx_transaction(session: Session, user_id: int, fx_transaction_id: int) -> FxTransaction:
    """Approve and post. 403 `segregation_of_duties` for the preparer; 409 `invalid_status`;
    409 `period_not_open` (the ledger); 422 `journal_invalid`. Posts the journal (source
    `fx_conversion`) and sets status `posted`, `approved_*` and `journal_id` together."""
    require_user(session, user_id)
    record = get_fx_transaction(session, fx_transaction_id)
    _require_pending(record)
    if user_id == record.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The approver must be a different user from the preparer.",
            403,
        )
    sell_bank = session.get(BankAccount, record.sell_bank_account_id)
    balance, _ = bank_balances(session, sell_bank, record.trade_date)  # this record is not posted
    if balance < record.sell_amount_minor:
        raise err(
            "insufficient_funds",
            f"Bank account {sell_bank.code} holds {balance} {sell_bank.currency_code} on "
            f"{record.trade_date.isoformat()}; {record.sell_amount_minor} is needed.",
            422,
            balance_minor=balance,
            required_minor=record.sell_amount_minor,
            currency_code=sell_bank.currency_code,
        )
    lines, _ = fx_transaction_lines(session, record)
    description = f"FX conversion {record.transaction_number}"
    if record.reference:
        description += f": {record.reference}"
    journal = post_subledger_journal(
        session,
        company_id=record.company_id,
        source="fx_conversion",
        source_reference=record.transaction_number,
        gl_date=record.trade_date,
        description=description,
        lines=lines,
        prepared_by_user_id=record.prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    record.status = POSTED
    record.approved_by_user_id = user_id
    record.approved_at = utc_now()
    record.journal_id = journal.id
    session.flush()
    audit(
        session,
        user_id,
        [record.company_id],
        "fx_transaction",
        record.id,
        "approved",
        transaction_number=record.transaction_number,
        journal_number=journal.journal_number,
    )
    audit(
        session,
        user_id,
        [record.company_id],
        "fx_transaction",
        record.id,
        "posted",
        transaction_number=record.transaction_number,
        journal_number=journal.journal_number,
        realised_fx_minor=record.realised_fx_minor,
    )
    session.flush()
    return record


def reject_fx_transaction(
    session: Session, user_id: int, fx_transaction_id: int, reason: str
) -> FxTransaction:
    """Reject a pending record: 422 `invalid_reason` (5-500 characters), 403
    `segregation_of_duties` for the preparer, 409 `invalid_status`. No journal exists."""
    require_user(session, user_id)
    record = get_fx_transaction(session, fx_transaction_id)
    _require_pending(record)
    text = clean_reason(reason)
    if user_id == record.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The preparer cannot reject their own FX transaction; ask another user.",
            403,
        )
    record.status = REJECTED
    record.rejected_by_user_id = user_id
    record.rejected_at = utc_now()
    record.rejection_reason = text
    session.flush()
    audit(
        session,
        user_id,
        [record.company_id],
        "fx_transaction",
        record.id,
        "rejected",
        transaction_number=record.transaction_number,
        reason=text,
    )
    session.flush()
    return record
