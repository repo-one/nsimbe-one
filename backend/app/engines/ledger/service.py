"""Journal workflow on a database session: draft, submit, approve, reject, post, reverse.

No HTTP and no role-permission checks here (the API layer checks permissions per company). The
service does enforce segregation of duties (approver differs from preparer), the period rule and
every journal validation rule.

TRANSACTION CONTRACT FOR THE CALLER (the API layer)
---------------------------------------------------
The service never commits and never rolls back. It flushes, so every change is visible in the
session, and the caller owns the single transaction. Each call is all-or-nothing as long as the
caller commits only on success or on a persisted rejection.

A validation failure at `submit` or `approve` must be RECORDED: the journal becomes `rejected`,
with its reasons, and still an error is raised. Those two facts conflict with "roll back on
error", so a `JournalError` carries `state_changed`:

    try:
        journal = service.submit(session, user_id, journal_id)
    except JournalError as error:
        if error.state_changed:      # only code == "journal_rejected" at submit / approve
            session.commit()         # persist the rejection, the number and the audit row
        else:
            session.rollback()
        raise <map error.http_status / error.code / error.message / error.extra to HTTP>
    session.commit()

`state_changed` is True exactly when the service wrote a rejection that must be kept. Every other
error is raised before anything is changed (state_changed False), so rolling back is always safe.
`create_reversal` that fails validation saves nothing (state_changed False).
"""

import json
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ledger.money import format_rate
from app.engines.ledger.validation import (
    AccountInfo,
    JournalLineInput,
    PeriodInfo,
    ValidationResult,
    validate_journal,
)
from app.models import (
    AuditLog,
    ChartOfAccount,
    Company,
    Contractor,
    CostCentre,
    Customer,
    FinancialPeriod,
    JournalHeader,
    JournalLine,
    JournalSequence,
    LedgerEntry,
    Project,
    Supplier,
)
from app.models.ledger import COUNTERPARTY_TYPES, JOURNAL_TYPES

SERIES = "MJ"
# Entity prefix used in journal numbers MJ-{prefix}-YYYY-MM-NNNN.
ENTITY_PREFIXES = {"MCUK": "UK", "MIEG": "EU", "MPME": "ME"}
MAX_AMOUNT_MINOR = 10**13
MAX_LINES = 200
UNIT_RATE = format_rate("1.0000")

DRAFT = "draft"
PENDING = "pending_approval"
APPROVED = "approved"
POSTED = "posted"
REJECTED = "rejected"


class JournalError(Exception):
    """A refused journal action. `state_changed` is True only when a rejection was written."""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int,
        extra: dict | None = None,
        *,
        state_changed: bool = False,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.extra = extra or {}
        self.state_changed = state_changed


@dataclass
class LineInput:
    account_code: str
    side: str
    amount_minor: int
    currency_code: str | None = None
    description: str | None = None
    project_code: str | None = None
    cost_centre_code: str | None = None
    counterparty_type: str | None = None
    counterparty_code: str | None = None
    reference: str | None = None


@dataclass
class JournalInput:
    company_id: int
    journal_type: str
    gl_date: date
    description: str
    lines: list[LineInput] = field(default_factory=list)
    reference: str | None = None


# --- helpers ------------------------------------------------------------------------------


def _fail(code: str, message: str, http_status: int, **extra) -> JournalError:
    return JournalError(code, message, http_status, extra)


_COUNTERPARTY_MODELS = {"supplier": Supplier, "customer": Customer, "contractor": Contractor}


def check_counterparty(
    session: Session,
    company_id: int,
    number: int,
    counterparty_type: str | None,
    counterparty_code: str | None,
) -> None:
    """A line's counterparty code must exist in master data of the journal's company.

    The code is looked up in `suppliers`, `customers` or `contractors` according to the line's
    counterparty type, restricted to the journal's company. Raises 422 `unknown_counterparty`
    (nothing saved) for an unknown code, a code of another type, another company's code, or a code
    without a type. A line with no code is not checked here (validation decides whether a control
    account needs one).
    """
    if not counterparty_code:
        return
    label = f"Line {number}"
    model = _COUNTERPARTY_MODELS.get(counterparty_type or "")
    if model is None:
        raise _fail(
            "unknown_counterparty",
            f"{label}: counterparty code {counterparty_code!r} needs a counterparty type "
            "(supplier, customer or contractor).",
            422,
            line=number,
        )
    found = session.scalars(
        select(model.id).where(model.code == counterparty_code, model.company_id == company_id)
    ).first()
    if found is None:
        raise _fail(
            "unknown_counterparty",
            f"{label}: {counterparty_type} {counterparty_code!r} does not exist in this company.",
            422,
            line=number,
        )


def _load_journal(session: Session, journal_id: int) -> JournalHeader:
    journal = session.get(JournalHeader, journal_id)
    if journal is None:
        raise _fail("not_found", "Journal not found.", 404)
    return journal


def _require_status(journal: JournalHeader, *allowed: str) -> None:
    if journal.status not in allowed:
        raise _fail(
            "invalid_status",
            f"The journal is {journal.status}; this action needs {' or '.join(allowed)}.",
            409,
            status=journal.status,
        )


def _find_period(session: Session, company_id: int, gl_date: date) -> FinancialPeriod | None:
    return session.scalars(
        select(FinancialPeriod)
        .where(
            FinancialPeriod.company_id == company_id,
            FinancialPeriod.start_date <= gl_date,
            FinancialPeriod.end_date >= gl_date,
        )
        .execution_options(populate_existing=True)
    ).first()


def _fresh_period(session: Session, period_id: int) -> FinancialPeriod:
    return session.scalars(
        select(FinancialPeriod)
        .where(FinancialPeriod.id == period_id)
        .execution_options(populate_existing=True)
    ).one()


def _audit(
    session: Session, user_id: int, journal: JournalHeader, action: str, **detail: object
) -> None:
    payload = {
        "journal_number": journal.journal_number,
        "total_debit_minor": journal.total_debit_minor,
        "total_credit_minor": journal.total_credit_minor,
        **detail,
    }
    session.add(
        AuditLog(
            actor_user_id=user_id,
            company_id=journal.company_id,
            action=action,
            entity_type="journal",
            entity_id=str(journal.id),
            detail_json=json.dumps(payload, sort_keys=True),
        )
    )


def _next_number(session: Session, company: Company, gl_date: date, series: str = SERIES) -> str:
    """Gapless {MJ|AP|AR}-{UK|EU|ME}-YYYY-MM-NNNN per company, series and GL calendar month."""
    prefix = ENTITY_PREFIXES.get(company.code)
    if prefix is None:
        raise _fail("journal_series_missing", f"No journal prefix for {company.code}.", 500)
    key = (
        JournalSequence.company_id == company.id,
        JournalSequence.series == series,
        JournalSequence.year == gl_date.year,
        JournalSequence.month == gl_date.month,
    )
    # UPDATE first: it takes the SQLite write lock, so two submitters cannot read the same value.
    updated = session.execute(
        update(JournalSequence).where(*key).values(last_number=JournalSequence.last_number + 1)
    )
    if updated.rowcount == 0:
        session.add(
            JournalSequence(
                company_id=company.id,
                series=series,
                year=gl_date.year,
                month=gl_date.month,
                last_number=1,
            )
        )
    session.flush()
    last = session.execute(
        select(JournalSequence.last_number).where(*key).execution_options(populate_existing=True)
    ).scalar_one()
    return f"{series}-{prefix}-{gl_date.year}-{gl_date.month:02d}-{last:04d}"


def _lines(session: Session, journal_id: int) -> list[JournalLine]:
    return list(
        session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    )


def _run_validation(
    session: Session,
    *,
    company: Company,
    gl_date: date,
    period: FinancialPeriod | None,
    lines: list[JournalLine],
) -> ValidationResult:
    account_rows = {
        account.id: account
        for account in session.scalars(
            select(ChartOfAccount).where(ChartOfAccount.id.in_({line.account_id for line in lines}))
        )
    }
    project_company = dict(
        session.execute(
            select(Project.id, Project.company_id).where(
                Project.id.in_({line.project_id for line in lines if line.project_id})
            )
        ).all()
    )
    cost_centre_company = dict(
        session.execute(
            select(CostCentre.id, CostCentre.company_id).where(
                CostCentre.id.in_({line.cost_centre_id for line in lines if line.cost_centre_id})
            )
        ).all()
    )
    inputs = [
        JournalLineInput(
            line_number=line.line_number,
            account_code=account_rows[line.account_id].code,
            side=line.side,
            currency_code=line.currency_code,
            transaction_amount_minor=line.transaction_amount_minor,
            exchange_rate=line.exchange_rate,
            functional_amount_minor=line.functional_amount_minor,
            counterparty_type=line.counterparty_type,
            counterparty_code=line.counterparty_code,
            project_company_id=project_company.get(line.project_id),
            cost_centre_company_id=cost_centre_company.get(line.cost_centre_id),
        )
        for line in lines
    ]
    return validate_journal(
        company_id=company.id,
        functional_currency=company.functional_currency_code,
        gl_date=gl_date,
        period=PeriodInfo(period.name, period.status) if period else None,
        lines=inputs,
        accounts={
            account.code: AccountInfo(account.code, account.is_active, account.control_type)
            for account in account_rows.values()
        },
    )


def _rejection_error(journal: JournalHeader, result: ValidationResult, *, state_changed: bool):
    reasons = [reason.as_dict() for reason in result.reasons]
    first = result.reasons[0].message if result.reasons else "Validation failed."
    return JournalError(
        "journal_rejected",
        f"Journal rejected: {first}"
        + (f" (and {len(reasons) - 1} more)" if len(reasons) > 1 else ""),
        422,
        {
            "reasons": reasons,
            "imbalance_minor": result.imbalance_minor,
            "journal_id": journal.id,
        },
        state_changed=state_changed,
    )


def _reject_for_validation(
    session: Session, user_id: int, journal: JournalHeader, result: ValidationResult
) -> JournalError:
    reasons = [reason.as_dict() for reason in result.reasons]
    now = utc_now()
    journal.status = REJECTED
    journal.rejection_source = "validation"
    journal.rejection_reasons_json = json.dumps(reasons)
    journal.rejected_at = now
    journal.rejected_by_user_id = None
    journal.total_debit_minor = result.total_debit_minor
    journal.total_credit_minor = result.total_credit_minor
    _audit(
        session,
        user_id,
        journal,
        "journal.rejected",
        source="validation",
        reasons=reasons,
        imbalance_minor=result.imbalance_minor,
    )
    session.flush()
    return _rejection_error(journal, result, state_changed=True)


# --- structural checks on input -----------------------------------------------------------


def _lookup_references(session: Session, company: Company, line, number: int):
    """Resolve a line's account, project and cost centre codes (structural errors, 422)."""
    label = f"Line {number}"
    account = session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == line.account_code)
    ).first()
    if account is None:
        raise _fail(
            "unknown_account",
            f"{label}: account {line.account_code} does not exist.",
            422,
            line=number,
        )
    project = None
    if line.project_code:
        project = session.scalars(select(Project).where(Project.code == line.project_code)).first()
        if project is None:
            raise _fail(
                "unknown_project",
                f"{label}: project {line.project_code} does not exist.",
                422,
                line=number,
            )
        if project.company_id != company.id:
            raise _fail(
                "dimension_wrong_company",
                f"{label}: project {line.project_code} belongs to another company.",
                422,
                line=number,
            )
    cost_centre = None
    if line.cost_centre_code:
        cost_centre = session.scalars(
            select(CostCentre).where(CostCentre.code == line.cost_centre_code)
        ).first()
        if cost_centre is None:
            raise _fail(
                "unknown_cost_centre",
                f"{label}: cost centre {line.cost_centre_code} does not exist.",
                422,
                line=number,
            )
        if cost_centre.company_id != company.id:
            raise _fail(
                "dimension_wrong_company",
                f"{label}: cost centre {line.cost_centre_code} belongs to another company.",
                422,
                line=number,
            )
    return account, project, cost_centre


def _resolve_input(session: Session, data: JournalInput):
    """Check the input and resolve codes to rows. Raises JournalError (nothing saved)."""
    company = session.get(Company, data.company_id)
    if company is None:
        raise _fail("not_found", "Company not found.", 404)
    if data.journal_type not in JOURNAL_TYPES or data.journal_type == "reversal":
        raise _fail(
            "invalid_journal_type", f"Journal type {data.journal_type!r} is not allowed.", 422
        )
    if not data.description or not data.description.strip() or len(data.description) > 500:
        raise _fail("invalid_description", "Description must be 1 to 500 characters.", 422)
    if data.reference is not None and len(data.reference) > 50:
        raise _fail("invalid_reference", "Reference must be at most 50 characters.", 422)
    if not 1 <= len(data.lines) <= MAX_LINES:
        raise _fail("invalid_lines", f"A journal takes 1 to {MAX_LINES} lines.", 422)
    period = _find_period(session, company.id, data.gl_date)
    if period is None:
        raise _fail(
            "period_not_found", f"No financial period exists for GL date {data.gl_date}.", 422
        )

    resolved = []
    for number, line in enumerate(data.lines, start=1):
        label = f"Line {number}"
        if line.side not in ("Dr", "Cr"):
            raise _fail("invalid_side", f"{label}: side must be Dr or Cr.", 422, line=number)
        if (
            isinstance(line.amount_minor, bool)
            or not isinstance(line.amount_minor, int)
            or not 1 <= line.amount_minor <= MAX_AMOUNT_MINOR
        ):
            raise _fail(
                "invalid_amount",
                f"{label}: amount must be a whole number of minor units, 1 to {MAX_AMOUNT_MINOR}.",
                422,
                line=number,
            )
        currency = line.currency_code or company.functional_currency_code
        if currency != company.functional_currency_code:
            raise _fail(
                "foreign_currency_not_supported",
                f"{label}: manual journals are in "
                f"{company.functional_currency_code} only on Day 2.",
                422,
                line=number,
            )
        if line.counterparty_type not in (None, *COUNTERPARTY_TYPES):
            raise _fail(
                "invalid_counterparty_type",
                f"{label}: counterparty type must be customer, supplier or contractor.",
                422,
                line=number,
            )
        for text_value, name, limit in (
            (line.description, "description", 200),
            (line.reference, "reference", 50),
            (line.counterparty_code, "counterparty code", 30),
        ):
            if text_value is not None and len(text_value) > limit:
                raise _fail(
                    "invalid_text",
                    f"{label}: {name} must be at most {limit} characters.",
                    422,
                    line=number,
                )
        check_counterparty(
            session, company.id, number, line.counterparty_type, line.counterparty_code
        )
        account, project, cost_centre = _lookup_references(session, company, line, number)
        resolved.append((number, line, account, project, cost_centre, currency))
    return company, period, resolved


def _write_lines(session: Session, journal: JournalHeader, resolved) -> None:
    total_debit = total_credit = 0
    for number, line, account, project, cost_centre, currency in resolved:
        session.add(
            JournalLine(
                journal_id=journal.id,
                line_number=number,
                account_id=account.id,
                side=line.side,
                currency_code=currency,
                transaction_amount_minor=line.amount_minor,
                exchange_rate=UNIT_RATE,
                functional_amount_minor=line.amount_minor,
                description=line.description,
                project_id=project.id if project else None,
                cost_centre_id=cost_centre.id if cost_centre else None,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
            )
        )
        if line.side == "Dr":
            total_debit += line.amount_minor
        else:
            total_credit += line.amount_minor
    journal.total_debit_minor = total_debit
    journal.total_credit_minor = total_credit
    session.flush()


# --- workflow -----------------------------------------------------------------------------


def create_draft(session: Session, user_id: int, data: JournalInput) -> JournalHeader:
    """Save a new draft. Structural errors raise JournalError and save nothing."""
    company, period, resolved = _resolve_input(session, data)
    journal = JournalHeader(
        company_id=company.id,
        source="manual",
        journal_type=data.journal_type,
        gl_date=data.gl_date,
        period_id=period.id,
        description=data.description.strip(),
        reference=data.reference,
        currency_code=company.functional_currency_code,
        status=DRAFT,
        prepared_by_user_id=user_id,
        prepared_at=utc_now(),
    )
    session.add(journal)
    session.flush()
    _write_lines(session, journal, resolved)
    _audit(session, user_id, journal, "journal.created", line_count=len(resolved))
    session.flush()
    return journal


def update_draft(
    session: Session, user_id: int, journal_id: int, data: JournalInput
) -> JournalHeader:
    """Replace header fields and all lines of a draft. Preparer only."""
    journal = _load_journal(session, journal_id)
    _require_status(journal, DRAFT)
    if journal.prepared_by_user_id != user_id:
        raise _fail("forbidden", "Only the preparer can edit a draft.", 403)
    if data.company_id != journal.company_id:
        raise _fail("company_mismatch", "A journal cannot move to another company.", 422)
    _, period, resolved = _resolve_input(session, data)
    journal.journal_type = data.journal_type
    journal.gl_date = data.gl_date
    journal.period_id = period.id
    journal.description = data.description.strip()
    journal.reference = data.reference
    for old in _lines(session, journal.id):
        session.delete(old)
    session.flush()
    _write_lines(session, journal, resolved)
    _audit(session, user_id, journal, "journal.updated", line_count=len(resolved))
    session.flush()
    return journal


def submit(session: Session, user_id: int, journal_id: int) -> JournalHeader:
    """draft -> pending_approval (number assigned), or draft -> rejected + JournalError.

    On a validation failure the journal is saved as `rejected` (it still gets its number) and
    `journal_rejected` is raised with `state_changed=True`: see the module docstring.
    """
    journal = _load_journal(session, journal_id)
    _require_status(journal, DRAFT)
    if journal.prepared_by_user_id != user_id:
        raise _fail("forbidden", "Only the preparer can submit a draft.", 403)
    company = session.get(Company, journal.company_id)
    lines = _lines(session, journal.id)
    result = _run_validation(
        session,
        company=company,
        gl_date=journal.gl_date,
        period=_fresh_period(session, journal.period_id),
        lines=lines,
    )
    journal.journal_number = _next_number(session, company, journal.gl_date)
    journal.submitted_at = utc_now()
    if not result.ok:
        raise _reject_for_validation(session, user_id, journal, result)
    journal.total_debit_minor = result.total_debit_minor
    journal.total_credit_minor = result.total_credit_minor
    journal.status = PENDING
    _audit(session, user_id, journal, "journal.submitted")
    session.flush()
    return journal


def approve(session: Session, user_id: int, journal_id: int) -> JournalHeader:
    """pending_approval -> approved. Approver must differ from preparer (403). Re-validates."""
    journal = _load_journal(session, journal_id)
    _require_status(journal, PENDING)
    if journal.prepared_by_user_id == user_id:
        raise _fail(
            "segregation_of_duties", "The approver must be a different user from the preparer.", 403
        )
    company = session.get(Company, journal.company_id)
    result = _run_validation(
        session,
        company=company,
        gl_date=journal.gl_date,
        period=_fresh_period(session, journal.period_id),
        lines=_lines(session, journal.id),
    )
    if not result.ok:
        raise _reject_for_validation(session, user_id, journal, result)
    journal.status = APPROVED
    journal.approved_by_user_id = user_id
    journal.approved_at = utc_now()
    _audit(session, user_id, journal, "journal.approved")
    session.flush()
    return journal


def reject(session: Session, user_id: int, journal_id: int, reason: str) -> JournalHeader:
    """Approver rejects a pending journal with a reason of 3 to 500 characters."""
    journal = _load_journal(session, journal_id)
    _require_status(journal, PENDING)
    if journal.prepared_by_user_id == user_id:
        raise _fail(
            "segregation_of_duties", "The approver must be a different user from the preparer.", 403
        )
    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 500:
        raise _fail("invalid_reason", "A rejection reason of 3 to 500 characters is required.", 422)
    reasons = [{"code": "approver_rejected", "message": reason}]
    journal.status = REJECTED
    journal.rejection_source = "approver"
    journal.rejection_reasons_json = json.dumps(reasons)
    journal.rejected_by_user_id = user_id
    journal.rejected_at = utc_now()
    _audit(session, user_id, journal, "journal.rejected", source="approver", reasons=reasons)
    session.flush()
    return journal


def post(session: Session, user_id: int, journal_id: int) -> JournalHeader:
    """approved -> posted, creating one immutable ledger entry per line in the same transaction.

    The period is re-checked; if it is no longer open this raises 409 `period_not_open` and the
    journal stays `approved` (nothing was changed, so the caller rolls back). An approver other
    than the preparer must be on record (403 `segregation_of_duties` otherwise).
    """
    journal = _load_journal(session, journal_id)
    _require_status(journal, APPROVED)
    return _post_approved(session, user_id, journal)


def _post_approved(
    session: Session, user_id: int, journal: JournalHeader, **audit_detail: object
) -> JournalHeader:
    """Shared by `post` and the sub-ledger entry point: approved -> entries -> posted."""
    if (
        journal.approved_by_user_id is None
        or journal.approved_by_user_id == journal.prepared_by_user_id
    ):
        raise _fail(
            "segregation_of_duties",
            "A journal can only be posted when a user other than the preparer approved it.",
            403,
        )
    period = _fresh_period(session, journal.period_id)
    if period.status != "open":
        raise _fail(
            "period_not_open",
            f"Period {period.name} is {period.status}; the journal cannot be posted.",
            409,
            period_status=period.status,
        )
    posted_at = utc_now()
    for line in _lines(session, journal.id):
        is_debit = line.side == "Dr"
        session.add(
            LedgerEntry(
                company_id=journal.company_id,
                journal_id=journal.id,
                journal_line_id=line.id,
                account_id=line.account_id,
                period_id=journal.period_id,
                gl_date=journal.gl_date,
                debit_minor=line.functional_amount_minor if is_debit else 0,
                credit_minor=0 if is_debit else line.functional_amount_minor,
                currency_code=journal.currency_code,
                transaction_currency_code=line.currency_code,
                transaction_amount_minor=line.transaction_amount_minor,
                project_id=line.project_id,
                cost_centre_id=line.cost_centre_id,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
                posted_at=posted_at,
            )
        )
    # The database only accepts a ledger entry while its journal is `approved` (trigger), so the
    # entries must reach the database BEFORE the status change: flush them first.
    session.flush()
    journal.status = POSTED
    journal.posted_by_user_id = user_id
    journal.posted_at = posted_at
    _audit(session, user_id, journal, "journal.posted", **audit_detail)
    session.flush()
    return journal


def create_reversal(
    session: Session, user_id: int, journal_id: int, gl_date: date, reason: str
) -> JournalHeader:
    """Create the reversal of a posted journal: sides swapped, `pending_approval`, numbered.

    409 already_reversed (a live reversal exists), 409 cannot_reverse_reversal, 409
    invalid_status. A validation failure (e.g. closed period) raises `journal_rejected` with
    `state_changed=False` and saves nothing.
    """
    original = _load_journal(session, journal_id)
    if original.source != "manual":
        raise _fail(
            "subledger_journal",
            f"Journal {original.journal_number} comes from {original.source} "
            f"{original.source_reference}; correct it through that document, not by reversal.",
            409,
            source=original.source,
            source_reference=original.source_reference,
        )
    _require_status(original, POSTED)
    if original.reverses_journal_id is not None:
        raise _fail("cannot_reverse_reversal", "A reversal journal cannot itself be reversed.", 409)
    live = session.scalars(
        select(JournalHeader).where(
            JournalHeader.reverses_journal_id == original.id, JournalHeader.status != REJECTED
        )
    ).first()
    if live is not None:
        raise _fail(
            "already_reversed",
            f"Journal {original.journal_number} is already reversed by {live.journal_number}.",
            409,
            reversed_by_id=live.id,
        )
    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 500:
        raise _fail("invalid_reason", "A reversal reason of 3 to 500 characters is required.", 422)

    company = session.get(Company, original.company_id)
    period = _find_period(session, company.id, gl_date)
    if period is None:
        raise _fail("period_not_found", f"No financial period exists for GL date {gl_date}.", 422)

    reversal = JournalHeader(
        company_id=company.id,
        source="manual",
        journal_type="reversal",
        gl_date=gl_date,
        period_id=period.id,
        description=f"Reversal of {original.journal_number}: {original.description}"[:500],
        reference=original.journal_number,
        currency_code=original.currency_code,
        status=DRAFT,
        total_debit_minor=original.total_debit_minor,
        total_credit_minor=original.total_credit_minor,
        prepared_by_user_id=user_id,
        prepared_at=utc_now(),
        reverses_journal_id=original.id,
        reversal_reason=reason,
    )
    session.add(reversal)
    session.flush()
    for line in _lines(session, original.id):
        session.add(
            JournalLine(
                journal_id=reversal.id,
                line_number=line.line_number,
                account_id=line.account_id,
                side="Cr" if line.side == "Dr" else "Dr",
                currency_code=line.currency_code,
                transaction_amount_minor=line.transaction_amount_minor,
                exchange_rate=line.exchange_rate,
                functional_amount_minor=line.functional_amount_minor,
                description=line.description,
                project_id=line.project_id,
                cost_centre_id=line.cost_centre_id,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
            )
        )
    session.flush()
    result = _run_validation(
        session,
        company=company,
        gl_date=gl_date,
        period=period,
        lines=_lines(session, reversal.id),
    )
    if not result.ok:
        # Nothing is kept: remove the working rows so even a caller that commits saves nothing.
        for line in _lines(session, reversal.id):
            session.delete(line)
        session.flush()
        session.delete(reversal)
        session.flush()
        error = _rejection_error(reversal, result, state_changed=False)
        error.extra["journal_id"] = None
        raise error
    reversal.journal_number = _next_number(session, company, gl_date)
    reversal.submitted_at = utc_now()
    reversal.status = PENDING
    _audit(
        session,
        user_id,
        reversal,
        "journal.reversal_created",
        reverses_journal_id=original.id,
        reverses_journal_number=original.journal_number,
        reason=reason,
    )
    session.flush()
    return reversal


def parse_reasons(journal: JournalHeader) -> list[dict]:
    """The stored rejection reasons as a list of {code, message}."""
    return json.loads(journal.rejection_reasons_json) if journal.rejection_reasons_json else []


def imbalance_minor(journal: JournalHeader) -> int:
    """Cached total debits minus total credits."""
    return journal.total_debit_minor - journal.total_credit_minor


__all__ = [
    "JournalError",
    "JournalInput",
    "LineInput",
    "approve",
    "check_counterparty",
    "create_draft",
    "create_reversal",
    "imbalance_minor",
    "parse_reasons",
    "post",
    "reject",
    "submit",
    "update_draft",
]
