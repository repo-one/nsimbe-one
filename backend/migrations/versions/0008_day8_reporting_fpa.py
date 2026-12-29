"""Day 8: reporting and FP&A schema (statement definitions, budgets, forecasts, scenarios,
management accounts packs and the report-run log).

Revision ID: 0008_day8_reporting_fpa
Revises: 0007_day7_workforce_finance

UPGRADE (one transaction, as 0003-0007)
  new tables  report_definitions, report_lines, report_line_accounts, budgets, budget_lines,
              forecast_versions, forecast_lines, forecast_scenarios, forecast_assumptions,
              management_accounts, management_account_comments, report_runs, with their CHECKs,
              UNIQUEs, indexes, the two partial unique indexes (one approved budget per company
              and fiscal year; one non-returned management accounts pack per company and period)
              and these triggers:
    - a budget, a forecast version and a management accounts pack are inserted as drafts, move
      only along legal status steps (budget and forecast version: draft -> submitted ->
      approved / rejected, rejected -> draft; pack: draft -> in_review -> issued / returned), an
      approved budget or forecast version and an issued or returned pack are frozen, and only a
      draft is deleted;
    - budget lines: the period belongs to the budget's company and fiscal year, the account is a
      P&L account (income, cost_of_sales, expense or finance), and lines change (insert, update,
      delete) only while the budget is a draft;
    - forecast lines: the same, and the period falls after the version's actuals-through period
      (so a forecast line never overlaps a month that is read live from the ledger);
    - forecast versions: the base budget has the version's company and fiscal year, the actuals
      period is in that year, a copied-from version is of the same company, and the company, year
      and actuals-through period cannot change under existing lines;
    - assumptions: the start period is in the owner's company and fiscal year, and the
      assumptions of a version change only while the version is a draft;
    - report line accounts: the line belongs to the same definition;
    - management account comments: frozen once the pack is issued;
    - report runs are insert-only (UPDATE and DELETE are refused) and hold no figures.
  Segregation of duties is also a CHECK on each workflow table: budget approver, forecast approver
  and pack issuer differ from the preparer.
  NOT BUILT (plan D4): financial_kpis, reporting_snapshots, export_jobs. No ledger table is
  rebuilt, no journal source or counterparty type is added and no chart account is created.

DOWNGRADE to 0007
  Refuses (RuntimeError, nothing changed) when any Day 8 table holds a row. Otherwise the Day 8
  triggers and tables (and with them their indexes) are dropped, so the 0007 schema is restored
  exactly (compare sqlite_master).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_day8_reporting_fpa"
down_revision: str | None = "0007_day7_workforce_finance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Creation order; the downgrade drops them in reverse (children first).
_NEW_TABLE_NAMES = (
    "report_definitions",
    "report_lines",
    "report_line_accounts",
    "budgets",
    "budget_lines",
    "forecast_versions",
    "forecast_lines",
    "forecast_scenarios",
    "forecast_assumptions",
    "management_accounts",
    "management_account_comments",
    "report_runs",
)

PL_TYPES = "('income', 'cost_of_sales', 'expense', 'finance')"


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


def _trigger(name: str, event: str, table: str, when: str, message: str) -> tuple[str, str]:
    return (
        name,
        f"CREATE TRIGGER {name} BEFORE {event} ON {table}\n"
        f"WHEN {when}\nBEGIN SELECT RAISE(ABORT, '{message}'); END",
    )


def _legal(rows: dict[str, tuple[str, ...]]) -> str:
    """SQL for a legal status step `OLD.status -> NEW.status`."""
    return " OR ".join(
        f"(OLD.status = '{old}' AND NEW.status IN ({', '.join(repr(n) for n in new)}))"
        for old, new in rows.items()
    )


# --- new tables -------------------------------------------------------------------------------
#
# The DDL of the Day 8 models (CREATE TABLE as SQLAlchemy emits it for SQLite), written out so the
# migration never depends on the models.

_NEW_TABLES = (
    (
        "report_definitions",
        """CREATE TABLE report_definitions (
    id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    statement VARCHAR(2) NOT NULL,
    name VARCHAR(100) NOT NULL,
    is_active BOOLEAN DEFAULT '1' NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_report_definitions PRIMARY KEY (id),
    CONSTRAINT ck_report_definitions_statement_values CHECK (statement IN ('pl', 'bs', 'cf')),
    CONSTRAINT ck_report_definitions_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_report_definitions_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT uq_report_definitions_code UNIQUE (code)
)""",
    ),
    (
        "report_lines",
        """CREATE TABLE report_lines (
    id INTEGER NOT NULL,
    definition_id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    label VARCHAR(150) NOT NULL,
    line_type VARCHAR(10) NOT NULL,
    sort_order INTEGER NOT NULL,
    components TEXT,
    always_show BOOLEAN DEFAULT '0' NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_report_lines PRIMARY KEY (id),
    CONSTRAINT uq_report_lines_definition_id_code UNIQUE (definition_id, code),
    CONSTRAINT ck_report_lines_line_type_values CHECK (line_type IN ('accounts', 'group', 'subtotal', 'fixed', 'note')),
    CONSTRAINT ck_report_lines_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_report_lines_label_not_blank CHECK (length(trim(label)) > 0),
    CONSTRAINT ck_report_lines_components_json CHECK (components IS NULL OR json_valid(components)),
    CONSTRAINT fk_report_lines_definition_id_report_definitions FOREIGN KEY(definition_id) REFERENCES report_definitions (id)
)""",
    ),
    (
        "report_line_accounts",
        """CREATE TABLE report_line_accounts (
    id INTEGER NOT NULL,
    definition_id INTEGER NOT NULL,
    line_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    cash_flow_role VARCHAR(40),
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_report_line_accounts PRIMARY KEY (id),
    CONSTRAINT uq_report_line_accounts_definition_id_account_id UNIQUE (definition_id, account_id),
    CONSTRAINT ck_report_line_accounts_cash_flow_role_not_blank CHECK (cash_flow_role IS NULL OR length(trim(cash_flow_role)) > 0),
    CONSTRAINT fk_report_line_accounts_definition_id_report_definitions FOREIGN KEY(definition_id) REFERENCES report_definitions (id),
    CONSTRAINT fk_report_line_accounts_line_id_report_lines FOREIGN KEY(line_id) REFERENCES report_lines (id),
    CONSTRAINT fk_report_line_accounts_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id)
)""",
    ),
    (
        "budgets",
        """CREATE TABLE budgets (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    fiscal_year INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(150) NOT NULL,
    status VARCHAR(10) DEFAULT 'draft' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_by_user_id INTEGER,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    reject_reason VARCHAR(500),
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_budgets PRIMARY KEY (id),
    CONSTRAINT uq_budgets_company_id_fiscal_year_code UNIQUE (company_id, fiscal_year, code),
    CONSTRAINT ck_budgets_status_values CHECK (status IN ('draft', 'submitted', 'approved', 'rejected')),
    CONSTRAINT ck_budgets_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_budgets_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_budgets_fiscal_year_range CHECK (fiscal_year BETWEEN 2000 AND 2100),
    CONSTRAINT ck_budgets_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_budgets_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_budgets_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND reject_reason IS NOT NULL AND length(trim(reject_reason)) > 0)),
    CONSTRAINT fk_budgets_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_budgets_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_budgets_submitted_by_user_id_users FOREIGN KEY(submitted_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_budgets_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_budgets_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "budget_lines",
        """CREATE TABLE budget_lines (
    id INTEGER NOT NULL,
    budget_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_budget_lines PRIMARY KEY (id),
    CONSTRAINT uq_budget_lines_budget_id_account_id_period_id UNIQUE (budget_id, account_id, period_id),
    CONSTRAINT fk_budget_lines_budget_id_budgets FOREIGN KEY(budget_id) REFERENCES budgets (id),
    CONSTRAINT fk_budget_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_budget_lines_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id)
)""",
    ),
    (
        "forecast_versions",
        """CREATE TABLE forecast_versions (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    fiscal_year INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(150) NOT NULL,
    base_budget_id INTEGER NOT NULL,
    copied_from_id INTEGER,
    actuals_through_period_id INTEGER NOT NULL,
    status VARCHAR(10) DEFAULT 'draft' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_by_user_id INTEGER,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    reject_reason VARCHAR(500),
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_forecast_versions PRIMARY KEY (id),
    CONSTRAINT uq_forecast_versions_code UNIQUE (code),
    CONSTRAINT ck_forecast_versions_status_values CHECK (status IN ('draft', 'submitted', 'approved', 'rejected')),
    CONSTRAINT ck_forecast_versions_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_forecast_versions_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_forecast_versions_fiscal_year_range CHECK (fiscal_year BETWEEN 2000 AND 2100),
    CONSTRAINT ck_forecast_versions_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_forecast_versions_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_forecast_versions_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND reject_reason IS NOT NULL AND length(trim(reject_reason)) > 0)),
    CONSTRAINT ck_forecast_versions_not_copied_from_itself CHECK (copied_from_id IS NULL OR copied_from_id <> id),
    CONSTRAINT fk_forecast_versions_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_forecast_versions_base_budget_id_budgets FOREIGN KEY(base_budget_id) REFERENCES budgets (id),
    CONSTRAINT fk_forecast_versions_copied_from_id_forecast_versions FOREIGN KEY(copied_from_id) REFERENCES forecast_versions (id),
    CONSTRAINT fk_forecast_versions_actuals_through_period_id_financial_periods FOREIGN KEY(actuals_through_period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_forecast_versions_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_forecast_versions_submitted_by_user_id_users FOREIGN KEY(submitted_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_forecast_versions_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_forecast_versions_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "forecast_lines",
        """CREATE TABLE forecast_lines (
    id INTEGER NOT NULL,
    version_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_forecast_lines PRIMARY KEY (id),
    CONSTRAINT uq_forecast_lines_version_id_account_id_period_id UNIQUE (version_id, account_id, period_id),
    CONSTRAINT fk_forecast_lines_version_id_forecast_versions FOREIGN KEY(version_id) REFERENCES forecast_versions (id),
    CONSTRAINT fk_forecast_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_forecast_lines_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id)
)""",
    ),
    (
        "forecast_scenarios",
        """CREATE TABLE forecast_scenarios (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    base_version_id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(150) NOT NULL,
    created_by_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_forecast_scenarios PRIMARY KEY (id),
    CONSTRAINT uq_forecast_scenarios_company_id_code UNIQUE (company_id, code),
    CONSTRAINT ck_forecast_scenarios_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_forecast_scenarios_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT fk_forecast_scenarios_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_forecast_scenarios_base_version_id_forecast_versions FOREIGN KEY(base_version_id) REFERENCES forecast_versions (id),
    CONSTRAINT fk_forecast_scenarios_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "forecast_assumptions",
        """CREATE TABLE forecast_assumptions (
    id INTEGER NOT NULL,
    version_id INTEGER,
    scenario_id INTEGER,
    driver VARCHAR(30) NOT NULL,
    value_pct VARCHAR(10) NOT NULL,
    from_period_id INTEGER NOT NULL,
    note VARCHAR(300),
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_forecast_assumptions PRIMARY KEY (id),
    CONSTRAINT ck_forecast_assumptions_one_owner CHECK ((version_id IS NULL) <> (scenario_id IS NULL)),
    CONSTRAINT ck_forecast_assumptions_driver_values CHECK (driver IN ('revenue_pct', 'cost_of_sales_pct', 'payroll_pct', 'overheads_pct')),
    CONSTRAINT ck_forecast_assumptions_value_pct_format CHECK ((CASE WHEN substr(value_pct, 1, 1) = '-' THEN substr(value_pct, 2) ELSE value_pct END) GLOB '[0-9]*' AND (CASE WHEN substr(value_pct, 1, 1) = '-' THEN substr(value_pct, 2) ELSE value_pct END) NOT GLOB '*[^0-9.]*' AND (CASE WHEN substr(value_pct, 1, 1) = '-' THEN substr(value_pct, 2) ELSE value_pct END) NOT GLOB '*.*.*' AND (CASE WHEN substr(value_pct, 1, 1) = '-' THEN substr(value_pct, 2) ELSE value_pct END) GLOB '*[0-9].[0-9][0-9]' AND CAST(value_pct AS REAL) BETWEEN -100 AND 1000),
    CONSTRAINT fk_forecast_assumptions_version_id_forecast_versions FOREIGN KEY(version_id) REFERENCES forecast_versions (id),
    CONSTRAINT fk_forecast_assumptions_scenario_id_forecast_scenarios FOREIGN KEY(scenario_id) REFERENCES forecast_scenarios (id),
    CONSTRAINT fk_forecast_assumptions_from_period_id_financial_periods FOREIGN KEY(from_period_id) REFERENCES financial_periods (id)
)""",
    ),
    (
        "management_accounts",
        """CREATE TABLE management_accounts (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    status VARCHAR(10) DEFAULT 'draft' NOT NULL,
    budget_id INTEGER,
    forecast_version_id INTEGER,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_by_user_id INTEGER,
    submitted_at DATETIME,
    issued_by_user_id INTEGER,
    issued_at DATETIME,
    returned_by_user_id INTEGER,
    returned_at DATETIME,
    return_reason VARCHAR(500),
    issued_fingerprint VARCHAR(200),
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_management_accounts PRIMARY KEY (id),
    CONSTRAINT ck_management_accounts_status_values CHECK (status IN ('draft', 'in_review', 'issued', 'returned')),
    CONSTRAINT ck_management_accounts_issuer_not_preparer CHECK (issued_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_management_accounts_issued_has_issuer_and_fingerprint CHECK (status <> 'issued' OR (issued_by_user_id IS NOT NULL AND issued_at IS NOT NULL AND issued_fingerprint IS NOT NULL)),
    CONSTRAINT ck_management_accounts_returned_has_who_and_why CHECK (status <> 'returned' OR (returned_by_user_id IS NOT NULL AND returned_at IS NOT NULL AND return_reason IS NOT NULL AND length(trim(return_reason)) > 0)),
    CONSTRAINT fk_management_accounts_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_management_accounts_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_management_accounts_budget_id_budgets FOREIGN KEY(budget_id) REFERENCES budgets (id),
    CONSTRAINT fk_management_accounts_forecast_version_id_forecast_versions FOREIGN KEY(forecast_version_id) REFERENCES forecast_versions (id),
    CONSTRAINT fk_management_accounts_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_management_accounts_submitted_by_user_id_users FOREIGN KEY(submitted_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_management_accounts_issued_by_user_id_users FOREIGN KEY(issued_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_management_accounts_returned_by_user_id_users FOREIGN KEY(returned_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "management_account_comments",
        """CREATE TABLE management_account_comments (
    id INTEGER NOT NULL,
    pack_id INTEGER NOT NULL,
    section VARCHAR(40) NOT NULL,
    line_code VARCHAR(60),
    body TEXT NOT NULL,
    author_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_management_account_comments PRIMARY KEY (id),
    CONSTRAINT ck_management_account_comments_section_not_blank CHECK (length(trim(section)) > 0),
    CONSTRAINT ck_management_account_comments_body_not_blank CHECK (length(trim(body)) > 0),
    CONSTRAINT fk_management_account_comments_pack_id_management_accounts FOREIGN KEY(pack_id) REFERENCES management_accounts (id),
    CONSTRAINT fk_management_account_comments_author_user_id_users FOREIGN KEY(author_user_id) REFERENCES users (id)
)""",
    ),
    (
        "report_runs",
        """CREATE TABLE report_runs (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    kind VARCHAR(40) NOT NULL,
    parameters TEXT NOT NULL,
    format VARCHAR(10) NOT NULL,
    ledger_fingerprint VARCHAR(200) NOT NULL,
    management_account_id INTEGER,
    generated_by_user_id INTEGER NOT NULL,
    generated_at DATETIME NOT NULL,
    CONSTRAINT pk_report_runs PRIMARY KEY (id),
    CONSTRAINT ck_report_runs_format_values CHECK (format IN ('csv', 'zip', 'screen')),
    CONSTRAINT ck_report_runs_kind_not_blank CHECK (length(trim(kind)) > 0),
    CONSTRAINT ck_report_runs_parameters_json CHECK (json_valid(parameters)),
    CONSTRAINT fk_report_runs_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_report_runs_management_account_id_management_accounts FOREIGN KEY(management_account_id) REFERENCES management_accounts (id),
    CONSTRAINT fk_report_runs_generated_by_user_id_users FOREIGN KEY(generated_by_user_id) REFERENCES users (id)
)""",
    ),
)

_NEW_INDEXES = (
    "CREATE INDEX ix_report_lines_definition_id_sort_order ON report_lines (definition_id, sort_order)",
    "CREATE INDEX ix_report_line_accounts_account_id ON report_line_accounts (account_id)",
    "CREATE INDEX ix_report_line_accounts_line_id ON report_line_accounts (line_id)",
    "CREATE INDEX ix_budgets_company_id_status ON budgets (company_id, status)",
    "CREATE UNIQUE INDEX uq_budgets_company_id_fiscal_year_approved ON budgets (company_id, fiscal_year) WHERE status = 'approved'",
    "CREATE INDEX ix_budget_lines_account_id ON budget_lines (account_id)",
    "CREATE INDEX ix_budget_lines_period_id ON budget_lines (period_id)",
    "CREATE INDEX ix_forecast_versions_base_budget_id ON forecast_versions (base_budget_id)",
    "CREATE INDEX ix_forecast_versions_company_id_fiscal_year ON forecast_versions (company_id, fiscal_year)",
    "CREATE INDEX ix_forecast_lines_account_id ON forecast_lines (account_id)",
    "CREATE INDEX ix_forecast_lines_period_id ON forecast_lines (period_id)",
    "CREATE INDEX ix_forecast_scenarios_base_version_id ON forecast_scenarios (base_version_id)",
    "CREATE INDEX ix_forecast_assumptions_from_period_id ON forecast_assumptions (from_period_id)",
    "CREATE INDEX ix_forecast_assumptions_scenario_id ON forecast_assumptions (scenario_id)",
    "CREATE INDEX ix_forecast_assumptions_version_id ON forecast_assumptions (version_id)",
    "CREATE INDEX ix_management_accounts_company_id_status ON management_accounts (company_id, status)",
    "CREATE UNIQUE INDEX uq_management_accounts_company_id_period_id_live ON management_accounts (company_id, period_id) WHERE status <> 'returned'",
    "CREATE INDEX ix_management_account_comments_pack_id_section ON management_account_comments (pack_id, section)",
    "CREATE INDEX ix_report_runs_company_id_generated_at ON report_runs (company_id, generated_at)",
    "CREATE INDEX ix_report_runs_management_account_id ON report_runs (management_account_id)",
)

# --- triggers ---------------------------------------------------------------------------------


def _workflow_triggers(
    table: str, noun: str, steps: dict[str, tuple[str, ...]], frozen: tuple[str, ...]
) -> list[tuple[str, str]]:
    """Insert as draft, legal status steps, frozen end states, delete only a draft."""
    frozen_list = ", ".join(repr(status) for status in frozen)
    return [
        _trigger(
            f"trg_{table}_insert_draft",
            "INSERT",
            table,
            "NEW.status <> 'draft'",
            f"a {noun} can only be inserted as a draft",
        ),
        _trigger(
            f"trg_{table}_status_steps",
            "UPDATE",
            table,
            f"OLD.status NOT IN ({frozen_list}) AND NEW.status <> OLD.status "
            f"AND NOT ({_legal(steps)})",
            f"illegal {noun} status step",
        ),
        _trigger(
            f"trg_{table}_frozen",
            "UPDATE",
            table,
            f"OLD.status IN ({frozen_list})",
            f"{_FROZEN_TEXT[frozen]} {noun} cannot be changed",
        ),
        _trigger(
            f"trg_{table}_delete_draft_only",
            "DELETE",
            table,
            "OLD.status <> 'draft'",
            f"only a draft {noun} can be deleted",
        ),
    ]


_FROZEN_TEXT = {("approved",): "an approved", ("issued", "returned"): "an issued or returned"}
_WORKFLOW_STEPS = {
    "draft": ("submitted",),
    "submitted": ("approved", "rejected"),
    "rejected": ("draft",),
}


def _budget_triggers() -> list[tuple[str, str]]:
    triggers = _workflow_triggers("budgets", "budget", _WORKFLOW_STEPS, ("approved",))
    triggers.append(
        _trigger(
            "trg_budgets_identity_fixed",
            "UPDATE",
            "budgets",
            "(NEW.company_id IS NOT OLD.company_id OR NEW.fiscal_year IS NOT OLD.fiscal_year) "
            "AND (EXISTS (SELECT 1 FROM budget_lines l WHERE l.budget_id = OLD.id) "
            "OR EXISTS (SELECT 1 FROM forecast_versions v WHERE v.base_budget_id = OLD.id))",
            "the company and fiscal year of a budget in use cannot be changed",
        )
    )
    on_budget = (
        "NOT EXISTS (SELECT 1 FROM budgets b JOIN financial_periods p ON p.id = NEW.period_id "
        "AND p.company_id = b.company_id AND p.fiscal_year = b.fiscal_year "
        "WHERE b.id = NEW.budget_id)"
    )
    pl_account = (
        "NOT EXISTS (SELECT 1 FROM chart_of_accounts a WHERE a.id = NEW.account_id "
        f"AND a.account_type IN {PL_TYPES})"
    )
    for event in ("INSERT", "UPDATE"):
        suffix = event.lower()
        triggers.append(
            _trigger(
                f"trg_budget_lines_period_{suffix}",
                event,
                "budget_lines",
                on_budget,
                "the budget line period must belong to the budget company and fiscal year",
            )
        )
        triggers.append(
            _trigger(
                f"trg_budget_lines_account_{suffix}",
                event,
                "budget_lines",
                pl_account,
                "a budget line must be on a P&L account (income, cost of sales, expense or finance)",
            )
        )
    triggers += _lines_frozen("budget_lines", "budget_id", "budgets", "budget")
    return triggers


def _lines_frozen(table: str, parent_column: str, parent: str, noun: str) -> list[tuple[str, str]]:
    """Lines change (insert, update, delete) only while the parent is a draft."""

    def not_draft(row: str) -> str:
        return f"(SELECT status FROM {parent} WHERE id = {row}.{parent_column}) <> 'draft'"

    message = f"{noun} lines change only while the {noun} is a draft"
    return [
        _trigger(f"trg_{table}_frozen_insert", "INSERT", table, not_draft("NEW"), message),
        _trigger(
            f"trg_{table}_frozen_update",
            "UPDATE",
            table,
            f"{not_draft('OLD')} OR {not_draft('NEW')}",
            message,
        ),
        _trigger(f"trg_{table}_frozen_delete", "DELETE", table, not_draft("OLD"), message),
    ]


def _forecast_triggers() -> list[tuple[str, str]]:
    triggers = _workflow_triggers(
        "forecast_versions", "forecast version", _WORKFLOW_STEPS, ("approved",)
    )
    references = (
        "NOT EXISTS (SELECT 1 FROM budgets b WHERE b.id = NEW.base_budget_id "
        "AND b.company_id = NEW.company_id AND b.fiscal_year = NEW.fiscal_year) "
        "OR NOT EXISTS (SELECT 1 FROM financial_periods p "
        "WHERE p.id = NEW.actuals_through_period_id AND p.company_id = NEW.company_id "
        "AND p.fiscal_year = NEW.fiscal_year) "
        "OR (NEW.copied_from_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM forecast_versions c "
        "WHERE c.id = NEW.copied_from_id AND c.company_id = NEW.company_id))"
    )
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_forecast_versions_references_{event.lower()}",
                event,
                "forecast_versions",
                references,
                "the forecast base budget and actuals period must be of the version company and "
                "fiscal year, and a copied-from version of the same company",
            )
        )
    triggers.append(
        _trigger(
            "trg_forecast_versions_lines_consistent",
            "UPDATE",
            "forecast_versions",
            "(NEW.company_id IS NOT OLD.company_id OR NEW.fiscal_year IS NOT OLD.fiscal_year "
            "OR NEW.actuals_through_period_id IS NOT OLD.actuals_through_period_id) "
            "AND EXISTS (SELECT 1 FROM forecast_lines l JOIN financial_periods p "
            "ON p.id = l.period_id JOIN financial_periods a ON a.id = NEW.actuals_through_period_id "
            "WHERE l.version_id = OLD.id AND (p.start_date <= a.end_date "
            "OR p.company_id <> NEW.company_id OR p.fiscal_year <> NEW.fiscal_year))",
            "the company, fiscal year and actuals period of a forecast version cannot move past "
            "its lines",
        )
    )
    after_actuals = (
        "NOT EXISTS (SELECT 1 FROM forecast_versions v "
        "JOIN financial_periods p ON p.id = NEW.period_id AND p.company_id = v.company_id "
        "AND p.fiscal_year = v.fiscal_year "
        "JOIN financial_periods a ON a.id = v.actuals_through_period_id "
        "WHERE v.id = NEW.version_id AND p.start_date > a.end_date)"
    )
    pl_account = (
        "NOT EXISTS (SELECT 1 FROM chart_of_accounts a WHERE a.id = NEW.account_id "
        f"AND a.account_type IN {PL_TYPES})"
    )
    for event in ("INSERT", "UPDATE"):
        suffix = event.lower()
        triggers.append(
            _trigger(
                f"trg_forecast_lines_period_{suffix}",
                event,
                "forecast_lines",
                after_actuals,
                "a forecast line period must be in the version fiscal year and after its "
                "actuals-through period",
            )
        )
        triggers.append(
            _trigger(
                f"trg_forecast_lines_account_{suffix}",
                event,
                "forecast_lines",
                pl_account,
                "a forecast line must be on a P&L account (income, cost of sales, expense or "
                "finance)",
            )
        )
    triggers += _lines_frozen("forecast_lines", "version_id", "forecast_versions", "forecast")
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_forecast_scenarios_base_company_{event.lower()}",
                event,
                "forecast_scenarios",
                "NOT EXISTS (SELECT 1 FROM forecast_versions v WHERE v.id = NEW.base_version_id "
                "AND v.company_id = NEW.company_id)",
                "the scenario base version must belong to the scenario company",
            )
        )
    owner_period = (
        "(NEW.version_id IS NOT NULL OR NEW.scenario_id IS NOT NULL) AND NOT EXISTS ("
        "SELECT 1 FROM financial_periods p WHERE p.id = NEW.from_period_id AND ("
        "(NEW.version_id IS NOT NULL AND EXISTS (SELECT 1 FROM forecast_versions v "
        "WHERE v.id = NEW.version_id AND v.company_id = p.company_id "
        "AND v.fiscal_year = p.fiscal_year)) "
        "OR (NEW.scenario_id IS NOT NULL AND EXISTS (SELECT 1 FROM forecast_scenarios s "
        "JOIN forecast_versions bv ON bv.id = s.base_version_id WHERE s.id = NEW.scenario_id "
        "AND s.company_id = p.company_id AND bv.fiscal_year = p.fiscal_year))))"
    )
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_forecast_assumptions_period_{event.lower()}",
                event,
                "forecast_assumptions",
                owner_period,
                "the assumption start period must be in the owner company and fiscal year",
            )
        )

    def version_not_draft(row: str) -> str:
        return (
            f"{row}.version_id IS NOT NULL AND (SELECT status FROM forecast_versions "
            f"WHERE id = {row}.version_id) <> 'draft'"
        )

    message = "the assumptions of a forecast version change only while it is a draft"
    triggers.append(
        _trigger(
            "trg_forecast_assumptions_frozen_insert",
            "INSERT",
            "forecast_assumptions",
            version_not_draft("NEW"),
            message,
        )
    )
    triggers.append(
        _trigger(
            "trg_forecast_assumptions_frozen_update",
            "UPDATE",
            "forecast_assumptions",
            f"({version_not_draft('OLD')}) OR ({version_not_draft('NEW')})",
            message,
        )
    )
    triggers.append(
        _trigger(
            "trg_forecast_assumptions_frozen_delete",
            "DELETE",
            "forecast_assumptions",
            version_not_draft("OLD"),
            message,
        )
    )
    return triggers


def _reporting_triggers() -> list[tuple[str, str]]:
    triggers = []
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_report_line_accounts_line_{event.lower()}",
                event,
                "report_line_accounts",
                "NOT EXISTS (SELECT 1 FROM report_lines l WHERE l.id = NEW.line_id "
                "AND l.definition_id = NEW.definition_id)",
                "the report line must belong to the report definition",
            )
        )
    triggers += _workflow_triggers(
        "management_accounts",
        "management accounts pack",
        {"draft": ("in_review",), "in_review": ("issued", "returned")},
        ("issued", "returned"),
    )
    references = (
        "NOT EXISTS (SELECT 1 FROM financial_periods p WHERE p.id = NEW.period_id "
        "AND p.company_id = NEW.company_id) "
        "OR (NEW.budget_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM budgets b "
        "WHERE b.id = NEW.budget_id AND b.company_id = NEW.company_id)) "
        "OR (NEW.forecast_version_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM forecast_versions "
        "v WHERE v.id = NEW.forecast_version_id AND v.company_id = NEW.company_id))"
    )
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_management_accounts_references_{event.lower()}",
                event,
                "management_accounts",
                references,
                "the pack period, budget and forecast version must belong to the pack company",
            )
        )

    def pack_issued(row: str) -> str:
        return f"(SELECT status FROM management_accounts WHERE id = {row}.pack_id) = 'issued'"

    message = "the comments of an issued management accounts pack cannot be changed"
    triggers.append(
        _trigger(
            "trg_management_account_comments_frozen_insert",
            "INSERT",
            "management_account_comments",
            pack_issued("NEW"),
            message,
        )
    )
    triggers.append(
        _trigger(
            "trg_management_account_comments_frozen_update",
            "UPDATE",
            "management_account_comments",
            f"{pack_issued('OLD')} OR {pack_issued('NEW')}",
            message,
        )
    )
    triggers.append(
        _trigger(
            "trg_management_account_comments_frozen_delete",
            "DELETE",
            "management_account_comments",
            pack_issued("OLD"),
            message,
        )
    )
    triggers.append(
        _trigger(
            "trg_report_runs_pack_company",
            "INSERT",
            "report_runs",
            "NEW.management_account_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
            "management_accounts m WHERE m.id = NEW.management_account_id "
            "AND m.company_id = NEW.company_id)",
            "the report run pack must belong to the run company",
        )
    )
    for event in ("UPDATE", "DELETE"):
        triggers.append(
            _trigger(
                f"trg_report_runs_no_{event.lower()}",
                event,
                "report_runs",
                "1",
                "report runs are insert-only: a row cannot be changed or deleted",
            )
        )
    return triggers


def _new_triggers() -> tuple[tuple[str, str], ...]:
    return tuple(_budget_triggers() + _forecast_triggers() + _reporting_triggers())


def _new_trigger_names() -> tuple[str, ...]:
    return tuple(name for name, _ in _new_triggers())


# --- upgrade / downgrade ----------------------------------------------------------------------


def upgrade() -> None:
    _begin_atomic()
    for _name, statement in _NEW_TABLES:
        _sql(statement)
    for statement in _NEW_INDEXES:
        _sql(statement)
    for _name, statement in _new_triggers():
        _sql(statement)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 8 data."""
    connection = op.get_bind()
    held = {
        table: count
        for table in _NEW_TABLE_NAMES
        if (count := connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar())
    }
    if held:
        listing = ", ".join(f"{table}: {count}" for table, count in held.items())
        raise RuntimeError(
            "Cannot downgrade 0008_day8_reporting_fpa to 0007_day7_workforce_finance: "
            f"the database holds Day 8 data ({listing}). Downgrading would destroy it. "
            "Restore a Day 7 backup instead."
        )


def downgrade() -> None:
    _check_downgrade_allowed()
    _begin_atomic()
    for name in _new_trigger_names():
        _sql(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_NEW_TABLE_NAMES):
        _sql(f"DROP TABLE {table}")
