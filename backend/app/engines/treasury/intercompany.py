"""Intercompany funding records (Day 5 AC11).

A funding transfer from a bank account of company A (the lender) to a bank account of company B
(the borrower) in the same currency. Number `IC-{YYYY}-{NNNN}` (group-wide; the year of the
transaction date).

`create_intercompany` rules: the companies differ; each bank account belongs to its company, is
active and is in the transaction currency; the amount is a whole number of minor units > 0; the date
is in an OPEN period of BOTH companies; the rate of the date to each company's functional currency
exists (`rate_for`, exact date, 422 `rate_not_found`; same currency is 1.0000). Status
`pending_approval`; audit rows for both companies.

Approval posts BOTH journals in the caller's transaction (source `intercompany`, source reference =
the IC number, GL date = the transaction date, each in its company's ledger):

    lender    1  Dr 1300 Intercompany receivable   2  Cr lender bank GL
    borrower  1  Dr borrower bank GL               2  Cr 2300 Intercompany payable

each line in the transaction currency at the rate of the date to that company's functional currency
(functional = HALF_UP(amount x rate)); every line's reference is `{IC number} {other company code}`
(1300 / 2300 carry no counterparty dimension on Day 5). Approver != preparer (403
`segregation_of_duties`); a ledger refusal (closed period, ...) leaves nothing posted (the caller
rolls back). Rejection needs a reason of 5-500 characters (the preparer cannot reject).

Permissions are the API's: preparing needs `treasury.intercompany.prepare` in the lender's company;
approving needs `treasury.intercompany.approve` in BOTH companies: `companies_needing_approval`
returns the two company ids.

Register (`intercompany_register`): each record with both sides and the agreement of the lender's
1300 item (transaction balance of the lines carrying `{IC number} {borrower code}`) with the
borrower's 2300 item (`{IC number} {lender code}`), in the transaction currency; the agreement is
None until both journals are posted.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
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
    err,
    gl_code,
    next_sequence,
    require_currency,
    require_open_period,
    require_user,
)
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    IntercompanyTransaction,
    JournalHeader,
    LedgerEntry,
)

RECEIVABLE_ACCOUNT = "1300"
PAYABLE_ACCOUNT = "2300"
PENDING, POSTED, REJECTED = "pending_approval", "posted", "rejected"


def companies_needing_approval(record: IntercompanyTransaction) -> tuple[int, int]:
    """`(lender company id, borrower company id)`: the caller needs
    `treasury.intercompany.approve` in BOTH to approve or reject the record."""
    return record.from_company_id, record.to_company_id


def _company(session: Session, company_id: object, label: str) -> Company:
    company = (
        session.get(Company, company_id)
        if isinstance(company_id, int) and not isinstance(company_id, bool)
        else None
    )
    if company is None:
        raise err("not_found", f"The {label} company was not found.", 404)
    return company


def _bank(
    session: Session, company: Company, bank_account_id: object, currency: str, label: str
) -> BankAccount:
    bank = (
        session.get(BankAccount, bank_account_id)
        if isinstance(bank_account_id, int) and not isinstance(bank_account_id, bool)
        else None
    )
    if bank is None or bank.company_id != company.id:
        raise err(
            "bank_account_company_mismatch",
            f"The {label} bank account must be a bank account of {company.code}.",
        )
    if not bank.is_active:
        raise err("bank_account_inactive", f"Bank account {bank.code} is not active.")
    if bank.currency_code != currency:
        raise err(
            "bank_currency_mismatch",
            f"Bank account {bank.code} is in {bank.currency_code}; the transfer is in {currency}.",
        )
    return bank


def create_intercompany(session: Session, user_id: int, data: dict) -> IntercompanyTransaction:
    """Save a funding transfer as `pending_approval` (see the module docstring).

    data: from_company_id, to_company_id, transaction_date, currency_code, amount_minor,
    from_bank_account_id, to_bank_account_id, description (1-200 characters).
    """
    require_user(session, user_id)
    lender = _company(session, data.get("from_company_id"), "lender")
    borrower = _company(session, data.get("to_company_id"), "borrower")
    if lender.id == borrower.id:
        raise err("same_company", "An intercompany transfer needs two different companies.")
    currency = require_currency(session, data.get("currency_code"))
    amount = as_int(data.get("amount_minor"), "amount_minor", 1, MAX_AMOUNT_MINOR)
    on = as_date(data.get("transaction_date"), "transaction_date")
    description = as_text(data.get("description"), "description", maximum=200)
    from_bank = _bank(session, lender, data.get("from_bank_account_id"), currency, "lender")
    to_bank = _bank(session, borrower, data.get("to_bank_account_id"), currency, "borrower")
    require_open_period(session, lender.id, on)
    require_open_period(session, borrower.id, on)
    rate_for(session, currency, lender.functional_currency_code, on)
    rate_for(session, currency, borrower.functional_currency_code, on)

    record = IntercompanyTransaction(
        ic_number=next_sequence(session, IntercompanyTransaction.ic_number, f"IC-{on.year}-", 4),
        from_company_id=lender.id,
        to_company_id=borrower.id,
        transaction_date=on,
        currency_code=currency,
        amount_minor=amount,
        from_bank_account_id=from_bank.id,
        to_bank_account_id=to_bank.id,
        description=description,
        status=PENDING,
        prepared_by_user_id=user_id,
        prepared_at=utc_now(),
    )
    session.add(record)
    session.flush()
    audit(
        session,
        user_id,
        [lender.id, borrower.id],
        "intercompany_transaction",
        record.id,
        "prepared",
        ic_number=record.ic_number,
        from_company=lender.code,
        to_company=borrower.code,
        currency_code=currency,
        amount_minor=amount,
    )
    session.flush()
    return record


def get_intercompany(session: Session, record_id: int) -> IntercompanyTransaction:
    """The record, or 404 `not_found`."""
    record = session.get(IntercompanyTransaction, record_id) if isinstance(record_id, int) else None
    if record is None:
        raise err("not_found", "Intercompany record not found.", 404)
    return record


@dataclass(frozen=True)
class IntercompanyJournalPlan:
    """One company's journal of a record: lines as posted (or as they will be)."""

    company_id: int
    company_code: str
    functional_currency: str
    rate: str
    functional_amount_minor: int
    lines: list[SubledgerLine]
    journal_id: int | None

    @property
    def total_debit_minor(self) -> int:
        return sum(line.functional_amount_minor for line in self.lines if line.side == "Dr")

    @property
    def total_credit_minor(self) -> int:
        return sum(line.functional_amount_minor for line in self.lines if line.side == "Cr")


def _plan(
    session: Session,
    record: IntercompanyTransaction,
    *,
    lender: bool,
    posted_journal_id: int | None,
) -> IntercompanyJournalPlan:
    company = session.get(Company, record.from_company_id if lender else record.to_company_id)
    other = session.get(Company, record.to_company_id if lender else record.from_company_id)
    bank = session.get(
        BankAccount, record.from_bank_account_id if lender else record.to_bank_account_id
    )
    rate = rate_for(
        session, record.currency_code, company.functional_currency_code, record.transaction_date
    )
    functional = convert_half_up(record.amount_minor, rate)
    reference = f"{record.ic_number} {other.code}"

    def line(account: str, side: str, description: str) -> SubledgerLine:
        return SubledgerLine(
            account_code=account,
            side=side,
            currency_code=record.currency_code,
            transaction_amount_minor=record.amount_minor,
            exchange_rate=rate,
            functional_amount_minor=functional,
            description=description,
            reference=reference,
        )

    bank_code = gl_code(session, bank.gl_account_id)
    if lender:
        lines = [
            line(RECEIVABLE_ACCOUNT, "Dr", f"Funding lent to {other.code}"),
            line(bank_code, "Cr", f"Funding paid to {other.code} from {bank.code}"),
        ]
    else:
        lines = [
            line(bank_code, "Dr", f"Funding received from {other.code} into {bank.code}"),
            line(PAYABLE_ACCOUNT, "Cr", f"Funding owed to {other.code}"),
        ]
    return IntercompanyJournalPlan(
        company_id=company.id,
        company_code=company.code,
        functional_currency=company.functional_currency_code,
        rate=rate,
        functional_amount_minor=functional,
        lines=lines,
        journal_id=posted_journal_id,
    )


def intercompany_journals(
    session: Session, record: IntercompanyTransaction
) -> tuple[IntercompanyJournalPlan, IntercompanyJournalPlan]:
    """`(lender plan, borrower plan)`: the two journals, lender first (journal ids once posted)."""
    return (
        _plan(session, record, lender=True, posted_journal_id=record.from_journal_id),
        _plan(session, record, lender=False, posted_journal_id=record.to_journal_id),
    )


def _require_pending(record: IntercompanyTransaction) -> None:
    if record.status != PENDING:
        raise err(
            "invalid_status",
            f"The intercompany record is {record.status}; this action needs {PENDING}.",
            409,
            status=record.status,
        )


def approve_intercompany(session: Session, user_id: int, record_id: int) -> IntercompanyTransaction:
    """Approve and post both journals in one transaction. 403 `segregation_of_duties` for the
    preparer; 409 `invalid_status`; ledger refusals (409 `period_not_open`, 422 `journal_invalid`)
    propagate with nothing kept by the caller's rollback. The caller must hold
    `treasury.intercompany.approve` in both companies (`companies_needing_approval`)."""
    require_user(session, user_id)
    record = get_intercompany(session, record_id)
    _require_pending(record)
    if user_id == record.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The approver must be a different user from the preparer.",
            403,
        )
    lender_plan, borrower_plan = intercompany_journals(session, record)
    journals = []
    with session.begin_nested():  # both journals or neither, whatever the caller does next
        for plan in (lender_plan, borrower_plan):
            other = borrower_plan if plan is lender_plan else lender_plan
            journals.append(
                post_subledger_journal(
                    session,
                    company_id=plan.company_id,
                    source="intercompany",
                    source_reference=record.ic_number,
                    gl_date=record.transaction_date,
                    description=(
                        f"Intercompany funding {record.ic_number} with {other.company_code}"
                    ),
                    lines=plan.lines,
                    prepared_by_user_id=record.prepared_by_user_id,
                    approved_by_user_id=user_id,
                    posted_by_user_id=user_id,
                )
            )
    record.status = POSTED
    record.approved_by_user_id = user_id
    record.approved_at = utc_now()
    record.from_journal_id = journals[0].id
    record.to_journal_id = journals[1].id
    session.flush()
    for verb in ("approved", "posted"):
        audit(
            session,
            user_id,
            companies_needing_approval(record),
            "intercompany_transaction",
            record.id,
            verb,
            ic_number=record.ic_number,
            from_journal_number=journals[0].journal_number,
            to_journal_number=journals[1].journal_number,
        )
    session.flush()
    return record


def reject_intercompany(
    session: Session, user_id: int, record_id: int, reason: str
) -> IntercompanyTransaction:
    """Reject a pending record (422 `invalid_reason`, 403 `segregation_of_duties`, 409
    `invalid_status`). No journal exists."""
    require_user(session, user_id)
    record = get_intercompany(session, record_id)
    _require_pending(record)
    text = clean_reason(reason)
    if user_id == record.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The preparer cannot reject their own intercompany record; ask another user.",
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
        companies_needing_approval(record),
        "intercompany_transaction",
        record.id,
        "rejected",
        ic_number=record.ic_number,
        reason=text,
    )
    session.flush()
    return record


# --- register -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class IntercompanyAgreement:
    """The lender's 1300 item against the borrower's 2300 item, in the transaction currency.
    `payable_2300_minor` is a magnitude."""

    receivable_1300_minor: int
    payable_2300_minor: int

    @property
    def difference_minor(self) -> int:
        return self.receivable_1300_minor - self.payable_2300_minor

    @property
    def agrees(self) -> bool:
        return self.difference_minor == 0


@dataclass
class IntercompanyRow:
    record: IntercompanyTransaction
    lender: IntercompanyJournalPlan
    borrower: IntercompanyJournalPlan
    agreement: IntercompanyAgreement | None
    from_bank_account: BankAccount
    to_bank_account: BankAccount
    journals: list[IntercompanyJournalPlan] = field(default_factory=list)


def _item_balance(
    session: Session, company_id: int, account_code: str, reference: str, currency: str
) -> int:
    """Signed (Dr +) transaction balance of the posted lines of one 1300 / 2300 item."""
    signed = case(
        (LedgerEntry.debit_minor > 0, LedgerEntry.transaction_amount_minor),
        else_=-LedgerEntry.transaction_amount_minor,
    )
    return int(
        session.scalar(
            select(func.coalesce(func.sum(signed), 0))
            .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
            .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
            .where(
                LedgerEntry.company_id == company_id,
                ChartOfAccount.code == account_code,
                LedgerEntry.reference == reference,
                LedgerEntry.transaction_currency_code == currency,
                JournalHeader.status == "posted",
            )
        )
    )


def intercompany_row(session: Session, record: IntercompanyTransaction) -> IntercompanyRow:
    """Both sides of one record and, once posted, the agreement of 1300 (lender) and 2300
    (borrower)."""
    lender, borrower = intercompany_journals(session, record)
    agreement = None
    if record.status == POSTED:
        agreement = IntercompanyAgreement(
            receivable_1300_minor=_item_balance(
                session,
                record.from_company_id,
                RECEIVABLE_ACCOUNT,
                f"{record.ic_number} {borrower.company_code}",
                record.currency_code,
            ),
            payable_2300_minor=-_item_balance(
                session,
                record.to_company_id,
                PAYABLE_ACCOUNT,
                f"{record.ic_number} {lender.company_code}",
                record.currency_code,
            ),
        )
    return IntercompanyRow(
        record=record,
        lender=lender,
        borrower=borrower,
        agreement=agreement,
        from_bank_account=session.get(BankAccount, record.from_bank_account_id),
        to_bank_account=session.get(BankAccount, record.to_bank_account_id),
        journals=[lender, borrower],
    )


def intercompany_register(
    session: Session,
    company_id: int | None = None,
    *,
    company_ids: Iterable[int] | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[IntercompanyRow], int]:
    """`(rows, total)`: records where `company_id` is lender or borrower (all records when None;
    `company_ids` restricts a group view to the companies the caller may see: a record is listed
    when the caller may see EITHER side), newest first, each with both sides and the agreement."""
    query = select(IntercompanyTransaction)
    if company_id is not None:
        query = query.where(
            or_(
                IntercompanyTransaction.from_company_id == company_id,
                IntercompanyTransaction.to_company_id == company_id,
            )
        )
    elif company_ids is not None:
        allowed = list(company_ids)
        query = query.where(
            or_(
                IntercompanyTransaction.from_company_id.in_(allowed),
                IntercompanyTransaction.to_company_id.in_(allowed),
            )
        )
    if status is not None:
        query = query.where(IntercompanyTransaction.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    records = list(
        session.scalars(
            query.order_by(
                IntercompanyTransaction.transaction_date.desc(), IntercompanyTransaction.id.desc()
            )
            .limit(limit)
            .offset(offset)
        )
    )
    return [intercompany_row(session, record) for record in records], int(total)
