"""FX revaluation (Day 5 AC6): month-end revaluation of foreign-currency monetary items.

For a company and an OPEN period, at the period-end date and the `exchange_rates` closing rate of
that date for each currency (exact date; a missing rate is 422 `rate_not_found` naming the pair):

    revalued   = HALF_UP(transaction balance x closing rate)      signed, Dr +
    adjustment = revalued - carrying amount                        signed, Dr +

A positive adjustment is Dr item / Cr 7200 (a gain: an asset worth more or a liability worth less);
a negative one is Dr 7200 / Cr item (a loss). Revaluations are not reversed next period: they
change the item's carrying amount, and the next revaluation or a settlement measures against it
(CONVENTIONS section 5).

Workflow (one live revaluation per company and period):

    preview_fx_revaluation   computes, saves nothing
    prepare_fx_revaluation   status `proposed` + its journal `pending_approval` (source
                             fx_revaluation, series FX); one pair of lines per item with a non-zero
                             adjustment, item order, debit line first
    approve_fx_revaluation   a DIFFERENT user; re-computes the items (changed since preparation ->
                             409 `revaluation_stale`), posts the journal unchanged, status `posted`
    reject_fx_revaluation    reason 5 to 500 characters; the journal is rejected; a new revaluation
                             may then be prepared for the period

No HTTP, no permission check (the API checks `fx.revaluations.*`); the caller owns the transaction.
Errors are `DocumentError` (or the ledger's `JournalError` for a journal the ledger refuses); each
is raised before anything is written. Audit rows: fx_revaluation.prepared | approved | posted |
rejected.
"""

import json
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.errors import DocumentError
from app.engines.fx.positions import ItemAnomaly, MonetaryItem, scan_monetary_items
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.engines.ledger.service import ENTITY_PREFIXES
from app.engines.ledger.subledger import (
    SubledgerLine,
    approve_and_post_subledger_journal,
    propose_subledger_journal,
    reject_subledger_journal,
)
from app.models import (
    AuditLog,
    Company,
    FinancialPeriod,
    FxRevaluation,
    FxRevaluationLine,
    JournalHeader,
    User,
)

UNREALISED_FX_ACCOUNT = "7200"
FUNCTIONAL_RATE = "1.0000"
SOURCE = "fx_revaluation"
MIN_REASON, MAX_REASON = 5, 500
MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
GAIN, LOSS, NONE = "gain", "loss", "none"


@dataclass(frozen=True)
class RevaluationItem:
    """One revalued item. `outcome` is `gain` (7200 credited), `loss` (7200 debited) or `none`
    (zero adjustment: listed, no journal lines). Journal line numbers are 1-based within the
    revaluation journal, None for an item with no lines."""

    item_number: int
    item: MonetaryItem
    closing_rate: str
    revalued_minor: int
    adjustment_minor: int
    outcome: str
    item_journal_line_number: int | None = None
    fx_journal_line_number: int | None = None


@dataclass
class RevaluationPreview:
    """What `prepare_fx_revaluation` would create. Nothing is saved."""

    company_id: int
    period_id: int
    period_name: str
    revaluation_date: date
    functional_currency: str
    description: str
    items: list[RevaluationItem]
    lines: list[SubledgerLine]
    anomalies: list[ItemAnomaly] = field(default_factory=list)

    @property
    def items_revalued(self) -> int:
        return sum(1 for item in self.items if item.adjustment_minor)

    @property
    def total_gain_minor(self) -> int:
        return sum(i.adjustment_minor for i in self.items if i.adjustment_minor > 0)

    @property
    def total_loss_minor(self) -> int:
        return -sum(i.adjustment_minor for i in self.items if i.adjustment_minor < 0)

    @property
    def net_unrealised_minor(self) -> int:
        """Net credit to 7200 (gain positive): total gain less total loss."""
        return self.total_gain_minor - self.total_loss_minor

    @property
    def journal_total_minor(self) -> int:
        """Total Dr = total Cr of the journal (functional)."""
        return self.total_gain_minor + self.total_loss_minor


def _err(code: str, message: str, http_status: int = 422, **extra) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


def calculate_unrealised_fx(
    transaction_balance_minor: int, carrying_minor: int, closing_rate: str
) -> tuple[int, int]:
    """`(revalued_minor, adjustment_minor)`, both signed (Dr +).

    revalued = HALF_UP(|balance| x rate) with the sign of the balance; adjustment = revalued -
    carrying. A positive adjustment is a gain, a negative one a loss, for an asset (Dr balance)
    and for a liability (Cr balance) alike: a liability that falls moves toward zero, so the
    adjustment is positive.
    """
    revalued = convert_half_up(transaction_balance_minor, closing_rate)
    return revalued, revalued - carrying_minor


def _period(session: Session, company_id: int, period_id: int) -> FinancialPeriod:
    period = session.get(FinancialPeriod, period_id)
    if period is None or period.company_id != company_id:
        raise _err("not_found", "Financial period not found.", 404)
    return period


def _require_open(period: FinancialPeriod) -> None:
    if period.status != "open":
        raise _err(
            "period_not_open",
            f"Period {period.name} is {period.status}; a revaluation needs an open period.",
            409,
            period=period.name,
        )


def _revalue(
    session: Session, company: Company, as_at: date
) -> tuple[list[RevaluationItem], list[SubledgerLine], list[ItemAnomaly]]:
    """The items at `as_at` with their revaluation and the journal lines they give."""
    scan = scan_monetary_items(session, company.id, as_at)
    rates: dict[str, str] = {}
    items: list[RevaluationItem] = []
    lines: list[SubledgerLine] = []
    for number, item in enumerate(scan.items, start=1):
        if item.currency_code not in rates:
            rates[item.currency_code] = rate_for(
                session, item.currency_code, company.functional_currency_code, as_at
            )
        rate = rates[item.currency_code]
        revalued, adjustment = calculate_unrealised_fx(
            item.transaction_balance_minor, item.carrying_minor, rate
        )
        item_line = fx_line = None
        if adjustment:
            gain = adjustment > 0
            amount = abs(adjustment)
            item_side, fx_side = ("Dr", "Cr") if gain else ("Cr", "Dr")
            item_journal_line = SubledgerLine(
                account_code=item.account_code,
                side=item_side,
                currency_code=item.currency_code,
                transaction_amount_minor=0,
                exchange_rate=rate,
                functional_amount_minor=amount,
                description=f"Revaluation of {item.currency_code} balance at {rate}",
                counterparty_type=item.counterparty_type,
                counterparty_code=item.counterparty_code,
                reference=item.reference,
            )
            fx_journal_line = SubledgerLine(
                account_code=UNREALISED_FX_ACCOUNT,
                side=fx_side,
                currency_code=company.functional_currency_code,
                transaction_amount_minor=amount,
                exchange_rate=FUNCTIONAL_RATE,
                functional_amount_minor=amount,
                description=f"Unrealised FX {'gain' if gain else 'loss'} on {item.currency_code}",
                reference=item.reference,
            )
            pair = (
                [item_journal_line, fx_journal_line]
                if gain
                else [fx_journal_line, item_journal_line]
            )
            first = len(lines) + 1
            item_line, fx_line = (first, first + 1) if gain else (first + 1, first)
            lines.extend(pair)
        items.append(
            RevaluationItem(
                item_number=number,
                item=item,
                closing_rate=rate,
                revalued_minor=revalued,
                adjustment_minor=adjustment,
                outcome=GAIN if adjustment > 0 else LOSS if adjustment < 0 else NONE,
                item_journal_line_number=item_line,
                fx_journal_line_number=fx_line,
            )
        )
    return items, lines, scan.anomalies


def _describe(as_at: date) -> str:
    return f"FX revaluation {MONTH_NAMES[as_at.month - 1]} {as_at.year}"


def preview_fx_revaluation(session: Session, company_id: int, period_id: int) -> RevaluationPreview:
    """Compute the revaluation of an open period without saving anything.

    422 `rate_not_found` (naming the pair) when a currency has no rate on the period-end date,
    409 `period_not_open`, 404 `not_found`.
    """
    company = session.get(Company, company_id)
    if company is None:
        raise _err("not_found", "Company not found.", 404)
    period = _period(session, company_id, period_id)
    _require_open(period)
    items, lines, anomalies = _revalue(session, company, period.end_date)
    return RevaluationPreview(
        company_id=company_id,
        period_id=period.id,
        period_name=period.name,
        revaluation_date=period.end_date,
        functional_currency=company.functional_currency_code,
        description=_describe(period.end_date),
        items=items,
        lines=lines,
        anomalies=anomalies,
    )


def _require_user(session: Session, user_id: object) -> None:
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or session.get(User, user_id) is None
    ):
        raise _err("unknown_user", f"User {user_id!r} does not exist.")


def _audit(session: Session, user_id: int, revaluation: FxRevaluation, verb: str, **detail) -> None:
    session.add(
        AuditLog(
            actor_user_id=user_id,
            company_id=revaluation.company_id,
            action=f"fx_revaluation.{verb}",
            entity_type="fx_revaluation",
            entity_id=str(revaluation.id),
            detail_json=json.dumps(
                {
                    "revaluation_number": revaluation.revaluation_number,
                    "journal_id": revaluation.journal_id,
                    "net_unrealised_minor": revaluation.net_unrealised_minor,
                    **detail,
                },
                sort_keys=True,
            ),
        )
    )


def _check_order(session: Session, company_id: int, period: FinancialPeriod) -> None:
    live = session.execute(
        select(FxRevaluation, FinancialPeriod)
        .join(FinancialPeriod, FinancialPeriod.id == FxRevaluation.period_id)
        .where(FxRevaluation.company_id == company_id, FxRevaluation.status != "rejected")
    ).all()
    for revaluation, other in live:
        if other.id == period.id:
            raise _err(
                "revaluation_exists",
                f"Period {period.name} already has revaluation {revaluation.revaluation_number} "
                f"({revaluation.status}); reject it before preparing another.",
                409,
                revaluation_number=revaluation.revaluation_number,
            )
    for revaluation, other in live:
        if other.start_date > period.start_date:
            raise _err(
                "later_revaluation_exists",
                f"A later period ({other.name}) already has revaluation "
                f"{revaluation.revaluation_number}; revalue periods in order.",
                409,
                revaluation_number=revaluation.revaluation_number,
            )
    for revaluation, other in live:
        if other.start_date < period.start_date and revaluation.status == "proposed":
            raise _err(
                "earlier_revaluation_pending",
                f"The revaluation of the earlier period {other.name} "
                f"({revaluation.revaluation_number}) is still proposed; approve or reject "
                "it first.",
                409,
                revaluation_number=revaluation.revaluation_number,
            )


def _next_number(session: Session, company: Company, as_at: date) -> str:
    prefix = f"FXR-{ENTITY_PREFIXES[company.code]}-{as_at.year}-{as_at.month:02d}-"
    used = session.scalar(
        select(func.count())
        .select_from(FxRevaluation)
        .where(FxRevaluation.revaluation_number.like(f"{prefix}%"))
    )
    return f"{prefix}{int(used) + 1:02d}"


def prepare_fx_revaluation(
    session: Session, user_id: int, company_id: int, period_id: int
) -> FxRevaluation:
    """Create the revaluation (status `proposed`) and its journal (`pending_approval`).

    Refused: 409 `revaluation_exists` (one live revaluation per company and period),
    409 `later_revaluation_exists`, 409 `earlier_revaluation_pending`, 409 `period_not_open`,
    422 `rate_not_found`, 422 `nothing_to_revalue` (no item has a non-zero adjustment), and
    whatever the ledger refuses (JournalError).
    """
    _require_user(session, user_id)
    preview = preview_fx_revaluation(session, company_id, period_id)
    company = session.get(Company, company_id)
    period = _period(session, company_id, period_id)
    _check_order(session, company_id, period)
    if not preview.lines:
        raise _err(
            "nothing_to_revalue",
            f"No foreign-currency item needs revaluing at {preview.revaluation_date.isoformat()}.",
        )
    number = _next_number(session, company, period.end_date)
    journal = propose_subledger_journal(
        session,
        company_id=company_id,
        source=SOURCE,
        source_reference=number,
        gl_date=period.end_date,
        description=preview.description,
        lines=preview.lines,
        prepared_by_user_id=user_id,
    )
    revaluation = FxRevaluation(
        company_id=company_id,
        period_id=period.id,
        revaluation_number=number,
        revaluation_date=period.end_date,
        status="proposed",
        journal_id=journal.id,
        items_count=preview.items_revalued,
        total_gain_minor=preview.total_gain_minor,
        total_loss_minor=preview.total_loss_minor,
        net_unrealised_minor=preview.net_unrealised_minor,
        prepared_by_user_id=user_id,
        prepared_at=utc_now(),
    )
    session.add(revaluation)
    session.flush()
    for entry in preview.items:
        item = entry.item
        session.add(
            FxRevaluationLine(
                revaluation_id=revaluation.id,
                item_number=entry.item_number,
                item_kind=item.item_kind,
                account_id=item.account_id,
                currency_code=item.currency_code,
                closing_rate=entry.closing_rate,
                bank_account_id=item.bank_account_id,
                counterparty_type=item.counterparty_type,
                counterparty_code=item.counterparty_code,
                reference=item.reference,
                customer_invoice_id=item.customer_invoice_id,
                supplier_invoice_id=item.supplier_invoice_id,
                supplier_credit_note_id=item.supplier_credit_note_id,
                transaction_balance_minor=item.transaction_balance_minor,
                carrying_minor=item.carrying_minor,
                revalued_minor=entry.revalued_minor,
                adjustment_minor=entry.adjustment_minor,
                item_journal_line_number=entry.item_journal_line_number,
                fx_journal_line_number=entry.fx_journal_line_number,
            )
        )
    session.flush()
    _audit(
        session,
        user_id,
        revaluation,
        "prepared",
        period=period.name,
        items=len(preview.items),
        items_revalued=preview.items_revalued,
        journal_number=journal.journal_number,
    )
    session.flush()
    return revaluation


def _stored_signature(session: Session, revaluation: FxRevaluation) -> list[tuple]:
    rows = session.scalars(
        select(FxRevaluationLine)
        .where(FxRevaluationLine.revaluation_id == revaluation.id)
        .order_by(FxRevaluationLine.item_number)
    )
    return [
        (
            row.account_id,
            row.currency_code,
            row.bank_account_id,
            row.counterparty_type,
            row.counterparty_code,
            row.reference,
            row.transaction_balance_minor,
            row.carrying_minor,
            row.closing_rate,
            row.revalued_minor,
            row.adjustment_minor,
        )
        for row in rows
    ]


def _live_signature(items: list[RevaluationItem]) -> list[tuple]:
    return [
        (
            entry.item.account_id,
            entry.item.currency_code,
            entry.item.bank_account_id,
            entry.item.counterparty_type,
            entry.item.counterparty_code,
            entry.item.reference,
            entry.item.transaction_balance_minor,
            entry.item.carrying_minor,
            entry.closing_rate,
            entry.revalued_minor,
            entry.adjustment_minor,
        )
        for entry in items
    ]


def _load(session: Session, revaluation_id: int) -> FxRevaluation:
    revaluation = session.get(FxRevaluation, revaluation_id)
    if revaluation is None:
        raise _err("not_found", "Revaluation not found.", 404)
    return revaluation


def _require_proposed(revaluation: FxRevaluation) -> None:
    if revaluation.status != "proposed":
        raise _err(
            "invalid_status",
            f"The revaluation is {revaluation.status}; this action needs proposed.",
            409,
            status=revaluation.status,
        )


def approve_fx_revaluation(session: Session, user_id: int, revaluation_id: int) -> FxRevaluation:
    """Approve and post a proposed revaluation.

    403 `segregation_of_duties` for the preparer; 409 `invalid_status` unless proposed; 409
    `period_not_open`; 409 `revaluation_stale` when the items, balances, carrying amounts or the
    closing rate differ from what was prepared (reject and prepare again). Otherwise the journal
    is posted unchanged through the ledger engine and the status becomes `posted`.
    """
    _require_user(session, user_id)
    revaluation = _load(session, revaluation_id)
    _require_proposed(revaluation)
    if user_id == revaluation.prepared_by_user_id:
        raise _err(
            "segregation_of_duties",
            "The approver must be a different user from the preparer.",
            403,
        )
    require_approval(  # Day 9 approval matrix
        session,
        document_type="fx_revaluation",
        company_id=revaluation.company_id,
        amount_minor=session.get(JournalHeader, revaluation.journal_id).total_debit_minor,
        approver_user_id=user_id,
        preparer_user_id=revaluation.prepared_by_user_id,
    )
    period = _period(session, revaluation.company_id, revaluation.period_id)
    _require_open(period)
    company = session.get(Company, revaluation.company_id)
    items, _lines, _anomalies = _revalue(session, company, revaluation.revaluation_date)
    if _live_signature(items) != _stored_signature(session, revaluation):
        raise _err(
            "revaluation_stale",
            f"The items or balances changed since {revaluation.revaluation_number} was prepared; "
            "reject it and prepare it again.",
            409,
            revaluation_number=revaluation.revaluation_number,
        )
    approve_and_post_subledger_journal(session, revaluation.journal_id, user_id)
    now = utc_now()
    revaluation.status = "posted"
    revaluation.approved_by_user_id = user_id
    revaluation.approved_at = now
    session.flush()
    journal = session.get(JournalHeader, revaluation.journal_id)
    _audit(session, user_id, revaluation, "approved", journal_number=journal.journal_number)
    _audit(session, user_id, revaluation, "posted", journal_number=journal.journal_number)
    session.flush()
    return revaluation


def reject_fx_revaluation(
    session: Session, user_id: int, revaluation_id: int, reason: str
) -> FxRevaluation:
    """Reject a proposed revaluation and its journal. 422 `invalid_reason` unless the reason has
    5 to 500 characters; 403 `segregation_of_duties` for the preparer; 409 `invalid_status`."""
    _require_user(session, user_id)
    revaluation = _load(session, revaluation_id)
    _require_proposed(revaluation)
    text = reason.strip() if isinstance(reason, str) else ""
    if not MIN_REASON <= len(text) <= MAX_REASON:
        raise _err(
            "invalid_reason", f"The reason must have {MIN_REASON} to {MAX_REASON} characters."
        )
    if user_id == revaluation.prepared_by_user_id:
        raise _err(
            "segregation_of_duties",
            "The preparer cannot reject their own revaluation; withdraw it by asking another user.",
            403,
        )
    reject_subledger_journal(session, revaluation.journal_id, user_id, text)
    revaluation.status = "rejected"
    revaluation.rejected_by_user_id = user_id
    revaluation.rejected_at = utc_now()
    revaluation.rejection_reason = text
    session.flush()
    _audit(session, user_id, revaluation, "rejected", reason=text)
    session.flush()
    return revaluation
