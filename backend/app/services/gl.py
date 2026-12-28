"""General ledger API service: permission checks per company, schema mapping, error mapping.

The journal workflow itself lives in `app.engines.ledger`; this module never changes accounting
state directly. It owns the transaction boundary demanded by the engine (commit a recorded
rejection, roll back every other error).
"""

from collections.abc import Callable
from datetime import date

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.banking.matching import resolve_bank_refs
from app.engines.ledger import queries, service
from app.engines.ledger.service import JournalError, JournalInput, LineInput
from app.models import (
    ChartOfAccount,
    CostCentre,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    ExpenseReimbursementBatch,
    ExpenseReport,
    FinancialPeriod,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    PayrollRun,
    Project,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
    User,
)
from app.permissions.access import AccessContext
from app.schemas import gl
from app.services.errors import ApiError, forbidden, not_found

READ_ACCOUNTS = "gl.accounts.read"
READ_PROJECTS = "projects.read"
READ_JOURNALS = "gl.journals.read"
PREPARE = "gl.journals.prepare"
APPROVE = "gl.journals.approve"
POST = "gl.journals.post"
READ_LEDGER = "gl.ledger.read"
# Opening-balance (take-on) journals use their own permissions instead of the manual-journal ones
# (create/update/submit: prepare; approve/reject/post: approve). Day 4 plan, fixed decisions.
OB_PREPARE = "gl.opening_balances.prepare"
OB_APPROVE = "gl.opening_balances.approve"
OPENING = "opening_balance"
# Day 5: their own workflows approve, reject and post these; the GL endpoints refuse them.
OWN_WORKFLOW_SOURCES = frozenset({"fx_revaluation", "fx_conversion", "intercompany"})


def prepare_permission(source: str) -> str:
    return OB_PREPARE if source == OPENING else PREPARE


def approve_permission(source: str) -> str:
    return OB_APPROVE if source == OPENING else APPROVE


def post_permission(source: str) -> str:
    return OB_APPROVE if source == OPENING else POST


def require_company_permission(access: AccessContext, company_id: int, code: str) -> None:
    """Inaccessible company -> 404 (indistinguishable from missing); no permission there -> 403."""
    if not access.can_access(company_id):
        raise not_found()
    if not access.has_permission(company_id, code):
        raise forbidden()


def load_journal(
    db: Session,
    access: AccessContext,
    journal_id: int,
    permission: str | Callable[[str], str],
) -> JournalHeader:
    """Load a journal the caller may act on. `permission` may be a function of the journal's
    source (manual and opening-balance journals need different permission codes)."""
    journal = db.get(JournalHeader, journal_id)
    if journal is None:
        raise not_found()
    code = permission(journal.source) if callable(permission) else permission
    require_company_permission(access, journal.company_id, code)
    return journal


# --- reference data -----------------------------------------------------------------------


def _account(row: ChartOfAccount) -> gl.Account:
    return gl.Account(
        id=row.id,
        code=row.code,
        name=row.name,
        account_type=row.account_type,
        normal_side=row.normal_side,
        is_contra=row.is_contra,
        control_type=row.control_type,
        description=row.description,
        is_active=row.is_active,
    )


def list_accounts(db: Session, include_inactive: bool) -> list[gl.Account]:
    query = select(ChartOfAccount).order_by(ChartOfAccount.code)
    if not include_inactive:
        query = query.where(ChartOfAccount.is_active.is_(True))
    return [_account(row) for row in db.scalars(query)]


def list_projects(db: Session, access: AccessContext, company_id: int) -> list[gl.ProjectRef]:
    if not access.can_access(company_id):
        raise not_found()
    rows = list(
        db.scalars(select(Project).where(Project.company_id == company_id).order_by(Project.code))
    )
    customers = {
        c.id: c
        for c in db.scalars(
            select(Customer).where(Customer.id.in_({p.client_customer_id for p in rows} - {None}))
        )
    }
    managers = {
        u.id: u
        for u in db.scalars(
            select(User).where(User.id.in_({p.project_manager_user_id for p in rows} - {None}))
        )
    }
    return [
        gl.ProjectRef(
            id=p.id,
            code=p.code,
            name=p.name,
            company_id=p.company_id,
            location=p.location,
            project_type=p.project_type,
            currency_code=p.currency_code,
            status=p.status,
            start_on=p.start_on,
            planned_completion_on=p.planned_completion_on,
            client=gl.ProjectClient(
                id=customers[p.client_customer_id].id,
                code=customers[p.client_customer_id].code,
                name=customers[p.client_customer_id].name,
            )
            if p.client_customer_id
            else None,
            project_manager=gl.UserRef(
                id=managers[p.project_manager_user_id].id,
                full_name=managers[p.project_manager_user_id].full_name,
                job_title=managers[p.project_manager_user_id].job_title,
            )
            if p.project_manager_user_id
            else None,
            description=p.description,
        )
        for p in rows
    ]


# --- journal mapping ----------------------------------------------------------------------


_SOURCE_MODELS = (
    (SupplierInvoice, "supplier_invoice", "supplier_invoice_number"),
    (SupplierCreditNote, "supplier_credit_note", "credit_note_number"),
    (SupplierPayment, "supplier_payment", "payment_number"),
    (CustomerInvoice, "customer_invoice", "invoice_number"),
    (CustomerReceipt, "customer_receipt", "receipt_number"),
    (ExpenseReport, "expense_claim", "claim_number"),
    (ExpenseReimbursementBatch, "expense_reimbursement", "batch_number"),
)


def _source_documents(db: Session, journals: list[JournalHeader]) -> dict[int, gl.SourceDocument]:
    """journal id -> the sub-ledger document it was posted from (sub-ledger journals only)."""
    found: dict[int, gl.SourceDocument] = {}
    # Day 7: the payroll run behind a run journal, a net pay journal it posted, or the manual
    # stand-in it adopted as its net pay (a manual journal is linked here too, so the stand-in
    # shows its run).
    all_ids = {j.id for j in journals}
    for run_row in db.scalars(
        select(PayrollRun).where(
            (PayrollRun.journal_id.in_(all_ids)) | (PayrollRun.net_pay_journal_id.in_(all_ids))
        )
    ):
        for journal_id in (run_row.journal_id, run_row.net_pay_journal_id):
            if journal_id in all_ids:
                found[journal_id] = gl.SourceDocument(
                    type="payroll_run", id=run_row.id, number=run_row.run_number
                )
    ids = {j.id for j in journals if j.source != "manual"}
    if not ids:
        return found
    for model, kind, number in _SOURCE_MODELS:
        for journal_id, row_id, doc_number in db.execute(
            select(model.journal_id, model.id, getattr(model, number)).where(
                model.journal_id.in_(ids)
            )
        ):
            found[journal_id] = gl.SourceDocument(type=kind, id=row_id, number=doc_number)
    return found


class _Context:
    """Rows needed to render a batch of journals, loaded in a handful of queries."""

    def __init__(self, db: Session, journals: list[JournalHeader]) -> None:
        user_ids = {
            user_id
            for j in journals
            for user_id in (
                j.prepared_by_user_id,
                j.approved_by_user_id,
                j.posted_by_user_id,
                j.rejected_by_user_id,
            )
            if user_id is not None
        }
        self.users = {
            u.id: gl.UserRef(id=u.id, full_name=u.full_name, job_title=u.job_title)
            for u in db.scalars(select(User).where(User.id.in_(user_ids)))
        }
        self.periods = {
            p.id: gl.JournalPeriod(
                id=p.id,
                name=p.name,
                fiscal_year=p.fiscal_year,
                period_number=p.period_number,
                status=p.status,
            )
            for p in db.scalars(
                select(FinancialPeriod).where(
                    FinancialPeriod.id.in_({j.period_id for j in journals})
                )
            )
        }
        reverses_ids = {j.reverses_journal_id for j in journals if j.reverses_journal_id}
        self.reverses = dict(
            db.execute(
                select(JournalHeader.id, JournalHeader.journal_number).where(
                    JournalHeader.id.in_(reverses_ids)
                )
            ).all()
        )
        self.sources = _source_documents(db, journals)
        self.live_reversal = {
            r.reverses_journal_id: r
            for r in db.scalars(
                select(JournalHeader).where(
                    JournalHeader.reverses_journal_id.in_({j.id for j in journals}),
                    JournalHeader.status != service.REJECTED,
                )
            )
        }


def _user(context: _Context, user_id: int | None) -> gl.UserRef | None:
    return context.users[user_id] if user_id is not None else None


def _summary_fields(context: _Context, j: JournalHeader) -> dict:
    reversal = context.live_reversal.get(j.id)
    return {
        "id": j.id,
        "journal_number": j.journal_number,
        "display_number": j.journal_number or f"Draft D-{j.id}",
        "company_id": j.company_id,
        "source": j.source,
        "source_reference": j.source_reference,
        "source_document": context.sources.get(j.id),
        "journal_type": j.journal_type,
        "gl_date": j.gl_date,
        "period": context.periods[j.period_id],
        "description": j.description,
        "reference": j.reference,
        "currency_code": j.currency_code,
        "status": j.status,
        "total_debit_minor": j.total_debit_minor,
        "total_credit_minor": j.total_credit_minor,
        "prepared_by": context.users[j.prepared_by_user_id],
        "approved_by": _user(context, j.approved_by_user_id),
        "posted_by": _user(context, j.posted_by_user_id),
        "reverses": gl.JournalLink(
            id=j.reverses_journal_id, journal_number=context.reverses.get(j.reverses_journal_id)
        )
        if j.reverses_journal_id is not None
        else None,
        "reversed_by": gl.ReversedByLink(
            id=reversal.id, journal_number=reversal.journal_number, status=reversal.status
        )
        if reversal is not None
        else None,
    }


def allowed_actions(
    access: AccessContext, journal: JournalHeader, has_live_reversal: bool
) -> list[str]:
    """Actions the caller may take now: status, permission in the journal's company, and SoD."""
    if journal.source in OWN_WORKFLOW_SOURCES:
        return []  # revaluation, FX and intercompany journals are decided in their own screens
    held = access.permissions_for(journal.company_id)
    is_preparer = journal.prepared_by_user_id == access.user.id
    actions: list[str] = []
    if (
        journal.status == service.DRAFT
        and prepare_permission(journal.source) in held
        and is_preparer
    ):
        actions += ["edit", "submit"]
    elif (
        journal.status == service.PENDING
        and approve_permission(journal.source) in held
        and not is_preparer
    ):
        actions += ["approve", "reject"]
    elif journal.status == service.APPROVED and post_permission(journal.source) in held:
        actions.append("post")
    elif (
        journal.status == service.POSTED
        and journal.source == "manual"
        and PREPARE in held
        and journal.reverses_journal_id is None
        and not has_live_reversal
    ):
        actions.append("reverse")
    return actions


def _line_bank_refs(db: Session, journal: JournalHeader) -> dict[int, str]:
    """journal line id -> `bank_ref` for the lines of a posted journal: the stored value, else the
    bank transaction ID of the active reconciliation match that clears the line (a line posted
    before the statement existed has none stored)."""
    if journal.status != service.POSTED:
        return {}
    entries = dict(
        db.execute(
            select(LedgerEntry.id, LedgerEntry.journal_line_id).where(
                LedgerEntry.journal_id == journal.id
            )
        ).all()
    )
    refs = resolve_bank_refs(db, list(entries))
    return {line_id: refs[entry_id] for entry_id, line_id in entries.items() if entry_id in refs}


def _detail(db: Session, access: AccessContext, j: JournalHeader) -> gl.Journal:
    context = _Context(db, [j])
    bank_refs = _line_bank_refs(db, j)
    lines = db.execute(
        select(JournalLine, ChartOfAccount, Project, CostCentre)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .outerjoin(Project, Project.id == JournalLine.project_id)
        .outerjoin(CostCentre, CostCentre.id == JournalLine.cost_centre_id)
        .where(JournalLine.journal_id == j.id)
        .order_by(JournalLine.line_number)
    ).all()
    return gl.Journal(
        **_summary_fields(context, j),
        imbalance_minor=service.imbalance_minor(j),
        prepared_at=j.prepared_at,
        submitted_at=j.submitted_at,
        approved_at=j.approved_at,
        posted_at=j.posted_at,
        rejected_at=j.rejected_at,
        rejected_by=_user(context, j.rejected_by_user_id),
        rejection_source=j.rejection_source,
        rejection_reasons=[gl.RejectionReason(**r) for r in service.parse_reasons(j)],
        reversal_reason=j.reversal_reason,
        lines=[
            gl.JournalLine(
                id=line.id,
                line_number=line.line_number,
                account=gl.DimensionRef(id=account.id, code=account.code, name=account.name),
                side=line.side,
                currency_code=line.currency_code,
                transaction_amount_minor=line.transaction_amount_minor,
                exchange_rate=line.exchange_rate,
                functional_amount_minor=line.functional_amount_minor,
                description=line.description,
                project=gl.DimensionRef(id=project.id, code=project.code, name=project.name)
                if project
                else None,
                cost_centre=gl.DimensionRef(id=centre.id, code=centre.code, name=centre.name)
                if centre
                else None,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
                bank_ref=line.bank_ref or bank_refs.get(line.id),
            )
            for line, account, project, centre in lines
        ],
        allowed_actions=allowed_actions(access, j, j.id in context.live_reversal),
    )


def list_journals(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    fiscal_year: int | None,
) -> list[gl.JournalSummary]:
    require_company_permission(access, company_id, READ_JOURNALS)
    query = select(JournalHeader).where(JournalHeader.company_id == company_id)
    if status is not None:
        query = query.where(JournalHeader.status == status)
    if fiscal_year is not None:
        query = query.join(FinancialPeriod, FinancialPeriod.id == JournalHeader.period_id).where(
            FinancialPeriod.fiscal_year == fiscal_year
        )
    journals = list(
        db.scalars(query.order_by(JournalHeader.gl_date.desc(), JournalHeader.id.desc()))
    )
    context = _Context(db, journals)
    return [gl.JournalSummary(**_summary_fields(context, j)) for j in journals]


def get_journal(db: Session, access: AccessContext, journal_id: int) -> gl.Journal:
    return _detail(db, access, load_journal(db, access, journal_id, READ_JOURNALS))


# --- workflow -----------------------------------------------------------------------------


def _to_engine_input(data: gl.JournalInput) -> JournalInput:
    return JournalInput(
        company_id=data.company_id,
        journal_type=data.journal_type,
        gl_date=data.gl_date,
        description=data.description,
        reference=data.reference,
        source=data.source,
        lines=[
            LineInput(
                account_code=line.account_code,
                side=line.side,
                amount_minor=line.amount_minor,
                currency_code=line.currency_code,
                exchange_rate=line.exchange_rate,
                description=line.description,
                project_code=line.project_code,
                cost_centre_code=line.cost_centre_code,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
            )
            for line in data.lines
        ],
    )


def _run(db: Session, access: AccessContext, action: Callable[[], JournalHeader]) -> gl.Journal:
    """Run an engine action under the engine's transaction contract and map its errors."""
    try:
        journal = action()
    except JournalError as error:
        extra = dict(error.extra)
        journal_id = extra.pop("journal_id", None)
        if error.state_changed:
            db.commit()  # persist the recorded rejection, its number and its audit row
        else:
            db.rollback()
        if error.code == "journal_rejected":
            rejected = (
                db.get(JournalHeader, journal_id)
                if error.state_changed and journal_id is not None
                else None
            )
            extra["journal"] = (
                jsonable_encoder(_detail(db, access, rejected)) if rejected is not None else None
            )
        raise ApiError(error.http_status, error.code, error.message, extra) from error
    except Exception:
        db.rollback()
        raise
    db.commit()
    return _detail(db, access, journal)


def create_journal(db: Session, access: AccessContext, data: gl.JournalInput) -> gl.Journal:
    require_company_permission(access, data.company_id, prepare_permission(data.source))
    return _run(
        db, access, lambda: service.create_draft(db, access.user.id, _to_engine_input(data))
    )


def update_journal(
    db: Session, access: AccessContext, journal_id: int, data: gl.JournalInput
) -> gl.Journal:
    load_journal(db, access, journal_id, prepare_permission)
    return _run(
        db,
        access,
        lambda: service.update_draft(db, access.user.id, journal_id, _to_engine_input(data)),
    )


def submit_journal(db: Session, access: AccessContext, journal_id: int) -> gl.Journal:
    load_journal(db, access, journal_id, prepare_permission)
    return _run(db, access, lambda: service.submit(db, access.user.id, journal_id))


def approve_journal(db: Session, access: AccessContext, journal_id: int) -> gl.Journal:
    load_journal(db, access, journal_id, approve_permission)
    return _run(db, access, lambda: service.approve(db, access.user.id, journal_id))


def reject_journal(db: Session, access: AccessContext, journal_id: int, reason: str) -> gl.Journal:
    load_journal(db, access, journal_id, approve_permission)
    return _run(db, access, lambda: service.reject(db, access.user.id, journal_id, reason))


def post_journal(db: Session, access: AccessContext, journal_id: int) -> gl.Journal:
    load_journal(db, access, journal_id, post_permission)
    return _run(db, access, lambda: service.post(db, access.user.id, journal_id))


def reverse_journal(
    db: Session, access: AccessContext, journal_id: int, gl_date: date, reason: str
) -> gl.Journal:
    load_journal(db, access, journal_id, PREPARE)
    return _run(
        db,
        access,
        lambda: service.create_reversal(db, access.user.id, journal_id, gl_date, reason),
    )


# --- ledger and trial balance -------------------------------------------------------------


def account_ledger(
    db: Session,
    access: AccessContext,
    company_id: int,
    account_code: str,
    date_from: date | None,
    date_to: date | None,
) -> gl.AccountLedger:
    require_company_permission(access, company_id, READ_LEDGER)
    account = db.scalars(select(ChartOfAccount).where(ChartOfAccount.code == account_code)).first()
    if account is None:
        raise not_found()
    result = queries.account_ledger(db, company_id, account.id, date_from, date_to)
    cleared = resolve_bank_refs(db, [e.id for e in result.entries if e.bank_ref is None])
    return gl.AccountLedger(
        company_id=result.company_id,
        currency_code=result.currency_code,
        account=_account(result.account),
        date_from=result.date_from,
        date_to=result.date_to,
        opening_balance_minor=result.opening_balance_minor,
        entries=[
            gl.LedgerEntry(
                id=e.id,
                gl_date=e.gl_date,
                journal_id=e.journal_id,
                journal_number=e.journal_number,
                line_number=e.line_number,
                description=e.description,
                project_code=e.project_code,
                counterparty_code=e.counterparty_code,
                reference=e.reference,
                bank_ref=e.bank_ref or cleared.get(e.id),
                debit_minor=e.debit_minor,
                credit_minor=e.credit_minor,
                running_balance_minor=e.running_balance_minor,
            )
            for e in result.entries
        ],
        total_debit_minor=result.total_debit_minor,
        total_credit_minor=result.total_credit_minor,
        closing_balance_minor=result.closing_balance_minor,
    )


def trial_balance(
    db: Session, access: AccessContext, company_id: int, as_at: date, include_zero: bool
) -> gl.TrialBalance:
    require_company_permission(access, company_id, READ_LEDGER)
    result = queries.trial_balance(db, company_id, as_at, include_zero)
    return gl.TrialBalance(
        company_id=result.company_id,
        currency_code=result.currency_code,
        as_at=result.as_at,
        rows=[
            gl.TrialBalanceRow(
                account_id=r.account_id,
                code=r.code,
                name=r.name,
                account_type=r.account_type,
                debit_minor=r.debit_minor,
                credit_minor=r.credit_minor,
            )
            for r in result.rows
        ],
        total_debit_minor=result.total_debit_minor,
        total_credit_minor=result.total_credit_minor,
        is_balanced=result.is_balanced,
    )
