"""Suspense register: clearing a suspense item to a named account (Day 4, piece P2).

Items are opened by an approved `suspense` adjustment (see `adjustments.py`). Clearing is a
two-person step: `prepare_clearance` (status `open` -> `pending_clearance`, target account, GL
date, reason), then `approve_clearance` by a different user (posts a `suspense_clearance` journal
through `post_subledger_journal`; status `cleared`) or `reject_clearance` (back to `open`).

Journal: the suspense account (the bank account's rule account, 2900) against the target, both
lines in the bank account's currency with `bank_ref` = the bank transaction ID (rate 1.0000 on a
functional-currency account; on a foreign-currency one the `exchange_rates` rate of the clearing
GL date, 422 `rate_not_found` otherwise).
It reverses the original entry: a receipt (amount > 0, credited to suspense) clears with
Dr suspense / Cr target; a payment (amount < 0, debited to suspense) with Dr target / Cr suspense.

Target rules: an active account other than the suspense account and any bank GL account (of any
company); a counterparty code (and type) is required for a control account (1100, 1110, 2100)
and the ledger engine validates it as usual. The GL date must fall in an open period of the
company and not precede the date the item was opened.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import functional_debit_total, require_approval
from app.engines.banking.accounts import (
    as_date,
    audit,
    clean_text,
    err,
    get_reconciliation_rules,
    load,
)
from app.engines.banking.manual import clean_reason
from app.engines.fx_rates import rate_for
from app.engines.ledger.service import _find_period
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    BankAccount,
    BankTransaction,
    ChartOfAccount,
    Company,
    SuspenseItem,
)


def _item(session: Session, item_id: int) -> SuspenseItem:
    return load(session, SuspenseItem, item_id, "Suspense item")


def _suspense_code(session: Session, item: SuspenseItem) -> str:
    rules = get_reconciliation_rules(session, item.bank_account_id)
    return session.get(ChartOfAccount, rules.suspense_account_id).code


def _target(
    session: Session, item: SuspenseItem, data: Mapping[str, Any]
) -> tuple[ChartOfAccount, str | None, str | None]:
    code = clean_text(data.get("account_code"), "Target account", 4)
    account = session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == code)).first()
    if account is None:
        raise err("unknown_account", f"Account {code} does not exist.", 422)
    if not account.is_active:
        raise err("account_inactive", f"Account {code} is not active.", 422)
    bank_gl_ids = set(session.scalars(select(BankAccount.gl_account_id)))
    if code == _suspense_code(session, item) or account.id in bank_gl_ids:
        raise err(
            "invalid_clearing_account",
            f"Account {code} cannot be the target of a suspense clearance "
            "(not the suspense account or a bank account).",
            422,
        )
    counterparty_type = clean_text(
        data.get("counterparty_type"), "Counterparty type", 10, required=False
    )
    counterparty_code = clean_text(
        data.get("counterparty_code"), "Counterparty code", 30, required=False
    )
    if account.control_type is not None and not counterparty_code:
        raise err(
            "counterparty_required",
            f"Account {code} is a control account; a counterparty is required.",
            422,
        )
    if counterparty_code and not counterparty_type:
        raise err("counterparty_required", "A counterparty code needs a counterparty type.", 422)
    return account, counterparty_type, counterparty_code


def _lines(
    session: Session,
    item: SuspenseItem,
    target: ChartOfAccount,
    counterparty_type: str | None,
    counterparty_code: str | None,
) -> list[SubledgerLine]:
    bank_txn_id = session.get(BankTransaction, item.bank_transaction_id).bank_txn_id
    amount = abs(item.amount_minor)
    functional = session.get(Company, item.company_id).functional_currency_code
    # Foreign-currency item (Day 5): both lines at the exchange_rates rate of the clearing GL date.
    rate = rate_for(session, item.currency_code, functional, item.clearing_gl_date)

    def line(code: str, side: str, *, counterparty: bool) -> SubledgerLine:
        return SubledgerLine(
            account_code=code,
            side=side,
            currency_code=item.currency_code,
            transaction_amount_minor=amount,
            exchange_rate=rate,
            counterparty_type=counterparty_type if counterparty else None,
            counterparty_code=counterparty_code if counterparty else None,
            bank_ref=bank_txn_id,
        )

    suspense = _suspense_code(session, item)
    if item.amount_minor > 0:
        return [
            line(suspense, "Dr", counterparty=False),
            line(target.code, "Cr", counterparty=True),
        ]
    return [line(target.code, "Dr", counterparty=True), line(suspense, "Cr", counterparty=False)]


def prepare_clearance(
    session: Session, user_id: int, item_id: int, data: Mapping[str, Any]
) -> SuspenseItem:
    """Name the target account, GL date and reason; waits for a second user."""
    item = _item(session, item_id)
    if item.status != "open":
        raise err(
            "invalid_status",
            f"Suspense item {item.id} is {item.status}; only an open item can be prepared.",
            409,
            status=item.status,
        )
    reason = clean_reason(data.get("reason"), "Clearing reason")
    gl_date = as_date(data.get("gl_date"), "GL date")
    account, counterparty_type, counterparty_code = _target(session, item, data)
    if gl_date < item.opened_on:
        raise err(
            "invalid_gl_date",
            f"The GL date cannot be before the item was opened ({item.opened_on}).",
            422,
        )
    period = _find_period(session, item.company_id, gl_date)
    if period is None:
        raise err("period_not_found", f"No financial period exists for {gl_date}.", 422)
    if period.status != "open":
        raise err("period_not_open", f"Period {period.name} is {period.status}.", 409)
    item.status = "pending_clearance"
    item.clearing_account_id = account.id
    item.clearing_counterparty_type = counterparty_type
    item.clearing_counterparty_code = counterparty_code
    item.clearing_gl_date = gl_date
    item.clearing_reason = reason
    item.clearance_prepared_by_user_id = user_id
    item.clearance_prepared_at = utc_now()
    session.flush()
    audit(
        session, user_id, item.company_id, "suspense_item", item.id, "prepared",
        account_code=account.code, counterparty_code=counterparty_code, gl_date=gl_date,
        reason=reason, amount_minor=item.amount_minor,
    )  # fmt: skip
    return item


def _pending(session: Session, item_id: int) -> SuspenseItem:
    item = _item(session, item_id)
    if item.status != "pending_clearance":
        raise err(
            "invalid_status",
            f"Suspense item {item.id} is {item.status}; it has no clearance waiting for approval.",
            409,
            status=item.status,
        )
    return item


def approve_clearance(session: Session, user_id: int, item_id: int) -> SuspenseItem:
    """Approve (a different user from the preparer) and post the `suspense_clearance` journal."""
    item = _pending(session, item_id)
    if user_id == item.clearance_prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The approver of a clearance must be a different user from its preparer.",
            403,
        )
    target = session.get(ChartOfAccount, item.clearing_account_id)
    lines = _lines(
        session, item, target, item.clearing_counterparty_type, item.clearing_counterparty_code
    )
    require_approval(  # Day 9 approval matrix
        session,
        document_type="suspense_clearance",
        company_id=item.company_id,
        amount_minor=functional_debit_total(lines),
        approver_user_id=user_id,
        preparer_user_id=item.clearance_prepared_by_user_id,
    )
    bank_txn_id = session.get(BankTransaction, item.bank_transaction_id).bank_txn_id
    journal = post_subledger_journal(
        session,
        company_id=item.company_id,
        source="suspense_clearance",
        source_reference=f"SUSP-{bank_txn_id}",
        gl_date=item.clearing_gl_date,
        description=f"Suspense clearance {bank_txn_id}: {item.clearing_reason}"[:500],
        lines=lines,
        prepared_by_user_id=item.clearance_prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    item.clearing_journal_id = journal.id
    item.clearance_approved_by_user_id = user_id
    item.clearance_approved_at = utc_now()
    item.status = "cleared"
    session.flush()
    audit(
        session, user_id, item.company_id, "suspense_item", item.id, "approved",
        journal_id=journal.id, journal_number=journal.journal_number,
    )  # fmt: skip
    audit(
        session, user_id, item.company_id, "suspense_item", item.id, "cleared",
        account_code=target.code, journal_id=journal.id, amount_minor=item.amount_minor,
        gl_date=item.clearing_gl_date,
    )  # fmt: skip
    return item


def reject_clearance(session: Session, user_id: int, item_id: int, reason: str) -> SuspenseItem:
    """Reject a pending clearance (reason required); the item returns to `open`."""
    item = _pending(session, item_id)
    reason = clean_reason(reason)
    detail = {
        "account_id": item.clearing_account_id,
        "gl_date": item.clearing_gl_date,
        "prepared_by": item.clearance_prepared_by_user_id,
        "prepared_reason": item.clearing_reason,
    }
    item.status = "open"
    item.clearing_account_id = None
    item.clearing_counterparty_type = None
    item.clearing_counterparty_code = None
    item.clearing_gl_date = None
    item.clearing_reason = None
    item.clearance_prepared_by_user_id = None
    item.clearance_prepared_at = None
    session.flush()
    audit(
        session, user_id, item.company_id, "suspense_item", item.id, "rejected",
        reason=reason, **detail,
    )  # fmt: skip
    return item
