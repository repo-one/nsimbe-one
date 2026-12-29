"""Drill-down from a statement figure to its ledger entries (Day 8, plan AC3). Read-only.

`drill_line(session, company_id, statement, line_code, *, date_from=None, date_to, column="amount")`
returns a `LineDrill`:
- a subtotal drills to its component lines (`components`, each with its amount; their sum is the
  line);
- any other line drills to its accounts (`accounts`; their `amount_minor` sum is the line). Each
  `DrillAccount` carries the range its ledger entries are read over (`date_from` None = from the
  beginning), a `sign` and, for the cash flow, the account's opening and closing balances (net
  debit) and movement, so that
  `amount_minor == sign * (sum of debits - credits of drill_account(...) over that range)`;
- the line `unmapped_accounts` drills to the accounts the definition does not cover, and a cash-flow
  `unclassified_movement` to the accounts that explain it;
- `tax` has nothing behind it: `kind` is `none`.
`column` picks a comparative: `ytd` (P&L, cash flow) or `prior_month_end` (balance sheet). For a
balance sheet `date_from` is ignored (`date_to` is the as-at date).

`drill_account(session, company_id, account_id, date_from, date_to, *, source=None)` returns the
account's ledger entries in the range (Day 2's account ledger) with the journal id and number, the
journal's source and the source document (supplier invoice, payment, customer invoice, receipt,
payroll run, expense claim) where one exists.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger import queries
from app.engines.reporting.cash_flow import compute_cf
from app.engines.reporting.definitions import (
    BS_DEFINITION,
    DEFINITION_BY_STATEMENT,
    PL_DEFINITION,
    Definition,
    load_definition,
)
from app.engines.reporting.statements import (
    UNMAPPED_CODE,
    Computed,
    Contribution,
    compute_bs,
    compute_pl,
    financial_year_bounds,
    get_company,
    prior_month_end,
    require_range,
)
from app.models import (
    CustomerInvoice,
    CustomerReceipt,
    ExpenseReimbursementBatch,
    ExpenseReport,
    JournalHeader,
    PayrollRun,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
)


@dataclass(frozen=True)
class DrillAccount:
    account_id: int
    code: str
    name: str
    account_type: str
    amount_minor: int
    date_from: date | None
    date_to: date
    sign: int
    opening_minor: int | None = None  # cash flow only (net debit)
    closing_minor: int | None = None
    movement_minor: int | None = None  # closing - opening (net debit)
    source: str | None = None


@dataclass(frozen=True)
class DrillComponent:
    code: str
    label: str
    amount_minor: int


@dataclass(frozen=True)
class LineDrill:
    company_id: int
    currency_code: str
    statement: str
    line_code: str
    label: str
    column: str
    date_from: date | None
    date_to: date
    kind: str  # 'accounts' | 'components' | 'none'
    amount_minor: int
    accounts: list[DrillAccount] = field(default_factory=list)
    components: list[DrillComponent] = field(default_factory=list)


@dataclass(frozen=True)
class SourceDocumentRef:
    type: str
    id: int
    number: str


@dataclass(frozen=True)
class DrillEntry:
    entry_id: int
    gl_date: date
    journal_id: int
    journal_number: str | None
    line_number: int
    description: str | None
    journal_source: str
    source_document: SourceDocumentRef | None
    project_code: str | None
    counterparty_code: str | None
    reference: str | None
    bank_ref: str | None
    debit_minor: int
    credit_minor: int
    net_debit_minor: int


@dataclass(frozen=True)
class AccountDrill:
    company_id: int
    currency_code: str
    account_id: int
    code: str
    name: str
    account_type: str
    date_from: date | None
    date_to: date
    source: str | None
    opening_net_debit_minor: int
    entries: list[DrillEntry]
    total_debit_minor: int
    total_credit_minor: int
    total_net_debit_minor: int


def _computed(
    session: Session,
    company_id: int,
    statement: str,
    date_from: date | None,
    date_to: date,
    column: str,
) -> tuple[Definition, Computed, date | None, date]:
    company = get_company(session, company_id)
    if statement not in DEFINITION_BY_STATEMENT:
        raise DocumentError("validation_error", "statement must be pl, bs or cf.", 422)
    definition = load_definition(session, DEFINITION_BY_STATEMENT[statement])
    if statement == "bs":
        as_at = date_to
        if column == "prior_month_end":
            as_at = prior_month_end(date_to)
        elif column != "amount":
            raise DocumentError("validation_error", "Unknown column for a balance sheet.", 422)
        fy_start, _ = financial_year_bounds(company, as_at)
        pl = load_definition(session, PL_DEFINITION)
        return (
            definition,
            compute_bs(session, company_id, definition, pl, as_at, fy_start),
            None,
            as_at,
        )
    if date_from is None:
        raise DocumentError("validation_error", "date_from is required.", 422)
    fy_start, _ = require_range(company, date_from, date_to)
    if column == "ytd":
        date_from = fy_start
    elif column != "amount":
        raise DocumentError("validation_error", "Unknown column for this statement.", 422)
    if statement == "pl":
        return (
            definition,
            compute_pl(session, company_id, definition, date_from, date_to),
            date_from,
            date_to,
        )
    bs = load_definition(session, BS_DEFINITION)
    pl = load_definition(session, PL_DEFINITION)
    return (
        definition,
        compute_cf(session, company_id, definition, bs, pl, date_from, date_to),
        date_from,
        date_to,
    )


def _drill_account(item: Contribution) -> DrillAccount:
    movement = (
        item.closing_minor - item.opening_minor
        if item.opening_minor is not None and item.closing_minor is not None
        else None
    )
    return DrillAccount(
        account_id=item.account.id,
        code=item.account.code,
        name=item.account.name,
        account_type=item.account.account_type,
        amount_minor=item.amount_minor,
        date_from=item.date_from,
        date_to=item.date_to,
        sign=item.sign,
        opening_minor=item.opening_minor,
        closing_minor=item.closing_minor,
        movement_minor=movement,
        source=item.source,
    )


def drill_line(
    session: Session,
    company_id: int,
    statement: str,
    line_code: str,
    *,
    date_from: date | None = None,
    date_to: date,
    column: str = "amount",
) -> LineDrill:
    definition, computed, start, end = _computed(
        session, company_id, statement, date_from, date_to, column
    )
    company = get_company(session, company_id)
    base = {
        "company_id": company_id,
        "currency_code": company.functional_currency_code,
        "statement": statement,
        "line_code": line_code,
        "column": column,
        "date_from": start,
        "date_to": end,
    }
    if line_code == UNMAPPED_CODE:
        accounts = [
            DrillAccount(
                account_id=item.account_id,
                code=item.code,
                name=item.name,
                account_type=item.account_type,
                amount_minor=item.amount_minor,
                date_from=start if statement != "bs" else None,
                date_to=end,
                sign=1 if item.account_type in ("asset", "liability") and statement == "bs" else -1,
            )
            for item in computed.unmapped
            if item.amount_minor
        ]
        return LineDrill(
            **base,
            label="Unmapped accounts",
            kind="accounts",
            amount_minor=sum(a.amount_minor for a in accounts),
            accounts=accounts,
        )
    line = definition.line(line_code)
    if line is None:
        raise DocumentError("not_found", f"Line {line_code} is not on this statement.", 404)
    amount = computed.values[line_code]
    if line.line_type == "subtotal":
        components = []
        for code in line.components:
            component = definition.line(code)
            components.append(
                DrillComponent(code, component.label if component else code, computed.values[code])
            )
        return LineDrill(
            **base, label=line.label, kind="components", amount_minor=amount, components=components
        )
    items = computed.contributions.get(line_code, [])
    if not items and line.line_type == "fixed" and amount == 0 and line_code == "tax":
        return LineDrill(**base, label=line.label, kind="none", amount_minor=amount)
    return LineDrill(
        **base,
        label=line.label,
        kind="accounts",
        amount_minor=amount,
        accounts=[_drill_account(item) for item in items],
    )


# --- account drill ---------------------------------------------------------------------------

_SOURCE_MODELS = (
    (SupplierInvoice, "supplier_invoice", "supplier_invoice_number"),
    (SupplierCreditNote, "supplier_credit_note", "credit_note_number"),
    (SupplierPayment, "supplier_payment", "payment_number"),
    (CustomerInvoice, "customer_invoice", "invoice_number"),
    (CustomerReceipt, "customer_receipt", "receipt_number"),
    (ExpenseReport, "expense_claim", "claim_number"),
    (ExpenseReimbursementBatch, "expense_reimbursement", "batch_number"),
)


def _source_documents(session: Session, journal_ids: set[int]) -> dict[int, SourceDocumentRef]:
    """journal id -> the sub-ledger document it was posted from (Days 3-7), where one exists."""
    found: dict[int, SourceDocumentRef] = {}
    if not journal_ids:
        return found
    for run in session.scalars(
        select(PayrollRun).where(
            (PayrollRun.journal_id.in_(journal_ids))
            | (PayrollRun.net_pay_journal_id.in_(journal_ids))
        )
    ):
        for journal_id in (run.journal_id, run.net_pay_journal_id):
            if journal_id in journal_ids:
                found[journal_id] = SourceDocumentRef("payroll_run", run.id, run.run_number)
    for model, kind, number in _SOURCE_MODELS:
        for journal_id, row_id, doc_number in session.execute(
            select(model.journal_id, model.id, getattr(model, number)).where(
                model.journal_id.in_(journal_ids)
            )
        ):
            found[journal_id] = SourceDocumentRef(kind, row_id, doc_number)
    return found


def drill_account(
    session: Session,
    company_id: int,
    account_id: int,
    date_from: date | None,
    date_to: date,
    *,
    source: str | None = None,
) -> AccountDrill:
    ledger = queries.account_ledger(session, company_id, account_id, date_from, date_to)
    journals = {
        journal_id: journal_source
        for journal_id, journal_source in session.execute(
            select(JournalHeader.id, JournalHeader.source).where(
                JournalHeader.id.in_({e.journal_id for e in ledger.entries})
            )
        )
    }
    rows = [e for e in ledger.entries if source is None or journals[e.journal_id] == source]
    documents = _source_documents(session, {e.journal_id for e in rows})
    entries = [
        DrillEntry(
            entry_id=e.id,
            gl_date=e.gl_date,
            journal_id=e.journal_id,
            journal_number=e.journal_number,
            line_number=e.line_number,
            description=e.description,
            journal_source=journals[e.journal_id],
            source_document=documents.get(e.journal_id),
            project_code=e.project_code,
            counterparty_code=e.counterparty_code,
            reference=e.reference,
            bank_ref=e.bank_ref,
            debit_minor=e.debit_minor,
            credit_minor=e.credit_minor,
            net_debit_minor=e.debit_minor - e.credit_minor,
        )
        for e in rows
    ]
    return AccountDrill(
        company_id=company_id,
        currency_code=ledger.currency_code,
        account_id=account_id,
        code=ledger.account.code,
        name=ledger.account.name,
        account_type=ledger.account.account_type,
        date_from=date_from,
        date_to=date_to,
        source=source,
        opening_net_debit_minor=ledger.opening_balance_minor,
        entries=entries,
        total_debit_minor=sum(e.debit_minor for e in entries),
        total_credit_minor=sum(e.credit_minor for e in entries),
        total_net_debit_minor=sum(e.net_debit_minor for e in entries),
    )


__all__ = [
    "AccountDrill",
    "DrillAccount",
    "DrillComponent",
    "DrillEntry",
    "LineDrill",
    "SourceDocumentRef",
    "drill_account",
    "drill_line",
]
