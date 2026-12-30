"""Balance sheet reconciliations (Day 4, piece P2; AC9).

For a company and a closed-or-open period, `balance_sheet_overview` lists every asset, liability
and equity account (active, or with a balance) with its GL balance at the period end and the
balance its source supports. Source by account:

- a bank GL account of the company's bank accounts -> `bank_reconciliation`: the adjusted ledger
  balance of the closed reconciliation session of that bank account whose period end is the
  period end, compared in the bank account's currency with the GL balance of that currency's
  transaction amounts (no closed session -> the support is unavailable);
- 1100 / 1110 / 2100 -> `subledger`: open sub-ledger balances of the company at the period end
  (same logic as the Day 3 data-quality checks, with a cut-off on the journal's GL date);
- the suspense account 2900 -> `suspense`: open suspense items (not yet cleared at the period end);
- anything else -> `manual`: a supporting figure and an explanation typed by the preparer.

Sign convention for every figure here: signed minor units, DEBIT positive (a liability or a
credit balance is negative). `difference = GL - supporting`.

`prepare_account_reconciliation` (status `prepared`, snapshot of both balances), then
`review_account_reconciliation` by a different user (refused unless the difference is 0 and the
balances still agree with the ledger and the source), or `reject_account_reconciliation`
(status `rejected`; a new one may be prepared). One live (prepared / reviewed) per company,
account and period.
"""

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.banking.accounts import audit, err, load
from app.engines.banking.manual import clean_reason
from app.engines.ledger.queries import account_balance
from app.models import (
    BalanceSheetReconciliation,
    BankAccount,
    ChartOfAccount,
    Company,
    CustomerInvoice,
    CustomerReceipt,
    FinancialPeriod,
    FxRevaluation,
    FxRevaluationLine,
    JournalHeader,
    PaymentBatchLine,
    ReceiptAllocation,
    ReconciliationSession,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
    SuspenseItem,
)

BS_TYPES = ("asset", "liability", "equity")
SUBLEDGER_ACCOUNTS = ("1100", "1110", "2100")
SUSPENSE_ACCOUNT = "2900"
LIVE_STATUSES = ("prepared", "reviewed")
EXPLANATION_MAX = 1000
EXPLANATION_MIN = 5


# --- support balances ------------------------------------------------------------------------


def _gl_date_before(model, as_at: date):
    """Condition: the document's journal is dated on or before `as_at`."""
    return model.journal_id.in_(select(JournalHeader.id).where(JournalHeader.gl_date <= as_at))


def _total(session: Session, query) -> int:
    return int(session.execute(query).scalar_one() or 0)


def revaluation_adjustment(
    session: Session, company_id: int, account_code: str, as_at: date
) -> int:
    """Functional adjustment (debit positive) that POSTED FX revaluations of the company made to
    the account, with a revaluation date on or before `as_at`. A revaluation moves the ledger's
    carrying amount of the open items (Day 3 data-quality check, `engines/carrying.py`) but not
    the documents' own amounts, so the sub-ledger adds it (decision D14)."""
    return _total(
        session,
        select(func.coalesce(func.sum(FxRevaluationLine.adjustment_minor), 0))
        .join(FxRevaluation, FxRevaluationLine.revaluation_id == FxRevaluation.id)
        .join(ChartOfAccount, ChartOfAccount.id == FxRevaluationLine.account_id)
        .where(
            FxRevaluation.company_id == company_id,
            FxRevaluation.status == "posted",
            FxRevaluation.revaluation_date <= as_at,
            ChartOfAccount.code == account_code,
        ),
    )


def subledger_balance(session: Session, company_id: int, account_code: str, as_at: date) -> int:
    """Open sub-ledger balance of the company at `as_at` in functional currency, debit positive
    (1100 and 1110 positive, 2100 negative). Same documents and signs as the Day 3 checks, plus
    the adjustments of posted FX revaluations on the account (`revaluation_adjustment`)."""
    if account_code in SUBLEDGER_ACCOUNTS:
        return _document_balance(session, company_id, account_code, as_at) + revaluation_adjustment(
            session, company_id, account_code, as_at
        )
    raise err("invalid_account", f"{account_code} has no sub-ledger.", 422)


def _document_balance(session: Session, company_id: int, account_code: str, as_at: date) -> int:
    """Document part of `subledger_balance`: invoices, credit notes and settlements."""
    if account_code == "2100":
        invoices = _total(
            session,
            select(func.coalesce(func.sum(SupplierInvoice.functional_total_minor), 0)).where(
                SupplierInvoice.company_id == company_id,
                SupplierInvoice.status == "approved",
                _gl_date_before(SupplierInvoice, as_at),
            ),
        )
        credit_notes = _total(
            session,
            select(func.coalesce(func.sum(SupplierCreditNote.functional_amount_minor), 0)).where(
                SupplierCreditNote.company_id == company_id,
                SupplierCreditNote.status == "approved",
                _gl_date_before(SupplierCreditNote, as_at),
            ),
        )
        paid_invoices = _total(
            session,
            select(func.coalesce(func.sum(PaymentBatchLine.carrying_minor), 0))
            .join(SupplierPayment, PaymentBatchLine.supplier_payment_id == SupplierPayment.id)
            .where(
                SupplierPayment.company_id == company_id,
                PaymentBatchLine.supplier_invoice_id.is_not(None),
                _gl_date_before(SupplierPayment, as_at),
            ),
        )
        paid_credit_notes = _total(
            session,
            select(func.coalesce(func.sum(PaymentBatchLine.carrying_minor), 0))
            .join(SupplierPayment, PaymentBatchLine.supplier_payment_id == SupplierPayment.id)
            .where(
                SupplierPayment.company_id == company_id,
                PaymentBatchLine.supplier_invoice_id.is_(None),
                _gl_date_before(SupplierPayment, as_at),
            ),
        )
        owed = invoices - credit_notes - paid_invoices + paid_credit_notes  # credit positive
        return -owed
    if account_code == "1100":
        due = _total(
            session,
            select(func.coalesce(func.sum(CustomerInvoice.functional_amount_due_minor), 0)).where(
                CustomerInvoice.company_id == company_id,
                CustomerInvoice.status == "approved",
                _gl_date_before(CustomerInvoice, as_at),
            ),
        )
        received = _total(
            session,
            select(func.coalesce(func.sum(ReceiptAllocation.carrying_minor), 0))
            .join(CustomerReceipt, ReceiptAllocation.customer_receipt_id == CustomerReceipt.id)
            .where(
                CustomerReceipt.company_id == company_id,
                CustomerReceipt.status == "approved",
                _gl_date_before(CustomerReceipt, as_at),
            ),
        )
        return due - received
    if account_code == "1110":
        # Retention withheld on approved invoices, less the gross of approved retention_release
        # invoices (Day 6): a release credits 1110 but carries no retention of its own.
        withheld = _total(
            session,
            select(func.coalesce(func.sum(CustomerInvoice.functional_retention_minor), 0)).where(
                CustomerInvoice.company_id == company_id,
                CustomerInvoice.status == "approved",
                _gl_date_before(CustomerInvoice, as_at),
            ),
        )
        released = _total(
            session,
            select(func.coalesce(func.sum(CustomerInvoice.functional_gross_minor), 0)).where(
                CustomerInvoice.company_id == company_id,
                CustomerInvoice.status == "approved",
                CustomerInvoice.invoice_kind == "retention_release",
                _gl_date_before(CustomerInvoice, as_at),
            ),
        )
        return withheld - released
    raise err("invalid_account", f"{account_code} has no sub-ledger.", 422)


def suspense_balance(session: Session, company_id: int, as_at: date) -> int:
    """Open suspense items at `as_at` as a debit-positive balance of the suspense account: a
    receipt held in suspense is a credit (negative), a payment a debit. An item counts from its
    `opened_on` until its clearing GL date."""
    held = _total(
        session,
        select(func.coalesce(func.sum(SuspenseItem.amount_minor), 0)).where(
            SuspenseItem.company_id == company_id,
            SuspenseItem.opened_on <= as_at,
            (SuspenseItem.status != "cleared") | (SuspenseItem.clearing_gl_date > as_at),
        ),
    )
    return -held


def _bank_account(session: Session, company_id: int, gl_account_id: int) -> BankAccount | None:
    return session.scalars(
        select(BankAccount).where(
            BankAccount.company_id == company_id, BankAccount.gl_account_id == gl_account_id
        )
    ).first()


def _closed_session(
    session: Session, bank_account: BankAccount, period_end: date
) -> ReconciliationSession | None:
    return session.scalars(
        select(ReconciliationSession)
        .where(
            ReconciliationSession.bank_account_id == bank_account.id,
            ReconciliationSession.status == "closed",
            ReconciliationSession.period_end == period_end,
        )
        .order_by(ReconciliationSession.id.desc())
    ).first()


def account_support(
    session: Session, company: Company, account: ChartOfAccount, period: FinancialPeriod
) -> dict[str, Any]:
    """GL balance, source and supporting balance of one account at the period end.

    `gl_balance_minor` / `supporting_balance_minor` / `difference_minor` are in `currency_code`
    (the bank account's currency for a bank account, the company's functional currency
    otherwise). `functional_gl_balance_minor` is always functional. `supporting_balance_minor` is
    None when the source cannot give one (`support_available` False, `support_note` says why).
    """
    end = period.end_date
    functional = account_balance(session, company.id, account.code, end)
    result: dict[str, Any] = {
        "account_id": account.id,
        "account_code": account.code,
        "account_name": account.name,
        "account_type": account.account_type,
        "currency_code": company.functional_currency_code,
        "functional_gl_balance_minor": functional,
        "gl_balance_minor": functional,
        "support_source": "manual",
        "supporting_balance_minor": None,
        "support_available": False,
        "support_note": "Enter the supporting figure and an explanation.",
        "bank_account_id": None,
        "session_id": None,
    }
    bank_account = _bank_account(session, company.id, account.id)
    if bank_account is not None:
        result.update(
            support_source="bank_reconciliation",
            currency_code=bank_account.currency_code,
            bank_account_id=bank_account.id,
            gl_balance_minor=account_balance(
                session,
                company.id,
                account.code,
                end,
                transaction_currency=bank_account.currency_code,
            ),
        )
        closed = _closed_session(session, bank_account, end)
        if closed is None:
            result["support_note"] = (
                f"No closed bank reconciliation of {bank_account.code} ends on {end}."
            )
        else:
            result.update(
                supporting_balance_minor=closed.adjusted_ledger_minor,
                support_available=True,
                support_note=f"Closed reconciliation {closed.session_number}.",
                session_id=closed.id,
            )
    elif account.code in SUBLEDGER_ACCOUNTS:
        result.update(
            support_source="subledger",
            supporting_balance_minor=subledger_balance(session, company.id, account.code, end),
            support_available=True,
            support_note="Open sub-ledger balances at the period end.",
        )
    elif account.code == SUSPENSE_ACCOUNT:
        result.update(
            support_source="suspense",
            supporting_balance_minor=suspense_balance(session, company.id, end),
            support_available=True,
            support_note="Open suspense items at the period end.",
        )
    support = result["supporting_balance_minor"]
    result["difference_minor"] = None if support is None else result["gl_balance_minor"] - support
    return result


# --- overview --------------------------------------------------------------------------------


def _period(session: Session, company_id: int, period_id: int) -> FinancialPeriod:
    period = load(session, FinancialPeriod, period_id, "Period")
    if period.company_id != company_id:
        raise err("not_found", "Period not found.", 404)
    return period


def latest_reconciliation(
    session: Session, company_id: int, account_id: int, period_id: int
) -> BalanceSheetReconciliation | None:
    return session.scalars(
        select(BalanceSheetReconciliation)
        .where(
            BalanceSheetReconciliation.company_id == company_id,
            BalanceSheetReconciliation.account_id == account_id,
            BalanceSheetReconciliation.period_id == period_id,
        )
        .order_by(BalanceSheetReconciliation.id.desc())
    ).first()


def balance_sheet_overview(
    session: Session, company_id: int, period_id: int
) -> list[dict[str, Any]]:
    """Every asset, liability and equity account with GL balance, support source and balance,
    difference and the latest reconciliation (status and ids), in account code order."""
    company = load(session, Company, company_id, "Company")
    period = _period(session, company.id, period_id)
    rows = []
    accounts = session.scalars(
        select(ChartOfAccount)
        .where(ChartOfAccount.account_type.in_(BS_TYPES))
        .order_by(ChartOfAccount.code)
    ).all()
    for account in accounts:
        row = account_support(session, company, account, period)
        if not account.is_active and row["functional_gl_balance_minor"] == 0:
            continue
        latest = latest_reconciliation(session, company.id, account.id, period.id)
        row.update(
            period_id=period.id,
            period_end=period.end_date,
            reconciliation_id=latest.id if latest else None,
            reconciliation_status=latest.status if latest else None,
            prepared_by_user_id=latest.prepared_by_user_id if latest else None,
        )
        rows.append(row)
    return rows


# --- workflow --------------------------------------------------------------------------------


def prepare_account_reconciliation(
    session: Session,
    user_id: int,
    company_id: int,
    period_id: int,
    account_code: str,
    supporting_balance_minor: int | None = None,
    explanation: str | None = None,
) -> BalanceSheetReconciliation:
    """Prepare the reconciliation of one account for a period (status `prepared`).

    The supporting balance comes from the account's source; only a `manual` account takes a typed
    `supporting_balance_minor` (and then an explanation of 5 to 1000 characters is required)."""
    company = load(session, Company, company_id, "Company")
    period = _period(session, company.id, period_id)
    if period.status == "future":
        raise err("period_not_reconcilable", f"Period {period.name} has not started (future).", 409)
    account = session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == account_code)
    ).first()
    if account is None:
        raise err("not_found", f"Account {account_code} not found.", 404)
    if account.account_type not in BS_TYPES:
        raise err(
            "not_balance_sheet_account",
            f"Account {account.code} is a {account.account_type} account; only asset, liability "
            "and equity accounts are reconciled.",
            422,
        )
    existing = session.scalars(
        select(BalanceSheetReconciliation).where(
            BalanceSheetReconciliation.company_id == company.id,
            BalanceSheetReconciliation.account_id == account.id,
            BalanceSheetReconciliation.period_id == period.id,
            BalanceSheetReconciliation.status.in_(LIVE_STATUSES),
        )
    ).first()
    if existing is not None:
        raise err(
            "reconciliation_exists",
            f"Account {account.code} already has a {existing.status} reconciliation for "
            f"{period.name}.",
            409,
            reconciliation_id=existing.id,
        )
    if explanation is not None and (
        not isinstance(explanation, str) or len(explanation.strip()) > EXPLANATION_MAX
    ):
        raise err(
            "invalid_explanation", f"Explanation must be at most {EXPLANATION_MAX} characters.", 422
        )
    explanation = explanation.strip() if isinstance(explanation, str) else None
    figures = account_support(session, company, account, period)
    source = figures["support_source"]
    if source == "manual":
        if isinstance(supporting_balance_minor, bool) or not isinstance(
            supporting_balance_minor, int
        ):
            raise err(
                "supporting_balance_required",
                f"Account {account.code} has no system source; give the supporting balance "
                "(whole minor units, debit positive).",
                422,
            )
        if not explanation or len(explanation) < EXPLANATION_MIN:
            raise err(
                "explanation_required",
                f"Explain the supporting figure ({EXPLANATION_MIN}-{EXPLANATION_MAX} characters).",
                422,
            )
        support = supporting_balance_minor
    else:
        if supporting_balance_minor is not None:
            raise err(
                "supporting_balance_not_editable",
                f"The supporting balance of account {account.code} comes from its source "
                f"({source}); it cannot be typed in.",
                422,
            )
        if not figures["support_available"]:
            raise err(
                "bank_reconciliation_not_closed",
                figures["support_note"] + " Close the bank reconciliation first.",
                409,
            )
        support = figures["supporting_balance_minor"]
    row = BalanceSheetReconciliation(
        company_id=company.id,
        account_id=account.id,
        period_id=period.id,
        gl_balance_minor=figures["gl_balance_minor"],
        support_source=source,
        supporting_balance_minor=support,
        difference_minor=figures["gl_balance_minor"] - support,
        currency_code=figures["currency_code"],
        explanation=explanation,
        status="prepared",
        prepared_by_user_id=user_id,
    )
    session.add(row)
    session.flush()
    audit(
        session, user_id, company.id, "balance_sheet_reconciliation", row.id, "prepared",
        account_code=account.code, period=period.name, source=source,
        gl_balance_minor=row.gl_balance_minor, supporting_balance_minor=support,
        difference_minor=row.difference_minor, currency_code=row.currency_code,
    )  # fmt: skip
    return row


def _load_prepared(session: Session, rec_id: int) -> BalanceSheetReconciliation:
    row = load(session, BalanceSheetReconciliation, rec_id, "Balance sheet reconciliation")
    if row.status != "prepared":
        raise err(
            "invalid_status",
            f"Reconciliation {row.id} is {row.status}; only a prepared one can be decided.",
            409,
            status=row.status,
        )
    return row


def review_account_reconciliation(
    session: Session, user_id: int, reconciliation_id: int
) -> BalanceSheetReconciliation:
    """Review (a different user from the preparer); refused unless the difference is 0 and the
    GL and source balances still equal the prepared ones."""
    row = _load_prepared(session, reconciliation_id)
    if user_id == row.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The reviewer of a balance sheet reconciliation must be a different user from its "
            "preparer.",
            403,
        )
    if row.difference_minor != 0:
        raise err(
            "difference_not_zero",
            f"The difference is {row.difference_minor} minor units; it must be 0 to review.",
            409,
            difference_minor=row.difference_minor,
        )
    company = session.get(Company, row.company_id)
    account = session.get(ChartOfAccount, row.account_id)
    period = session.get(FinancialPeriod, row.period_id)
    live = account_support(session, company, account, period)
    live_support = (
        row.supporting_balance_minor
        if row.support_source == "manual"
        else live["supporting_balance_minor"]
    )
    if (
        live["gl_balance_minor"] != row.gl_balance_minor
        or live_support != row.supporting_balance_minor
    ):
        raise err(
            "balances_changed",
            f"The GL or supporting balance of account {account.code} changed since it was "
            "prepared; reject it and prepare it again.",
            409,
            gl_balance_minor=live["gl_balance_minor"],
            supporting_balance_minor=live_support,
        )
    row.status = "reviewed"
    row.reviewed_by_user_id = user_id
    row.reviewed_at = utc_now()
    session.flush()
    audit(
        session, user_id, row.company_id, "balance_sheet_reconciliation", row.id, "approved",
        account_code=account.code, period=period.name, difference_minor=row.difference_minor,
    )  # fmt: skip
    return row


def reject_account_reconciliation(
    session: Session, user_id: int, reconciliation_id: int, reason: str
) -> BalanceSheetReconciliation:
    """Reject a prepared reconciliation (reason required); a new one may be prepared."""
    row = _load_prepared(session, reconciliation_id)
    reason = clean_reason(reason)
    row.status = "rejected"
    row.rejected_by_user_id = user_id
    row.rejected_at = utc_now()
    row.rejection_reason = reason
    session.flush()
    audit(
        session, user_id, row.company_id, "balance_sheet_reconciliation", row.id, "rejected",
        reason=reason,
    )  # fmt: skip
    return row
