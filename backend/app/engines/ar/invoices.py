"""Customer invoices with retention: draft, submit, approve (posts), reject, cancel.

Journal at approval (`ar_invoice`, description `Invoice {number}`, GL date = invoice date):

    Dr 1100 amount due   (customer, reference = invoice number)
    Dr 1110 retention    (customer, header project)         only when retention > 0
    Cr 4000 per invoice line (project)

Day 6: an invoice of kind `retention_release` (certificate release of retention held, created and
approved ONLY by `engines/projects/retention.py`, via `create_and_post_retention_release_invoice`)
has one line on 1110 with its project, no retention and no 4000 line; its journal is

    Dr 1100 gross   (customer, reference = invoice number)
    Cr 1110 gross   (customer, project, reference = invoice number)

The generic draft and update functions refuse that kind (422 `invoice_kind_not_allowed`, 409
`retention_release_locked`).

Write order matters to the P1 triggers: lines are replaced while the invoice is a draft, and the
`journal_id` is set in the same UPDATE that sets status `approved`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.ar.common import (
    as_date,
    as_int,
    as_percent,
    as_text,
    audit,
    err,
    get_company,
    invalid_status,
    require_open_period,
    require_user,
    segregation,
)
from app.engines.fx_rates import convert, rate_for
from app.engines.ledger.money import format_rate
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.engines.numbering import next_number, validate_number
from app.models import (
    ChartOfAccount,
    Company,
    Customer,
    CustomerInvoice,
    CustomerInvoiceLine,
    JournalLine,
    Project,
)

REVENUE_ACCOUNT = "4000"
RETENTION_ACCOUNT = "1110"
RELEASE_KIND = "retention_release"
MAX_INVOICE_LINES = 100
MAX_AMOUNT_MINOR = 10**13
_HUNDRED = Decimal(100)


def calculate_retention(gross_minor: int, rate: str | Decimal | int) -> int:
    """Retention = HALF_UP(gross x rate / 100) in minor units; rate 0-20 with at most 2 dp."""
    if isinstance(gross_minor, bool) or not isinstance(gross_minor, int) or gross_minor < 0:
        raise err("invalid_amount", "gross_minor must be a whole number of minor units, 0 or more.")
    percent = Decimal(as_percent(rate))
    return int((Decimal(gross_minor) * percent / _HUNDRED).quantize(Decimal(1), ROUND_HALF_UP))


@dataclass
class ValidatedLine:
    description: str
    project: Project
    amount_minor: int
    functional_amount_minor: int


@dataclass
class ValidatedInvoice:
    """A customer invoice's inputs after every check, with the amounts worked out."""

    company: Company
    customer: Customer
    invoice_date: date
    due_date: date
    project: Project | None
    contract_reference: str | None
    description: str | None
    retention_rate: str
    retention_minor: int
    gross_minor: int
    amount_due_minor: int
    currency_code: str
    exchange_rate: str
    functional_gross_minor: int
    functional_retention_minor: int
    functional_amount_due_minor: int
    lines: list[ValidatedLine] = field(default_factory=list)


def _project(session: Session, company: Company, code: object, label: str) -> Project:
    project = (
        session.scalars(select(Project).where(Project.code == code)).first()
        if isinstance(code, str)
        else None
    )
    if project is None or project.company_id != company.id:
        raise err("unknown_project", f"{label}: project {code!r} does not exist in this company.")
    return project


def validate_customer_invoice(session: Session, data: Mapping) -> ValidatedInvoice:
    """Check a customer invoice's inputs and work out retention, amount due and functional amounts.

    422 for bad input (`rate_not_found`, `retention_needs_project`, `invalid_retention_rate`, ...);
    nothing is written. The number is not part of this check (see create / update).
    """
    company = get_company(session, data)
    customer_code = data.get("customer_code")
    customer = (
        session.scalars(
            select(Customer).where(
                Customer.code == customer_code, Customer.company_id == company.id
            )
        ).first()
        if isinstance(customer_code, str)
        else None
    )
    if customer is None:
        raise err("unknown_customer", f"Customer {customer_code!r} does not exist in this company.")
    if not customer.is_active:
        raise err("customer_inactive", f"Customer {customer.code} is not active.")
    invoice_date = as_date(data.get("invoice_date"), "invoice_date")
    due_date = as_date(data.get("due_date"), "due_date", required=False)
    if due_date is None:
        due_date = invoice_date + timedelta(days=customer.payment_terms_days)
    if due_date < invoice_date:
        raise err("invalid_due_date", "The due date cannot be before the invoice date.")
    project = None
    if data.get("project_code"):
        project = _project(session, company, data["project_code"], "Invoice")
    contract_reference = as_text(
        data.get("contract_reference"), "contract_reference", maximum=50, required=False
    )
    description = as_text(data.get("description"), "description", maximum=500, required=False)
    retention_rate = as_percent(data.get("retention_rate", "0"))

    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list | tuple) or not 1 <= len(raw_lines) <= MAX_INVOICE_LINES:
        raise err("invalid_lines", f"An invoice takes 1 to {MAX_INVOICE_LINES} lines.")
    currency = customer.currency_code
    rate = format_rate(rate_for(session, currency, company.functional_currency_code, invoice_date))
    lines: list[ValidatedLine] = []
    for number, raw in enumerate(raw_lines, start=1):
        label = f"Line {number}"
        if not isinstance(raw, Mapping):
            raise err("invalid_lines", f"{label}: must be an object.")
        amount = as_int(raw.get("amount_minor"), "amount_minor", 1, MAX_AMOUNT_MINOR)
        lines.append(
            ValidatedLine(
                description=as_text(raw.get("description"), f"{label} description", maximum=200),
                project=_project(session, company, raw.get("project_code"), label),
                amount_minor=amount,
                functional_amount_minor=convert(amount, rate),
            )
        )
    gross = sum(line.amount_minor for line in lines)
    retention = calculate_retention(gross, retention_rate)
    if retention > 0 and project is None:
        raise err(
            "retention_needs_project",
            "An invoice with retention needs a header project (the retention line carries it).",
        )
    amount_due = gross - retention
    return ValidatedInvoice(
        company=company,
        customer=customer,
        invoice_date=invoice_date,
        due_date=due_date,
        project=project,
        contract_reference=contract_reference,
        description=description,
        retention_rate=retention_rate,
        retention_minor=retention,
        gross_minor=gross,
        amount_due_minor=amount_due,
        currency_code=currency,
        exchange_rate=rate,
        functional_gross_minor=sum(line.functional_amount_minor for line in lines),
        functional_retention_minor=convert(retention, rate),
        functional_amount_due_minor=convert(amount_due, rate),
        lines=lines,
    )


def _account_id(session: Session, code: str) -> int:
    account = session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == code)).first()
    if account is None:
        raise err("unknown_account", f"Account {code} does not exist.", 500)
    return account.id


def _apply(session: Session, invoice: CustomerInvoice, valid: ValidatedInvoice) -> None:
    invoice.customer_id = valid.customer.id
    invoice.project_id = valid.project.id if valid.project else None
    invoice.contract_reference = valid.contract_reference
    invoice.invoice_date = valid.invoice_date
    invoice.due_date = valid.due_date
    invoice.currency_code = valid.currency_code
    invoice.exchange_rate = valid.exchange_rate
    invoice.gross_minor = valid.gross_minor
    invoice.retention_rate = valid.retention_rate
    invoice.retention_minor = valid.retention_minor
    invoice.amount_due_minor = valid.amount_due_minor
    invoice.functional_gross_minor = valid.functional_gross_minor
    invoice.functional_retention_minor = valid.functional_retention_minor
    invoice.functional_amount_due_minor = valid.functional_amount_due_minor
    invoice.description = valid.description


def _write_lines(session: Session, invoice: CustomerInvoice, valid: ValidatedInvoice) -> None:
    account_id = _account_id(session, REVENUE_ACCOUNT)
    for number, line in enumerate(valid.lines, start=1):
        session.add(
            CustomerInvoiceLine(
                customer_invoice_id=invoice.id,
                line_number=number,
                description=line.description,
                account_id=account_id,
                project_id=line.project.id,
                amount_minor=line.amount_minor,
                functional_amount_minor=line.functional_amount_minor,
            )
        )


def _load(session: Session, invoice_id: int) -> CustomerInvoice:
    invoice = session.get(CustomerInvoice, invoice_id)
    if invoice is None:
        raise err("not_found", "Customer invoice not found.", 404)
    return invoice


def _refuse_release_kind(data: Mapping) -> None:
    """The generic path only creates standard invoices; a retention release has its own workflow."""
    kind = data.get("invoice_kind")
    if kind is not None and kind != "standard":
        raise err(
            "invoice_kind_not_allowed",
            "A retention release invoice is created only by the retention release workflow "
            "(Project Finance > Retention), not as a draft invoice.",
        )


def create_customer_invoice_draft(session: Session, user_id: int, data: Mapping) -> CustomerInvoice:
    """Create a draft. `number` (INV-UK-NNNN) is optional; blank means 1 + the highest in use."""
    require_user(session, user_id)
    _refuse_release_kind(data)
    valid = validate_customer_invoice(session, data)
    number = data.get("number")
    if number:
        number = validate_number(
            session, valid.company, "customer_invoice", number, valid.invoice_date
        )
    else:
        number = next_number(session, valid.company, "customer_invoice", valid.invoice_date)
    invoice = CustomerInvoice(
        company_id=valid.company.id,
        invoice_number=number,
        prepared_by_user_id=user_id,
        status="draft",
        customer_id=valid.customer.id,
        invoice_date=valid.invoice_date,
        due_date=valid.due_date,
        currency_code=valid.currency_code,
        exchange_rate=valid.exchange_rate,
        gross_minor=valid.gross_minor,
        amount_due_minor=valid.amount_due_minor,
        functional_gross_minor=valid.functional_gross_minor,
        functional_amount_due_minor=valid.functional_amount_due_minor,
    )
    _apply(session, invoice, valid)
    session.add(invoice)
    session.flush()
    _write_lines(session, invoice, valid)
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "customer_invoice",
        invoice.id,
        "created",
        number=number,
        customer=valid.customer.code,
        gross_minor=valid.gross_minor,
        retention_minor=valid.retention_minor,
    )
    return invoice


def update_customer_invoice_draft(
    session: Session, user_id: int, invoice_id: int, data: Mapping
) -> CustomerInvoice:
    """Replace a draft's content (the company and the user who prepared it stay)."""
    require_user(session, user_id)
    invoice = _load(session, invoice_id)
    if invoice.invoice_kind == RELEASE_KIND:
        raise err(
            "retention_release_locked",
            "A retention release invoice is managed by the retention release workflow.",
            409,
        )
    _refuse_release_kind(data)
    if invoice.status != "draft":
        raise invalid_status("customer invoice", invoice.status, "a draft")
    if user_id != invoice.prepared_by_user_id:
        raise err("forbidden", "Only the user who prepared the draft can change it.", 403)
    valid = validate_customer_invoice(session, {**data, "company_id": invoice.company_id})
    number = data.get("number")
    if number and number != invoice.invoice_number:
        invoice.invoice_number = validate_number(
            session, valid.company, "customer_invoice", number, valid.invoice_date
        )
    _apply(session, invoice, valid)
    session.execute(
        delete(CustomerInvoiceLine).where(CustomerInvoiceLine.customer_invoice_id == invoice.id)
    )
    session.flush()
    _write_lines(session, invoice, valid)
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "customer_invoice",
        invoice.id,
        "updated",
        number=invoice.invoice_number,
        gross_minor=valid.gross_minor,
        retention_minor=valid.retention_minor,
    )
    return invoice


def submit_customer_invoice(session: Session, user_id: int, invoice_id: int) -> CustomerInvoice:
    """draft -> pending_approval. The invoice date must fall in an open period."""
    require_user(session, user_id)
    invoice = _load(session, invoice_id)
    if invoice.status != "draft":
        raise invalid_status("customer invoice", invoice.status, "a draft")
    require_open_period(session, invoice.company_id, invoice.invoice_date)
    invoice.status = "pending_approval"
    invoice.submitted_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "customer_invoice",
        invoice.id,
        "submitted",
        number=invoice.invoice_number,
    )
    return invoice


def _journal_lines(session: Session, invoice: CustomerInvoice) -> list[SubledgerLine]:
    customer = session.get(Customer, invoice.customer_id)
    project = session.get(Project, invoice.project_id) if invoice.project_id else None
    if invoice.invoice_kind == RELEASE_KIND:
        return _release_journal_lines(session, invoice, customer, project)
    lines = [
        SubledgerLine(
            account_code="1100",
            side="Dr",
            currency_code=invoice.currency_code,
            transaction_amount_minor=invoice.amount_due_minor,
            exchange_rate=invoice.exchange_rate,
            counterparty_type="customer",
            counterparty_code=customer.code,
            reference=invoice.invoice_number,
        )
    ]
    if invoice.retention_minor > 0:
        lines.append(
            SubledgerLine(
                account_code="1110",
                side="Dr",
                currency_code=invoice.currency_code,
                transaction_amount_minor=invoice.retention_minor,
                exchange_rate=invoice.exchange_rate,
                project_code=project.code,
                counterparty_type="customer",
                counterparty_code=customer.code,
                reference=invoice.invoice_number,
            )
        )
    for line in session.scalars(
        select(CustomerInvoiceLine)
        .where(CustomerInvoiceLine.customer_invoice_id == invoice.id)
        .order_by(CustomerInvoiceLine.line_number)
    ):
        lines.append(
            SubledgerLine(
                account_code=REVENUE_ACCOUNT,
                side="Cr",
                currency_code=invoice.currency_code,
                transaction_amount_minor=line.amount_minor,
                exchange_rate=invoice.exchange_rate,
                description=line.description,
                project_code=session.get(Project, line.project_id).code,
            )
        )
    return lines


def _release_journal_lines(
    session: Session, invoice: CustomerInvoice, customer: Customer, project: Project
) -> list[SubledgerLine]:
    """Dr 1100 (customer, invoice reference) then Cr 1110 (customer, project, same reference)."""
    lines = [
        SubledgerLine(
            account_code="1100",
            side="Dr",
            currency_code=invoice.currency_code,
            transaction_amount_minor=invoice.amount_due_minor,
            exchange_rate=invoice.exchange_rate,
            counterparty_type="customer",
            counterparty_code=customer.code,
            reference=invoice.invoice_number,
        )
    ]
    for line in session.scalars(
        select(CustomerInvoiceLine)
        .where(CustomerInvoiceLine.customer_invoice_id == invoice.id)
        .order_by(CustomerInvoiceLine.line_number)
    ):
        lines.append(
            SubledgerLine(
                account_code=RETENTION_ACCOUNT,
                side="Cr",
                currency_code=invoice.currency_code,
                transaction_amount_minor=line.amount_minor,
                exchange_rate=invoice.exchange_rate,
                description=line.description,
                project_code=project.code,
                counterparty_type="customer",
                counterparty_code=customer.code,
                reference=invoice.invoice_number,
            )
        )
    return lines


def approve_customer_invoice(session: Session, user_id: int, invoice_id: int) -> CustomerInvoice:
    """pending_approval -> approved by a user other than the preparer; posts the journal."""
    require_user(session, user_id)
    invoice = _load(session, invoice_id)
    if invoice.status != "pending_approval":
        raise invalid_status("customer invoice", invoice.status, "pending approval")
    if user_id == invoice.prepared_by_user_id:
        raise segregation("The approver must be a different user from the preparer.")
    require_approval(  # Day 9 approval matrix
        session,
        document_type="ar_invoice",
        company_id=invoice.company_id,
        amount_minor=invoice.functional_gross_minor,
        approver_user_id=user_id,
        preparer_user_id=invoice.prepared_by_user_id,
    )
    require_open_period(session, invoice.company_id, invoice.invoice_date)
    journal = post_subledger_journal(
        session,
        company_id=invoice.company_id,
        source="ar_invoice",
        source_reference=invoice.invoice_number,
        gl_date=invoice.invoice_date,
        description=f"Invoice {invoice.invoice_number}",
        lines=_journal_lines(session, invoice),
        prepared_by_user_id=invoice.prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    # Carrying amounts come from the POSTED journal (rounding residue included), so the
    # sub-ledger always equals ledger 1100 / 1110 for this invoice.
    posted = {"1100": 0, "1110": 0}
    codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    for row in session.scalars(select(JournalLine).where(JournalLine.journal_id == journal.id)):
        code = codes[row.account_id]
        if code in posted:
            posted[code] += row.functional_amount_minor * (1 if row.side == "Dr" else -1)
    invoice.functional_amount_due_minor = posted["1100"]
    if invoice.invoice_kind != RELEASE_KIND:  # a release credits 1110; it holds no retention
        invoice.functional_retention_minor = posted["1110"]
    invoice.journal_id = journal.id
    invoice.approved_by_user_id = user_id
    invoice.approved_at = utc_now()
    invoice.status = "approved"
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "customer_invoice",
        invoice.id,
        "approved",
        number=invoice.invoice_number,
        journal_number=journal.journal_number,
    )
    return invoice


def reject_customer_invoice(
    session: Session, user_id: int, invoice_id: int, reason: str
) -> CustomerInvoice:
    """pending_approval -> rejected with a reason (5 to 500 characters)."""
    require_user(session, user_id)
    invoice = _load(session, invoice_id)
    if invoice.status != "pending_approval":
        raise invalid_status("customer invoice", invoice.status, "pending approval")
    reason = as_text(reason, "reason", minimum=5, maximum=500)
    invoice.status = "rejected"
    invoice.rejected_by_user_id = user_id
    invoice.rejected_at = utc_now()
    invoice.rejection_reason = reason
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "customer_invoice",
        invoice.id,
        "rejected",
        number=invoice.invoice_number,
        reason=reason,
    )
    return invoice


def cancel_customer_invoice(session: Session, user_id: int, invoice_id: int) -> CustomerInvoice:
    """Cancel a draft, pending or rejected invoice. An approved invoice has a journal: not here."""
    require_user(session, user_id)
    invoice = _load(session, invoice_id)
    if invoice.status not in ("draft", "pending_approval", "rejected"):
        raise invalid_status("customer invoice", invoice.status, "a draft, pending or rejected")
    invoice.status = "cancelled"
    invoice.cancelled_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "customer_invoice",
        invoice.id,
        "cancelled",
        number=invoice.invoice_number,
    )
    return invoice


def create_and_post_retention_release_invoice(
    session: Session,
    *,
    company_id: int,
    customer_id: int,
    project_id: int,
    invoice_number: str,
    invoice_date: date,
    amount_minor: int,
    prepared_by_user_id: int,
    approved_by_user_id: int,
    description: str,
    contract_reference: str | None = None,
) -> CustomerInvoice:
    """INTERNAL (used only by `engines/projects/retention.py`): create a `retention_release`
    invoice in the customer's currency and approve it, which posts Dr 1100 / Cr 1110 (source
    `ar_invoice`, GL date = invoice date). The number follows the Day 3 `INV` manual-number rules.
    The approver must differ from the preparer and the invoice date must be in an open period; any
    failure raises before anything is written (the caller owns the transaction).
    """
    require_user(session, prepared_by_user_id)
    require_user(session, approved_by_user_id)
    company = session.get(Company, company_id)
    customer = session.get(Customer, customer_id)
    project = session.get(Project, project_id)
    if company is None or customer is None or customer.company_id != company.id:
        raise err("unknown_customer", "The customer must be a customer of the company.")
    if project is None or project.company_id != company.id:
        raise err("unknown_project", "The project must be a project of the company.")
    if not isinstance(amount_minor, int) or isinstance(amount_minor, bool) or amount_minor <= 0:
        raise err(
            "invalid_amount", "The release amount must be a positive whole number of minor units."
        )
    if prepared_by_user_id == approved_by_user_id:
        raise segregation("The approver must be a different user from the preparer.")
    require_open_period(session, company.id, invoice_date)
    number = validate_number(session, company, "customer_invoice", invoice_number, invoice_date)
    currency = customer.currency_code
    rate = format_rate(rate_for(session, currency, company.functional_currency_code, invoice_date))
    functional = convert(amount_minor, rate)
    invoice = CustomerInvoice(
        company_id=company.id,
        invoice_number=number,
        invoice_kind=RELEASE_KIND,
        prepared_by_user_id=prepared_by_user_id,
        status="draft",
        customer_id=customer.id,
        project_id=project.id,
        contract_reference=contract_reference,
        invoice_date=invoice_date,
        due_date=invoice_date + timedelta(days=customer.payment_terms_days),
        currency_code=currency,
        exchange_rate=rate,
        gross_minor=amount_minor,
        retention_rate="0",
        retention_minor=0,
        amount_due_minor=amount_minor,
        functional_gross_minor=functional,
        functional_retention_minor=0,
        functional_amount_due_minor=functional,
        description=description,
    )
    session.add(invoice)
    session.flush()
    session.add(
        CustomerInvoiceLine(
            customer_invoice_id=invoice.id,
            line_number=1,
            description=description,
            account_id=_account_id(session, RETENTION_ACCOUNT),
            project_id=project.id,
            amount_minor=amount_minor,
            functional_amount_minor=functional,
        )
    )
    session.flush()
    audit(
        session,
        prepared_by_user_id,
        company.id,
        "customer_invoice",
        invoice.id,
        "created",
        number=number,
        customer=customer.code,
        gross_minor=amount_minor,
        retention_minor=0,
        invoice_kind=RELEASE_KIND,
    )
    submit_customer_invoice(session, prepared_by_user_id, invoice.id)
    return approve_customer_invoice(session, approved_by_user_id, invoice.id)
