"""Customer contracts, milestones and the contract FX summary (Day 5 AC9; Day 6 extends).

Inputs, outputs and rules
-------------------------
`create_contract(session, user_id, data)` registers a contract with its milestones.
    data: company_id, contract_number (`CT-{UK|EU|ME}-YYYY-NNN`, the prefix must be the company's),
    customer_id and project_id (both of the company; the customer active), title, currency_code
    (active), contract_value_minor (> 0), signed_on, milestones: [{code, description,
    share_percent, amount_minor, planned_on?}]. The signing rate is LOOKED UP (`rate_for`, exact
    date) for
    `signed_on` and stored; a functional-currency contract stores "1.0000"; a missing rate is 422
    `rate_not_found`. Milestone codes are unique, shares (2 dp) add to 100.00, amounts add to the
    value. Audit `contract.created`.
    Day 6 (AC2) optional terms; a caller passing none gets exactly the Day 5 behaviour:
    `billing_basis` `milestones` (default; at least one milestone, every Day 5 rule) or
    `applications` (interim applications: milestones optional, but any given are validated as on
    Day 5 and must add up); `retention_rate` (0-20, 2 dp text, default "0.00");
    `retention_release_1_share` (above 0, below 100, 2 dp, default "50.00");
    `defects_period_months` (0-60, default 12); `expected_completion_on` (optional date);
    milestone `planned_on` (optional date). 422 `invalid_billing_basis`, `invalid_retention_rate`,
    `invalid_release_share`, `invalid_defects_period`.

`link_milestone_invoice(session, user_id, contract_id, milestone_id, customer_invoice_id)` links one
    APPROVED standard (not retention_release) customer invoice of the contract's company, customer
    and currency whose gross amount
    (amount due + retention) equals the milestone amount; the invoice may be linked to one
    milestone only, a milestone is linked once. Audit `contract.milestone_linked`.

`contract_fx_summary(session, contract_id, as_at)` computes the 17 contract figures of the bar's
    EUR 2m contract at a date from the ledger, the sub-ledger and the rates. The attributes carry
    the YAML key names (`m1_invoiced_eur_minor` ...); generically they mean:

    - `m1_invoiced_*`: invoiced to date (Sum of the linked invoices dated <= as_at: gross in the
      contract currency, functional gross at the invoice rates);
    - `receipt_*`: approved receipts allocated to those invoices with GL date <= as_at (amount
      allocated; functional received = HALF_UP(allocated x receipt rate), the receipt's own
      functional amount when the receipt has one allocation); `debtor_cleared_*` the carrying amount
      cleared; `realised_fx_minor` = sum of (functional received - carrying cleared), gain +;
    - `open_debtor_*`: the invoices' trade-debtor items (account 1100) of `monetary_items`
      EXCLUDING the revaluation journal dated as_at, so that the figures are the same whether a
      revaluation for that date is absent, proposed or posted; revalued = HALF_UP(open x closing
      rate); `unrealised_fx_on_debtor_minor` = revalued - carrying before revaluation;
    - unbilled = value - invoiced; at signing = HALF_UP(unbilled x signing rate); at closing =
      HALF_UP(unbilled x rate of as_at); `fx_movement_..._not_posted_minor` = at closing - at
      signing. It is an ECONOMIC exposure: nothing here writes a journal;
    - `recognised_fx_from_contract_in_october_minor` = realised FX of receipts dated in the calendar
      month of as_at (up to as_at) + unrealised on the debtor.

    The closing rate is the `exchange_rates` row of as_at (422 `rate_not_found` when absent).
    A functional-currency contract has no FX: rates are 1.0000 and every FX figure is 0.

Nothing here commits; errors are `DocumentError`.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ar.balances import calculate_outstanding_balance
from app.engines.fx.positions import monetary_items
from app.engines.fx.revaluation import calculate_unrealised_fx
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.engines.treasury._common import (
    MAX_AMOUNT_MINOR,
    as_date,
    as_int,
    as_text,
    audit,
    company_prefix,
    err,
    get_company,
    month_start,
    require_currency,
    require_user,
)
from app.models import (
    Company,
    Contract,
    ContractMilestone,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    Project,
    ReceiptAllocation,
)
from app.models.project_finance import (
    BILLING_BASES,
    DEFAULT_DEFECTS_PERIOD_MONTHS,
    DEFAULT_RELEASE_1_SHARE,
    DEFAULT_RETENTION_RATE,
)

CONTRACT_NUMBER = re.compile(r"^CT-(UK|EU|ME)-\d{4}-\d{3}\Z")
SHARE_PERCENT = re.compile(r"^\d{1,3}(\.\d{1,2})?\Z")
ONE_HUNDRED = Decimal("100.00")
FIGURE_KEYS = (
    "contract_value_eur_minor",
    "contract_gbp_at_signing_reference_minor",
    "m1_invoiced_eur_minor",
    "m1_invoiced_gbp_minor",
    "receipt_eur_minor",
    "receipt_gbp_at_0_8710_minor",
    "debtor_cleared_at_carrying_rate_minor",
    "realised_fx_minor",
    "open_debtor_at_31_oct_eur_minor",
    "open_debtor_carrying_before_revaluation_minor",
    "open_debtor_revalued_at_0_8725_minor",
    "unrealised_fx_on_debtor_minor",
    "unbilled_contract_value_eur_minor",
    "unbilled_exposure_at_signing_rate_minor",
    "unbilled_exposure_at_closing_rate_minor",
    "fx_movement_on_unbilled_exposure_since_signing_not_posted_minor",
    "recognised_fx_from_contract_in_october_minor",
)


# --- register -----------------------------------------------------------------------------------


def _share(value: object, label: str) -> str:
    """A milestone share as 2 dp text (accepts '40', '40.5', 40, Decimal; never a float)."""
    if isinstance(value, bool) or isinstance(value, float):
        raise err("invalid_share", f"{label}: share_percent must be text such as '40.00'.")
    text = format(value, "f") if isinstance(value, Decimal) else str(value).strip()
    if not SHARE_PERCENT.match(text):
        raise err("invalid_share", f"{label}: share_percent must be a percentage with 2 dp.")
    share = Decimal(text)
    if not Decimal(0) < share <= ONE_HUNDRED:
        raise err("invalid_share", f"{label}: share_percent must be above 0 and at most 100.")
    return format(share.quantize(Decimal("0.01")), "f")


def _two_dp(
    value: object,
    field: str,
    code: str,
    low: Decimal,
    high: Decimal,
    *,
    open_low: bool,
    open_high: bool,
) -> str:
    """A percentage as 2 dp text (never a float), between `low` and `high`."""
    if isinstance(value, bool) or isinstance(value, float):
        raise err(code, f"{field} must be text such as '5.00', not a float.")
    text = format(value, "f") if isinstance(value, Decimal) else str(value).strip()
    if not SHARE_PERCENT.match(text):
        raise err(code, f"{field} must be a percentage with at most 2 decimal places.")
    number = Decimal(text)
    below = number <= low if open_low else number < low
    above = number >= high if open_high else number > high
    if below or above:
        raise err(code, f"{field} {text} is outside the allowed range.")
    return format(number.quantize(Decimal("0.01")), "f")


def _retention_terms(data: Mapping) -> dict:
    """Retention terms of a contract with their defaults (Day 6 AC2)."""
    rate = data.get("retention_rate")
    share = data.get("retention_release_1_share")
    months = data.get("defects_period_months")
    if months is None:
        months = DEFAULT_DEFECTS_PERIOD_MONTHS
    elif isinstance(months, bool) or not isinstance(months, int) or not 0 <= months <= 60:
        raise err("invalid_defects_period", "defects_period_months must be a whole number 0 to 60.")
    return {
        "retention_rate": DEFAULT_RETENTION_RATE
        if rate is None
        else _two_dp(
            rate,
            "retention_rate",
            "invalid_retention_rate",
            Decimal(0),
            Decimal(20),
            open_low=False,
            open_high=False,
        ),
        "retention_release_1_share": DEFAULT_RELEASE_1_SHARE
        if share is None
        else _two_dp(
            share,
            "retention_release_1_share",
            "invalid_release_share",
            Decimal(0),
            Decimal(100),
            open_low=True,
            open_high=True,
        ),
        "defects_period_months": months,
        "expected_completion_on": as_date(
            data.get("expected_completion_on"), "expected_completion_on", required=False
        ),
    }


def _parse_milestones(raw: object, value_minor: int, *, required: bool = True) -> list[dict]:
    if not required and (raw is None or (isinstance(raw, list | tuple) and not raw)):
        return []
    if not isinstance(raw, list | tuple) or not raw:
        raise err("milestones_required", "A contract needs at least one milestone.")
    parsed: list[dict] = []
    seen: set[str] = set()
    for number, item in enumerate(raw, start=1):
        label = f"Milestone {number}"
        if not isinstance(item, Mapping):
            raise err("invalid_milestone", f"{label}: must be an object.")
        code = as_text(item.get("code"), f"{label} code", maximum=20)
        if code in seen:
            raise err("milestone_code_duplicate", f"{label}: code {code} is used twice.")
        seen.add(code)
        parsed.append(
            {
                "code": code,
                "description": as_text(
                    item.get("description"), f"{label} description", maximum=200
                ),
                "share_percent": _share(item.get("share_percent"), label),
                "amount_minor": as_int(
                    item.get("amount_minor"), f"{label} amount_minor", 1, MAX_AMOUNT_MINOR
                ),
                "planned_on": as_date(
                    item.get("planned_on"), f"{label} planned_on", required=False
                ),
            }
        )
    shares = sum((Decimal(m["share_percent"]) for m in parsed), Decimal(0))
    if shares != ONE_HUNDRED:
        raise err(
            "milestone_shares_invalid",
            f"Milestone shares add to {shares}, not 100.00.",
            422,
            total=format(shares, "f"),
        )
    total = sum(m["amount_minor"] for m in parsed)
    if total != value_minor:
        raise err(
            "milestone_amounts_invalid",
            f"Milestone amounts add to {total}, not the contract value {value_minor}.",
            422,
            total_minor=total,
            contract_value_minor=value_minor,
        )
    return parsed


def create_contract(session: Session, user_id: int, data: Mapping) -> Contract:
    """Register a contract with its milestones (see the module docstring)."""
    require_user(session, user_id)
    company = get_company(session, data)
    number = as_text(data.get("contract_number"), "contract_number", maximum=20)
    match = CONTRACT_NUMBER.match(number)
    if not match:
        raise err(
            "invalid_contract_number",
            "Contract number must look like CT-UK-2026-007 (CT-UK|EU|ME-YYYY-NNN).",
        )
    if match.group(1) != company_prefix(company):
        raise err(
            "contract_number_company_mismatch",
            f"Contract number {number} must carry the prefix {company_prefix(company)} of "
            f"{company.code}.",
        )
    if session.scalars(select(Contract.id).where(Contract.contract_number == number)).first():
        raise err("duplicate_contract_number", f"Contract {number} already exists.", 409)
    customer_id = data.get("customer_id")
    customer = session.get(Customer, customer_id) if isinstance(customer_id, int) else None
    if customer is None or customer.company_id != company.id:
        raise err("unknown_customer", "The customer must be a customer of the contract company.")
    if not customer.is_active:
        raise err("customer_inactive", f"Customer {customer.code} is not active.")
    project_id = data.get("project_id")
    project = session.get(Project, project_id) if isinstance(project_id, int) else None
    if project is None or project.company_id != company.id:
        raise err("unknown_project", "The project must be a project of the contract company.")
    currency = require_currency(session, data.get("currency_code"))
    value = as_int(data.get("contract_value_minor"), "contract_value_minor", 1, MAX_AMOUNT_MINOR)
    signed_on = as_date(data.get("signed_on"), "signed_on")
    title = as_text(data.get("title"), "title", maximum=200)
    basis = data.get("billing_basis")
    if basis is None:
        basis = "milestones"
    if basis not in BILLING_BASES:
        raise err(
            "invalid_billing_basis", f"billing_basis must be one of {', '.join(BILLING_BASES)}."
        )
    terms = _retention_terms(data)
    milestones = _parse_milestones(data.get("milestones"), value, required=basis == "milestones")
    signing_rate = rate_for(session, currency, company.functional_currency_code, signed_on)

    contract = Contract(
        company_id=company.id,
        contract_number=number,
        customer_id=customer.id,
        project_id=project.id,
        title=title,
        currency_code=currency,
        contract_value_minor=value,
        signed_on=signed_on,
        signing_rate=signing_rate,
        status="active",
        billing_basis=basis,
        created_by_user_id=user_id,
        **terms,
    )
    session.add(contract)
    session.flush()
    for milestone in milestones:
        session.add(ContractMilestone(contract_id=contract.id, **milestone))
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "contract",
        contract.id,
        "created",
        contract_number=number,
        customer=customer.code,
        project=project.code,
        currency_code=currency,
        contract_value_minor=value,
        signing_rate=signing_rate,
        milestones=len(milestones),
        billing_basis=basis,
        retention_rate=terms["retention_rate"],
        retention_release_1_share=terms["retention_release_1_share"],
        defects_period_months=terms["defects_period_months"],
        expected_completion_on=terms["expected_completion_on"],
    )
    session.flush()
    return contract


def get_contract(session: Session, contract_id: int) -> Contract:
    """The contract, or 404 `not_found`."""
    contract = session.get(Contract, contract_id) if isinstance(contract_id, int) else None
    if contract is None:
        raise err("not_found", "Contract not found.", 404)
    return contract


def list_milestones(session: Session, contract_id: int) -> list[ContractMilestone]:
    """The contract's milestones in registration order."""
    return list(
        session.scalars(
            select(ContractMilestone)
            .where(ContractMilestone.contract_id == contract_id)
            .order_by(ContractMilestone.id)
        )
    )


@dataclass(frozen=True)
class ContractRow:
    """A contract with its milestone counts (the list screen's `milestones_count` and
    `milestones_linked_count`)."""

    contract: Contract
    milestones_count: int
    milestones_linked_count: int


def list_contracts(
    session: Session,
    company_ids: Iterable[int] | None = None,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ContractRow], int]:
    """`(rows, total)`: contracts of the given companies (all when None), newest signed first."""
    query = select(Contract)
    if company_ids is not None:
        query = query.where(Contract.company_id.in_(list(company_ids)))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    contracts = list(
        session.scalars(
            query.order_by(Contract.signed_on.desc(), Contract.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    rows = []
    for contract in contracts:
        count, linked = session.execute(
            select(func.count(), func.count(ContractMilestone.customer_invoice_id)).where(
                ContractMilestone.contract_id == contract.id
            )
        ).one()
        rows.append(ContractRow(contract, int(count), int(linked)))
    return rows, int(total)


def link_milestone_invoice(
    session: Session,
    user_id: int,
    contract_id: int,
    milestone_id: int,
    customer_invoice_id: int,
) -> ContractMilestone:
    """Link an approved customer invoice to a milestone (once). See the module docstring."""
    require_user(session, user_id)
    contract = get_contract(session, contract_id)
    milestone = (
        session.get(ContractMilestone, milestone_id) if isinstance(milestone_id, int) else None
    )
    if milestone is None or milestone.contract_id != contract.id:
        raise err("not_found", "Milestone not found on this contract.", 404)
    if milestone.customer_invoice_id is not None:
        raise err(
            "milestone_already_linked",
            f"Milestone {milestone.code} is already linked to an invoice.",
            409,
        )
    invoice = (
        session.get(CustomerInvoice, customer_invoice_id)
        if isinstance(customer_invoice_id, int) and not isinstance(customer_invoice_id, bool)
        else None
    )
    if invoice is None or invoice.company_id != contract.company_id:
        raise err("unknown_invoice", "The invoice must be an invoice of the contract company.")
    if invoice.invoice_kind != "standard":
        raise err(
            "invoice_kind_not_linkable",
            f"Invoice {invoice.invoice_number} is a {invoice.invoice_kind} invoice; only a "
            "standard invoice can be linked to a milestone.",
        )
    if invoice.status != "approved":
        raise err(
            "invoice_not_approved",
            f"Invoice {invoice.invoice_number} is {invoice.status}; only an approved invoice "
            "can be linked.",
        )
    if invoice.customer_id != contract.customer_id:
        raise err(
            "customer_mismatch",
            f"Invoice {invoice.invoice_number} is not an invoice of the contract's customer.",
        )
    if invoice.currency_code != contract.currency_code:
        raise err(
            "currency_mismatch",
            f"Invoice {invoice.invoice_number} is in {invoice.currency_code}, the contract is in "
            f"{contract.currency_code}.",
        )
    gross = invoice.amount_due_minor + invoice.retention_minor
    if gross != milestone.amount_minor:
        raise err(
            "amount_mismatch",
            f"Invoice {invoice.invoice_number} grosses {gross}; milestone {milestone.code} is "
            f"{milestone.amount_minor}.",
            422,
            invoice_gross_minor=gross,
            milestone_amount_minor=milestone.amount_minor,
        )
    other = session.scalars(
        select(ContractMilestone).where(ContractMilestone.customer_invoice_id == invoice.id)
    ).first()
    if other is not None:
        raise err(
            "invoice_already_linked",
            f"Invoice {invoice.invoice_number} is already linked to a milestone.",
            409,
        )
    milestone.customer_invoice_id = invoice.id
    milestone.linked_by_user_id = user_id
    milestone.linked_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [contract.company_id],
        "contract",
        contract.id,
        "milestone_linked",
        contract_number=contract.contract_number,
        milestone=milestone.code,
        invoice_number=invoice.invoice_number,
        amount_minor=milestone.amount_minor,
    )
    session.flush()
    return milestone


# --- FX summary ---------------------------------------------------------------------------------


def linked_invoices(session: Session, contract_id: int, as_at: date) -> list[CustomerInvoice]:
    """The contract's linked, approved invoices dated on or before `as_at`, oldest first."""
    return list(
        session.scalars(
            select(CustomerInvoice)
            .join(ContractMilestone, ContractMilestone.customer_invoice_id == CustomerInvoice.id)
            .where(
                ContractMilestone.contract_id == contract_id,
                CustomerInvoice.status == "approved",
                CustomerInvoice.invoice_date <= as_at,
            )
            .order_by(CustomerInvoice.invoice_date, CustomerInvoice.id)
        )
    )


def invoiced_minor(invoices: list[CustomerInvoice]) -> tuple[int, int]:
    """`(gross, functional gross)` of invoices (gross = amount due + retention)."""
    return (
        sum(invoice.gross_minor for invoice in invoices),
        sum(invoice.functional_gross_minor for invoice in invoices),
    )


def unbilled_minor(session: Session, contract: Contract, as_at: date) -> int:
    """Contract value less the gross of the linked invoices dated on or before `as_at`."""
    return (
        contract.contract_value_minor
        - invoiced_minor(linked_invoices(session, contract.id, as_at))[0]
    )


@dataclass(frozen=True)
class ContractReceiptLine:
    """One approved receipt allocation to a linked invoice (GL date <= as_at)."""

    receipt_number: str
    receipt_date: date
    invoice_number: str
    allocated_minor: int
    functional_received_minor: int
    carrying_cleared_minor: int

    @property
    def realised_fx_minor(self) -> int:
        return self.functional_received_minor - self.carrying_cleared_minor


def _receipt_lines(
    session: Session, invoices: list[CustomerInvoice], as_at: date
) -> list[ContractReceiptLine]:
    if not invoices:
        return []
    numbers = {invoice.id: invoice.invoice_number for invoice in invoices}
    rows = session.execute(
        select(ReceiptAllocation, CustomerReceipt)
        .join(CustomerReceipt, CustomerReceipt.id == ReceiptAllocation.customer_receipt_id)
        .where(
            ReceiptAllocation.customer_invoice_id.in_(list(numbers)),
            CustomerReceipt.status == "approved",
            CustomerReceipt.receipt_date <= as_at,
        )
        .order_by(CustomerReceipt.receipt_date, CustomerReceipt.id, ReceiptAllocation.id)
    ).all()
    counts = {
        receipt_id: int(count)
        for receipt_id, count in session.execute(
            select(ReceiptAllocation.customer_receipt_id, func.count())
            .where(ReceiptAllocation.customer_receipt_id.in_({r.id for _, r in rows} or {-1}))
            .group_by(ReceiptAllocation.customer_receipt_id)
        )
    }
    lines = []
    for allocation, receipt in rows:
        functional = (
            receipt.functional_amount_minor
            if counts.get(receipt.id) == 1
            else convert_half_up(allocation.amount_minor, receipt.receipt_rate)
        )
        lines.append(
            ContractReceiptLine(
                receipt_number=receipt.receipt_number,
                receipt_date=receipt.receipt_date,
                invoice_number=numbers[allocation.customer_invoice_id],
                allocated_minor=allocation.amount_minor,
                functional_received_minor=functional,
                carrying_cleared_minor=allocation.carrying_minor,
            )
        )
    return lines


def _open_debtor(
    session: Session, company: Company, invoices: list[CustomerInvoice], as_at: date
) -> tuple[int, int]:
    """`(open balance in the contract currency, carrying before the revaluation dated as_at)`."""
    if not invoices:
        return 0, 0
    if invoices[0].currency_code == company.functional_currency_code:
        balances = [calculate_outstanding_balance(session, i.id, as_at) for i in invoices]
        return (
            sum(b.outstanding_minor for b in balances),
            sum(b.outstanding_carrying_minor for b in balances),
        )
    ids = {invoice.id for invoice in invoices}
    items = [
        item
        for item in monetary_items(session, company.id, as_at, exclude_revaluation_dated=as_at)
        if item.account_code == "1100" and item.customer_invoice_id in ids
    ]
    return (
        sum(item.transaction_balance_minor for item in items),
        sum(item.carrying_minor for item in items),
    )


@dataclass(frozen=True)
class MilestoneFxRow:
    """A milestone at the as-at date. `invoiced_*` are zero while no invoice dated on or before
    as_at is linked; `outstanding_minor` is the open balance of the linked invoice."""

    id: int
    code: str
    description: str
    share_percent: str
    amount_minor: int
    customer_invoice_id: int | None
    invoice_number: str | None
    invoiced_minor: int
    functional_invoiced_minor: int
    received_minor: int
    outstanding_minor: int


@dataclass
class ContractFxSummary:
    """The contract FX summary at `as_at`. The 17 figures are the attributes named as the YAML keys
    (`figures()` returns them in the YAML order)."""

    contract_id: int
    contract_number: str
    as_at: date
    currency_code: str
    functional_currency: str
    signing_rate: str
    closing_rate: str
    contract_value_eur_minor: int
    contract_gbp_at_signing_reference_minor: int
    m1_invoiced_eur_minor: int
    m1_invoiced_gbp_minor: int
    receipt_eur_minor: int
    receipt_gbp_at_0_8710_minor: int
    debtor_cleared_at_carrying_rate_minor: int
    realised_fx_minor: int
    open_debtor_at_31_oct_eur_minor: int
    open_debtor_carrying_before_revaluation_minor: int
    open_debtor_revalued_at_0_8725_minor: int
    unrealised_fx_on_debtor_minor: int
    unbilled_contract_value_eur_minor: int
    unbilled_exposure_at_signing_rate_minor: int
    unbilled_exposure_at_closing_rate_minor: int
    fx_movement_on_unbilled_exposure_since_signing_not_posted_minor: int
    recognised_fx_from_contract_in_october_minor: int
    milestones: list[MilestoneFxRow] = field(default_factory=list)
    receipts: list[ContractReceiptLine] = field(default_factory=list)

    def figures(self) -> dict[str, int]:
        return {key: getattr(self, key) for key in FIGURE_KEYS}


def contract_fx_summary(session: Session, contract_id: int, as_at: date) -> ContractFxSummary:
    """The 17 figures of the contract at `as_at` (see the module docstring)."""
    if not isinstance(as_at, date) or hasattr(as_at, "hour"):
        raise err("invalid_date", "as_at must be a date (YYYY-MM-DD).")
    contract = get_contract(session, contract_id)
    company = session.get(Company, contract.company_id)
    functional = company.functional_currency_code
    closing_rate = rate_for(session, contract.currency_code, functional, as_at)
    invoices = linked_invoices(session, contract.id, as_at)
    gross, functional_gross = invoiced_minor(invoices)
    receipts = _receipt_lines(session, invoices, as_at)
    received = sum(line.allocated_minor for line in receipts)
    functional_received = sum(line.functional_received_minor for line in receipts)
    cleared = sum(line.carrying_cleared_minor for line in receipts)
    realised = sum(line.realised_fx_minor for line in receipts)
    realised_in_month = sum(
        line.realised_fx_minor for line in receipts if line.receipt_date >= month_start(as_at)
    )
    open_minor, carrying = _open_debtor(session, company, invoices, as_at)
    revalued, unrealised = calculate_unrealised_fx(open_minor, carrying, closing_rate)
    unbilled = contract.contract_value_minor - gross
    at_signing = convert_half_up(unbilled, contract.signing_rate)
    at_closing = convert_half_up(unbilled, closing_rate)

    milestone_rows = []
    by_invoice = {invoice.id: invoice for invoice in invoices}
    receipts_by_invoice: dict[str, int] = {}
    for line in receipts:
        receipts_by_invoice[line.invoice_number] = (
            receipts_by_invoice.get(line.invoice_number, 0) + line.allocated_minor
        )
    for milestone in list_milestones(session, contract.id):
        invoice = by_invoice.get(milestone.customer_invoice_id or -1)
        got = receipts_by_invoice.get(invoice.invoice_number, 0) if invoice else 0
        milestone_rows.append(
            MilestoneFxRow(
                id=milestone.id,
                code=milestone.code,
                description=milestone.description,
                share_percent=milestone.share_percent,
                amount_minor=milestone.amount_minor,
                customer_invoice_id=milestone.customer_invoice_id,
                invoice_number=invoice.invoice_number if invoice else None,
                invoiced_minor=invoice.gross_minor if invoice else 0,
                functional_invoiced_minor=invoice.functional_gross_minor if invoice else 0,
                received_minor=got,
                outstanding_minor=(invoice.amount_due_minor - got) if invoice else 0,
            )
        )

    return ContractFxSummary(
        contract_id=contract.id,
        contract_number=contract.contract_number,
        as_at=as_at,
        currency_code=contract.currency_code,
        functional_currency=functional,
        signing_rate=contract.signing_rate,
        closing_rate=closing_rate,
        contract_value_eur_minor=contract.contract_value_minor,
        contract_gbp_at_signing_reference_minor=convert_half_up(
            contract.contract_value_minor, contract.signing_rate
        ),
        m1_invoiced_eur_minor=gross,
        m1_invoiced_gbp_minor=functional_gross,
        receipt_eur_minor=received,
        receipt_gbp_at_0_8710_minor=functional_received,
        debtor_cleared_at_carrying_rate_minor=cleared,
        realised_fx_minor=realised,
        open_debtor_at_31_oct_eur_minor=open_minor,
        open_debtor_carrying_before_revaluation_minor=carrying,
        open_debtor_revalued_at_0_8725_minor=revalued,
        unrealised_fx_on_debtor_minor=unrealised,
        unbilled_contract_value_eur_minor=unbilled,
        unbilled_exposure_at_signing_rate_minor=at_signing,
        unbilled_exposure_at_closing_rate_minor=at_closing,
        fx_movement_on_unbilled_exposure_since_signing_not_posted_minor=at_closing - at_signing,
        recognised_fx_from_contract_in_october_minor=realised_in_month + unrealised,
        milestones=milestone_rows,
        receipts=receipts,
    )


__all__ = [
    "FIGURE_KEYS",
    "ContractFxSummary",
    "ContractReceiptLine",
    "ContractRow",
    "MilestoneFxRow",
    "contract_fx_summary",
    "create_contract",
    "get_contract",
    "invoiced_minor",
    "link_milestone_invoice",
    "linked_invoices",
    "list_contracts",
    "list_milestones",
    "unbilled_minor",
]
