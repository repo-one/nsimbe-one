"""Expense reimbursement batches (Day 7 AC8): approved, unpaid claims of one company paid from one
bank account.

prepare (`expenses.reimburse.prepare`): picks the claims (status approved, not in a batch) and
attaches them; the batch is `pending_approval`. approve (`expenses.reimburse.approve`, never the
preparer, never a claimant in the batch): POSTS the reimbursement journal (source
`expense_reimbursement`, series EX, GL date = payment date) Dr 2240 Employee expenses payable per
claim (counterparty the employee) / Cr the bank account's GL account (one line), marks the batch
approved (approved = posted) and the claims `paid`. reject: the batch is rejected and its claims are
released to be batched again. The payment itself is not sent to a bank (stated); it is the posting
that the bank reconciliation later matches.

Every call writes an audit row, raises `DocumentError` before it changes anything, never commits.
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ap._common import (
    as_date,
    audit,
    err,
    get_company,
    load,
    post_journal,
    reason_text,
    require_status,
)
from app.engines.ar.common import require_user
from app.engines.ledger.service import ENTITY_PREFIXES
from app.engines.ledger.subledger import SubledgerLine
from app.models import (
    BankAccount,
    ChartOfAccount,
    Employee,
    ExpenseReimbursementBatch,
    ExpenseReport,
)

ENTITY = "expense_reimbursement"
EMPLOYEE_PAYABLE_ACCOUNT = "2240"


def _next_number(session: Session, company_id: int, on: date) -> str:
    company = get_company(session, company_id)
    head = f"REB-{ENTITY_PREFIXES[company.code]}-{on.year}-"
    highest = 0
    for number in session.scalars(
        select(ExpenseReimbursementBatch.batch_number).where(
            ExpenseReimbursementBatch.batch_number.like(f"{head}%")
        )
    ):
        tail = number[len(head) :]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{head}{highest + 1:04d}"


def unpaid_claims(session: Session, company_id: int) -> list[ExpenseReport]:
    """Approved claims of the company that are in no batch (candidates for a new batch)."""
    return list(
        session.scalars(
            select(ExpenseReport)
            .where(
                ExpenseReport.company_id == company_id,
                ExpenseReport.status == "approved",
                ExpenseReport.reimbursement_batch_id.is_(None),
            )
            .order_by(ExpenseReport.claim_number)
        )
    )


def batch_claims(session: Session, batch_id: int) -> list[ExpenseReport]:
    return list(
        session.scalars(
            select(ExpenseReport)
            .where(ExpenseReport.reimbursement_batch_id == batch_id)
            .order_by(ExpenseReport.claim_number)
        )
    )


def prepare_batch(session: Session, user_id: int, data: Mapping) -> ExpenseReimbursementBatch:
    """Prepare a pending batch. data: company_id, bank_account_id (or bank_account_code),
    payment_date, claim_ids? (default: every unpaid approved claim of the company), batch_number?
    (default the next REB-UK-YYYY-NNNN)."""
    require_user(session, user_id)
    company = get_company(session, data.get("company_id"))
    payment_date = as_date(data.get("payment_date"), "Payment date")
    if data.get("bank_account_id") is not None:
        bank = session.get(BankAccount, data["bank_account_id"])
    else:
        bank = session.scalars(
            select(BankAccount).where(BankAccount.code == data.get("bank_account_code"))
        ).first()
    if bank is None or bank.company_id != company.id:
        raise err("unknown_bank_account", "The bank account does not exist in this company.")
    if not bank.is_active:
        raise err("bank_account_inactive", f"Bank account {bank.code} is inactive.")
    if bank.currency_code != company.functional_currency_code:
        raise err(
            "currency_mismatch",
            f"Claims are in {company.functional_currency_code}; {bank.code} is in "
            f"{bank.currency_code}.",
        )
    candidates = unpaid_claims(session, company.id)
    if data.get("claim_ids") is not None:
        wanted = list(data["claim_ids"])
        if len(set(wanted)) != len(wanted):
            raise err("duplicate_claim", "A claim appears twice.")
        by_id = {claim.id: claim for claim in candidates}
        unknown = [claim_id for claim_id in wanted if claim_id not in by_id]
        if unknown:
            raise err(
                "claim_not_payable",
                "Claims must be approved, unpaid and in no batch, of this company: "
                + ", ".join(str(c) for c in unknown),
                409,
                claim_ids=unknown,
            )
        candidates = [by_id[claim_id] for claim_id in wanted]
    if not candidates:
        raise err("nothing_to_pay", "There are no approved unpaid claims to reimburse.", 409)
    number = data.get("batch_number") or _next_number(session, company.id, payment_date)
    if session.scalars(
        select(ExpenseReimbursementBatch.id).where(ExpenseReimbursementBatch.batch_number == number)
    ).first():
        raise err("number_in_use", f"Batch number {number} is already in use.", 409)
    batch = ExpenseReimbursementBatch(
        company_id=company.id,
        batch_number=number,
        bank_account_id=bank.id,
        payment_date=payment_date,
        status="pending_approval",
        total_minor=sum(claim.total_minor for claim in candidates),
        prepared_by_user_id=user_id,
    )
    session.add(batch)
    session.flush()
    for claim in candidates:
        claim.reimbursement_batch_id = batch.id
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        ENTITY,
        batch.id,
        "prepared",
        batch_number=batch.batch_number,
        claims=[claim.claim_number for claim in candidates],
        total_minor=batch.total_minor,
    )
    return batch


def approve_batch(session: Session, user_id: int, batch_id: int) -> ExpenseReimbursementBatch:
    """pending_approval -> approved: posts Dr 2240 (employee) per claim / Cr the bank GL, and marks
    the claims paid. The approver must not be the preparer or a claimant in the batch (403
    `segregation_of_duties`); the payment date must be in an open period (409 `period_not_open`)."""
    require_user(session, user_id)
    batch = load(session, ExpenseReimbursementBatch, batch_id, "Reimbursement batch")
    require_status(batch, "reimbursement batch", "pending_approval")
    if user_id == batch.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The approver must be a different user from the preparer.",
            403,
        )
    claims = batch_claims(session, batch.id)
    if any(claim.claimant_user_id == user_id for claim in claims):
        raise err(
            "segregation_of_duties", "An approver cannot approve payment of their own claim.", 403
        )
    company = get_company(session, batch.company_id)
    bank = session.get(BankAccount, batch.bank_account_id)
    bank_code = session.get(ChartOfAccount, bank.gl_account_id).code
    employees = {e.id: e.employee_number for e in session.scalars(select(Employee))}
    currency = company.functional_currency_code
    lines = [
        SubledgerLine(
            account_code=EMPLOYEE_PAYABLE_ACCOUNT,
            side="Dr",
            currency_code=currency,
            transaction_amount_minor=claim.total_minor,
            exchange_rate="1.0000",
            description=f"Reimbursement of {claim.claim_number}",
            counterparty_type="employee",
            counterparty_code=employees[claim.employee_id],
            reference=claim.claim_number,
        )
        for claim in claims
    ]
    lines.append(
        SubledgerLine(
            account_code=bank_code,
            side="Cr",
            currency_code=currency,
            transaction_amount_minor=batch.total_minor,
            exchange_rate="1.0000",
            description=f"Expense reimbursements {batch.batch_number}",
            reference=batch.batch_number,
        )
    )
    journal = post_journal(
        session,
        company_id=company.id,
        source="expense_reimbursement",
        source_reference=batch.batch_number,
        gl_date=batch.payment_date,
        description=f"Expense reimbursement batch {batch.batch_number}",
        lines=lines,
        prepared_by_user_id=batch.prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    batch.journal_id = journal.id
    batch.approved_by_user_id = user_id
    batch.approved_at = utc_now()
    batch.status = "approved"
    session.flush()
    for claim in claims:
        claim.status = "paid"
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        ENTITY,
        batch.id,
        "approved",
        batch_number=batch.batch_number,
        journal_number=journal.journal_number,
        total_minor=batch.total_minor,
    )
    return batch


def reject_batch(
    session: Session, user_id: int, batch_id: int, reason: str
) -> ExpenseReimbursementBatch:
    """pending_approval -> rejected, releasing its claims so they can be batched again."""
    require_user(session, user_id)
    batch = load(session, ExpenseReimbursementBatch, batch_id, "Reimbursement batch")
    require_status(batch, "reimbursement batch", "pending_approval")
    reason = reason_text(reason)
    claims = batch_claims(session, batch.id)
    for claim in claims:
        claim.reimbursement_batch_id = None
    session.flush()
    batch.status = "rejected"
    batch.rejected_by_user_id = user_id
    batch.rejected_at = utc_now()
    batch.rejection_reason = reason
    session.flush()
    audit(
        session,
        user_id,
        batch.company_id,
        ENTITY,
        batch.id,
        "rejected",
        batch_number=batch.batch_number,
        reason=reason,
        claims=[claim.claim_number for claim in claims],
    )
    return batch


def batch_summary(session: Session, batch_id: int) -> dict[str, Any]:
    """The batch with its claims and (once approved) its journal number. Read-only."""
    from app.models import JournalHeader

    batch = load(session, ExpenseReimbursementBatch, batch_id, "Reimbursement batch")
    journal = session.get(JournalHeader, batch.journal_id) if batch.journal_id else None
    return {
        "id": batch.id,
        "batch_number": batch.batch_number,
        "status": batch.status,
        "payment_date": batch.payment_date,
        "total_minor": batch.total_minor,
        "journal_id": batch.journal_id,
        "journal_number": journal.journal_number if journal else None,
        "claims": [
            {
                "id": c.id,
                "claim_number": c.claim_number,
                "total_minor": c.total_minor,
                "status": c.status,
            }
            for c in batch_claims(session, batch.id)
        ],
    }
