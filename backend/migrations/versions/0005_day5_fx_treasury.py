"""Day 5: FX and treasury schema (journal sources, rate source and insert-only rates, settlement
bank accounts, revaluations, contracts, FX transactions, intercompany records).

Revision ID: 0005_day5_fx_treasury
Revises: 0004_day4_banking_reconciliation

UPGRADE (one transaction, FK checks deferred to commit, as 0003 and 0004)
  journal_headers   rebuilt: the source CHECK adds fx_revaluation, fx_conversion, intercompany.
                    Every index and trigger on the table is read from sqlite_master and recreated
                    verbatim, so the 0004 ledger rules are kept exactly as they were.
  exchange_rates    rebuilt: + created_by_user_id (NULL FK users), source CHECK IN
                    ('synthetic_bar', 'synthetic_demo', 'manual'); existing rows keep their source
                    ('synthetic_bar'). Triggers trg_exchange_rates_no_update / _no_delete make the
                    table insert-only. RESET PATH: a caller that must clear or correct the table
                    (the seed's reset, a test) drops those two triggers first and recreates them
                    afterwards with the statements in _rate_triggers(); there is no other bypass.
  payment_batches,  rebuilt: the bank_account_code IN ('1010') CHECK is dropped, bank_account_id
  customer_receipts   (NOT NULL FK bank_accounts) is added and backfilled with the company's bank
                    account whose GL account is 1010 (upgrade refuses, changing nothing, when a
                    company with batches or receipts has none). bank_account_code is kept; triggers
                    tie it to the GL code of bank_account_id's GL account and tie the bank account
                    to the row's company. Every Day 3 / Day 4 index and trigger on the two tables is
                    recreated verbatim, the two "frozen" triggers also freeze bank_account_id.
  new tables        fx_revaluations, fx_revaluation_lines, contracts, contract_milestones,
                    fx_transactions, intercompany_transactions, with their CHECKs, unique indexes
                    and triggers (insert-only lines; a posted or rejected revaluation, FX
                    transaction or intercompany record is frozen; a posted revaluation, FX
                    transaction or intercompany record needs its journal(s) posted; a milestone's
                    invoice link is set once).

DOWNGRADE to 0004
  Refuses (RuntimeError, nothing changed) when any Day 5 row exists: a row in a new table, a journal
  with a Day 5 source, a manual exchange rate, or a payment batch / receipt that settles into a bank
  account other than GL 1010. Otherwise the 0004 schema is restored exactly (tables, indexes,
  triggers). Rates with source synthetic_demo are kept (the 0004 table has no source CHECK).
"""

from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_day5_fx_treasury"
down_revision: str | None = "0004_day4_banking_reconciliation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DAY4_SOURCES_TAIL = "'suspense_clearance')"
DAY5_SOURCES_TAIL = "'suspense_clearance', 'fx_revaluation', 'fx_conversion', 'intercompany')"
NEW_SOURCES = "'fx_revaluation', 'fx_conversion', 'intercompany'"

_NEW_TABLE_NAMES = (
    "fx_revaluations",
    "fx_revaluation_lines",
    "contracts",
    "contract_milestones",
    "fx_transactions",
    "intercompany_transactions",
)
_SETTLEMENT_TABLES = ("payment_batches", "customer_receipts")
_BACKFILL_BANK_ACCOUNT = (
    "(SELECT ba.id FROM bank_accounts ba JOIN chart_of_accounts c ON c.id = ba.gl_account_id "
    "WHERE ba.company_id = o.company_id AND c.code = '1010')"
)


# --- helpers ----------------------------------------------------------------------------------


def _sql(statement: str, parameters: tuple = ()):
    """Run one statement verbatim (no bind-parameter parsing of the SQL text)."""
    return op.get_bind().exec_driver_sql(statement, parameters)


def _begin_atomic() -> None:
    """Open a real transaction now (pysqlite starts none for DDL) and defer FK checks to commit."""
    connection = op.get_bind()
    dbapi_connection = connection.connection.dbapi_connection
    if not dbapi_connection.in_transaction:
        op.execute("BEGIN")
    op.execute("PRAGMA defer_foreign_keys = ON")


def _replace_once(sql: str, old: str, new: str) -> str:
    if sql.count(old) != 1:
        raise RuntimeError(f"unexpected schema: expected exactly one {old!r} in the table SQL")
    return sql.replace(old, new)


def _rebuild(
    table: str,
    *,
    edit_table: Callable[[str], str],
    added: dict[str, str] | None = None,
    edit_trigger: Callable[[str, str], str] | None = None,
    drop_indexes: Sequence[str] = (),
    drop_triggers: Sequence[str] = (),
) -> None:
    """Recreate `table` from its edited CREATE statement, keeping rows, indexes and triggers.

    Rows are copied through a scratch table with their ids; `added` gives the SQL expression (over
    the scratch alias `o`) of every column the old table does not have. Indexes and triggers are
    read from sqlite_master before the drop and recreated verbatim (the trigger text may be edited);
    the ones named in `drop_indexes` / `drop_triggers` are not recreated.
    """
    objects = _sql(
        "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = ? AND sql IS NOT NULL",
        (table,),
    ).all()
    create = next(sql for kind, _name, sql in objects if kind == "table")
    indexes = [(n, s) for kind, n, s in objects if kind == "index" and n not in drop_indexes]
    triggers = [(n, s) for kind, n, s in objects if kind == "trigger" and n not in drop_triggers]
    _sql(f"CREATE TABLE _old_{table} AS SELECT * FROM {table}")
    _sql(f"DROP TABLE {table}")
    _sql(edit_table(create))
    columns = [row[1] for row in _sql(f"PRAGMA table_info({table})").all()]
    expressions = ", ".join((added or {}).get(column, f"o.{column}") for column in columns)
    _sql(
        f"INSERT INTO {table} ({', '.join(columns)}) SELECT {expressions} "
        f"FROM _old_{table} o ORDER BY o.id"
    )
    _sql(f"DROP TABLE _old_{table}")
    for _name, statement in indexes:
        _sql(statement)
    for name, statement in triggers:
        _sql(edit_trigger(name, statement) if edit_trigger else statement)


def _trigger(name: str, event: str, table: str, when: str, message: str) -> tuple[str, str]:
    return (
        name,
        f"CREATE TRIGGER {name} BEFORE {event} ON {table}\n"
        f"WHEN {when}\nBEGIN SELECT RAISE(ABORT, '{message}'); END",
    )


# --- journal_headers --------------------------------------------------------------------------


def _journal_headers_up(sql: str) -> str:
    return _replace_once(sql, DAY4_SOURCES_TAIL, DAY5_SOURCES_TAIL)


def _journal_headers_down(sql: str) -> str:
    return _replace_once(sql, DAY5_SOURCES_TAIL, DAY4_SOURCES_TAIL)


# --- exchange_rates ---------------------------------------------------------------------------

_RATE_TYPE_CHECK = (
    "    CONSTRAINT ck_exchange_rates_rate_type_values CHECK (rate_type IN ('daily', 'closing')),\n"
)
_RATE_SOURCE_CHECK = (
    "    CONSTRAINT ck_exchange_rates_source_values CHECK "
    "(source IN ('synthetic_bar', 'synthetic_demo', 'manual')),\n"
)
_RATE_CREATED_BY = "    created_by_user_id INTEGER,\n"
_RATE_LAST_FK = "FOREIGN KEY(to_currency) REFERENCES currencies (code)\n)"
_RATE_CREATED_BY_FK = (
    "FOREIGN KEY(to_currency) REFERENCES currencies (code),\n"
    "    CONSTRAINT fk_exchange_rates_created_by_user_id_users "
    "FOREIGN KEY(created_by_user_id) REFERENCES users (id)\n)"
)


def _exchange_rates_up(sql: str) -> str:
    sql = _replace_once(
        sql,
        "    created_at DATETIME NOT NULL,\n",
        f"    created_at DATETIME NOT NULL,\n{_RATE_CREATED_BY}",
    )
    sql = _replace_once(sql, _RATE_TYPE_CHECK, _RATE_TYPE_CHECK + _RATE_SOURCE_CHECK)
    return _replace_once(sql, _RATE_LAST_FK, _RATE_CREATED_BY_FK)


def _exchange_rates_down(sql: str) -> str:
    sql = _replace_once(
        sql,
        f"    created_at DATETIME NOT NULL,\n{_RATE_CREATED_BY}",
        "    created_at DATETIME NOT NULL,\n",
    )
    sql = _replace_once(sql, _RATE_TYPE_CHECK + _RATE_SOURCE_CHECK, _RATE_TYPE_CHECK)
    return _replace_once(sql, _RATE_CREATED_BY_FK, _RATE_LAST_FK)


def _rate_triggers() -> tuple[tuple[str, str], ...]:
    """Exchange rates are insert-only. Drop and recreate these two to reset the table."""
    return (
        (
            "trg_exchange_rates_no_update",
            """CREATE TRIGGER trg_exchange_rates_no_update BEFORE UPDATE ON exchange_rates
BEGIN SELECT RAISE(ABORT, 'exchange rates are insert-only: update refused'); END""",
        ),
        (
            "trg_exchange_rates_no_delete",
            """CREATE TRIGGER trg_exchange_rates_no_delete BEFORE DELETE ON exchange_rates
BEGIN SELECT RAISE(ABORT, 'exchange rates are insert-only: delete refused'); END""",
        ),
    )


# --- payment_batches and customer_receipts ----------------------------------------------------

_BANK_CODE_COLUMN = "    bank_account_code VARCHAR(4) DEFAULT '1010' NOT NULL,\n"
_BANK_ID_COLUMN = "    bank_account_id INTEGER NOT NULL,\n"
_FROZEN_OLD = "NEW.bank_account_code IS NOT OLD.bank_account_code"
_FROZEN_NEW = f"{_FROZEN_OLD} OR NEW.bank_account_id IS NOT OLD.bank_account_id"
_SETTLEMENT = {
    # table: (code CHECK line, constraint the CHECK sits before, last FK line, frozen trigger)
    "payment_batches": (
        "    CONSTRAINT ck_payment_batches_bank_account CHECK (bank_account_code IN ('1010')),\n",
        "    CONSTRAINT ck_payment_batches_total_non_negative",
        "    CONSTRAINT fk_payment_batches_rejected_by_user_id_users "
        "FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)\n)",
        "trg_payment_batches_released_frozen",
    ),
    "customer_receipts": (
        "    CONSTRAINT ck_customer_receipts_bank_account CHECK (bank_account_code IN ('1010')),\n",
        "    CONSTRAINT ck_customer_receipts_receipt_rate_format",
        "    CONSTRAINT fk_customer_receipts_journal_id_journal_headers "
        "FOREIGN KEY(journal_id) REFERENCES journal_headers (id)\n)",
        "trg_customer_receipts_approved_frozen",
    ),
}


def _bank_fk(table: str) -> str:
    return (
        f"    CONSTRAINT fk_{table}_bank_account_id_bank_accounts "
        "FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id)"
    )


def _settlement_up(table: str) -> Callable[[str], str]:
    check, _before, last_fk, _frozen = _SETTLEMENT[table]

    def edit(sql: str) -> str:
        sql = _replace_once(sql, _BANK_CODE_COLUMN, _BANK_CODE_COLUMN + _BANK_ID_COLUMN)
        sql = _replace_once(sql, check, "")
        return _replace_once(sql, last_fk, last_fk[:-2] + f",\n{_bank_fk(table)}\n)")

    return edit


def _settlement_down(table: str) -> Callable[[str], str]:
    check, before, last_fk, _frozen = _SETTLEMENT[table]

    def edit(sql: str) -> str:
        sql = _replace_once(sql, _BANK_CODE_COLUMN + _BANK_ID_COLUMN, _BANK_CODE_COLUMN)
        sql = _replace_once(sql, before, check + before)
        return _replace_once(sql, last_fk[:-2] + f",\n{_bank_fk(table)}\n)", last_fk)

    return edit


def _settlement_trigger_edit(table: str, *, up: bool) -> Callable[[str, str], str]:
    frozen = _SETTLEMENT[table][3]
    old, new = (_FROZEN_OLD, _FROZEN_NEW) if up else (_FROZEN_NEW, _FROZEN_OLD)

    def edit(name: str, sql: str) -> str:
        return _replace_once(sql, old, new) if name == frozen else sql

    return edit


def _settlement_triggers() -> tuple[tuple[str, str], ...]:
    """Tie bank_account_code to the GL code of bank_account_id and the bank account's company."""
    triggers = []
    for table, noun in (("payment_batches", "payment batch"), ("customer_receipts", "receipt")):
        for event in ("INSERT", "UPDATE"):
            name = f"trg_{table}_bank_account_{event.lower()}"
            triggers.append(
                (
                    name,
                    f"""CREATE TRIGGER {name} BEFORE {event} ON {table}
BEGIN
  SELECT RAISE(ABORT, 'the bank account must belong to the {noun} company')
  WHERE NOT EXISTS (SELECT 1 FROM bank_accounts b WHERE b.id = NEW.bank_account_id AND b.company_id = NEW.company_id);
  SELECT RAISE(ABORT, 'bank_account_code must be the GL code of the bank account')
  WHERE NOT EXISTS (SELECT 1 FROM bank_accounts b JOIN chart_of_accounts c ON c.id = b.gl_account_id WHERE b.id = NEW.bank_account_id AND c.code = NEW.bank_account_code);
END""",
                )
            )
    return tuple(triggers)


# --- new tables -------------------------------------------------------------------------------
#
# Tables are the DDL of the Day 5 models (CREATE TABLE as SQLAlchemy emits it for SQLite), written
# out so the migration never depends on the models.

_NEW_TABLES: tuple[tuple[str, str], ...] = (
    (
        "fx_revaluations",
        """CREATE TABLE fx_revaluations (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    revaluation_number VARCHAR(30) NOT NULL,
    revaluation_date DATE NOT NULL,
    status VARCHAR(10) DEFAULT 'proposed' NOT NULL,
    journal_id INTEGER NOT NULL,
    items_count INTEGER NOT NULL,
    total_gain_minor INTEGER NOT NULL,
    total_loss_minor INTEGER NOT NULL,
    net_unrealised_minor INTEGER NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_fx_revaluations PRIMARY KEY (id),
    CONSTRAINT ck_fx_revaluations_status_values CHECK (status IN ('proposed', 'posted', 'rejected')),
    CONSTRAINT ck_fx_revaluations_number_format CHECK (revaluation_number GLOB 'FXR-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND substr(revaluation_number, 5, 2) IN ('UK', 'EU', 'ME')),
    CONSTRAINT ck_fx_revaluations_items_positive CHECK (items_count > 0),
    CONSTRAINT ck_fx_revaluations_gain_non_negative CHECK (total_gain_minor >= 0),
    CONSTRAINT ck_fx_revaluations_loss_non_negative CHECK (total_loss_minor >= 0),
    CONSTRAINT ck_fx_revaluations_net_equals_gain_less_loss CHECK (net_unrealised_minor = total_gain_minor - total_loss_minor),
    CONSTRAINT ck_fx_revaluations_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_fx_revaluations_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_fx_revaluations_posted_has_approver CHECK (status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_fx_revaluations_approver_only_when_posted CHECK (status = 'posted' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_fx_revaluations_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT fk_fx_revaluations_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_fx_revaluations_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT uq_fx_revaluations_revaluation_number UNIQUE (revaluation_number),
    CONSTRAINT uq_fx_revaluations_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_fx_revaluations_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id),
    CONSTRAINT fk_fx_revaluations_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_fx_revaluations_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_fx_revaluations_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "fx_revaluation_lines",
        """CREATE TABLE fx_revaluation_lines (
    id INTEGER NOT NULL,
    revaluation_id INTEGER NOT NULL,
    item_number INTEGER NOT NULL,
    item_kind VARCHAR(15) NOT NULL,
    account_id INTEGER NOT NULL,
    currency_code CHAR(3) NOT NULL,
    closing_rate VARCHAR(20) NOT NULL,
    bank_account_id INTEGER,
    counterparty_type VARCHAR(10),
    counterparty_code VARCHAR(30),
    reference VARCHAR(50),
    customer_invoice_id INTEGER,
    supplier_invoice_id INTEGER,
    supplier_credit_note_id INTEGER,
    transaction_balance_minor INTEGER NOT NULL,
    carrying_minor INTEGER NOT NULL,
    revalued_minor INTEGER NOT NULL,
    adjustment_minor INTEGER NOT NULL,
    item_journal_line_number INTEGER,
    fx_journal_line_number INTEGER,
    CONSTRAINT pk_fx_revaluation_lines PRIMARY KEY (id),
    CONSTRAINT uq_fx_revaluation_lines_revaluation_id_item_number UNIQUE (revaluation_id, item_number),
    CONSTRAINT ck_fx_revaluation_lines_item_number_positive CHECK (item_number >= 1),
    CONSTRAINT ck_fx_revaluation_lines_item_kind_values CHECK (item_kind IN ('bank', 'debtor', 'creditor', 'intercompany', 'other')),
    CONSTRAINT ck_fx_revaluation_lines_closing_rate_format CHECK (closing_rate GLOB '[0-9]*' AND closing_rate NOT GLOB '*[^0-9.]*' AND closing_rate NOT GLOB '*.*.*' AND closing_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(closing_rate AS REAL) > 0),
    CONSTRAINT ck_fx_revaluation_lines_counterparty_type_values CHECK (counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor')),
    CONSTRAINT ck_fx_revaluation_lines_adjustment_equals_revalued_less_carrying CHECK (adjustment_minor = revalued_minor - carrying_minor),
    CONSTRAINT ck_fx_revaluation_lines_bank_kind_has_account CHECK ((item_kind = 'bank') = (bank_account_id IS NOT NULL)),
    CONSTRAINT ck_fx_revaluation_lines_at_most_one_document CHECK ((customer_invoice_id IS NOT NULL) + (supplier_invoice_id IS NOT NULL) + (supplier_credit_note_id IS NOT NULL) <= 1),
    CONSTRAINT ck_fx_revaluation_lines_item_journal_line_positive CHECK (item_journal_line_number IS NULL OR item_journal_line_number >= 1),
    CONSTRAINT ck_fx_revaluation_lines_fx_journal_line_positive CHECK (fx_journal_line_number IS NULL OR fx_journal_line_number >= 1),
    CONSTRAINT fk_fx_revaluation_lines_revaluation_id_fx_revaluations FOREIGN KEY(revaluation_id) REFERENCES fx_revaluations (id),
    CONSTRAINT fk_fx_revaluation_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_fx_revaluation_lines_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_fx_revaluation_lines_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_fx_revaluation_lines_customer_invoice_id_customer_invoices FOREIGN KEY(customer_invoice_id) REFERENCES customer_invoices (id),
    CONSTRAINT fk_fx_revaluation_lines_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id) REFERENCES supplier_invoices (id),
    CONSTRAINT fk_fx_revaluation_lines_supplier_credit_note_id_supplier_credit_notes FOREIGN KEY(supplier_credit_note_id) REFERENCES supplier_credit_notes (id)
)""",
    ),
    (
        "contracts",
        """CREATE TABLE contracts (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    contract_number VARCHAR(20) NOT NULL,
    customer_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    title VARCHAR(200) NOT NULL,
    currency_code CHAR(3) NOT NULL,
    contract_value_minor INTEGER NOT NULL,
    signed_on DATE NOT NULL,
    signing_rate VARCHAR(20) NOT NULL,
    status VARCHAR(15) DEFAULT 'active' NOT NULL,
    created_by_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_contracts PRIMARY KEY (id),
    CONSTRAINT ck_contracts_status_values CHECK (status IN ('active', 'completed', 'cancelled')),
    CONSTRAINT ck_contracts_number_format CHECK (contract_number GLOB 'CT-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9]' AND substr(contract_number, 4, 2) IN ('UK', 'EU', 'ME')),
    CONSTRAINT ck_contracts_value_positive CHECK (contract_value_minor > 0),
    CONSTRAINT ck_contracts_signing_rate_format CHECK (signing_rate GLOB '[0-9]*' AND signing_rate NOT GLOB '*[^0-9.]*' AND signing_rate NOT GLOB '*.*.*' AND signing_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(signing_rate AS REAL) > 0),
    CONSTRAINT ck_contracts_title_not_blank CHECK (length(trim(title)) > 0),
    CONSTRAINT fk_contracts_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_contracts_contract_number UNIQUE (contract_number),
    CONSTRAINT fk_contracts_customer_id_customers FOREIGN KEY(customer_id) REFERENCES customers (id),
    CONSTRAINT fk_contracts_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_contracts_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_contracts_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "contract_milestones",
        """CREATE TABLE contract_milestones (
    id INTEGER NOT NULL,
    contract_id INTEGER NOT NULL,
    code VARCHAR(20) NOT NULL,
    description VARCHAR(200) NOT NULL,
    share_percent VARCHAR(6) NOT NULL,
    amount_minor INTEGER NOT NULL,
    customer_invoice_id INTEGER,
    linked_by_user_id INTEGER,
    linked_at DATETIME,
    CONSTRAINT pk_contract_milestones PRIMARY KEY (id),
    CONSTRAINT uq_contract_milestones_contract_id_code UNIQUE (contract_id, code),
    CONSTRAINT ck_contract_milestones_share_percent_format CHECK (share_percent GLOB '[0-9]*' AND share_percent NOT GLOB '*[^0-9.]*' AND share_percent NOT GLOB '*.*.*' AND share_percent GLOB '*[0-9].[0-9][0-9]' AND CAST(share_percent AS REAL) > 0 AND CAST(share_percent AS REAL) <= 100),
    CONSTRAINT ck_contract_milestones_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_contract_milestones_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_contract_milestones_link_complete CHECK ((customer_invoice_id IS NULL) = (linked_by_user_id IS NULL) AND (customer_invoice_id IS NULL) = (linked_at IS NULL)),
    CONSTRAINT fk_contract_milestones_contract_id_contracts FOREIGN KEY(contract_id) REFERENCES contracts (id),
    CONSTRAINT uq_contract_milestones_customer_invoice_id UNIQUE (customer_invoice_id),
    CONSTRAINT fk_contract_milestones_customer_invoice_id_customer_invoices FOREIGN KEY(customer_invoice_id) REFERENCES customer_invoices (id),
    CONSTRAINT fk_contract_milestones_linked_by_user_id_users FOREIGN KEY(linked_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "fx_transactions",
        """CREATE TABLE fx_transactions (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    transaction_number VARCHAR(30) NOT NULL,
    trade_date DATE NOT NULL,
    sell_bank_account_id INTEGER NOT NULL,
    sell_currency CHAR(3) NOT NULL,
    sell_amount_minor INTEGER NOT NULL,
    buy_bank_account_id INTEGER NOT NULL,
    buy_currency CHAR(3) NOT NULL,
    buy_amount_minor INTEGER NOT NULL,
    sell_rate VARCHAR(20) NOT NULL,
    buy_rate VARCHAR(20) NOT NULL,
    realised_fx_minor INTEGER DEFAULT '0' NOT NULL,
    reference VARCHAR(50),
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    journal_id INTEGER,
    CONSTRAINT pk_fx_transactions PRIMARY KEY (id),
    CONSTRAINT ck_fx_transactions_status_values CHECK (status IN ('pending_approval', 'posted', 'rejected')),
    CONSTRAINT ck_fx_transactions_number_format CHECK (transaction_number GLOB 'FXT-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]' AND substr(transaction_number, 5, 2) IN ('UK', 'EU', 'ME')),
    CONSTRAINT ck_fx_transactions_accounts_differ CHECK (sell_bank_account_id <> buy_bank_account_id),
    CONSTRAINT ck_fx_transactions_sell_amount_positive CHECK (sell_amount_minor > 0),
    CONSTRAINT ck_fx_transactions_buy_amount_positive CHECK (buy_amount_minor > 0),
    CONSTRAINT ck_fx_transactions_sell_rate_format CHECK (sell_rate GLOB '[0-9]*' AND sell_rate NOT GLOB '*[^0-9.]*' AND sell_rate NOT GLOB '*.*.*' AND sell_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(sell_rate AS REAL) > 0),
    CONSTRAINT ck_fx_transactions_buy_rate_format CHECK (buy_rate GLOB '[0-9]*' AND buy_rate NOT GLOB '*[^0-9.]*' AND buy_rate NOT GLOB '*.*.*' AND buy_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(buy_rate AS REAL) > 0),
    CONSTRAINT ck_fx_transactions_transfer_has_equal_amounts_and_no_fx CHECK (sell_currency <> buy_currency OR (sell_amount_minor = buy_amount_minor AND realised_fx_minor = 0)),
    CONSTRAINT ck_fx_transactions_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_fx_transactions_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_fx_transactions_posted_has_approver_and_journal CHECK (status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_fx_transactions_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT fk_fx_transactions_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_fx_transactions_transaction_number UNIQUE (transaction_number),
    CONSTRAINT fk_fx_transactions_sell_bank_account_id_bank_accounts FOREIGN KEY(sell_bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_fx_transactions_sell_currency_currencies FOREIGN KEY(sell_currency) REFERENCES currencies (code),
    CONSTRAINT fk_fx_transactions_buy_bank_account_id_bank_accounts FOREIGN KEY(buy_bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_fx_transactions_buy_currency_currencies FOREIGN KEY(buy_currency) REFERENCES currencies (code),
    CONSTRAINT fk_fx_transactions_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_fx_transactions_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_fx_transactions_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_fx_transactions_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_fx_transactions_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "intercompany_transactions",
        """CREATE TABLE intercompany_transactions (
    id INTEGER NOT NULL,
    ic_number VARCHAR(20) NOT NULL,
    from_company_id INTEGER NOT NULL,
    to_company_id INTEGER NOT NULL,
    transaction_date DATE NOT NULL,
    currency_code CHAR(3) NOT NULL,
    amount_minor INTEGER NOT NULL,
    from_bank_account_id INTEGER NOT NULL,
    to_bank_account_id INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    from_journal_id INTEGER,
    to_journal_id INTEGER,
    CONSTRAINT pk_intercompany_transactions PRIMARY KEY (id),
    CONSTRAINT ck_intercompany_transactions_status_values CHECK (status IN ('pending_approval', 'posted', 'rejected')),
    CONSTRAINT ck_intercompany_transactions_number_format CHECK (ic_number GLOB 'IC-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'),
    CONSTRAINT ck_intercompany_transactions_companies_differ CHECK (from_company_id <> to_company_id),
    CONSTRAINT ck_intercompany_transactions_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_intercompany_transactions_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT ck_intercompany_transactions_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_intercompany_transactions_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_intercompany_transactions_journals_differ CHECK (from_journal_id IS NULL OR from_journal_id <> to_journal_id),
    CONSTRAINT ck_intercompany_transactions_posted_has_approver_and_journals CHECK (status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND from_journal_id IS NOT NULL AND to_journal_id IS NOT NULL)),
    CONSTRAINT ck_intercompany_transactions_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT uq_intercompany_transactions_ic_number UNIQUE (ic_number),
    CONSTRAINT fk_intercompany_transactions_from_company_id_companies FOREIGN KEY(from_company_id) REFERENCES companies (id),
    CONSTRAINT fk_intercompany_transactions_to_company_id_companies FOREIGN KEY(to_company_id) REFERENCES companies (id),
    CONSTRAINT fk_intercompany_transactions_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_intercompany_transactions_from_bank_account_id_bank_accounts FOREIGN KEY(from_bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_intercompany_transactions_to_bank_account_id_bank_accounts FOREIGN KEY(to_bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_intercompany_transactions_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_intercompany_transactions_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_intercompany_transactions_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_intercompany_transactions_from_journal_id UNIQUE (from_journal_id),
    CONSTRAINT fk_intercompany_transactions_from_journal_id_journal_headers FOREIGN KEY(from_journal_id) REFERENCES journal_headers (id),
    CONSTRAINT uq_intercompany_transactions_to_journal_id UNIQUE (to_journal_id),
    CONSTRAINT fk_intercompany_transactions_to_journal_id_journal_headers FOREIGN KEY(to_journal_id) REFERENCES journal_headers (id)
)""",
    ),
)

_NEW_INDEXES: tuple[str, ...] = (
    "CREATE INDEX ix_fx_revaluations_company_id_status ON fx_revaluations (company_id, status)",
    "CREATE UNIQUE INDEX uq_fx_revaluations_company_id_period_id_live ON fx_revaluations (company_id, period_id) WHERE status <> 'rejected'",
    "CREATE INDEX ix_fx_revaluation_lines_customer_invoice_id ON fx_revaluation_lines (customer_invoice_id)",
    "CREATE INDEX ix_fx_revaluation_lines_supplier_credit_note_id ON fx_revaluation_lines (supplier_credit_note_id)",
    "CREATE INDEX ix_fx_revaluation_lines_supplier_invoice_id ON fx_revaluation_lines (supplier_invoice_id)",
    "CREATE INDEX ix_contracts_company_id_status ON contracts (company_id, status)",
    "CREATE INDEX ix_contracts_customer_id ON contracts (customer_id)",
    "CREATE INDEX ix_fx_transactions_company_id_status ON fx_transactions (company_id, status)",
    "CREATE INDEX ix_fx_transactions_company_id_trade_date ON fx_transactions (company_id, trade_date)",
    "CREATE INDEX ix_intercompany_transactions_from_company_id_status ON intercompany_transactions (from_company_id, status)",
    "CREATE INDEX ix_intercompany_transactions_to_company_id_status ON intercompany_transactions (to_company_id, status)",
)

_FOREIGN_JOURNAL_POSTED = (
    "(SELECT status FROM journal_headers WHERE id = NEW.{column}) IS NOT 'posted'"
)


def _new_triggers() -> tuple[tuple[str, str], ...]:
    triggers: list[tuple[str, str]] = []

    # Revaluations: created proposed, journal of the right company/source/period/date, a posted
    # one needs its journal posted, a posted or rejected one is frozen, none is ever deleted.
    triggers.append(
        _trigger(
            "trg_fx_revaluations_insert_proposed",
            "INSERT",
            "fx_revaluations",
            "NEW.status <> 'proposed'",
            "a revaluation can only be inserted as proposed",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_revaluations_journal_matches",
            "INSERT",
            "fx_revaluations",
            "NOT EXISTS (SELECT 1 FROM journal_headers h WHERE h.id = NEW.journal_id "
            "AND h.source = 'fx_revaluation' AND h.company_id = NEW.company_id "
            "AND h.period_id = NEW.period_id AND h.gl_date = NEW.revaluation_date)",
            "the journal must be an fx_revaluation journal of the same company, period and date",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_revaluations_final_no_update",
            "UPDATE",
            "fx_revaluations",
            "OLD.status IN ('posted', 'rejected')",
            "a posted or rejected revaluation cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_revaluations_no_delete",
            "DELETE",
            "fx_revaluations",
            "1",
            "revaluations cannot be deleted",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_revaluations_posted_needs_posted_journal",
            "UPDATE",
            "fx_revaluations",
            "NEW.status = 'posted' AND " + _FOREIGN_JOURNAL_POSTED.format(column="journal_id"),
            "a revaluation can only be posted when its journal is posted",
        )
    )

    # Revaluation lines: insert-only, and only while the revaluation is proposed.
    triggers.append(
        _trigger(
            "trg_fx_revaluation_lines_no_update",
            "UPDATE",
            "fx_revaluation_lines",
            "1",
            "revaluation lines are insert-only: update refused",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_revaluation_lines_no_delete",
            "DELETE",
            "fx_revaluation_lines",
            "1",
            "revaluation lines are insert-only: delete refused",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_revaluation_lines_insert_while_proposed",
            "INSERT",
            "fx_revaluation_lines",
            "(SELECT status FROM fx_revaluations WHERE id = NEW.revaluation_id) <> 'proposed'",
            "revaluation lines can only be added while the revaluation is proposed",
        )
    )

    # Contracts: the customer and the project belong to the contract's company.
    triggers.append(
        _trigger(
            "trg_contracts_party_insert",
            "INSERT",
            "contracts",
            "NOT EXISTS (SELECT 1 FROM customers c WHERE c.id = NEW.customer_id "
            "AND c.company_id = NEW.company_id) OR NOT EXISTS (SELECT 1 FROM projects p "
            "WHERE p.id = NEW.project_id AND p.company_id = NEW.company_id)",
            "the customer and the project must belong to the contract company",
        )
    )

    # Milestones: the invoice link is set once; it must be an approved invoice of the contract's
    # company, customer and currency whose gross amount equals the milestone amount.
    link_matches = (
        "NOT EXISTS (SELECT 1 FROM customer_invoices i JOIN contracts c ON c.id = NEW.contract_id "
        "WHERE i.id = NEW.customer_invoice_id AND i.company_id = c.company_id "
        "AND i.customer_id = c.customer_id AND i.currency_code = c.currency_code "
        "AND i.status = 'approved' AND i.gross_minor = NEW.amount_minor)"
    )
    link_message = (
        "a milestone links an approved invoice of the contract company, customer and currency "
        "with the same gross amount"
    )
    triggers.append(
        _trigger(
            "trg_contract_milestones_link_insert",
            "INSERT",
            "contract_milestones",
            f"NEW.customer_invoice_id IS NOT NULL AND {link_matches}",
            link_message,
        )
    )
    triggers.append(
        _trigger(
            "trg_contract_milestones_link_update",
            "UPDATE",
            "contract_milestones",
            "NEW.customer_invoice_id IS NOT NULL "
            f"AND NEW.customer_invoice_id IS NOT OLD.customer_invoice_id AND {link_matches}",
            link_message,
        )
    )
    triggers.append(
        _trigger(
            "trg_contract_milestones_link_set_once",
            "UPDATE",
            "contract_milestones",
            "OLD.customer_invoice_id IS NOT NULL AND (NEW.customer_invoice_id IS NOT "
            "OLD.customer_invoice_id OR NEW.linked_by_user_id IS NOT OLD.linked_by_user_id "
            "OR NEW.linked_at IS NOT OLD.linked_at OR NEW.amount_minor IS NOT OLD.amount_minor "
            "OR NEW.contract_id IS NOT OLD.contract_id)",
            "a milestone invoice link is set once and cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_contract_milestones_linked_no_delete",
            "DELETE",
            "contract_milestones",
            "OLD.customer_invoice_id IS NOT NULL",
            "a linked milestone cannot be deleted",
        )
    )

    # FX transactions: pending when created, both bank accounts of the company in the stated
    # currencies, a posted one needs its journal posted, posted and rejected ones are frozen.
    triggers.append(
        _trigger(
            "trg_fx_transactions_insert_pending",
            "INSERT",
            "fx_transactions",
            "NEW.status <> 'pending_approval'",
            "an FX transaction can only be inserted as pending_approval",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_transactions_bank_accounts_insert",
            "INSERT",
            "fx_transactions",
            "NOT EXISTS (SELECT 1 FROM bank_accounts s, bank_accounts b "
            "WHERE s.id = NEW.sell_bank_account_id AND s.company_id = NEW.company_id "
            "AND s.currency_code = NEW.sell_currency AND b.id = NEW.buy_bank_account_id "
            "AND b.company_id = NEW.company_id AND b.currency_code = NEW.buy_currency)",
            "both bank accounts must belong to the company and match the sell and buy currencies",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_transactions_final_no_update",
            "UPDATE",
            "fx_transactions",
            "OLD.status IN ('posted', 'rejected')",
            "a posted or rejected FX transaction cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_transactions_no_delete",
            "DELETE",
            "fx_transactions",
            "1",
            "FX transactions cannot be deleted",
        )
    )
    triggers.append(
        _trigger(
            "trg_fx_transactions_posted_needs_posted_journal",
            "UPDATE",
            "fx_transactions",
            "NEW.status = 'posted' AND " + _FOREIGN_JOURNAL_POSTED.format(column="journal_id"),
            "an FX transaction can only be posted when its journal is posted",
        )
    )

    # Intercompany records: as FX transactions, with one journal and one bank account per company.
    triggers.append(
        _trigger(
            "trg_intercompany_insert_pending",
            "INSERT",
            "intercompany_transactions",
            "NEW.status <> 'pending_approval'",
            "an intercompany record can only be inserted as pending_approval",
        )
    )
    triggers.append(
        _trigger(
            "trg_intercompany_bank_accounts_insert",
            "INSERT",
            "intercompany_transactions",
            "NOT EXISTS (SELECT 1 FROM bank_accounts f, bank_accounts t "
            "WHERE f.id = NEW.from_bank_account_id AND f.company_id = NEW.from_company_id "
            "AND f.currency_code = NEW.currency_code AND t.id = NEW.to_bank_account_id "
            "AND t.company_id = NEW.to_company_id AND t.currency_code = NEW.currency_code)",
            "each bank account must belong to its company and be in the transaction currency",
        )
    )
    triggers.append(
        _trigger(
            "trg_intercompany_final_no_update",
            "UPDATE",
            "intercompany_transactions",
            "OLD.status IN ('posted', 'rejected')",
            "a posted or rejected intercompany record cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_intercompany_no_delete",
            "DELETE",
            "intercompany_transactions",
            "1",
            "intercompany records cannot be deleted",
        )
    )
    triggers.append(
        _trigger(
            "trg_intercompany_posted_needs_posted_journals",
            "UPDATE",
            "intercompany_transactions",
            "NEW.status = 'posted' AND ("
            + _FOREIGN_JOURNAL_POSTED.format(column="from_journal_id")
            + " OR "
            + _FOREIGN_JOURNAL_POSTED.format(column="to_journal_id")
            + ")",
            "an intercompany record can only be posted when both journals are posted",
        )
    )
    return tuple(triggers)


def _new_trigger_names() -> tuple[str, ...]:
    return tuple(name for name, _ in _new_triggers())


# --- upgrade / downgrade ----------------------------------------------------------------------


def _check_upgrade_allowed() -> None:
    """Refuse (before anything changes) when settlements cannot be given a bank account."""
    connection = op.get_bind()
    orphans = connection.execute(
        sa.text(
            "SELECT count(*) FROM (SELECT company_id FROM payment_batches UNION ALL "
            "SELECT company_id FROM customer_receipts) t WHERE NOT EXISTS ("
            "SELECT 1 FROM bank_accounts ba JOIN chart_of_accounts c ON c.id = ba.gl_account_id "
            "WHERE ba.company_id = t.company_id AND c.code = '1010')"
        )
    ).scalar()
    if orphans:
        raise RuntimeError(
            "Cannot upgrade 0004_day4_banking_reconciliation to 0005_day5_fx_treasury: "
            f"{orphans} payment batch(es) / receipt(s) belong to a company without a bank account "
            "on GL 1010, so bank_account_id cannot be backfilled. Create the bank account first."
        )


def upgrade() -> None:
    _check_upgrade_allowed()
    _begin_atomic()
    _rebuild("journal_headers", edit_table=_journal_headers_up)
    _rebuild("exchange_rates", edit_table=_exchange_rates_up, added={"created_by_user_id": "NULL"})
    for _name, statement in _rate_triggers():
        _sql(statement)
    for table in _SETTLEMENT_TABLES:
        _rebuild(
            table,
            edit_table=_settlement_up(table),
            added={"bank_account_id": _BACKFILL_BANK_ACCOUNT},
            edit_trigger=_settlement_trigger_edit(table, up=True),
        )
        _sql(f"CREATE INDEX ix_{table}_bank_account_id ON {table} (bank_account_id)")
    for _name, statement in _settlement_triggers():
        _sql(statement)
    for _name, statement in _NEW_TABLES:
        _sql(statement)
    for statement in _NEW_INDEXES:
        _sql(statement)
    for _name, statement in _new_triggers():
        _sql(statement)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 5 data."""
    connection = op.get_bind()
    held = {
        table: count
        for table in _NEW_TABLE_NAMES
        if (count := connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar())
    }
    day5_journals = connection.execute(
        sa.text(f"SELECT count(*) FROM journal_headers WHERE source IN ({NEW_SOURCES})")
    ).scalar()
    manual_rates = connection.execute(
        sa.text(
            "SELECT count(*) FROM exchange_rates "
            "WHERE source = 'manual' OR created_by_user_id IS NOT NULL"
        )
    ).scalar()
    other_bank = connection.execute(
        sa.text(
            "SELECT (SELECT count(*) FROM payment_batches WHERE bank_account_code <> '1010') "
            "+ (SELECT count(*) FROM customer_receipts WHERE bank_account_code <> '1010')"
        )
    ).scalar()
    if held or day5_journals or manual_rates or other_bank:
        listing = ", ".join(f"{table}: {count}" for table, count in held.items())
        raise RuntimeError(
            "Cannot downgrade 0005_day5_fx_treasury to 0004_day4_banking_reconciliation: "
            f"the database holds Day 5 data ({listing or 'no Day 5 table rows'}; "
            f"{day5_journals} FX / intercompany journal(s); {manual_rates} manually entered "
            f"exchange rate(s); {other_bank} settlement(s) into a bank account other than GL 1010)."
            " Downgrading would destroy or corrupt it. Restore a Day 4 backup instead."
        )


def downgrade() -> None:
    _check_downgrade_allowed()
    _begin_atomic()
    for name in _new_trigger_names():
        _sql(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_NEW_TABLE_NAMES):
        _sql(f"DROP TABLE {table}")
    settlement_triggers = tuple(name for name, _ in _settlement_triggers())
    for table in reversed(_SETTLEMENT_TABLES):
        _rebuild(
            table,
            edit_table=_settlement_down(table),
            edit_trigger=_settlement_trigger_edit(table, up=False),
            drop_indexes=(f"ix_{table}_bank_account_id",),
            drop_triggers=settlement_triggers,
        )
    _rebuild(
        "exchange_rates",
        edit_table=_exchange_rates_down,
        drop_triggers=tuple(name for name, _ in _rate_triggers()),
    )
    _rebuild("journal_headers", edit_table=_journal_headers_down)
