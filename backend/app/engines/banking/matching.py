"""Matching engine R0-R5 (scenario D, Day 4 plan "Matching rules"), piece P1.

`match_transactions` runs R1 (auto-match, creating active matches) and then `identify_breaks`,
which recomputes every exception from the current state: R0 duplicate rows, R2 proposals (an
exception naming both sides, never a match), R3 bank fees, R4 unmatched bank rows, R5 timing
differences and `currency_mismatch` ledger entries. Both are re-runnable: active matches and
resolved or excluded exceptions are kept; open and timing exceptions become `superseded` and the
current ones are created afresh.

Conventions
- Reference normalisation: upper case, every run of whitespace removed.
- A ledger line's *match keys* are every non-empty reference on its journal (header reference,
  source reference and each line reference), normalised. Its *displayed* reference is the entry's
  own line reference, else the header reference, else the source reference.
- R1 and R2 walk statement rows in (date, row number) order; candidates are unmatched ledger lines
  with the same signed amount and |date difference| <= tolerance (R1 also needs a match key inside
  the normalised statement reference). Tie-break: smallest |date difference|, then earliest GL
  date, then lowest ledger entry id. One bank row to one ledger line.
- Candidate ledger lines: entries on the bank account's GL account (company), GL date <= statement
  period end, not in an active match, not from an `opening_balance` journal. Entries in another
  transaction currency, or with a transaction amount of 0, are not candidates; they raise
  `currency_mismatch`. Exception (Day 5): revaluation lines (journal source `fx_revaluation`,
  transaction 0, account currency) are not part of the reconciliation at all: not candidates, no
  `currency_mismatch`, not listed. Lines not matched in one period are candidates again in the next.
- A reference_mismatch exception that is `resolved` without a match is a *rejected* proposal: the
  pair is not proposed again.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.engines.banking.accounts import audit, err, get_reconciliation_rules, load
from app.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
)

_WHITESPACE = re.compile(r"\s+")
_RECOMPUTED = ("open", "timing")


def normalise_reference(text: str | None) -> str:
    """Upper case with every run of whitespace removed ('spaces collapsed')."""
    return _WHITESPACE.sub("", (text or "").upper())


@dataclass(frozen=True)
class LedgerLineView:
    """One ledger entry on the bank GL account, as the reconciliation sees it."""

    entry_id: int
    journal_id: int
    journal_number: str | None
    source: str
    source_reference: str | None
    gl_date: date
    signed_amount_minor: int  # transaction amount, + debit (money in), - credit (money out)
    transaction_currency: str
    displayed_reference: str | None
    match_keys: tuple[str, ...]
    stored_bank_ref: str | None
    description: str | None = None

    @property
    def direction(self) -> str:
        return "in" if self.signed_amount_minor > 0 else "out"


@dataclass
class BreakSummary:
    created: list[ReconciliationException] = field(default_factory=list)
    superseded: int = 0

    def of_type(self, exception_type: str) -> list[ReconciliationException]:
        return [e for e in self.created if e.exception_type == exception_type]


@dataclass
class MatchResult:
    auto_matches: list[ReconciliationMatch]
    breaks: BreakSummary


# --- context -------------------------------------------------------------------------------


def _require_in_progress(rec: ReconciliationSession) -> None:
    if rec.status != "in_progress":
        raise err(
            "invalid_status",
            f"Reconciliation {rec.session_number} is {rec.status}; matching needs in_progress.",
            409,
            status=rec.status,
        )


def _context(session: Session, rec: ReconciliationSession):
    account = session.get(BankAccount, rec.bank_account_id)
    statement = session.get(BankStatement, rec.statement_id)
    return account, statement, get_reconciliation_rules(session, account.id)


def _signed(entry: LedgerEntry) -> int:
    amount = entry.transaction_amount_minor
    return amount if entry.debit_minor > 0 else -amount


def _active_ledger_entry_ids(session: Session) -> set[int]:
    return set(
        session.scalars(
            select(ReconciliationMatchItem.ledger_entry_id).where(
                ReconciliationMatchItem.is_active.is_(True),
                ReconciliationMatchItem.ledger_entry_id.is_not(None),
            )
        )
    )


def _views(session: Session, rows: list[tuple[LedgerEntry, JournalHeader]]) -> list[LedgerLineView]:
    journal_ids = {header.id for _, header in rows}
    references: dict[int, set[str]] = defaultdict(set)
    if journal_ids:
        for journal_id, reference in session.execute(
            select(JournalLine.journal_id, JournalLine.reference).where(
                JournalLine.journal_id.in_(journal_ids), JournalLine.reference.is_not(None)
            )
        ):
            references[journal_id].add(reference)
    views = []
    for entry, header in rows:
        keys = {normalise_reference(r) for r in references[header.id]}
        keys |= {
            normalise_reference(header.reference),
            normalise_reference(header.source_reference),
        }
        keys.discard("")
        views.append(
            LedgerLineView(
                entry_id=entry.id,
                journal_id=header.id,
                journal_number=header.journal_number,
                source=header.source,
                source_reference=header.source_reference,
                gl_date=entry.gl_date,
                signed_amount_minor=_signed(entry),
                transaction_currency=entry.transaction_currency_code,
                displayed_reference=entry.reference or header.reference or header.source_reference,
                match_keys=tuple(sorted(keys)),
                stored_bank_ref=entry.bank_ref,
                description=header.description,
            )
        )
    return views


REVALUATION_SOURCE = "fx_revaluation"


def is_revaluation_line(view: LedgerLineView, account_currency: str) -> bool:
    """A Day 5 revaluation line on the bank GL account: journal source `fx_revaluation`,
    transaction amount 0, in the account's currency. It changes the functional carrying amount
    only, so it is neither a reconciliation candidate nor a `currency_mismatch`."""
    return (
        view.source == REVALUATION_SOURCE
        and view.signed_amount_minor == 0
        and view.transaction_currency == account_currency
    )


def _bank_ledger_views(session: Session, rec: ReconciliationSession) -> list[LedgerLineView]:
    """Every non-opening-balance ledger entry on the account's GL account up to the period end,
    except revaluation lines (see `is_revaluation_line`)."""
    account, _, _ = _context(session, rec)
    rows = session.execute(
        select(LedgerEntry, JournalHeader)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .where(
            LedgerEntry.company_id == account.company_id,
            LedgerEntry.account_id == account.gl_account_id,
            LedgerEntry.gl_date <= rec.period_end,
            JournalHeader.source != "opening_balance",
        )
        .order_by(LedgerEntry.gl_date, LedgerEntry.id)
    ).all()
    views = _views(session, [(entry, header) for entry, header in rows])
    return [view for view in views if not is_revaluation_line(view, account.currency_code)]


def candidate_ledger_lines(session: Session, rec: ReconciliationSession) -> list[LedgerLineView]:
    """Ledger lines open to matching: same currency as the account, non-zero, not in an active
    match (this includes lines carried forward from earlier periods)."""
    account, _, _ = _context(session, rec)
    matched = _active_ledger_entry_ids(session)
    return [
        view
        for view in _bank_ledger_views(session, rec)
        if view.entry_id not in matched
        and view.transaction_currency == account.currency_code
        and view.signed_amount_minor != 0
    ]


def currency_mismatch_lines(session: Session, rec: ReconciliationSession) -> list[LedgerLineView]:
    """Entries on the GL account in another transaction currency, or with transaction amount 0."""
    account, _, _ = _context(session, rec)
    return [
        view
        for view in _bank_ledger_views(session, rec)
        if view.transaction_currency != account.currency_code or view.signed_amount_minor == 0
    ]


def resolve_bank_refs(session: Session, entry_ids: list[int]) -> dict[int, str]:
    """`bank_ref` of ledger entries: the stored one, else the bank transaction ID of the active
    match that clears the line (a line posted before the statement existed has none stored)."""
    if not entry_ids:
        return {}
    refs = {
        entry_id: bank_ref
        for entry_id, bank_ref in session.execute(
            select(LedgerEntry.id, LedgerEntry.bank_ref).where(
                LedgerEntry.id.in_(entry_ids), LedgerEntry.bank_ref.is_not(None)
            )
        )
    }
    ledger_items = ReconciliationMatchItem
    pairs = session.execute(
        select(ledger_items.ledger_entry_id, ledger_items.match_id).where(
            ledger_items.ledger_entry_id.in_(entry_ids), ledger_items.is_active.is_(True)
        )
    ).all()
    for entry_id, match_id in pairs:
        if entry_id in refs:
            continue
        bank_id = session.scalars(
            select(BankTransaction.bank_txn_id)
            .join(
                ReconciliationMatchItem,
                ReconciliationMatchItem.bank_transaction_id == BankTransaction.id,
            )
            .where(
                ReconciliationMatchItem.match_id == match_id,
                ReconciliationMatchItem.is_active.is_(True),
            )
        ).first()
        if bank_id is not None:
            refs[entry_id] = bank_id
    return refs


# --- matching ------------------------------------------------------------------------------


def _unmatched_rows(session: Session, rec: ReconciliationSession) -> list[BankTransaction]:
    matched = set(
        session.scalars(
            select(ReconciliationMatchItem.bank_transaction_id).where(
                ReconciliationMatchItem.is_active.is_(True),
                ReconciliationMatchItem.bank_transaction_id.is_not(None),
            )
        )
    )
    rows = session.scalars(
        select(BankTransaction)
        .where(
            BankTransaction.statement_id == rec.statement_id, BankTransaction.status != "duplicate"
        )
        .order_by(BankTransaction.txn_date, BankTransaction.row_number)
    ).all()
    return [row for row in rows if row.id not in matched]


def _pick(
    row: BankTransaction, pool: dict[int, list[LedgerLineView]], tolerance: int, key_check: bool
) -> LedgerLineView | None:
    reference = normalise_reference(row.reference)
    best: tuple[tuple[int, date, int], LedgerLineView] | None = None
    for line in pool.get(row.amount_minor, ()):
        gap = abs((row.txn_date - line.gl_date).days)
        if gap > tolerance:
            continue
        if key_check and not any(key in reference for key in line.match_keys):
            continue
        rank = (gap, line.gl_date, line.entry_id)
        if best is None or rank < best[0]:
            best = (rank, line)
    return best[1] if best else None


def _index(lines: list[LedgerLineView]) -> dict[int, list[LedgerLineView]]:
    pool: dict[int, list[LedgerLineView]] = defaultdict(list)
    for line in lines:
        pool[line.signed_amount_minor].append(line)
    return pool


def _remove(pool: dict[int, list[LedgerLineView]], line: LedgerLineView) -> None:
    pool[line.signed_amount_minor] = [
        other for other in pool[line.signed_amount_minor] if other.entry_id != line.entry_id
    ]


def match_transactions(
    session: Session, user_id: int, rec: ReconciliationSession | int
) -> MatchResult:
    """R1 auto-matches, then `identify_breaks` (R0, R2-R5, currency). Safe to run again."""
    if isinstance(rec, int):
        rec = load(session, ReconciliationSession, rec, "Reconciliation")
    _require_in_progress(rec)
    account, _, rules = _context(session, rec)
    pool = _index(candidate_ledger_lines(session, rec))
    created: list[ReconciliationMatch] = []
    for row in _unmatched_rows(session, rec):
        line = _pick(row, pool, rules.date_tolerance_days, key_check=True)
        if line is None:
            continue
        _remove(pool, line)
        match = ReconciliationMatch(
            session_id=rec.id, match_type="auto", rule="R1", created_by_user_id=user_id
        )
        session.add(match)
        session.flush()
        session.add(ReconciliationMatchItem(match_id=match.id, bank_transaction_id=row.id))
        session.add(ReconciliationMatchItem(match_id=match.id, ledger_entry_id=line.entry_id))
        row.status = "matched"
        session.flush()
        audit(
            session, user_id, rec.company_id, "reconciliation_match", match.id, "matched",
            rule="R1", session_number=rec.session_number, bank_txn_id=row.bank_txn_id,
            ledger_entry_id=line.entry_id, amount_minor=row.amount_minor,
        )  # fmt: skip
        created.append(match)
    breaks = identify_breaks(session, user_id, rec)
    audit(
        session, user_id, rec.company_id, "reconciliation_session", rec.id, "matched",
        session_number=rec.session_number, auto_matches=len(created),
        exceptions=len(breaks.created),
        superseded=breaks.superseded,
    )  # fmt: skip
    return MatchResult(auto_matches=created, breaks=breaks)


def _new_exception(
    session: Session,
    rec: ReconciliationSession,
    user_id: int,
    exception_type: str,
    rule: str,
    status: str,
    amount_minor: int,
    *,
    row: BankTransaction | None = None,
    line: LedgerLineView | None = None,
    note: str | None = None,
) -> ReconciliationException:
    exception = ReconciliationException(
        session_id=rec.id,
        exception_type=exception_type,
        rule=rule,
        bank_transaction_id=row.id if row else None,
        ledger_entry_id=line.entry_id if line else None,
        amount_minor=amount_minor,
        status=status,
        created_by_user_id=user_id,
        note=note,
    )
    session.add(exception)
    return exception


def identify_breaks(
    session: Session, user_id: int, rec: ReconciliationSession | int
) -> BreakSummary:
    """Recompute the exceptions of an in-progress session from the current matches.

    Supersedes the open and timing exceptions, keeps resolved and excluded ones, then raises R0
    (duplicate rows), R2 (proposals), R3 (fees), R4 (unmatched bank rows), R5 (timing differences)
    and currency_mismatch for what is not matched.
    """
    if isinstance(rec, int):
        rec = load(session, ReconciliationSession, rec, "Reconciliation")
    _require_in_progress(rec)
    account, statement, rules = _context(session, rec)
    summary = BreakSummary()
    result = session.execute(
        update(ReconciliationException)
        .where(
            ReconciliationException.session_id == rec.id,
            ReconciliationException.status.in_(_RECOMPUTED),
        )
        .values(status="superseded")
        .execution_options(synchronize_session="fetch")
    )
    summary.superseded = result.rowcount or 0
    session.flush()

    kept = session.scalars(
        select(ReconciliationException).where(
            ReconciliationException.session_id == rec.id,
            ReconciliationException.status.in_(("resolved", "excluded")),
        )
    ).all()
    rejected_pairs = {
        (e.bank_transaction_id, e.ledger_entry_id)
        for e in kept
        if e.exception_type == "reference_mismatch" and e.match_id is None
    }
    handled_rows = {
        e.bank_transaction_id
        for e in kept
        if e.exception_type in ("bank_fee", "unmatched_bank", "duplicate_import")
    }
    handled_entries = {e.ledger_entry_id for e in kept if e.exception_type == "currency_mismatch"}

    # R0: duplicate rows of the statement (stored at import with status `duplicate`).
    for row in session.scalars(
        select(BankTransaction)
        .where(
            BankTransaction.statement_id == rec.statement_id, BankTransaction.status == "duplicate"
        )
        .order_by(BankTransaction.row_number)
    ):
        if row.id in handled_rows:
            continue
        original = session.get(BankTransaction, row.duplicate_of_id)
        summary.created.append(
            _new_exception(
                session, rec, user_id, "duplicate_import", "R0", "excluded", row.amount_minor,
                row=row,
                note=f"Repeats bank transaction {original.bank_txn_id} "
                f"(row {original.row_number}); "
                "excluded.",
            )
        )  # fmt: skip

    rows = [row for row in _unmatched_rows(session, rec) if row.id not in handled_rows]
    pool = _index(candidate_ledger_lines(session, rec))

    # R2: same amount and date window, reference not found -> a proposal, never a match.
    remaining: list[BankTransaction] = []
    for row in rows:
        allowed = {
            row.amount_minor: [
                cand
                for cand in pool.get(row.amount_minor, [])
                if (row.id, cand.entry_id) not in rejected_pairs
            ]
        }
        line = _pick(row, allowed, rules.date_tolerance_days, key_check=False)
        if line is None:
            remaining.append(row)
            continue
        _remove(pool, line)
        summary.created.append(
            _new_exception(
                session, rec, user_id, "reference_mismatch", "R2", "open", row.amount_minor,
                row=row, line=line,
                note=f"Proposed: statement reference {row.reference!r} does not contain the "
                f"ledger reference {line.displayed_reference!r}; same amount, dates "
                f"{abs((row.txn_date - line.gl_date).days)} day(s) apart.",
            )
        )  # fmt: skip

    # R3 fees, R4 everything else.
    keywords = [normalise_reference(k) for k in rules.fee_keywords.split(",") if k.strip()]
    for row in remaining:
        reference = normalise_reference(row.reference)
        if any(keyword in reference for keyword in keywords):
            summary.created.append(
                _new_exception(
                    session, rec, user_id, "bank_fee", "R3", "open", row.amount_minor, row=row,
                    note="Reference contains a fee keyword; propose a bank charges journal.",
                )
            )  # fmt: skip
        else:
            summary.created.append(
                _new_exception(
                    session, rec, user_id, "unmatched_bank", "R4", "open", row.amount_minor,
                    row=row, note="No ledger line for this statement row; post to suspense.",
                )
            )  # fmt: skip

    # R5: what is still unmatched in the ledger is a timing difference.
    for line in sorted(
        (cand for lines in pool.values() for cand in lines),
        key=lambda cand: (cand.gl_date, cand.entry_id),
    ):
        paying = line.signed_amount_minor < 0
        summary.created.append(
            _new_exception(
                session, rec, user_id,
                "unpresented_payment" if paying else "deposit_in_transit", "R5", "timing",
                line.signed_amount_minor, line=line,
                note="Posted in the ledger, not on the statement yet.",
            )
        )  # fmt: skip

    # Entries in another currency (or a transaction-0 revaluation line) cannot be reconciled here.
    for line in currency_mismatch_lines(session, rec):
        if line.entry_id in handled_entries:
            continue
        summary.created.append(
            _new_exception(
                session, rec, user_id, "currency_mismatch", "currency", "open",
                line.signed_amount_minor, line=line,
                note=f"Ledger entry in {line.transaction_currency} on a {account.currency_code} "
                "bank account (or a revaluation line); not reconcilable until Day 5.",
            )
        )  # fmt: skip
    session.flush()
    return summary
