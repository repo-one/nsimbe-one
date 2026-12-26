"""Reconciliation sessions: start, live figures and the read helpers the API needs (piece P1).

One session per imported statement, number `REC-{UK|EU|ME}-{YYYY}-{NNNN}` (YYYY = year of the
statement period end; the next number is 1 + the highest used in that series). The figures are
computed from the ledger every time (`account_balance`), never stored while the session is open;
the snapshot columns are written by the sign-off (piece P2) from `figures.snapshot()` and a closed
session answers with its snapshot.
"""

import re
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.banking.accounts import audit, company_prefix, err, load
from app.engines.banking.matching import (
    LedgerLineView,
    MatchResult,
    _bank_ledger_views,
    match_transactions,
    resolve_bank_refs,
)
from app.engines.ledger.queries import account_balance
from app.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    ChartOfAccount,
    Company,
    ReconciliationAdjustment,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
)
from app.models.banking import SESSION_SNAPSHOT_COLUMNS

_NUMBER = re.compile(r"-(\d+)\Z")


def _next_session_number(session: Session, company: Company, year: int) -> str:
    prefix = f"REC-{company_prefix(company)}-{year}-"
    highest = 0
    for (number,) in session.execute(
        select(ReconciliationSession.session_number).where(
            ReconciliationSession.session_number.like(f"{prefix}%")
        )
    ):
        match = _NUMBER.search(number)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}{highest + 1:04d}"


def start_reconciliation(
    session: Session, user_id: int, statement_id: int
) -> tuple[ReconciliationSession, MatchResult]:
    """Create the session of an imported statement and run matching (R0-R5)."""
    statement = load(session, BankStatement, statement_id, "Statement")
    existing = session.scalars(
        select(ReconciliationSession).where(ReconciliationSession.statement_id == statement.id)
    ).first()
    if existing is not None:
        raise err(
            "reconciliation_exists",
            f"Statement {statement.statement_reference} already has reconciliation "
            f"{existing.session_number}.",
            409,
            session_id=existing.id,
        )
    account = session.get(BankAccount, statement.bank_account_id)
    if not account.is_active:
        raise err("bank_account_inactive", f"Bank account {account.code} is not active.", 409)
    company = session.get(Company, statement.company_id)
    rec = ReconciliationSession(
        company_id=company.id,
        bank_account_id=account.id,
        statement_id=statement.id,
        session_number=_next_session_number(session, company, statement.period_end.year),
        period_start=statement.period_start,
        period_end=statement.period_end,
        status="in_progress",
        prepared_by_user_id=user_id,
    )
    session.add(rec)
    session.flush()
    audit(
        session, user_id, company.id, "reconciliation_session", rec.id, "created",
        session_number=rec.session_number, bank_account=account.code,
        statement_reference=statement.statement_reference,
    )  # fmt: skip
    return rec, match_transactions(session, user_id, rec)


# --- figures -------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReconciliationFigures:
    """Every figure of the reconciliation, in the bank account's currency (minor units).

    Field names equal the snapshot columns of `reconciliation_sessions`."""

    currency_code: str
    statement_closing_minor: int
    ledger_before_adjustments_minor: int
    adjustments_minor: int
    adjusted_ledger_minor: int
    unadjusted_difference_minor: int
    unpresented_payments_minor: int  # positive
    deposits_in_transit_minor: int
    reconciled_bank_minor: int
    unreconciled_difference_minor: int
    statement_rows_imported: int
    duplicate_rows_excluded: int
    auto_matched_pairs: int
    reference_mismatch_count: int
    bank_fee_rows: int
    bank_fees_minor: int  # positive: sum of |amount|
    unmatched_bank_rows: int
    unmatched_bank_minor: int  # signed sum
    unpresented_payment_count: int
    deposit_in_transit_count: int

    def snapshot(self) -> dict[str, int]:
        """Column name -> value, for the sign-off to store on the session."""
        return {column: getattr(self, column) for column in SESSION_SNAPSHOT_COLUMNS}

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _exceptions(session: Session, rec: ReconciliationSession, exception_type: str, *statuses: str):
    query = select(ReconciliationException).where(
        ReconciliationException.session_id == rec.id,
        ReconciliationException.exception_type == exception_type,
    )
    if statuses:
        query = query.where(ReconciliationException.status.in_(statuses))
    else:
        query = query.where(ReconciliationException.status != "superseded")
    return session.scalars(query).all()


def adjustment_journal_ids(session: Session, rec: ReconciliationSession) -> list[int]:
    return list(
        session.scalars(
            select(ReconciliationAdjustment.journal_id).where(
                ReconciliationAdjustment.session_id == rec.id,
                ReconciliationAdjustment.status == "posted",
                ReconciliationAdjustment.journal_id.is_not(None),
            )
        )
    )


def reconciliation_figures(
    session: Session, rec: ReconciliationSession | int
) -> ReconciliationFigures:
    """The figures of the session: live from the ledger while open, the snapshot once closed.

    ledger before adjustments = signed sum of the transaction amounts of the entries on the bank GL
    account (company, GL date <= period end), without this session's adjustment journals;
    adjustments = what those journals did to the account; unpresented payments and deposits in
    transit are the open R5 items. Nothing about the ledger is stored or typed in.
    """
    if isinstance(rec, int):
        rec = load(session, ReconciliationSession, rec, "Reconciliation")
    account = session.get(BankAccount, rec.bank_account_id)
    statement = session.get(BankStatement, rec.statement_id)
    if rec.status == "closed":
        return ReconciliationFigures(
            currency_code=account.currency_code,
            **{column: getattr(rec, column) for column in SESSION_SNAPSHOT_COLUMNS},
        )
    gl_code = session.get(ChartOfAccount, account.gl_account_id).code
    journals = adjustment_journal_ids(session, rec)
    before = account_balance(
        session,
        rec.company_id,
        gl_code,
        rec.period_end,
        transaction_currency=account.currency_code,
        exclude_journal_ids=journals,
    )
    with_adjustments = account_balance(
        session,
        rec.company_id,
        gl_code,
        rec.period_end,
        transaction_currency=account.currency_code,
    )
    adjustments = with_adjustments - before
    unpresented = _exceptions(session, rec, "unpresented_payment", "timing")
    in_transit = _exceptions(session, rec, "deposit_in_transit", "timing")
    unpresented_total = sum(abs(e.amount_minor) for e in unpresented)
    in_transit_total = sum(abs(e.amount_minor) for e in in_transit)
    closing = statement.closing_balance_minor
    reconciled = closing - unpresented_total + in_transit_total
    adjusted = before + adjustments
    fees = _exceptions(session, rec, "bank_fee")
    unmatched = _exceptions(session, rec, "unmatched_bank")
    auto_pairs = session.scalar(
        select(func.count())
        .select_from(ReconciliationMatch)
        .where(
            ReconciliationMatch.session_id == rec.id,
            ReconciliationMatch.rule == "R1",
            ReconciliationMatch.status == "active",
        )
    )
    return ReconciliationFigures(
        currency_code=account.currency_code,
        statement_closing_minor=closing,
        ledger_before_adjustments_minor=before,
        adjustments_minor=adjustments,
        adjusted_ledger_minor=adjusted,
        unadjusted_difference_minor=closing - before,
        unpresented_payments_minor=unpresented_total,
        deposits_in_transit_minor=in_transit_total,
        reconciled_bank_minor=reconciled,
        unreconciled_difference_minor=reconciled - adjusted,
        statement_rows_imported=statement.rows_imported,
        duplicate_rows_excluded=statement.duplicates_excluded,
        auto_matched_pairs=int(auto_pairs or 0),
        reference_mismatch_count=len(_exceptions(session, rec, "reference_mismatch")),
        bank_fee_rows=len(fees),
        bank_fees_minor=sum(abs(e.amount_minor) for e in fees),
        unmatched_bank_rows=len(unmatched),
        unmatched_bank_minor=sum(e.amount_minor for e in unmatched),
        unpresented_payment_count=len(unpresented),
        deposit_in_transit_count=len(in_transit),
    )


# --- read helpers for the API --------------------------------------------------------------

_ROW_STATE_BY_TYPE = {
    "reference_mismatch": "proposed",
    "bank_fee": "bank_fee",
    "unmatched_bank": "unmatched_bank",
    "duplicate_import": "duplicate",
}


def reconciliation_rows(session: Session, rec: ReconciliationSession) -> list[dict[str, Any]]:
    """Every statement row (duplicates included) with its state and its match or exception.

    `state`: matched, proposed, bank_fee, unmatched_bank, duplicate or open (not yet classified).
    Exceptions are the live ones (not superseded); a resolved fee or suspense row is also matched
    once its adjustment line is matched.
    """
    rows = session.scalars(
        select(BankTransaction)
        .where(BankTransaction.statement_id == rec.statement_id)
        .order_by(BankTransaction.row_number)
    ).all()
    matches: dict[int, tuple[ReconciliationMatch, int | None]] = {}
    for item, match in session.execute(
        select(ReconciliationMatchItem, ReconciliationMatch)
        .join(ReconciliationMatch, ReconciliationMatch.id == ReconciliationMatchItem.match_id)
        .where(
            ReconciliationMatch.session_id == rec.id,
            ReconciliationMatchItem.is_active.is_(True),
            ReconciliationMatchItem.bank_transaction_id.is_not(None),
        )
    ):
        partner = session.scalars(
            select(ReconciliationMatchItem.ledger_entry_id).where(
                ReconciliationMatchItem.match_id == match.id,
                ReconciliationMatchItem.ledger_entry_id.is_not(None),
                ReconciliationMatchItem.is_active.is_(True),
            )
        ).first()
        matches[item.bank_transaction_id] = (match, partner)
    exceptions: dict[int, ReconciliationException] = {}
    for exception in session.scalars(
        select(ReconciliationException)
        .where(
            ReconciliationException.session_id == rec.id,
            ReconciliationException.bank_transaction_id.is_not(None),
            ReconciliationException.status != "superseded",
        )
        .order_by(ReconciliationException.id)
    ):
        exceptions[exception.bank_transaction_id] = exception  # the latest one wins
    result = []
    for row in rows:
        match, partner = matches.get(row.id, (None, None))
        exception = exceptions.get(row.id)
        if match is not None:
            state = "matched"
        elif exception is not None:
            state = _ROW_STATE_BY_TYPE.get(exception.exception_type, "open")
        else:
            state = "open"
        result.append(
            {
                "id": row.id,
                "row_number": row.row_number,
                "bank_txn_id": row.bank_txn_id,
                "txn_date": row.txn_date,
                "reference": row.reference,
                "amount_minor": row.amount_minor,
                "currency_code": row.currency_code,
                "status": row.status,
                "duplicate_of_id": row.duplicate_of_id,
                "state": state,
                "match_id": match.id if match else None,
                "match_rule": match.rule if match else None,
                "matched_ledger_entry_id": partner,
                "exception_id": exception.id if exception else None,
                "exception_type": exception.exception_type if exception else None,
                "exception_status": exception.status if exception else None,
                "proposed_ledger_entry_id": (
                    exception.ledger_entry_id
                    if exception is not None and exception.exception_type == "reference_mismatch"
                    else None
                ),
            }
        )
    return result


def _line_dict(line: LedgerLineView, bank_ref: str | None) -> dict[str, Any]:
    return {
        "entry_id": line.entry_id,
        "journal_id": line.journal_id,
        "journal_number": line.journal_number,
        "source": line.source,
        "source_reference": line.source_reference,
        "source_document": " ".join(p for p in (line.source, line.source_reference) if p),
        "gl_date": line.gl_date,
        "amount_minor": line.signed_amount_minor,
        "currency_code": line.transaction_currency,
        "displayed_reference": line.displayed_reference,
        "description": line.description,
        "bank_ref": bank_ref,
    }


_LINE_STATE_BY_TYPE = {
    "reference_mismatch": "proposed",
    "unpresented_payment": "unpresented",
    "deposit_in_transit": "in_transit",
    "currency_mismatch": "currency_mismatch",
}


def reconciliation_ledger_lines(
    session: Session, rec: ReconciliationSession
) -> list[dict[str, Any]]:
    """The ledger lines of the account up to the period end that are open or matched in this
    session, with displayed reference, source document, `bank_ref` (stored, or from the active
    match) and state (matched, proposed, unpresented, in_transit, currency_mismatch, open).
    Lines matched in an earlier session are not shown."""
    matched_here: dict[int, ReconciliationMatch] = {}
    for item, match in session.execute(
        select(ReconciliationMatchItem, ReconciliationMatch)
        .join(ReconciliationMatch, ReconciliationMatch.id == ReconciliationMatchItem.match_id)
        .where(
            ReconciliationMatch.session_id == rec.id,
            ReconciliationMatchItem.is_active.is_(True),
            ReconciliationMatchItem.ledger_entry_id.is_not(None),
        )
    ):
        matched_here[item.ledger_entry_id] = match
    matched_anywhere = set(
        session.scalars(
            select(ReconciliationMatchItem.ledger_entry_id).where(
                ReconciliationMatchItem.is_active.is_(True),
                ReconciliationMatchItem.ledger_entry_id.is_not(None),
            )
        )
    )
    exceptions = {
        e.ledger_entry_id: e
        for e in session.scalars(
            select(ReconciliationException)
            .where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.ledger_entry_id.is_not(None),
                ReconciliationException.status != "superseded",
            )
            .order_by(ReconciliationException.id)
        )
    }
    views = [
        view
        for view in _bank_ledger_views(session, rec)
        if view.entry_id in matched_here or view.entry_id not in matched_anywhere
    ]
    refs = resolve_bank_refs(session, [view.entry_id for view in views])
    lines = []
    for view in views:
        entry = _line_dict(view, refs.get(view.entry_id))
        match = matched_here.get(view.entry_id)
        exception = exceptions.get(view.entry_id)
        if match is not None:
            entry.update(state="matched", match_id=match.id, match_rule=match.rule)
        else:
            entry.update(match_id=None, match_rule=None)
            entry["state"] = (
                _LINE_STATE_BY_TYPE.get(exception.exception_type, "open") if exception else "open"
            )
        entry["exception_id"] = exception.id if exception else None
        entry["exception_type"] = exception.exception_type if exception else None
        entry["exception_status"] = exception.status if exception else None
        lines.append(entry)
    return lines


def reconciliation_exceptions(
    session: Session, rec: ReconciliationSession, *, include_superseded: bool = False
) -> list[ReconciliationException]:
    query = select(ReconciliationException).where(ReconciliationException.session_id == rec.id)
    if not include_superseded:
        query = query.where(ReconciliationException.status != "superseded")
    return list(session.scalars(query.order_by(ReconciliationException.id)))
