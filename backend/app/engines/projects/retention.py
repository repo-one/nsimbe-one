"""Retention held, the retention schedule and releases on certificates (Day 6 AC11, AC12).

Rules
-----
Retention is a contract asset in account 1110 (CONVENTIONS s.9): customer invoices with retention
debit it (Day 3), and each certificate reclassifies a tranche to trade debtors 1100 through a
`retention_release` customer invoice (Dr 1100 / Cr 1110, source `ar_invoice`). Receipts of that
invoice use the Day 3 AR receipt flow unchanged.

`calculate_retention(session, contract_id, as_at)` -> `RetentionPosition`
    held = sum of signed 1110 ledger entries (debit - credit) with the contract's customer
    counterparty and project, GL date <= as_at (ledger entries exist only for posted journals).
    Exactly one ACTIVE contract per company + customer + project is required, else 409
    `retention_contract_ambiguous`; a contract that is not active is 409 `contract_not_active`.

`retention_schedule(session, contract_id, as_at)` -> `RetentionSchedule`
    held; two tranches. Tranche 1 (`practical_completion`): released = the posted release dated
    <= as_at, else unreleased = HALF_UP(held x release-1 share), expected on the contract's expected
    completion date. Tranche 2 (`making_good_defects`): released likewise, else unreleased = held -
    tranche 1 (when tranche 1 is released: all of held), expected on (actual PC certificate date if
    released, else the expected completion date) + defects period months.
    `due_after_more_than_one_year_minor`
    = sum of unreleased tranches whose expected date is after as_at + 1 year (no date known: not
    counted, and the tranche says so). Released tranches carry the invoice, journal and receipt
    status. Every 1110 entry is listed (journal number, line, GL date, Dr, Cr).

`retention_schedule_for_company(session, company_id, as_at)` -> `CompanyRetentionSchedule`
    one schedule per active contract that has retention terms, held or releases, plus totals.

`prepare_retention_release(session, user_id, data)`
    data: contract_id, certificate_type, certificate_number, certificate_date,
    release_invoice_number (manual, Day 3 `INV` rules). Held is computed at the certificate date;
    practical_completion releases HALF_UP(held x share), making_good_defects releases all that is
    left. Refused: nothing held (409 `no_retention_held`), a second release of the same certificate
    type (409 `retention_release_exists`), making good defects before a POSTED practical completion
    (409 `making_good_before_practical_completion`), an invoice number in use (409 `number_in_use`
    / 422 `invalid_number`), a contract or customer currency other than the functional currency (422
    `retention_currency_unsupported`: held is a functional-currency ledger balance). Status
    `pending_approval`. Audit `project_retention.prepared`.

`approve_retention_release(session, user_id, release_id)`
    approver != preparer (403 `segregation_of_duties`); held at the certificate date is computed
    again and, if it moved, 409 `retention_stale` (reject and prepare again); the invoice date must
    be in an OPEN period (409 `period_not_open`); the currency rule is checked again. Creates and
    posts the release invoice and sets the
    release `posted` with its invoice. Audit `project_retention.approved` and `.posted`.

`reject_retention_release(session, user_id, release_id, reason)`: approver != preparer, reason of 5
    to 500 characters, status `rejected` (the certificate type and invoice number are free again).
    Audit `project_retention.rejected`.

Nothing here commits; errors are `DocumentError`. The engines do not check permissions (the API
does) but they enforce segregation of duties.
"""

import calendar
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ar.invoices import create_and_post_retention_release_invoice
from app.engines.numbering import validate_number
from app.engines.projects._common import (
    DocumentError,
    as_date,
    as_text,
    audit,
    err,
    load_record,
    reject_record,
    require_user,
)
from app.engines.treasury.contracts import get_contract
from app.models import (
    ChartOfAccount,
    Company,
    Contract,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    Project,
    ProjectRetention,
    ReceiptAllocation,
)
from app.models.project_finance import CERTIFICATE_TYPES

PRACTICAL_COMPLETION = "practical_completion"
MAKING_GOOD_DEFECTS = "making_good_defects"
RETENTION_ACCOUNT = "1110"
_HUNDRED = Decimal(100)

__all__ = [
    "CompanyRetentionSchedule",
    "DocumentError",
    "ReleaseReceipt",
    "RetentionEntry",
    "RetentionPosition",
    "RetentionSchedule",
    "RetentionTranche",
    "add_months",
    "approve_retention_release",
    "calculate_retention",
    "get_retention_release",
    "list_retention_releases",
    "prepare_retention_release",
    "reject_retention_release",
    "retention_schedule",
    "retention_schedule_for_company",
]


# --- helpers ------------------------------------------------------------------------------------


def add_months(on: date, months: int) -> date:
    """`on` plus whole months; the day is clamped to the end of a shorter month."""
    index = on.year * 12 + (on.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(on.day, calendar.monthrange(year, month)[1]))


def _as_at(value: object) -> date:
    return as_date(value, "as_at")


def _half_up_share(held_minor: int, share: str) -> int:
    return int(
        (Decimal(held_minor) * Decimal(share) / _HUNDRED).quantize(Decimal(1), ROUND_HALF_UP)
    )


def _functional(session: Session, contract: Contract) -> str:
    return session.get(Company, contract.company_id).functional_currency_code


def _active_contracts_for(session: Session, contract: Contract) -> list[Contract]:
    return list(
        session.scalars(
            select(Contract).where(
                Contract.company_id == contract.company_id,
                Contract.customer_id == contract.customer_id,
                Contract.project_id == contract.project_id,
                Contract.status == "active",
            )
        )
    )


def _require_unambiguous(session: Session, contract: Contract) -> None:
    if contract.status != "active":
        raise err(
            "contract_not_active",
            f"Contract {contract.contract_number} is {contract.status}; retention actions need "
            "an active contract.",
            409,
        )
    rivals = _active_contracts_for(session, contract)
    if len(rivals) != 1:
        raise err(
            "retention_contract_ambiguous",
            "More than one active contract exists for this customer and project "
            f"({', '.join(sorted(c.contract_number for c in rivals))}); retention cannot be "
            "attributed to one contract.",
            409,
            contracts=sorted(c.contract_number for c in rivals),
        )


def _held_minor(session: Session, contract: Contract, as_at: date) -> int:
    customer = session.get(Customer, contract.customer_id)
    value = session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor), 0))
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            LedgerEntry.company_id == contract.company_id,
            ChartOfAccount.code == RETENTION_ACCOUNT,
            LedgerEntry.counterparty_type == "customer",
            LedgerEntry.counterparty_code == customer.code,
            LedgerEntry.project_id == contract.project_id,
            LedgerEntry.gl_date <= as_at,
        )
    )
    return int(value)


# --- calculate ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class RetentionEntry:
    """One 1110 ledger entry of the contract's customer and project (traceable to its journal)."""

    ledger_entry_id: int
    journal_id: int
    journal_number: str
    journal_source: str
    line_number: int
    gl_date: date
    debit_minor: int
    credit_minor: int
    reference: str | None

    @property
    def signed_minor(self) -> int:
        return self.debit_minor - self.credit_minor


@dataclass
class RetentionPosition:
    contract_id: int
    contract_number: str
    customer_code: str
    project_code: str
    as_at: date
    currency_code: str  # the ledger (functional) currency
    held_minor: int
    entries: list[RetentionEntry] = field(default_factory=list)


def _entries(session: Session, contract: Contract, as_at: date) -> list[RetentionEntry]:
    customer = session.get(Customer, contract.customer_id)
    rows = session.execute(
        select(LedgerEntry, JournalHeader, JournalLine.line_number)
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .join(JournalLine, JournalLine.id == LedgerEntry.journal_line_id)
        .where(
            LedgerEntry.company_id == contract.company_id,
            ChartOfAccount.code == RETENTION_ACCOUNT,
            LedgerEntry.counterparty_type == "customer",
            LedgerEntry.counterparty_code == customer.code,
            LedgerEntry.project_id == contract.project_id,
            LedgerEntry.gl_date <= as_at,
        )
        .order_by(LedgerEntry.gl_date, LedgerEntry.id)
    ).all()
    return [
        RetentionEntry(
            ledger_entry_id=entry.id,
            journal_id=journal.id,
            journal_number=journal.journal_number,
            journal_source=journal.source,
            line_number=line_number,
            gl_date=entry.gl_date,
            debit_minor=entry.debit_minor,
            credit_minor=entry.credit_minor,
            reference=entry.reference,
        )
        for entry, journal, line_number in rows
    ]


def calculate_retention(session: Session, contract_id: int, as_at: date) -> RetentionPosition:
    """Retention held on the contract at `as_at` with its 1110 entries (module docstring)."""
    as_at = _as_at(as_at)
    contract = get_contract(session, contract_id)
    _require_unambiguous(session, contract)
    return _position(session, contract, as_at)


def _position(session: Session, contract: Contract, as_at: date) -> RetentionPosition:
    entries = _entries(session, contract, as_at)
    return RetentionPosition(
        contract_id=contract.id,
        contract_number=contract.contract_number,
        customer_code=session.get(Customer, contract.customer_id).code,
        project_code=session.get(Project, contract.project_id).code,
        as_at=as_at,
        currency_code=_functional(session, contract),
        held_minor=sum(entry.signed_minor for entry in entries),
        entries=entries,
    )


# --- schedule -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReleaseReceipt:
    receipt_id: int
    receipt_number: str
    receipt_date: date
    allocated_minor: int
    journal_id: int | None


@dataclass
class RetentionTranche:
    """One tranche. `status` is `released` (posted release dated on or before as_at) or
    `expected`. `expected_date` is None when no date can be derived (`expected_date_note`)."""

    sequence: int
    certificate_type: str
    status: str
    amount_minor: int
    expected_date: date | None
    expected_date_note: str | None
    due_after_more_than_one_year: bool
    release_id: int | None = None
    certificate_number: str | None = None
    certificate_date: date | None = None
    invoice_id: int | None = None
    invoice_number: str | None = None
    journal_id: int | None = None
    journal_number: str | None = None
    receipt_status: str | None = None  # awaiting_receipt | part_received | received
    received_minor: int = 0
    receipts: list[ReleaseReceipt] = field(default_factory=list)


@dataclass
class RetentionSchedule:
    contract_id: int
    contract_number: str
    customer_code: str
    project_code: str
    as_at: date
    one_year_after_as_at: date
    currency_code: str
    retention_rate: str
    release_1_share: str
    defects_period_months: int
    expected_completion_on: date | None
    held_minor: int
    tranches: list[RetentionTranche]
    due_after_more_than_one_year_minor: int
    due_within_one_year_minor: int
    entries: list[RetentionEntry]
    releases: list[ProjectRetention]  # every non-rejected release, any date, any status
    ambiguous: bool = False
    ambiguity_reason: str | None = None


def _release_row(
    session: Session, contract: Contract, certificate_type: str, as_at: date | None
) -> ProjectRetention | None:
    """The live (not rejected) release of a type; with `as_at` only a POSTED one dated by then."""
    query = select(ProjectRetention).where(
        ProjectRetention.contract_id == contract.id,
        ProjectRetention.certificate_type == certificate_type,
        ProjectRetention.status != "rejected",
    )
    if as_at is not None:
        query = query.where(
            ProjectRetention.status == "posted", ProjectRetention.certificate_date <= as_at
        )
    return session.scalars(query).first()


def _receipt_status(
    session: Session, invoice: CustomerInvoice, as_at: date
) -> tuple[str, int, list[ReleaseReceipt]]:
    rows = session.execute(
        select(CustomerReceipt, ReceiptAllocation.amount_minor)
        .join(ReceiptAllocation, ReceiptAllocation.customer_receipt_id == CustomerReceipt.id)
        .where(
            ReceiptAllocation.customer_invoice_id == invoice.id,
            CustomerReceipt.status == "approved",
            CustomerReceipt.receipt_date <= as_at,
        )
        .order_by(CustomerReceipt.receipt_date, CustomerReceipt.id)
    ).all()
    receipts = [
        ReleaseReceipt(r.id, r.receipt_number, r.receipt_date, amount, r.journal_id)
        for r, amount in rows
    ]
    received = sum(item.allocated_minor for item in receipts)
    if received >= invoice.amount_due_minor:
        status = "received"
    elif received > 0:
        status = "part_received"
    else:
        status = "awaiting_receipt"
    return status, received, receipts


def _released_tranche(
    session: Session, row: ProjectRetention, sequence: int, as_at: date
) -> RetentionTranche:
    invoice = session.get(CustomerInvoice, row.customer_invoice_id)
    journal = session.get(JournalHeader, invoice.journal_id)
    status, received, receipts = _receipt_status(session, invoice, as_at)
    return RetentionTranche(
        sequence=sequence,
        certificate_type=row.certificate_type,
        status="released",
        amount_minor=row.release_minor,
        expected_date=row.certificate_date,
        expected_date_note=None,
        due_after_more_than_one_year=False,
        release_id=row.id,
        certificate_number=row.certificate_number,
        certificate_date=row.certificate_date,
        invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        journal_id=journal.id,
        journal_number=journal.journal_number,
        receipt_status=status,
        received_minor=received,
        receipts=receipts,
    )


def _schedule(session: Session, contract: Contract, as_at: date) -> RetentionSchedule:
    position = _position(session, contract, as_at)
    held = position.held_minor
    cutoff = add_months(as_at, 12)
    pc_row = _release_row(session, contract, PRACTICAL_COMPLETION, as_at)
    mgd_row = _release_row(session, contract, MAKING_GOOD_DEFECTS, as_at)
    expected_completion = contract.expected_completion_on

    tranches: list[RetentionTranche] = []
    if pc_row is not None:
        tranche_1 = _released_tranche(session, pc_row, 1, as_at)
        tranche_1_unreleased = 0
    else:
        tranche_1_unreleased = _half_up_share(max(held, 0), contract.retention_release_1_share)
        tranche_1 = RetentionTranche(
            sequence=1,
            certificate_type=PRACTICAL_COMPLETION,
            status="expected",
            amount_minor=tranche_1_unreleased,
            expected_date=expected_completion,
            expected_date_note=None
            if expected_completion
            else "No expected practical completion date on the contract.",
            due_after_more_than_one_year=False,
        )
    tranches.append(tranche_1)

    if mgd_row is not None:
        tranche_2 = _released_tranche(session, mgd_row, 2, as_at)
    else:
        base = pc_row.certificate_date if pc_row is not None else expected_completion
        expected = add_months(base, contract.defects_period_months) if base else None
        tranche_2 = RetentionTranche(
            sequence=2,
            certificate_type=MAKING_GOOD_DEFECTS,
            status="expected",
            amount_minor=max(held, 0) - tranche_1_unreleased,
            expected_date=expected,
            expected_date_note=None
            if expected
            else "No expected practical completion date on the contract.",
            due_after_more_than_one_year=False,
        )
    tranches.append(tranche_2)

    after_one_year = within_one_year = 0
    for tranche in tranches:
        if tranche.status != "expected":
            continue
        if tranche.expected_date is not None and tranche.expected_date > cutoff:
            tranche.due_after_more_than_one_year = True
            after_one_year += tranche.amount_minor
        else:
            within_one_year += tranche.amount_minor

    releases = list(
        session.scalars(
            select(ProjectRetention)
            .where(
                ProjectRetention.contract_id == contract.id, ProjectRetention.status != "rejected"
            )
            .order_by(ProjectRetention.certificate_date, ProjectRetention.id)
        )
    )
    return RetentionSchedule(
        contract_id=contract.id,
        contract_number=contract.contract_number,
        customer_code=position.customer_code,
        project_code=position.project_code,
        as_at=as_at,
        one_year_after_as_at=cutoff,
        currency_code=position.currency_code,
        retention_rate=contract.retention_rate,
        release_1_share=contract.retention_release_1_share,
        defects_period_months=contract.defects_period_months,
        expected_completion_on=expected_completion,
        held_minor=held,
        tranches=tranches,
        due_after_more_than_one_year_minor=after_one_year,
        due_within_one_year_minor=within_one_year,
        entries=position.entries,
        releases=releases,
    )


def retention_schedule(session: Session, contract_id: int, as_at: date) -> RetentionSchedule:
    """The contract's retention schedule at `as_at` (see the module docstring)."""
    as_at = _as_at(as_at)
    contract = get_contract(session, contract_id)
    _require_unambiguous(session, contract)
    return _schedule(session, contract, as_at)


@dataclass
class CompanyRetentionSchedule:
    company_id: int
    as_at: date
    functional_currency: str
    schedules: list[RetentionSchedule]
    held_total_minor: int
    due_after_more_than_one_year_minor: int
    due_within_one_year_minor: int


def retention_schedule_for_company(
    session: Session, company_id: int, as_at: date
) -> CompanyRetentionSchedule:
    """Schedules of the company's active contracts that have retention terms, held retention or
    releases, with totals. A contract that shares customer and project with another active
    contract is listed as `ambiguous` with held 0 and left out of the totals (never guessed)."""
    as_at = _as_at(as_at)
    company = session.get(Company, company_id) if isinstance(company_id, int) else None
    if company is None:
        raise err("not_found", "Company not found.", 404)
    contracts = list(
        session.scalars(
            select(Contract)
            .where(Contract.company_id == company_id, Contract.status == "active")
            .order_by(Contract.contract_number)
        )
    )
    groups: dict[tuple[int, int], int] = {}
    for contract in contracts:
        key = (contract.customer_id, contract.project_id)
        groups[key] = groups.get(key, 0) + 1
    schedules: list[RetentionSchedule] = []
    for contract in contracts:
        if groups[(contract.customer_id, contract.project_id)] > 1:
            schedule = _schedule(session, contract, as_at)
            numbers = sorted(
                c.contract_number
                for c in contracts
                if (c.customer_id, c.project_id) == (contract.customer_id, contract.project_id)
            )
            schedule.ambiguous = True
            schedule.ambiguity_reason = (
                f"retention_contract_ambiguous: active contracts {', '.join(numbers)} share this "
                "customer and project."
            )
            schedule.held_minor = 0
            schedule.tranches = []
            schedule.entries = []
            schedule.due_after_more_than_one_year_minor = 0
            schedule.due_within_one_year_minor = 0
            schedules.append(schedule)
            continue
        schedule = _schedule(session, contract, as_at)
        if (
            Decimal(contract.retention_rate) > 0
            or schedule.held_minor != 0
            or schedule.releases
            or schedule.entries
        ):
            schedules.append(schedule)
    live = [s for s in schedules if not s.ambiguous]
    return CompanyRetentionSchedule(
        company_id=company_id,
        as_at=as_at,
        functional_currency=company.functional_currency_code,
        schedules=schedules,
        held_total_minor=sum(s.held_minor for s in live),
        due_after_more_than_one_year_minor=sum(s.due_after_more_than_one_year_minor for s in live),
        due_within_one_year_minor=sum(s.due_within_one_year_minor for s in live),
    )


# --- releases -----------------------------------------------------------------------------------


def get_retention_release(session: Session, release_id: int) -> ProjectRetention:
    """The release, or 404 `not_found`."""
    return load_record(session, ProjectRetention, release_id, "Retention release")


def list_retention_releases(session: Session, contract_id: int) -> list[ProjectRetention]:
    """Every release of the contract (any status), oldest certificate first."""
    return list(
        session.scalars(
            select(ProjectRetention)
            .where(ProjectRetention.contract_id == contract_id)
            .order_by(ProjectRetention.certificate_date, ProjectRetention.id)
        )
    )


def _check_release_preconditions(
    session: Session, contract: Contract, certificate_type: str, certificate_date: date
) -> None:
    """Order: making good defects follows a POSTED practical completion certificate."""
    if certificate_type != MAKING_GOOD_DEFECTS:
        return
    posted_pc = session.scalars(
        select(ProjectRetention).where(
            ProjectRetention.contract_id == contract.id,
            ProjectRetention.certificate_type == PRACTICAL_COMPLETION,
            ProjectRetention.status == "posted",
        )
    ).first()
    if posted_pc is None:
        raise err(
            "making_good_before_practical_completion",
            "The practical completion release must be posted before the making good defects "
            "release.",
            409,
        )
    if certificate_date < posted_pc.certificate_date:
        raise err(
            "making_good_before_practical_completion",
            f"The making good defects certificate date {certificate_date.isoformat()} is before "
            f"the practical completion certificate date {posted_pc.certificate_date.isoformat()}.",
            409,
        )


def _require_functional_currency(session: Session, contract: Contract) -> None:
    """Held is a functional-currency ledger balance and the release invoice is raised in the
    customer's currency: both the contract and the customer must be in the functional currency."""
    functional = _functional(session, contract)
    customer = session.get(Customer, contract.customer_id)
    for label, currency in (
        (f"Contract {contract.contract_number}", contract.currency_code),
        (f"Customer {customer.code}", customer.currency_code),
    ):
        if currency != functional:
            raise err(
                "retention_currency_unsupported",
                f"{label} is in {currency}; retention releases are supported only when the "
                f"contract and the customer are in the functional currency {functional}.",
            )


def _release_amount(contract: Contract, certificate_type: str, held: int) -> int:
    if held <= 0:
        raise err(
            "no_retention_held",
            "There is no retention held on this contract at the certificate date.",
            409,
            held_minor=held,
        )
    amount = (
        _half_up_share(held, contract.retention_release_1_share)
        if certificate_type == PRACTICAL_COMPLETION
        else held
    )
    if amount <= 0:
        raise err(
            "no_retention_held",
            "The release rounds to nothing at this held amount.",
            409,
            held_minor=held,
        )
    return amount


def prepare_retention_release(session: Session, user_id: int, data: Mapping) -> ProjectRetention:
    """Prepare a release on a certificate (see the module docstring); status `pending_approval`."""
    require_user(session, user_id)
    contract = get_contract(session, data.get("contract_id"))
    _require_unambiguous(session, contract)
    certificate_type = data.get("certificate_type")
    if certificate_type not in CERTIFICATE_TYPES:
        raise err(
            "invalid_certificate_type",
            f"certificate_type must be one of {', '.join(CERTIFICATE_TYPES)}.",
        )
    certificate_number = as_text(data.get("certificate_number"), "certificate_number", maximum=50)
    certificate_date = as_date(data.get("certificate_date"), "certificate_date")
    company = session.get(Company, contract.company_id)
    _require_functional_currency(session, contract)
    existing = _release_row(session, contract, certificate_type, None)
    if existing is not None:
        raise err(
            "retention_release_exists",
            f"A {certificate_type} release ({existing.certificate_number}, {existing.status}) "
            "already exists for this contract; only one release per certificate type.",
            409,
        )
    number = data.get("release_invoice_number")
    number = validate_number(session, company, "customer_invoice", number, certificate_date)
    pending_number = session.scalars(
        select(ProjectRetention.id).where(
            ProjectRetention.release_invoice_number == number,
            ProjectRetention.status != "rejected",
        )
    ).first()
    if pending_number is not None:
        raise err("number_in_use", f"The customer invoice number {number} is already in use.", 409)
    _check_release_preconditions(session, contract, certificate_type, certificate_date)
    held = _held_minor(session, contract, certificate_date)
    amount = _release_amount(contract, certificate_type, held)

    row = ProjectRetention(
        contract_id=contract.id,
        project_id=contract.project_id,
        customer_id=contract.customer_id,
        certificate_type=certificate_type,
        certificate_number=certificate_number,
        certificate_date=certificate_date,
        held_before_minor=held,
        release_minor=amount,
        release_invoice_number=number,
        status="pending_approval",
        prepared_by_user_id=user_id,
    )
    session.add(row)
    session.flush()
    audit(
        session,
        user_id,
        [contract.company_id],
        "project_retention",
        row.id,
        "prepared",
        contract_number=contract.contract_number,
        certificate_type=certificate_type,
        certificate_number=certificate_number,
        certificate_date=certificate_date,
        held_before_minor=held,
        release_minor=amount,
        release_invoice_number=number,
    )
    session.flush()
    return row


def approve_retention_release(session: Session, user_id: int, release_id: int) -> ProjectRetention:
    """Approve and post a release: re-check, create and post the release invoice."""
    require_user(session, user_id)
    row = get_retention_release(session, release_id)
    if row.status != "pending_approval":
        raise err(
            "invalid_status",
            f"The retention release is {row.status}; this action needs pending_approval.",
            409,
            status=row.status,
        )
    if row.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            "The retention release must be approved by a different user from the preparer.",
            403,
        )
    contract = get_contract(session, row.contract_id)
    _require_unambiguous(session, contract)
    _require_functional_currency(session, contract)
    _check_release_preconditions(session, contract, row.certificate_type, row.certificate_date)
    held = _held_minor(session, contract, row.certificate_date)
    if held != row.held_before_minor:
        raise err(
            "retention_stale",
            f"Retention held at {row.certificate_date.isoformat()} is now {held}, not "
            f"{row.held_before_minor} as when the release was prepared; reject it and prepare "
            "it again.",
            409,
            held_now_minor=held,
            held_before_minor=row.held_before_minor,
        )
    invoice = create_and_post_retention_release_invoice(
        session,
        company_id=contract.company_id,
        customer_id=contract.customer_id,
        project_id=contract.project_id,
        invoice_number=row.release_invoice_number,
        invoice_date=row.certificate_date,
        amount_minor=row.release_minor,
        prepared_by_user_id=row.prepared_by_user_id,
        approved_by_user_id=user_id,
        description=f"Retention release, certificate {row.certificate_number}",
        contract_reference=contract.contract_number,
    )
    row.customer_invoice_id = invoice.id
    row.approved_by_user_id = user_id
    row.approved_at = utc_now()
    row.status = "posted"
    session.flush()
    journal = session.get(JournalHeader, invoice.journal_id)
    for verb in ("approved", "posted"):
        audit(
            session,
            user_id,
            [contract.company_id],
            "project_retention",
            row.id,
            verb,
            contract_number=contract.contract_number,
            certificate_type=row.certificate_type,
            certificate_number=row.certificate_number,
            release_minor=row.release_minor,
            invoice_number=invoice.invoice_number,
            journal_number=journal.journal_number,
        )
    session.flush()
    return row


def reject_retention_release(
    session: Session, user_id: int, release_id: int, reason: object
) -> ProjectRetention:
    """Reject a pending release (approver != preparer, 5 to 500 character reason)."""
    row = get_retention_release(session, release_id)
    return reject_record(session, user_id, row, reason, "retention release", "project_retention")
