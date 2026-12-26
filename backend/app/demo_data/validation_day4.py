"""Day 4 data-quality checks (bank accounts and reconciliation); run by `run_data_quality`.

Master-data checks (the 15 seeded bank accounts, their GL links, rules and CSV mappings) run on the
seeded data. The integrity checks (statements and transactions, bank-source journals, matches,
opening-balance journals) are real functions that run on any database; the seed stores no
statements, transactions, sessions or journals, so on a fresh seed they report NOT APPLICABLE,
never PASS on empty data. The tests build the records directly and corrupt them to show every
check can fail.
"""

import re
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data.banking import BANK_ACCOUNTS
from app.demo_data.validation import CheckResult, _result
from app.demo_data.validation_day3 import _result_or_na
from app.engines.banking.accounts import MASKED_NUMBER, validate_mapping
from app.engines.errors import DocumentError
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    ChartOfAccount,
    Company,
    Currency,
    JournalHeader,
    LedgerEntry,
    ReconciliationAdjustment,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationRule,
    ReconciliationSession,
    StatementImportMapping,
    SuspenseItem,
)

BANK_SOURCES = ("bank_charges", "bank_suspense", "suspense_clearance")
BANK_SERIES = "BK"
# The GL name family of a bank account: "Bank – GBP operating account" is a GBP account.
GL_NAME_CURRENCY = re.compile(r"^Bank – ([A-Z]{3})\b")
FEE_ACCOUNT_TYPES = ("expense", "finance")
SUSPENSE_ACCOUNT_TYPES = ("liability", "asset")
ADJUSTMENT_SOURCE = {"bank_charges": "bank_charges", "suspense": "bank_suspense"}


def _bank_accounts(session: Session) -> list[BankAccount]:
    return list(session.scalars(select(BankAccount).order_by(BankAccount.id)))


# --- master data ---------------------------------------------------------------------------------


def check_bank_accounts_plan(session: Session) -> CheckResult:
    """Every bank account of the Day 4 plan exists with its company, currency and GL account, and
    every bank account (planned or added later) carries its company's prefix and its currency in
    its code, is synthetic in bank name and masked number, and is unique in code."""
    failures: list[str] = []
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    gl_codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    accounts = _bank_accounts(session)
    found = {account.code: account for account in accounts}
    for company, code, currency, _purpose, gl_code, _masked in BANK_ACCOUNTS:
        account = found.get(code)
        if account is None:
            failures.append(f"bank account {code} is missing")
            continue
        actual = (
            companies.get(account.company_id),
            account.currency_code,
            gl_codes.get(account.gl_account_id),
        )
        if actual != (company, currency, gl_code):
            failures.append(
                f"bank account {code}: company/currency/GL account are {actual}, "
                f"expected {(company, currency, gl_code)}"
            )
    seen: set[str] = set()
    for account in accounts:
        if account.code in seen:
            failures.append(f"bank account code {account.code} appears more than once")
        seen.add(account.code)
        company = companies.get(account.company_id)
        parts = account.code.split("-")
        if company is None:
            failures.append(f"bank account {account.code} belongs to no existing company")
        elif len(parts) != 4 or parts[0] != "BA" or parts[1] != ENTITY_PREFIXES.get(company):
            failures.append(f"bank account {account.code} does not carry the prefix of {company}")
        if len(parts) == 4 and parts[2] != account.currency_code:
            failures.append(
                f"bank account {account.code} names {parts[2]} but is in {account.currency_code}"
            )
        if not MASKED_NUMBER.match(account.masked_account_number or ""):
            failures.append(f"bank account {account.code}: number is not masked SYN-****NNNN")
        if "(demo)" not in (account.bank_name or ""):
            failures.append(f"bank account {account.code}: bank name is not labelled (demo)")
    return _result("Bank accounts equal the plan", len(accounts), failures)


def check_bank_account_links(session: Session) -> CheckResult:
    """Each active bank account is linked to an active asset GL account of the chart (unique per
    company), its currency exists, and the currency matches the GL account's naming family."""
    failures: list[str] = []
    currencies = set(session.scalars(select(Currency.code)))
    gl = {row.id: row for row in session.scalars(select(ChartOfAccount))}
    accounts = _bank_accounts(session)
    taken: dict[tuple[int, int], str] = {}
    for account in accounts:
        if account.currency_code not in currencies:
            failures.append(f"bank account {account.code}: currency {account.currency_code!r}")
        key = (account.company_id, account.gl_account_id)
        if key in taken:
            failures.append(
                f"bank accounts {taken[key]} and {account.code} share a GL account in one company"
            )
        taken.setdefault(key, account.code)
        row = gl.get(account.gl_account_id)
        if row is None:
            failures.append(f"bank account {account.code} is linked to no existing GL account")
            continue
        if not account.is_active:
            continue
        if not row.is_active or row.account_type != "asset":
            failures.append(
                f"bank account {account.code}: GL account {row.code} is not an active asset account"
            )
        family = GL_NAME_CURRENCY.match(row.name)
        if family is None or family.group(1) != account.currency_code:
            failures.append(
                f"bank account {account.code} ({account.currency_code}): GL account {row.code} "
                f"is named {row.name!r}, not a {account.currency_code} bank account"
            )
    return _result("Bank account GL links and currency", len(accounts), failures)


def check_reconciliation_rules(session: Session) -> CheckResult:
    """Every bank account has exactly one rules row, with a tolerance of 0 to 31 days, fee keywords,
    an expense or finance fee account and a liability or asset suspense account."""
    failures: list[str] = []
    accounts = _bank_accounts(session)
    gl = {row.id: row for row in session.scalars(select(ChartOfAccount))}
    rules: dict[int, list[ReconciliationRule]] = {}
    for rule in session.scalars(select(ReconciliationRule).order_by(ReconciliationRule.id)):
        rules.setdefault(rule.bank_account_id, []).append(rule)
    known = {account.id for account in accounts}
    failures += [
        f"rules row for bank account id {account_id} that does not exist"
        for account_id in sorted(rules.keys() - known)
    ]
    for account in accounts:
        rows = rules.get(account.id, [])
        if len(rows) != 1:
            failures.append(f"bank account {account.code} has {len(rows)} rules rows, expected 1")
            continue
        rule = rows[0]
        if not 0 <= rule.date_tolerance_days <= 31:
            failures.append(f"bank account {account.code}: tolerance {rule.date_tolerance_days}")
        keywords = [part.strip() for part in rule.fee_keywords.split(",")]
        if not all(keywords):
            failures.append(f"bank account {account.code}: fee keywords {rule.fee_keywords!r}")
        fee, suspense = gl.get(rule.fee_account_id), gl.get(rule.suspense_account_id)
        if fee is None or not fee.is_active or fee.account_type not in FEE_ACCOUNT_TYPES:
            failures.append(f"bank account {account.code}: fee account is not an active expense")
        if (
            suspense is None
            or not suspense.is_active
            or suspense.account_type not in SUSPENSE_ACCOUNT_TYPES
            or suspense.id == account.gl_account_id
        ):
            failures.append(f"bank account {account.code}: suspense account is not usable")
    return _result("Reconciliation rules", len(accounts), failures)


def check_statement_mappings(session: Session) -> CheckResult:
    """Every bank account has at least one CSV mapping, each valid under the import rules."""
    failures: list[str] = []
    accounts = _bank_accounts(session)
    by_account: dict[int, list[StatementImportMapping]] = {}
    for mapping in session.scalars(
        select(StatementImportMapping).order_by(StatementImportMapping.id)
    ):
        by_account.setdefault(mapping.bank_account_id, []).append(mapping)
    known = {account.id for account in accounts}
    failures += [
        f"mapping for bank account id {account_id} that does not exist"
        for account_id in sorted(by_account.keys() - known)
    ]
    checked = 0
    for account in accounts:
        mappings = by_account.get(account.id, [])
        if not mappings:
            failures.append(f"bank account {account.code} has no CSV mapping")
        for mapping in mappings:
            checked += 1
            try:
                validate_mapping(
                    {
                        "name": mapping.name,
                        "has_header": mapping.has_header,
                        "delimiter": mapping.delimiter,
                        "date_format": mapping.date_format,
                        "col_bank_txn_id": mapping.col_bank_txn_id,
                        "col_date": mapping.col_date,
                        "col_reference": mapping.col_reference,
                        "col_amount": mapping.col_amount,
                        "col_debit": mapping.col_debit,
                        "col_credit": mapping.col_credit,
                    }
                )
            except DocumentError as error:
                failures.append(f"bank account {account.code}, mapping {mapping.name!r}: {error}")
    return _result("Statement import mappings", len(accounts) + checked, failures)


# --- integrity (NOT APPLICABLE until a database is in use) ---------------------------------------


def check_statement_integrity(session: Session) -> CheckResult:
    """Each statement and each of its transactions belongs to the same company and bank account
    as the statement, in the account currency; the statement's counts equal its rows; the
    non-duplicate rows take the opening balance to the closing balance; a reconciliation session
    sits on its statement's company and bank account."""
    failures: list[str] = []
    accounts = {account.id: account for account in _bank_accounts(session)}
    statements = session.scalars(select(BankStatement).order_by(BankStatement.id)).all()
    for statement in statements:
        label = f"statement {statement.statement_reference}"
        account = accounts.get(statement.bank_account_id)
        if account is None:
            failures.append(f"{label}: bank account does not exist")
            continue
        if account.company_id != statement.company_id:
            failures.append(f"{label}: company differs from that of bank account {account.code}")
        rows = session.scalars(
            select(BankTransaction).where(BankTransaction.statement_id == statement.id)
        ).all()
        for row in rows:
            if (row.company_id, row.bank_account_id) != (
                statement.company_id,
                statement.bank_account_id,
            ):
                failures.append(f"{label} row {row.row_number}: company or bank account differs")
            if row.currency_code != account.currency_code:
                failures.append(
                    f"{label} row {row.row_number}: currency {row.currency_code} is not "
                    f"{account.currency_code}"
                )
        duplicates = sum(1 for row in rows if row.status == "duplicate")
        if (len(rows), duplicates) != (statement.rows_imported, statement.duplicates_excluded):
            failures.append(
                f"{label}: {len(rows)} rows / {duplicates} duplicates stored but "
                f"{statement.rows_imported} / {statement.duplicates_excluded} recorded"
            )
        net = sum(row.amount_minor for row in rows if row.status != "duplicate")
        if statement.opening_balance_minor + net != statement.closing_balance_minor:
            failures.append(
                f"{label}: opening {statement.opening_balance_minor} + rows {net} != "
                f"closing {statement.closing_balance_minor}"
            )
    for reconciliation in session.scalars(select(ReconciliationSession)):
        statement = session.get(BankStatement, reconciliation.statement_id)
        if statement is None or (statement.company_id, statement.bank_account_id) != (
            reconciliation.company_id,
            reconciliation.bank_account_id,
        ):
            failures.append(
                f"session {reconciliation.session_number}: company or bank account differs "
                "from its statement"
            )
    return _result_or_na(
        "Bank statement and transaction integrity",
        len(statements),
        failures,
        "no bank statements exist at seed time (they are imported in the app)",
    )


def check_bank_journal_traceability(session: Session) -> CheckResult:
    """Every posted bank-source journal (bank_charges, bank_suspense, suspense_clearance) traces to
    a reconciliation adjustment, suspense item or clearance of its company, and every posted
    adjustment, suspense item and cleared item points at a posted journal of the right source."""
    failures: list[str] = []
    journals = {
        journal.id: journal
        for journal in session.scalars(
            select(JournalHeader).where(
                JournalHeader.source.in_(BANK_SOURCES), JournalHeader.status == "posted"
            )
        )
    }
    adjustments = session.scalars(select(ReconciliationAdjustment)).all()
    items = session.scalars(select(SuspenseItem)).all()
    sessions = {row.id: row for row in session.scalars(select(ReconciliationSession))}
    suspense_journal_ids = {
        adjustment.journal_id
        for adjustment in adjustments
        if adjustment.status == "posted" and adjustment.kind == "suspense"
    }
    traced: set[int] = set()

    def trace(label: str, journal_id: int | None, source: str, company_id: int | None) -> None:
        journal = session.get(JournalHeader, journal_id) if journal_id is not None else None
        if journal is None:
            failures.append(f"{label}: journal {journal_id} does not exist")
            return
        traced.add(journal.id)
        if journal.status != "posted" or journal.source != source:
            failures.append(
                f"{label}: journal {journal.journal_number} is {journal.status}/{journal.source}, "
                f"expected posted/{source}"
            )
        if company_id is not None and journal.company_id != company_id:
            failures.append(f"{label}: journal {journal.journal_number} is of another company")
        if not (journal.journal_number or "").startswith(f"{BANK_SERIES}-"):
            failures.append(f"{label}: journal {journal.journal_number} is not in the BK series")

    for adjustment in adjustments:
        label = f"{adjustment.kind} adjustment {adjustment.id}"
        owner = sessions.get(adjustment.session_id)
        if adjustment.status == "posted":
            trace(
                label,
                adjustment.journal_id,
                ADJUSTMENT_SOURCE[adjustment.kind],
                owner.company_id if owner else None,
            )
        elif adjustment.journal_id is not None:
            failures.append(f"{label} is {adjustment.status} but has a journal")
    for item in items:
        label = f"suspense item {item.id}"
        trace(label, item.journal_id, "bank_suspense", item.company_id)
        if item.journal_id not in suspense_journal_ids:
            failures.append(f"{label}: its journal is not that of a posted suspense adjustment")
        owner = sessions.get(item.session_id)
        if owner is not None and owner.company_id != item.company_id:
            failures.append(f"{label}: company differs from its session")
        if (item.status == "cleared") != (item.clearing_journal_id is not None):
            failures.append(
                f"{label} is {item.status} with clearing journal {item.clearing_journal_id}"
            )
        if item.clearing_journal_id is not None:
            trace(label, item.clearing_journal_id, "suspense_clearance", item.company_id)
    failures += [
        f"posted {journal.source} journal {journal.journal_number} traces to no adjustment, "
        "suspense item or clearance"
        for journal_id, journal in sorted(journals.items())
        if journal_id not in traced
    ]
    return _result_or_na(
        "Bank journal traceability",
        len(journals) + len(adjustments) + len(items),
        failures,
        "no bank-source journals, adjustments or suspense items exist at seed time",
    )


def check_match_integrity(session: Session) -> CheckResult:
    """Every active match item names an existing bank transaction or ledger entry of its session's
    company and bank account (ledger entries on the account's GL account); no ledger entry or bank
    transaction is in two active matches; an active match has both sides, a reversed one none."""
    failures: list[str] = []
    matches = session.scalars(select(ReconciliationMatch).order_by(ReconciliationMatch.id)).all()
    accounts = {account.id: account for account in _bank_accounts(session)}
    sessions = {row.id: row for row in session.scalars(select(ReconciliationSession))}
    ledger_seen: dict[int, int] = {}
    bank_seen: dict[int, int] = {}
    for match in matches:
        label = f"match {match.id}"
        owner = sessions.get(match.session_id)
        account = accounts.get(owner.bank_account_id) if owner else None
        if owner is None or account is None:
            failures.append(f"{label}: its session or bank account does not exist")
            continue
        items = session.scalars(
            select(ReconciliationMatchItem)
            .where(ReconciliationMatchItem.match_id == match.id)
            .order_by(ReconciliationMatchItem.id)
        ).all()
        active = [item for item in items if item.is_active]
        if match.status == "reversed" and active:
            failures.append(f"{label} is reversed but has active items")
        if match.status == "active" and (
            not any(item.bank_transaction_id is not None for item in active)
            or not any(item.ledger_entry_id is not None for item in active)
        ):
            failures.append(f"{label} is active but lacks a bank row or a ledger line")
        for item in active:
            if item.bank_transaction_id is not None:
                row = session.get(BankTransaction, item.bank_transaction_id)
                if row is None:
                    failures.append(f"{label}: bank transaction {item.bank_transaction_id} missing")
                elif (row.company_id, row.bank_account_id) != (owner.company_id, account.id):
                    failures.append(
                        f"{label}: bank transaction {row.bank_txn_id} is on another account"
                    )
                if item.bank_transaction_id in bank_seen:
                    failures.append(
                        f"bank transaction {item.bank_transaction_id} is in active matches "
                        f"{bank_seen[item.bank_transaction_id]} and {match.id}"
                    )
                bank_seen.setdefault(item.bank_transaction_id, match.id)
            if item.ledger_entry_id is not None:
                entry = session.get(LedgerEntry, item.ledger_entry_id)
                if entry is None:
                    failures.append(f"{label}: ledger entry {item.ledger_entry_id} does not exist")
                elif (entry.company_id, entry.account_id) != (
                    owner.company_id,
                    account.gl_account_id,
                ):
                    failures.append(
                        f"{label}: ledger entry {entry.id} is not on the GL account of "
                        f"{account.code}"
                    )
                if item.ledger_entry_id in ledger_seen:
                    failures.append(
                        f"ledger entry {item.ledger_entry_id} is in active matches "
                        f"{ledger_seen[item.ledger_entry_id]} and {match.id}"
                    )
                ledger_seen.setdefault(item.ledger_entry_id, match.id)
    return _result_or_na(
        "Reconciliation match integrity",
        len(matches),
        failures,
        "no reconciliation matches exist at seed time",
    )


def check_opening_balance_journals(session: Session) -> CheckResult:
    """At most one live (not rejected) opening-balance journal per company, and a posted one is in
    the company's OB series."""
    failures: list[str] = []
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    journals = session.scalars(
        select(JournalHeader)
        .where(JournalHeader.source == "opening_balance")
        .order_by(JournalHeader.id)
    ).all()
    live: dict[int, int] = {}
    for journal in journals:
        if journal.status == "rejected":
            continue
        live[journal.company_id] = live.get(journal.company_id, 0) + 1
        prefix = ENTITY_PREFIXES.get(companies.get(journal.company_id, ""), "")
        if journal.status == "posted" and not (journal.journal_number or "").startswith(
            f"OB-{prefix}-"
        ):
            failures.append(
                f"opening-balance journal {journal.journal_number or journal.id} is not in the "
                "OB series of its company"
            )
    failures += [
        f"company {companies.get(company_id, company_id)} has {count} live opening-balance journals"
        for company_id, count in sorted(live.items())
        if count > 1
    ]
    return _result_or_na(
        "Opening balance journals",
        len(journals),
        failures,
        "no opening-balance journal exists at seed time (it is posted in the app)",
    )


DAY4_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_bank_accounts_plan,
    check_bank_account_links,
    check_reconciliation_rules,
    check_statement_mappings,
    check_statement_integrity,
    check_bank_journal_traceability,
    check_match_integrity,
    check_opening_balance_journals,
)
