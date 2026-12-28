"""Day 5 data-quality checks (FX rates, revaluations, contracts, FX transactions, intercompany,
settlement bank accounts); run by `run_data_quality`.

The two rate checks run on the seeded data (the 8 bar EURGBP rates and the 496 synthetic demo
rates).
The integrity checks are real functions that run on any database; the seed stores no contracts,
revaluations, FX transactions or intercompany records, so on a fresh seed they report NOT
APPLICABLE, never PASS on empty data. The tests build the records directly and corrupt them to show
every check can fail.
"""

import re
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data.exchange_rates import (
    DEMO_SOURCE,
    EURGBP_RATES,
    FROM_CURRENCY,
    SOURCE,
    TO_CURRENCY,
    demo_rows,
    rate_type,
)
from app.demo_data.validation import CheckResult, _result
from app.demo_data.validation_day3 import _result_or_na
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Contract,
    ContractMilestone,
    Currency,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    ExchangeRate,
    FinancialPeriod,
    FxRevaluation,
    FxRevaluationLine,
    FxTransaction,
    IntercompanyTransaction,
    JournalHeader,
    JournalLine,
    PaymentBatch,
    Project,
    SupplierCreditNote,
    SupplierInvoice,
)

RATE_FORMAT = re.compile(r"^[0-9]+\.[0-9]{4}$")
RATE_SOURCES = ("synthetic_bar", "synthetic_demo", "manual")
RATE_TYPES = ("daily", "closing")
FUNCTIONAL_RATE = "1.0000"
REVALUATION_ACCOUNT = "7200"
REALISED_ACCOUNT = "7100"
IC_RECEIVABLE = "1300"
IC_PAYABLE = "2300"
# The ledger status a journal must have for each status of the record that owns it.
JOURNAL_STATUS = {"posted": "posted", "proposed": "pending_approval", "rejected": "rejected"}
TREASURY_JOURNAL_STATUS = {
    "posted": "posted",
    "pending_approval": "pending_approval",
    "rejected": "rejected",
}


def _account_ids(session: Session) -> dict[str, int]:
    return dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())


def _journal_lines(session: Session, journal_id: int) -> dict[int, JournalLine]:
    return {
        line.line_number: line
        for line in session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    }


# --- exchange rates (master data) ------------------------------------------------------------


def check_exchange_rate_rules(session: Session) -> CheckResult:
    """Every rate is between two different, existing currencies, positive and exactly 4 dp, with a
    known type and source; the 8 bar EURGBP rates exist with source synthetic_bar and no other
    EURGBP row (of any other source) exists."""
    failures: list[str] = []
    currencies = set(session.scalars(select(Currency.code)))
    rows = session.scalars(select(ExchangeRate).order_by(ExchangeRate.id)).all()
    for row in rows:
        label = f"rate {row.from_currency}{row.to_currency} {row.rate_date}"
        if row.from_currency == row.to_currency:
            failures.append(f"{label}: the two currencies are the same")
        if row.from_currency not in currencies or row.to_currency not in currencies:
            failures.append(f"{label}: a currency does not exist")
        if not RATE_FORMAT.match(row.rate or "") or Decimal(row.rate or "0") <= 0:
            failures.append(f"{label}: rate {row.rate!r} is not positive with exactly 4 dp")
        if row.rate_type not in RATE_TYPES:
            failures.append(f"{label}: rate type {row.rate_type!r} is not daily or closing")
        if row.source not in RATE_SOURCES:
            failures.append(f"{label}: source {row.source!r} is unknown")
    eurgbp = {
        row.rate_date: row
        for row in rows
        if (row.from_currency, row.to_currency) == (FROM_CURRENCY, TO_CURRENCY)
    }
    for rate_date, rate in EURGBP_RATES:
        row = eurgbp.get(rate_date)
        if row is None:
            failures.append(f"bar rate EURGBP {rate_date} is missing")
        elif (row.rate, row.rate_type, row.source) != (rate, rate_type(rate_date), SOURCE):
            failures.append(
                f"bar rate EURGBP {rate_date}: (rate, type, source) is "
                f"{(row.rate, row.rate_type, row.source)}, expected "
                f"{(rate, rate_type(rate_date), SOURCE)}"
            )
    bar_dates = {rate_date for rate_date, _rate in EURGBP_RATES}
    failures += [
        f"EURGBP {rate_date} has source {row.source!r}: only the 8 synthetic_bar rows may exist"
        for rate_date, row in sorted(eurgbp.items())
        if rate_date not in bar_dates or row.source != SOURCE
    ]
    return _result("Exchange rate rules", len(rows), failures)


def check_demo_rates_match_generator(session: Session) -> CheckResult:
    """The `synthetic_demo` rows equal the deterministic generator exactly: every pair, every day
    from 2026-09-30 to 2026-11-30, rate, type and source, with nothing missing and nothing extra."""
    failures: list[str] = []
    expected = {
        (from_currency, to_currency, rate_date): (rate, kind)
        for from_currency, to_currency, rate_date, rate, kind in demo_rows()
    }
    found = {
        (row.from_currency, row.to_currency, row.rate_date): (row.rate, row.rate_type)
        for row in session.scalars(select(ExchangeRate).where(ExchangeRate.source == DEMO_SOURCE))
    }
    failures += [
        f"demo rate {key[0]}{key[1]} {key[2]} is missing"
        for key in sorted(expected.keys() - found.keys())
    ]
    failures += [
        f"demo rate {key[0]}{key[1]} {key[2]} is not in the generated set"
        for key in sorted(found.keys() - expected.keys())
    ]
    failures += [
        f"demo rate {key[0]}{key[1]} {key[2]}: (rate, type) is {found[key]}, "
        f"the generator gives {expected[key]}"
        for key in sorted(expected.keys() & found.keys())
        if found[key] != expected[key]
    ]
    return _result("Synthetic demo rates equal the generator", len(expected), failures)


# --- revaluations ----------------------------------------------------------------------------


def _revaluation_journal_failures(
    session: Session,
    revaluation: FxRevaluation,
    lines: list[FxRevaluationLine],
    journal: JournalHeader,
    functional: str,
    accounts: dict[str, int],
) -> list[str]:
    """The journal carries, for each item with an adjustment, exactly the item line and the 7200
    line the revaluation lines state, and nothing else; totals equal."""
    failures: list[str] = []
    label = f"revaluation {revaluation.revaluation_number}"
    journal_lines = _journal_lines(session, journal.id)
    used: set[int] = set()
    total = 0
    for line in sorted(lines, key=lambda row: row.item_number):
        name = f"{label} item {line.item_number}"
        adjustment = line.adjustment_minor
        numbers = (line.item_journal_line_number, line.fx_journal_line_number)
        if adjustment == 0:
            if any(number is not None for number in numbers):
                failures.append(f"{name}: no adjustment but journal lines are named")
            continue
        total += abs(adjustment)
        item_side, fx_side = ("Dr", "Cr") if adjustment > 0 else ("Cr", "Dr")
        item = journal_lines.get(numbers[0]) if numbers[0] is not None else None
        fx = journal_lines.get(numbers[1]) if numbers[1] is not None else None
        if item is None or fx is None or numbers[0] == numbers[1]:
            failures.append(f"{name}: its item and 7200 journal lines are not both in the journal")
            continue
        used.update(numbers)
        if (
            item.account_id != line.account_id
            or item.side != item_side
            or item.currency_code != line.currency_code
            or item.transaction_amount_minor != 0
            or item.exchange_rate != line.closing_rate
            or item.functional_amount_minor != abs(adjustment)
            or item.counterparty_type != line.counterparty_type
            or item.counterparty_code != line.counterparty_code
            or (line.reference is not None and item.reference != line.reference)
        ):
            failures.append(f"{name}: journal line {numbers[0]} differs from the stored item")
        if (
            fx.account_id != accounts.get(REVALUATION_ACCOUNT)
            or fx.side != fx_side
            or fx.currency_code != functional
            or fx.exchange_rate != FUNCTIONAL_RATE
            or fx.transaction_amount_minor != abs(adjustment)
            or fx.functional_amount_minor != abs(adjustment)
            or (line.reference is not None and fx.reference != line.reference)
        ):
            failures.append(f"{name}: 7200 journal line {numbers[1]} differs from the stored item")
    failures += [
        f"{label}: journal line {number} belongs to no revalued item"
        for number in sorted(journal_lines.keys() - used)
    ]
    if (journal.total_debit_minor, journal.total_credit_minor) != (total, total):
        failures.append(
            f"{label}: journal totals {journal.total_debit_minor}/{journal.total_credit_minor} "
            f"differ from the items' {total}"
        )
    return failures


def _revaluation_document_failures(
    session: Session, revaluation: FxRevaluation, line: FxRevaluationLine
) -> list[str]:
    """An item that points at a document points at one of its counterparty, company and currency."""
    name = f"revaluation {revaluation.revaluation_number} item {line.item_number}"
    failures: list[str] = []
    if line.customer_invoice_id is not None:
        invoice = session.get(CustomerInvoice, line.customer_invoice_id)
        customer = session.get(Customer, invoice.customer_id) if invoice else None
        if invoice is None or customer is None:
            return [f"{name}: its customer invoice does not exist"]
        owner = (customer.code, "customer", invoice.company_id, invoice.currency_code)
    elif line.supplier_invoice_id is not None:
        supplier_invoice = session.get(SupplierInvoice, line.supplier_invoice_id)
        if supplier_invoice is None:
            return [f"{name}: its supplier invoice does not exist"]
        kind = "supplier" if supplier_invoice.supplier_id is not None else "contractor"
        owner = (
            supplier_invoice.counterparty_code,
            kind,
            supplier_invoice.company_id,
            supplier_invoice.currency_code,
        )
    elif line.supplier_credit_note_id is not None:
        note = session.get(SupplierCreditNote, line.supplier_credit_note_id)
        if note is None:
            return [f"{name}: its supplier credit note does not exist"]
        kind = "supplier" if note.supplier_id is not None else "contractor"
        owner = (note.counterparty_code, kind, note.company_id, note.currency_code)
    else:
        return failures
    code, kind, company_id, currency = owner
    if (line.counterparty_code, line.counterparty_type) != (code, kind):
        failures.append(
            f"{name}: counterparty {line.counterparty_type} {line.counterparty_code} is not that "
            f"of its document ({kind} {code})"
        )
    if company_id != revaluation.company_id:
        failures.append(f"{name}: its document is of another company")
    if currency != line.currency_code:
        failures.append(f"{name}: its document is in {currency}, not {line.currency_code}")
    return failures


def check_revaluation_integrity(session: Session) -> CheckResult:
    """A revaluation sits on a period of its company and is dated at the period end; its journal
    (source fx_revaluation, same company, status matching) holds exactly the item and 7200 lines of
    its stored items, with equal totals; gain, loss, net and item counts agree with the items; at
    most one live (not rejected) revaluation per company and period; every item that names a
    document names one of that counterparty, company and currency."""
    failures: list[str] = []
    accounts = _account_ids(session)
    functional = {row.id: row.functional_currency_code for row in session.scalars(select(Company))}
    revaluations = session.scalars(select(FxRevaluation).order_by(FxRevaluation.id)).all()
    live: dict[tuple[int, int], list[str]] = {}
    for revaluation in revaluations:
        label = f"revaluation {revaluation.revaluation_number}"
        lines = session.scalars(
            select(FxRevaluationLine)
            .where(FxRevaluationLine.revaluation_id == revaluation.id)
            .order_by(FxRevaluationLine.item_number)
        ).all()
        if revaluation.status != "rejected":
            live.setdefault((revaluation.company_id, revaluation.period_id), []).append(
                revaluation.revaluation_number
            )
        period = session.get(FinancialPeriod, revaluation.period_id)
        if (
            period is None
            or period.company_id != revaluation.company_id
            or period.end_date != revaluation.revaluation_date
        ):
            failures.append(f"{label}: not dated at the end of a period of its company")
        gain = sum(row.adjustment_minor for row in lines if row.adjustment_minor > 0)
        loss = -sum(row.adjustment_minor for row in lines if row.adjustment_minor < 0)
        nonzero = sum(1 for row in lines if row.adjustment_minor != 0)
        if (revaluation.total_gain_minor, revaluation.total_loss_minor) != (gain, loss):
            failures.append(
                f"{label}: gain/loss {revaluation.total_gain_minor}/{revaluation.total_loss_minor} "
                f"differ from the items' {gain}/{loss}"
            )
        if revaluation.net_unrealised_minor != gain - loss:
            failures.append(f"{label}: net {revaluation.net_unrealised_minor} is not {gain - loss}")
        if revaluation.items_count not in (len(lines), nonzero):
            failures.append(
                f"{label}: {revaluation.items_count} items recorded, {len(lines)} stored"
            )
        journal = session.get(JournalHeader, revaluation.journal_id)
        if journal is None:
            failures.append(f"{label}: journal {revaluation.journal_id} does not exist")
            continue
        wanted = JOURNAL_STATUS.get(revaluation.status)
        if journal.status != wanted:
            failures.append(
                f"{label} is {revaluation.status} but its journal {journal.journal_number} is "
                f"{journal.status}, expected {wanted}"
            )
        if journal.source != "fx_revaluation" or journal.company_id != revaluation.company_id:
            failures.append(
                f"{label}: journal {journal.journal_number} is {journal.source} of another "
                "source or company"
            )
        if journal.gl_date != revaluation.revaluation_date:
            failures.append(f"{label}: journal dated {journal.gl_date}, not the revaluation date")
        if revaluation.status != "rejected":
            failures += _revaluation_journal_failures(
                session,
                revaluation,
                lines,
                journal,
                functional.get(revaluation.company_id, ""),
                accounts,
            )
        for line in lines:
            failures += _revaluation_document_failures(session, revaluation, line)
    failures += [
        f"company {company_id} period {period_id} has {len(numbers)} live revaluations "
        f"({', '.join(numbers)})"
        for (company_id, period_id), numbers in sorted(live.items())
        if len(numbers) > 1
    ]
    return _result_or_na(
        "FX revaluation integrity",
        len(revaluations),
        failures,
        "no FX revaluations exist at seed time (they are prepared in the app)",
    )


# --- contracts -------------------------------------------------------------------------------


def check_contract_integrity(session: Session) -> CheckResult:
    """A contract carries its company's number prefix, a customer and project of its company, and
    (for a foreign currency) the rate of its signing date; its milestone amounts add to the contract
    value and shares to 100.00 (an `applications` contract may have none); a milestone linked to an
    invoice names an approved customer invoice of the same company, customer and currency whose
    gross amount is the milestone amount."""
    failures: list[str] = []
    companies = {row.id: row for row in session.scalars(select(Company))}
    contracts = session.scalars(select(Contract).order_by(Contract.id)).all()
    for contract in contracts:
        label = f"contract {contract.contract_number}"
        company = companies.get(contract.company_id)
        if company is None:
            failures.append(f"{label}: its company does not exist")
            continue
        if contract.contract_number[3:5] != ENTITY_PREFIXES.get(company.code):
            failures.append(f"{label}: number does not carry the prefix of {company.code}")
        customer = session.get(Customer, contract.customer_id)
        if customer is None or customer.company_id != contract.company_id:
            failures.append(f"{label}: its customer is not a customer of {company.code}")
        project = session.get(Project, contract.project_id)
        if project is None or project.company_id != contract.company_id:
            failures.append(f"{label}: its project is not a project of {company.code}")
        if contract.currency_code == company.functional_currency_code:
            if contract.signing_rate != FUNCTIONAL_RATE:
                failures.append(f"{label}: signing rate {contract.signing_rate} is not 1.0000")
        else:
            stored = session.scalars(
                select(ExchangeRate.rate).where(
                    ExchangeRate.from_currency == contract.currency_code,
                    ExchangeRate.to_currency == company.functional_currency_code,
                    ExchangeRate.rate_date == contract.signed_on,
                )
            ).first()
            if stored != contract.signing_rate:
                failures.append(
                    f"{label}: signing rate {contract.signing_rate} is not the rate "
                    f"{stored} of {contract.signed_on}"
                )
        milestones = session.scalars(
            select(ContractMilestone)
            .where(ContractMilestone.contract_id == contract.id)
            .order_by(ContractMilestone.code)
        ).all()
        # Day 6: an `applications` contract (interim applications) may have no milestones; any it
        # does have, like every milestone-basis contract's, add to the value and to 100.00
        if milestones or contract.billing_basis == "milestones":
            amount = sum(row.amount_minor for row in milestones)
            if amount != contract.contract_value_minor:
                failures.append(
                    f"{label}: milestone amounts add to {amount}, the value is "
                    f"{contract.contract_value_minor}"
                )
            share = sum((Decimal(row.share_percent) for row in milestones), Decimal(0))
            if share != Decimal("100.00"):
                failures.append(f"{label}: milestone shares add to {share}, not 100.00")
        for milestone in milestones:
            if milestone.customer_invoice_id is None:
                continue
            name = f"{label} milestone {milestone.code}"
            invoice = session.get(CustomerInvoice, milestone.customer_invoice_id)
            if invoice is None:
                failures.append(f"{name}: its invoice does not exist")
                continue
            if invoice.status != "approved":
                failures.append(f"{name}: invoice {invoice.invoice_number} is {invoice.status}")
            if (invoice.company_id, invoice.customer_id, invoice.currency_code) != (
                contract.company_id,
                contract.customer_id,
                contract.currency_code,
            ):
                failures.append(
                    f"{name}: invoice {invoice.invoice_number} differs in company, customer "
                    "or currency"
                )
            if invoice.gross_minor != milestone.amount_minor:
                failures.append(
                    f"{name}: invoice gross {invoice.gross_minor} is not the milestone "
                    f"amount {milestone.amount_minor}"
                )
    return _result_or_na(
        "Contract and milestone integrity",
        len(contracts),
        failures,
        "no customer contracts exist at seed time (they are registered in the app)",
    )


# --- FX transactions and intercompany --------------------------------------------------------


def _journal_status_failures(
    label: str,
    status: str,
    journal: JournalHeader | None,
    source: str,
    company_id: int,
    *,
    required: bool,
) -> list[str]:
    """posted <=> its journal posted; a pending record's journal (if any) is pending, a rejected
    record's is rejected; the journal has the right source and company."""
    if journal is None:
        return [f"{label} is {status} but has no journal"] if required else []
    failures: list[str] = []
    wanted = TREASURY_JOURNAL_STATUS.get(status)
    if journal.status != wanted:
        failures.append(
            f"{label} is {status} but its journal {journal.journal_number} is {journal.status}"
        )
    if journal.source != source:
        failures.append(f"{label}: journal {journal.journal_number} source is {journal.source}")
    if journal.company_id != company_id:
        failures.append(f"{label}: journal {journal.journal_number} is of another company")
    return failures


def check_fx_transaction_integrity(session: Session) -> CheckResult:
    """An FX transaction's bank accounts belong to its company and currencies; it is posted exactly
    when its journal is posted (source fx_conversion, same company); a posted one's journal debits
    the buy account and credits the sell account in their currencies and amounts, with a 7100 line
    of the stated realised FX and none when it is zero."""
    failures: list[str] = []
    accounts = _account_ids(session)
    transactions = session.scalars(select(FxTransaction).order_by(FxTransaction.id)).all()
    journal_owner: dict[int, str] = {}
    for transaction in transactions:
        label = f"FX transaction {transaction.transaction_number}"
        sell = session.get(BankAccount, transaction.sell_bank_account_id)
        buy = session.get(BankAccount, transaction.buy_bank_account_id)
        for side, account, currency in (
            ("sell", sell, transaction.sell_currency),
            ("buy", buy, transaction.buy_currency),
        ):
            if account is None:
                failures.append(f"{label}: {side} bank account does not exist")
            elif account.company_id != transaction.company_id or account.currency_code != currency:
                failures.append(f"{label}: {side} bank account differs in company or currency")
        journal = (
            session.get(JournalHeader, transaction.journal_id)
            if transaction.journal_id is not None
            else None
        )
        if transaction.journal_id is not None:
            if transaction.journal_id in journal_owner:
                failures.append(
                    f"{label}: shares its journal with {journal_owner[transaction.journal_id]}"
                )
            journal_owner[transaction.journal_id] = transaction.transaction_number
        failures += _journal_status_failures(
            label,
            transaction.status,
            journal,
            "fx_conversion",
            transaction.company_id,
            required=transaction.status == "posted",
        )
        if journal is None or journal.status != "posted" or sell is None or buy is None:
            continue
        lines = list(_journal_lines(session, journal.id).values())
        sold = [row for row in lines if row.account_id == sell.gl_account_id and row.side == "Cr"]
        bought = [row for row in lines if row.account_id == buy.gl_account_id and row.side == "Dr"]
        if sum(
            row.transaction_amount_minor for row in sold
        ) != transaction.sell_amount_minor or any(
            row.currency_code != transaction.sell_currency for row in sold
        ):
            failures.append(f"{label}: journal does not credit the sell account with its amount")
        if sum(
            row.transaction_amount_minor for row in bought
        ) != transaction.buy_amount_minor or any(
            row.currency_code != transaction.buy_currency for row in bought
        ):
            failures.append(f"{label}: journal does not debit the buy account with its amount")
        realised = sum(
            row.functional_amount_minor if row.side == "Cr" else -row.functional_amount_minor
            for row in lines
            if row.account_id == accounts.get(REALISED_ACCOUNT)
        )
        if abs(realised) != abs(transaction.realised_fx_minor):
            failures.append(
                f"{label}: 7100 lines carry {realised}, realised FX is "
                f"{transaction.realised_fx_minor}"
            )
    failures += _unclaimed_journals(session, "fx_conversion", journal_owner, "FX transaction")
    return _result_or_na(
        "FX transaction integrity",
        len(transactions),
        failures,
        "no FX transactions exist at seed time (they are prepared in the app)",
    )


def _unclaimed_journals(
    session: Session, source: str, claimed: dict[int, str], noun: str
) -> list[str]:
    """Every posted journal of `source` belongs to a record of that kind."""
    return [
        f"posted {source} journal {journal.journal_number} belongs to no {noun}"
        for journal in session.scalars(
            select(JournalHeader)
            .where(JournalHeader.source == source, JournalHeader.status == "posted")
            .order_by(JournalHeader.id)
        )
        if journal.id not in claimed
    ]


def _ic_side_failures(
    session: Session,
    label: str,
    journal: JournalHeader,
    bank: BankAccount | None,
    *,
    ic_account_id: int | None,
    ic_side: str,
    bank_side: str,
    transaction: IntercompanyTransaction,
) -> list[str]:
    """One side of an IC record: the 1300 (Dr) or 2300 (Cr) line and the bank line, both in the
    record's currency and for its amount."""
    failures: list[str] = []
    lines = list(_journal_lines(session, journal.id).values())
    ic_lines = [row for row in lines if row.account_id == ic_account_id and row.side == ic_side]
    ic_amount = sum(row.transaction_amount_minor for row in ic_lines)
    if (
        ic_amount != transaction.amount_minor
        or any(row.currency_code != transaction.currency_code for row in ic_lines)
        or not ic_lines
    ):
        failures.append(
            f"{label}: {journal.journal_number} carries {ic_amount} on the intercompany account, "
            f"the record is {transaction.amount_minor} {transaction.currency_code}"
        )
    if bank is not None:
        bank_lines = [
            row for row in lines if row.account_id == bank.gl_account_id and row.side == bank_side
        ]
        if sum(row.transaction_amount_minor for row in bank_lines) != transaction.amount_minor:
            failures.append(f"{label}: {journal.journal_number} has no {bank_side} on {bank.code}")
    return failures


def check_intercompany_integrity(session: Session) -> CheckResult:
    """An intercompany record's bank accounts belong to its two companies in its currency; it is
    posted exactly when both journals are posted (source intercompany, one per company); and per
    record the 1300 receivable of the sending company agrees with the 2300 payable of the receiving
    company, in the record's currency and amount."""
    failures: list[str] = []
    accounts = _account_ids(session)
    records = session.scalars(
        select(IntercompanyTransaction).order_by(IntercompanyTransaction.id)
    ).all()
    claimed: dict[int, str] = {}
    for record in records:
        label = f"IC record {record.ic_number}"
        from_bank = session.get(BankAccount, record.from_bank_account_id)
        to_bank = session.get(BankAccount, record.to_bank_account_id)
        for side, bank, company_id in (
            ("sending", from_bank, record.from_company_id),
            ("receiving", to_bank, record.to_company_id),
        ):
            if bank is None:
                failures.append(f"{label}: {side} bank account does not exist")
            elif bank.company_id != company_id or bank.currency_code != record.currency_code:
                failures.append(f"{label}: {side} bank account differs in company or currency")
        journals = (
            (record.from_journal_id, record.from_company_id, "sending"),
            (record.to_journal_id, record.to_company_id, "receiving"),
        )
        loaded: list[JournalHeader | None] = []
        for journal_id, company_id, side in journals:
            journal = session.get(JournalHeader, journal_id) if journal_id is not None else None
            loaded.append(journal)
            if journal_id is not None:
                claimed[journal_id] = record.ic_number
            failures += _journal_status_failures(
                f"{label} ({side} side)",
                record.status,
                journal,
                "intercompany",
                company_id,
                required=record.status == "posted",
            )
        from_journal, to_journal = loaded
        if from_journal is not None and from_journal.status == "posted":
            failures += _ic_side_failures(
                session,
                label,
                from_journal,
                from_bank,
                ic_account_id=accounts.get(IC_RECEIVABLE),
                ic_side="Dr",
                bank_side="Cr",
                transaction=record,
            )
        if to_journal is not None and to_journal.status == "posted":
            failures += _ic_side_failures(
                session,
                label,
                to_journal,
                to_bank,
                ic_account_id=accounts.get(IC_PAYABLE),
                ic_side="Cr",
                bank_side="Dr",
                transaction=record,
            )
        if (from_journal is not None and from_journal.status == "posted") != (
            to_journal is not None and to_journal.status == "posted"
        ):
            failures.append(f"{label}: only one of its two journals is posted")
    failures += _unclaimed_journals(session, "intercompany", claimed, "intercompany record")
    return _result_or_na(
        "Intercompany journals and 1300 / 2300 agreement",
        len(records),
        failures,
        "no intercompany records exist at seed time (they are prepared in the app)",
    )


# --- settlement bank accounts ----------------------------------------------------------------


def check_settlement_bank_accounts(session: Session) -> CheckResult:
    """A payment batch or customer receipt settles through a bank account of its own company, and
    its `bank_account_code` is the GL code of that bank account."""
    failures: list[str] = []
    gl_codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    batches = session.scalars(select(PaymentBatch).order_by(PaymentBatch.id)).all()
    receipts = session.scalars(select(CustomerReceipt).order_by(CustomerReceipt.id)).all()
    documents = [(f"payment batch {row.batch_number}", row) for row in batches] + [
        (f"receipt {row.receipt_number}", row) for row in receipts
    ]
    for label, row in documents:
        account = session.get(BankAccount, row.bank_account_id)
        if account is None:
            failures.append(f"{label}: bank account {row.bank_account_id} does not exist")
            continue
        if account.company_id != row.company_id:
            failures.append(f"{label}: bank account {account.code} is of another company")
        if row.bank_account_code != gl_codes.get(account.gl_account_id):
            failures.append(
                f"{label}: bank_account_code {row.bank_account_code} is not the GL code "
                f"{gl_codes.get(account.gl_account_id)} of {account.code}"
            )
    return _result_or_na(
        "Settlement bank accounts",
        len(documents),
        failures,
        "no payment batches or receipts exist at seed time",
    )


DAY5_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_exchange_rate_rules,
    check_demo_rates_match_generator,
    check_revaluation_integrity,
    check_contract_integrity,
    check_fx_transaction_integrity,
    check_intercompany_integrity,
    check_settlement_bank_accounts,
)
