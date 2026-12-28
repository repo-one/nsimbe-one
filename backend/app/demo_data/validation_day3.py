"""Day 3 data-quality checks (master data and sub-ledger integrity); run by `run_data_quality`.

Master-data checks run on the seeded data. The sub-ledger integrity checks are real functions that
run on any database; on a fresh seed (which creates no transactions) they report NOT APPLICABLE,
never PASS on empty data. The tests build documents and journals directly and corrupt them to
show every check can fail.
"""

import re
from collections.abc import Callable
from datetime import date

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.demo_data.exchange_rates import EURGBP_RATES, FROM_CURRENCY, SOURCE, TO_CURRENCY, rate_type
from app.demo_data.validation import NOT_APPLICABLE, CheckResult, _compare, _result
from app.engines.errors import DocumentError
from app.engines.ledger.service import ENTITY_PREFIXES
from app.engines.numbering import validate_party_code
from app.models import (
    ChartOfAccount,
    Company,
    Contractor,
    ContractorAssignment,
    Currency,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    ExchangeRate,
    FxRevaluation,
    FxRevaluationLine,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    PaymentBatch,
    PaymentBatchLine,
    Permission,
    Project,
    ReceiptAllocation,
    RolePermission,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
    Timesheet,
    TimesheetLine,
    User,
    UserRole,
)

# (kind, company, name, currency, payment terms days) for every bar counterparty. An independent
# literal (the tests also parse the bar YAML) so a corrupted row is caught rather than compared
# with itself. Terms are 30 days net: scenario C states it; A and the other bar parties imply it.
BAR_PARTIES = {
    "SUP-DE-RHEIN": ("supplier", "MCUK", "Rheinstahl Baustoffe GmbH", "EUR", 30),
    "SUP-UK-KESTR": ("supplier", "MCUK", "Kestrel Scaffolding Ltd", "GBP", 30),
    "SUP-UK-NORTH": ("supplier", "MCUK", "Northgate Plant Hire Ltd", "GBP", 30),
    "SUP-UK-APEX": ("supplier", "MCUK", "Apex Electrical Ltd", "GBP", 30),
    "SUP-UK-MIDCV": ("supplier", "MCUK", "Midland Civil Subcontractors Ltd", "GBP", 30),
    "SUP-DE-BAYRN": ("supplier", "MCUK", "Bayern Fertigteile GmbH", "EUR", 30),
    "CON-UK-OKAFOR": ("contractor", "MCUK", "Okafor Site Services Ltd", "GBP", 30),
    "CUS-UK-THAMES": ("customer", "MCUK", "Thameside Developments Ltd", "GBP", 30),
    "CUS-UK-HARBR": ("customer", "MCUK", "Harbour Retail Ltd", "GBP", 30),
    "CUS-NL-NOORD": ("customer", "MCUK", "Noordzee Energie B.V.", "EUR", 30),
    "CUS-UK-WMTP": ("customer", "MCUK", "West Midlands Transit Partnership", "GBP", 30),
}
BAR_ASSIGNMENT = {
    "assignment_number": "ASG-UK-2026-031",
    "contractor": "CON-UK-OKAFOR",
    "project": "LCT",
    "start_date": date(2026, 9, 1),
    "end_date": date(2026, 12, 18),
    "hourly_rate_minor": 6250,
    "currency_code": "GBP",
    "approver": "michael.brennan",
}
# Currencies a company's parties may use: MCUK mostly GBP with some EUR, MIEG EUR, MPME AED/USD.
COMPANY_PARTY_CURRENCIES = {"MCUK": {"GBP", "EUR"}, "MIEG": {"EUR"}, "MPME": {"AED", "USD"}}
# Journal sources that are not claimed by an AP/AR document: manual journals, the Day 4
# opening-balance and bank-reconciliation journals (traced by the Day 4 checks) and the Day 5
# revaluation, FX conversion and intercompany journals (traced by the Day 5 checks) and the Day 7
# payroll, expense claim and reimbursement journals (traced by the Day 7 checks).
DAY4_JOURNAL_SOURCES = (
    "manual",
    "opening_balance",
    "bank_charges",
    "bank_suspense",
    "suspense_clearance",
    "fx_revaluation",
    "fx_conversion",
    "intercompany",
    "payroll",
    "expense_claim",
    "expense_reimbursement",
)
PARTY_MODELS = (("supplier", Supplier), ("customer", Customer), ("contractor", Contractor))
TIMESHEET_APPROVE = "timesheets.approve"


def _na(name: str, note: str) -> CheckResult:
    return CheckResult(name, NOT_APPLICABLE, 0, note=note)


def _result_or_na(name: str, checked: int, failures: list[str], note: str) -> CheckResult:
    """NOT APPLICABLE when there was nothing to check (never PASS on empty data)."""
    if checked == 0 and not failures:
        return _na(name, note)
    return _result(name, checked, failures)


# --- master data -------------------------------------------------------------------------------


def check_party_codes(session: Session) -> CheckResult:
    """Every supplier, customer and contractor code is valid for its type and unique group-wide."""
    failures: list[str] = []
    seen: dict[str, str] = {}
    checked = 0
    for kind, model in PARTY_MODELS:
        for code in session.scalars(select(model.code).order_by(model.id)):
            checked += 1
            try:
                validate_party_code(code, kind)
            except DocumentError as error:
                failures.append(f"{kind} code {code!r}: {error}")
            if code in seen:
                failures.append(f"code {code} is used by a {seen[code]} and a {kind}")
            seen.setdefault(code, kind)
        duplicates = session.execute(
            select(model.code, func.count()).group_by(model.code).having(func.count() > 1)
        ).all()
        failures += [f"{kind} code {code} appears {count} times" for code, count in duplicates]
    return _result("Party codes valid and unique", checked, failures)


def check_party_attributes(session: Session) -> CheckResult:
    """Each party belongs to an existing company and uses an existing currency suited to that
    company; suppliers and customers carry a two-letter country code."""
    failures: list[str] = []
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    currencies = set(session.scalars(select(Currency.code)))
    checked = 0
    for kind, model in PARTY_MODELS:
        for row in session.scalars(select(model).order_by(model.id)):
            checked += 1
            company = companies.get(row.company_id)
            if company is None:
                failures.append(f"{kind} {row.code} belongs to no existing company")
                continue
            if row.currency_code not in currencies:
                failures.append(f"{kind} {row.code} currency {row.currency_code!r} does not exist")
            elif row.currency_code not in COMPANY_PARTY_CURRENCIES.get(company, set()):
                failures.append(
                    f"{kind} {row.code} ({company}) uses {row.currency_code}, "
                    f"which {company} does not deal in"
                )
            country = getattr(row, "country_code", None)
            if kind != "contractor" and not re.fullmatch(r"[A-Z]{2}", country or ""):
                failures.append(f"{kind} {row.code} country {country!r} is not a 2-letter code")
            if not row.name or not row.name.strip():
                failures.append(f"{kind} {row.code} has no name")
    return _result("Party company and currency", checked, failures)


def check_bar_parties(session: Session) -> CheckResult:
    """The bar's counterparties exist with the bar's code, name, company, currency and terms, and
    ASG-UK-2026-031 is as scenario B states."""
    failures: list[str] = []
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    models = dict(PARTY_MODELS)
    for code, (kind, company, name, currency, terms) in BAR_PARTIES.items():
        model = models[kind]
        row = session.scalars(select(model).where(model.code == code)).first()
        if row is None:
            failures.append(f"bar {kind} {code} is missing")
            continue
        found = {
            "name": row.name,
            "company": companies.get(row.company_id),
            "currency": row.currency_code,
            "payment terms": row.payment_terms_days,
        }
        expected = {"name": name, "company": company, "currency": currency, "payment terms": terms}
        _compare(f"bar {kind} {code}", found, expected, failures)
        if kind == "contractor" and row.engagement_type != "limited_company":
            failures.append(f"bar contractor {code}: engagement_type is {row.engagement_type!r}")
        if not row.is_active:
            failures.append(f"bar {kind} {code} is inactive")
    number = BAR_ASSIGNMENT["assignment_number"]
    assignment = session.scalars(
        select(ContractorAssignment).where(ContractorAssignment.assignment_number == number)
    ).first()
    if assignment is None:
        failures.append(f"bar assignment {number} is missing")
    else:
        contractor = session.get(Contractor, assignment.contractor_id)
        project = session.get(Project, assignment.project_id)
        approver = session.get(User, assignment.approver_user_id)
        found = {
            "contractor": contractor.code if contractor else None,
            "project": project.code if project else None,
            "start_date": assignment.start_date,
            "end_date": assignment.end_date,
            "hourly_rate_minor": assignment.hourly_rate_minor,
            "currency_code": assignment.currency_code,
            "approver": approver.username if approver else None,
        }
        expected = {
            key: value for key, value in BAR_ASSIGNMENT.items() if key != "assignment_number"
        }
        _compare(f"bar assignment {number}", found, expected, failures)
    return _result("Bar parties and assignment", len(BAR_PARTIES) + 1, failures)


def _approvers(session: Session) -> dict[int, set[int | None]]:
    """user id -> company ids (None = group scope) where the user holds timesheets.approve."""
    holders: dict[int, set[int | None]] = {}
    rows = session.execute(
        select(UserRole.user_id, UserRole.company_id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .join(User, User.id == UserRole.user_id)
        .where(Permission.code == TIMESHEET_APPROVE, User.is_active.is_(True))
    )
    for user_id, company_id in rows:
        holders.setdefault(user_id, set()).add(company_id)
    return holders


def check_contractor_assignments(session: Session) -> CheckResult:
    """Every contractor has an assignment; each assignment's contractor, project and approver
    belong to its company, the approver holds timesheets.approve there, the number is valid."""
    failures: list[str] = []
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    contractors = {row.id: row for row in session.scalars(select(Contractor))}
    project_company = dict(session.execute(select(Project.id, Project.company_id)).all())
    users = {row.id: row for row in session.scalars(select(User))}
    holders = _approvers(session)
    assignments = session.scalars(
        select(ContractorAssignment).order_by(ContractorAssignment.id)
    ).all()
    with_assignment = {row.contractor_id for row in assignments}
    failures += [
        f"contractor {row.code} has no assignment"
        for row in sorted(contractors.values(), key=lambda row: row.code)
        if row.id not in with_assignment
    ]
    for row in assignments:
        label = f"assignment {row.assignment_number}"
        contractor = contractors.get(row.contractor_id)
        if contractor is None:
            failures.append(f"{label}: contractor does not exist")
        else:
            if contractor.company_id != row.company_id:
                failures.append(f"{label}: contractor {contractor.code} is in another company")
            if contractor.currency_code != row.currency_code:
                failures.append(
                    f"{label}: currency {row.currency_code} differs from contractor "
                    f"{contractor.code} ({contractor.currency_code})"
                )
        if project_company.get(row.project_id) != row.company_id:
            failures.append(f"{label}: project does not belong to the assignment's company")
        approver = users.get(row.approver_user_id)
        if approver is None:
            failures.append(f"{label}: approver does not exist")
        else:
            scopes = holders.get(approver.id, set())
            if row.company_id not in scopes and None not in scopes:
                failures.append(
                    f"{label}: approver {approver.username} does not hold {TIMESHEET_APPROVE} "
                    f"in {companies.get(row.company_id)}"
                )
        prefix = ENTITY_PREFIXES.get(companies.get(row.company_id), "??")
        match = re.fullmatch(rf"ASG-{prefix}-(\d{{4}})-(\d{{3,8}})", row.assignment_number or "")
        if match is None or int(match.group(2)) == 0:
            failures.append(f"{label}: number is not ASG-{prefix}-YYYY-NNN")
        elif int(match.group(1)) != row.start_date.year:
            failures.append(f"{label}: number year differs from start year {row.start_date.year}")
        if row.hourly_rate_minor <= 0 or row.end_date < row.start_date:
            failures.append(f"{label}: rate or dates invalid")
    return _result("Contractor assignments", len(contractors) + len(assignments), failures)


def check_exchange_rates(session: Session) -> CheckResult:
    """The EURGBP rows and the `synthetic_bar` rows are exactly the bar's eight EURGBP rates
    (CONVENTIONS s.4): rate, type and source. Other pairs (the Day 5 synthetic demo rates and
    manually entered rates) are checked by validation_day5.py."""
    failures: list[str] = []
    expected = {
        (FROM_CURRENCY, TO_CURRENCY, rate_date): (rate, rate_type(rate_date), SOURCE)
        for rate_date, rate in EURGBP_RATES
    }
    found = {
        (row.from_currency, row.to_currency, row.rate_date): (row.rate, row.rate_type, row.source)
        for row in session.scalars(
            select(ExchangeRate).where(
                or_(
                    ExchangeRate.source == SOURCE,
                    and_(
                        ExchangeRate.from_currency == FROM_CURRENCY,
                        ExchangeRate.to_currency == TO_CURRENCY,
                    ),
                )
            )
        )
    }
    for key in sorted(expected.keys() - found.keys()):
        failures.append(f"rate {key[0]}{key[1]} {key[2]} is missing")
    for key in sorted(found.keys() - expected.keys()):
        failures.append(f"rate {key[0]}{key[1]} {key[2]} is not a bar rate")
    for key in sorted(expected.keys() & found.keys()):
        if found[key] != expected[key]:
            failures.append(
                f"rate {key[0]}{key[1]} {key[2]}: (rate, type, source) {found[key]}, "
                f"expected {expected[key]}"
            )
    return _result("Exchange rates equal the bar", len(expected), failures)


# --- sub-ledger integrity (NOT APPLICABLE until documents exist) -------------------------------

_LIVE_BATCH = ("draft", "pending_approval", "approved", "released")


def _supplier_payment_failures(session: Session) -> tuple[int, list[str]]:
    failures: list[str] = []
    checked = 0
    for payment in session.scalars(select(SupplierPayment).order_by(SupplierPayment.id)):
        checked += 1
        label = f"payment {payment.payment_number}"
        lines = session.scalars(
            select(PaymentBatchLine).where(PaymentBatchLine.supplier_payment_id == payment.id)
        ).all()
        net = carrying = 0
        for line in lines:
            sign = 1 if line.supplier_invoice_id is not None else -1
            net += sign * line.amount_minor
            carrying += sign * line.carrying_minor
            document = (
                session.get(SupplierInvoice, line.supplier_invoice_id)
                if line.supplier_invoice_id is not None
                else session.get(SupplierCreditNote, line.supplier_credit_note_id)
            )
            if document is None or document.counterparty_code != payment.counterparty_code:
                failures.append(f"{label}: a line clears a document of another counterparty")
            elif document.company_id != payment.company_id:
                failures.append(f"{label}: a line clears a document of another company")
        if not lines:
            failures.append(f"{label} has no lines")
        if net != payment.amount_minor:
            failures.append(f"{label}: amount {payment.amount_minor} but its lines net {net}")
        if carrying != payment.carrying_amount_minor:
            failures.append(
                f"{label}: carrying {payment.carrying_amount_minor} but its lines net {carrying}"
            )
    live = select(PaymentBatch.id).where(PaymentBatch.status.in_(_LIVE_BATCH))
    for kind, model, column, value in (
        ("invoice", SupplierInvoice, PaymentBatchLine.supplier_invoice_id, "total_minor"),
        (
            "credit note",
            SupplierCreditNote,
            PaymentBatchLine.supplier_credit_note_id,
            "amount_minor",
        ),
    ):
        settled = session.execute(
            select(column, func.sum(PaymentBatchLine.amount_minor))
            .join(SupplierPayment, SupplierPayment.id == PaymentBatchLine.supplier_payment_id)
            .where(column.is_not(None), SupplierPayment.payment_batch_id.in_(live))
            .group_by(column)
        ).all()
        for document_id, total in settled:
            checked += 1
            document = session.get(model, document_id)
            if document is not None and total > getattr(document, value):
                failures.append(
                    f"supplier {kind} {document_id} is settled for {total}, "
                    f"more than its {getattr(document, value)}"
                )
    return checked, failures


def _receipt_failures(session: Session) -> tuple[int, list[str]]:
    failures: list[str] = []
    checked = 0
    for receipt in session.scalars(select(CustomerReceipt).order_by(CustomerReceipt.id)):
        checked += 1
        label = f"receipt {receipt.receipt_number}"
        allocations = session.scalars(
            select(ReceiptAllocation).where(ReceiptAllocation.customer_receipt_id == receipt.id)
        ).all()
        allocated = sum(row.amount_minor for row in allocations)
        if allocated != receipt.amount_minor:
            failures.append(
                f"{label}: amount {receipt.amount_minor} but allocations sum {allocated}"
            )
        for row in allocations:
            invoice = session.get(CustomerInvoice, row.customer_invoice_id)
            if invoice is None or invoice.customer_id != receipt.customer_id:
                failures.append(f"{label}: an allocation is to another customer's invoice")
            elif invoice.currency_code != receipt.currency_code:
                failures.append(f"{label}: an allocation is to an invoice in another currency")
    live = select(CustomerReceipt.id).where(CustomerReceipt.status != "rejected")
    for invoice_id, total in session.execute(
        select(ReceiptAllocation.customer_invoice_id, func.sum(ReceiptAllocation.amount_minor))
        .where(ReceiptAllocation.customer_receipt_id.in_(live))
        .group_by(ReceiptAllocation.customer_invoice_id)
    ):
        checked += 1
        invoice = session.get(CustomerInvoice, invoice_id)
        if invoice is not None and total > invoice.amount_due_minor:
            failures.append(
                f"customer invoice {invoice.invoice_number} is settled for {total}, "
                f"more than its amount due {invoice.amount_due_minor}"
            )
    return checked, failures


def check_payment_allocation(session: Session) -> CheckResult:
    """A payment equals the sum of its lines (invoices less credit notes cleared); a receipt equals
    the sum of its allocations; no supplier invoice, credit note or customer invoice is settled for
    more than it is worth."""
    paid, paid_failures = _supplier_payment_failures(session)
    received, received_failures = _receipt_failures(session)
    return _result_or_na(
        "Payment allocation",
        paid + received,
        paid_failures + received_failures,
        "no payments or receipts exist before Day 3 use",
    )


def _ledger_by_counterparty(session: Session, account_code: str) -> dict[tuple, list[int]]:
    """(company id, counterparty code) -> [functional, transaction] balance on a control account:
    credit-positive for 2100, debit-positive for 1100 and 1110."""
    sign = case((LedgerEntry.credit_minor > 0, 1), else_=-1)
    rows = session.execute(
        select(
            LedgerEntry.company_id,
            LedgerEntry.counterparty_code,
            func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor),
            func.sum(sign * LedgerEntry.transaction_amount_minor),
        )
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(ChartOfAccount.code == account_code)
        .group_by(LedgerEntry.company_id, LedgerEntry.counterparty_code)
    )
    flip = 1 if account_code == "2100" else -1
    return {
        (company_id, code): [flip * functional, flip * transaction]
        for company_id, code, functional, transaction in rows
    }


def _revaluation_adjustments(session: Session, account_code: str) -> dict[tuple, int]:
    """(company id, counterparty code) -> functional adjustment (Dr +) that POSTED FX revaluations
    made to the account. A revaluation line carries transaction amount 0, so it moves the ledger's
    functional balance (the carrying amount, plan AC4) and never the transaction balance."""
    rows = session.execute(
        select(
            FxRevaluation.company_id,
            FxRevaluationLine.counterparty_code,
            func.sum(FxRevaluationLine.adjustment_minor),
        )
        .join(FxRevaluationLine, FxRevaluationLine.revaluation_id == FxRevaluation.id)
        .join(ChartOfAccount, ChartOfAccount.id == FxRevaluationLine.account_id)
        .where(FxRevaluation.status == "posted", ChartOfAccount.code == account_code)
        .group_by(FxRevaluation.company_id, FxRevaluationLine.counterparty_code)
    )
    return {(company_id, code): adjustment for company_id, code, adjustment in rows}


def _add(target: dict[tuple, list[int]], key: tuple, functional: int, transaction: int) -> None:
    pair = target.setdefault(key, [0, 0])
    pair[0] += functional
    pair[1] += transaction


def _reconcile(
    session: Session,
    name: str,
    expected: dict[tuple, list[int]],
    account_code: str,
    note: str,
) -> CheckResult:
    ledger = _ledger_by_counterparty(session, account_code)
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    keys = sorted(
        expected.keys() | ledger.keys(), key=lambda key: (key[0], key[1] is None, key[1] or "")
    )
    failures: list[str] = []
    for key in keys:
        want = expected.get(key, [0, 0])
        have = ledger.get(key, [0, 0])
        if want != have:
            failures.append(
                f"{companies.get(key[0])} {key[1] or '(no counterparty)'}: sub-ledger "
                f"{want[0]} functional / {want[1]} transaction, ledger {account_code} "
                f"{have[0]} / {have[1]}"
            )
    return _result_or_na(name, len(keys), failures, note)


def check_ap_reconciliation(session: Session) -> CheckResult:
    """Open AP documents per counterparty equal the ledger 2100 balance per counterparty:
    approved invoices, less approved credit notes, less the invoice lines of released payments,
    plus their credit-note lines, plus the functional adjustments of posted FX revaluations; in
    functional and in transaction currency."""
    expected: dict[tuple, list[int]] = {}
    for company_id, code, functional, transaction in session.execute(
        select(
            SupplierInvoice.company_id,
            SupplierInvoice.counterparty_code,
            SupplierInvoice.functional_total_minor,
            SupplierInvoice.total_minor,
        ).where(SupplierInvoice.status == "approved")
    ):
        _add(expected, (company_id, code), functional, transaction)
    for company_id, code, functional, transaction in session.execute(
        select(
            SupplierCreditNote.company_id,
            SupplierCreditNote.counterparty_code,
            SupplierCreditNote.functional_amount_minor,
            SupplierCreditNote.amount_minor,
        ).where(SupplierCreditNote.status == "approved")
    ):
        _add(expected, (company_id, code), -functional, -transaction)
    for company_id, code, invoice_id, carrying, amount in session.execute(
        select(
            SupplierPayment.company_id,
            SupplierPayment.counterparty_code,
            PaymentBatchLine.supplier_invoice_id,
            PaymentBatchLine.carrying_minor,
            PaymentBatchLine.amount_minor,
        )
        .join(PaymentBatchLine, PaymentBatchLine.supplier_payment_id == SupplierPayment.id)
        .where(SupplierPayment.journal_id.is_not(None))
    ):
        sign = -1 if invoice_id is not None else 1
        _add(expected, (company_id, code), sign * carrying, sign * amount)
    for key, adjustment in _revaluation_adjustments(session, "2100").items():
        _add(expected, key, -adjustment, 0)  # credit-positive: a Dr adjustment lowers the debt
    return _reconcile(
        session,
        "AP sub-ledger to control account 2100",
        expected,
        "2100",
        "no supplier or contractor documents and no 2100 balances exist",
    )


def check_ar_reconciliation(session: Session) -> CheckResult:
    """Open AR amount due per customer (approved invoices' amount due less the allocations of
    approved receipts, plus the functional adjustments of posted FX revaluations) equals the
    ledger 1100 balance per customer."""
    codes = dict(session.execute(select(Customer.id, Customer.code)).all())
    expected: dict[tuple, list[int]] = {}
    for company_id, customer_id, functional, transaction in session.execute(
        select(
            CustomerInvoice.company_id,
            CustomerInvoice.customer_id,
            CustomerInvoice.functional_amount_due_minor,
            CustomerInvoice.amount_due_minor,
        ).where(CustomerInvoice.status == "approved")
    ):
        _add(expected, (company_id, codes.get(customer_id)), functional, transaction)
    for company_id, customer_id, carrying, amount in session.execute(
        select(
            CustomerReceipt.company_id,
            CustomerReceipt.customer_id,
            ReceiptAllocation.carrying_minor,
            ReceiptAllocation.amount_minor,
        )
        .join(ReceiptAllocation, ReceiptAllocation.customer_receipt_id == CustomerReceipt.id)
        .where(CustomerReceipt.status == "approved")
    ):
        _add(expected, (company_id, codes.get(customer_id)), -carrying, -amount)
    for key, adjustment in _revaluation_adjustments(session, "1100").items():
        _add(expected, key, adjustment, 0)
    return _reconcile(
        session,
        "AR sub-ledger to control account 1100",
        expected,
        "1100",
        "no customer invoices or receipts and no 1100 balances exist",
    )


def check_retention_reconciliation(session: Session) -> CheckResult:
    """Retention held per customer (retention withheld on approved invoices, less the gross of
    approved `retention_release` invoices, which credit 1110 on Day 6) equals the ledger 1110
    balance per customer."""
    codes = dict(session.execute(select(Customer.id, Customer.code)).all())
    expected: dict[tuple, list[int]] = {}
    for company_id, customer_id, functional, transaction in session.execute(
        select(
            CustomerInvoice.company_id,
            CustomerInvoice.customer_id,
            CustomerInvoice.functional_retention_minor,
            CustomerInvoice.retention_minor,
        ).where(CustomerInvoice.status == "approved")
    ):
        _add(expected, (company_id, codes.get(customer_id)), functional, transaction)
    for company_id, customer_id, functional, transaction in session.execute(
        select(
            CustomerInvoice.company_id,
            CustomerInvoice.customer_id,
            CustomerInvoice.functional_gross_minor,
            CustomerInvoice.gross_minor,
        ).where(
            CustomerInvoice.status == "approved",
            CustomerInvoice.invoice_kind == "retention_release",
        )
    ):
        _add(expected, (company_id, codes.get(customer_id)), -functional, -transaction)
    for key, adjustment in _revaluation_adjustments(session, "1110").items():
        _add(expected, key, adjustment, 0)
    expected = {key: value for key, value in expected.items() if value != [0, 0]}
    return _reconcile(
        session,
        "Retention held to control account 1110",
        expected,
        "1110",
        "no retention is held and no 1110 balances exist",
    )


def _documents(session: Session) -> list[tuple[str, str, str, int, int | None, bool]]:
    """(source, number, label, company id, journal id, approved) for every sub-ledger document."""
    documents = []
    for row in session.scalars(select(SupplierInvoice)):
        documents.append(
            (
                "ap_invoice",
                row.supplier_invoice_number,
                f"supplier invoice {row.supplier_invoice_number}",
                row.company_id,
                row.journal_id,
                row.status == "approved",
            )
        )
    for row in session.scalars(select(SupplierCreditNote)):
        documents.append(
            (
                "ap_credit_note",
                row.credit_note_number,
                f"supplier credit note {row.credit_note_number}",
                row.company_id,
                row.journal_id,
                row.status == "approved",
            )
        )
    released = set(
        session.scalars(select(PaymentBatch.id).where(PaymentBatch.status == "released"))
    )
    for row in session.scalars(select(SupplierPayment)):
        documents.append(
            (
                "ap_payment",
                row.payment_number,
                f"payment {row.payment_number}",
                row.company_id,
                row.journal_id,
                row.payment_batch_id in released,
            )
        )
    for row in session.scalars(select(CustomerInvoice)):
        documents.append(
            (
                "ar_invoice",
                row.invoice_number,
                f"customer invoice {row.invoice_number}",
                row.company_id,
                row.journal_id,
                row.status == "approved",
            )
        )
    for row in session.scalars(select(CustomerReceipt)):
        documents.append(
            (
                "ar_receipt",
                row.receipt_number,
                f"receipt {row.receipt_number}",
                row.company_id,
                row.journal_id,
                row.status == "approved",
            )
        )
    return documents


def check_document_journals(session: Session) -> CheckResult:
    """Every approved document has a posted journal of the right source whose source_reference is
    the document number; unapproved documents have none; every sub-ledger journal is claimed by
    exactly one document. Opening-balance and bank-source journals belong to Day 4 (see
    validation_day4.py), not to a document."""
    failures: list[str] = []
    journals = {row.id: row for row in session.scalars(select(JournalHeader))}
    documents = _documents(session)
    claimed: dict[int, int] = {}
    for source, number, label, company_id, journal_id, approved in documents:
        if journal_id is not None:
            claimed[journal_id] = claimed.get(journal_id, 0) + 1
        if not approved:
            if journal_id is not None:
                failures.append(f"{label} is not approved but has journal {journal_id}")
            continue
        journal = journals.get(journal_id) if journal_id is not None else None
        if journal is None:
            failures.append(f"{label} is approved but has no journal")
            continue
        tag = journal.journal_number
        if journal.status != "posted":
            failures.append(f"{label}: journal {tag} is {journal.status}")
        if journal.source != source:
            failures.append(f"{label}: journal {tag} source is {journal.source}, expected {source}")
        if journal.source_reference != number:
            failures.append(
                f"{label}: journal {tag} source_reference is {journal.source_reference!r}, "
                f"expected {number!r}"
            )
        if journal.company_id != company_id:
            failures.append(f"{label}: journal {tag} is in another company")
    subledger = [row for row in journals.values() if row.source not in DAY4_JOURNAL_SOURCES]
    for journal in subledger:
        count = claimed.get(journal.id, 0)
        if count != 1:
            failures.append(
                f"journal {journal.journal_number} ({journal.source}) is claimed by {count} "
                "documents, expected 1"
            )
    return _result_or_na(
        "Document and journal traceability",
        len(documents) + len(subledger),
        failures,
        "no sub-ledger documents or journals exist before Day 3 use",
    )


def _timesheet_failures(session: Session, sheet: Timesheet) -> list[str]:
    failures: list[str] = []
    label = f"timesheet {sheet.timesheet_number}"
    lines = session.scalars(
        select(TimesheetLine).where(TimesheetLine.timesheet_id == sheet.id)
    ).all()
    line_hours = sum(row.hours_centi for row in lines)
    if line_hours != sheet.hours_submitted_centi:
        failures.append(
            f"{label}: lines sum {line_hours} but submitted {sheet.hours_submitted_centi}"
        )
    assignment = session.get(ContractorAssignment, sheet.assignment_id)
    if assignment is None:
        return [*failures, f"{label}: assignment does not exist"]
    if assignment.company_id != sheet.company_id:
        failures.append(f"{label}: assignment is in another company")
    if sheet.period_start < assignment.start_date or sheet.period_end > assignment.end_date:
        failures.append(f"{label}: period is outside the assignment dates")
    if sheet.status == "submitted":
        if sheet.hours_approved_centi is not None or sheet.approved_by_user_id is not None:
            failures.append(f"{label}: submitted but already carries an approval")
        return failures
    approved, disputed = sheet.hours_approved_centi, sheet.hours_disputed_centi
    if approved is None or disputed is None:
        return [*failures, f"{label}: {sheet.status} without approved and disputed hours"]
    if approved + disputed != sheet.hours_submitted_centi:
        failures.append(
            f"{label}: approved {approved} + disputed {disputed} != submitted "
            f"{sheet.hours_submitted_centi}"
        )
    if sum(row.hours_approved_centi or 0 for row in lines) != approved:
        failures.append(f"{label}: line approved hours do not sum to {approved}")
    reason = (sheet.dispute_reason or "").strip()
    if disputed > 0 and not 5 <= len(reason) <= 500:
        failures.append(f"{label}: {disputed} disputed hours without a dispute reason")
    implied = "approved" if disputed == 0 else "rejected" if approved == 0 else "partially_approved"
    if sheet.status != implied:
        failures.append(f"{label}: status {sheet.status}, the hours imply {implied}")
    if sheet.approved_by_user_id != assignment.approver_user_id:
        failures.append(f"{label}: not decided by the assignment's named approver")
    if sheet.approved_by_user_id == sheet.recorded_by_user_id:
        failures.append(f"{label}: approved by the user who recorded it")
    bill = session.scalars(
        select(SupplierInvoice).where(
            SupplierInvoice.timesheet_id == sheet.id,
            SupplierInvoice.status.not_in(("rejected", "cancelled")),
        )
    ).first()
    if bill is not None:
        expected_total = (approved * assignment.hourly_rate_minor + 50) // 100
        if bill.total_minor != expected_total:
            failures.append(
                f"{label}: self-bill {bill.supplier_invoice_number} is {bill.total_minor}, "
                f"approved hours x rate is {expected_total}"
            )
    return failures


def check_timesheet_hours(session: Session) -> CheckResult:
    """Hours identity: lines sum to the submitted hours; approved + disputed = submitted; status,
    dispute reason, approver and assignment dates agree; a self-bill is approved hours x rate."""
    timesheets = session.scalars(select(Timesheet).order_by(Timesheet.id)).all()
    failures = [text for sheet in timesheets for text in _timesheet_failures(session, sheet)]
    return _result_or_na(
        "Timesheet hours identity",
        len(timesheets),
        failures,
        "no timesheets exist before Day 3 use",
    )


def check_journal_balancing(session: Session) -> CheckResult:
    """Every non-draft journal balances in functional currency, its header totals equal its lines,
    and every posted journal has one ledger entry per line."""
    failures: list[str] = []
    journals = session.scalars(
        select(JournalHeader).where(JournalHeader.status != "draft").order_by(JournalHeader.id)
    ).all()
    for journal in journals:
        label = f"journal {journal.journal_number or journal.id}"
        rows = session.execute(
            select(JournalLine.side, func.sum(JournalLine.functional_amount_minor), func.count())
            .where(JournalLine.journal_id == journal.id)
            .group_by(JournalLine.side)
        ).all()
        totals = {side: amount for side, amount, _count in rows}
        debit, credit = totals.get("Dr", 0), totals.get("Cr", 0)
        if debit != credit:
            failures.append(f"{label}: debits {debit} != credits {credit}")
        if (debit, credit) != (journal.total_debit_minor, journal.total_credit_minor):
            failures.append(
                f"{label}: header totals {journal.total_debit_minor}/{journal.total_credit_minor} "
                f"differ from lines {debit}/{credit}"
            )
        if journal.status == "posted":
            line_count = sum(count for _side, _amount, count in rows)
            entries = session.scalar(
                select(func.count())
                .select_from(LedgerEntry)
                .where(LedgerEntry.journal_id == journal.id)
            )
            if entries != line_count:
                failures.append(f"{label}: {line_count} lines but {entries} ledger entries")
    return _result_or_na(
        "Journal balancing",
        len(journals),
        failures,
        "no journal records exist at seed time (the ledger starts empty)",
    )


DAY3_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_party_codes,
    check_party_attributes,
    check_bar_parties,
    check_contractor_assignments,
    check_exchange_rates,
    check_payment_allocation,
    check_ap_reconciliation,
    check_ar_reconciliation,
    check_retention_reconciliation,
    check_document_journals,
    check_timesheet_hours,
    check_journal_balancing,
)
