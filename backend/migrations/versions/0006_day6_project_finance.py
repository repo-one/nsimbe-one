"""Day 6: project finance schema (project records, contract retention terms, release invoices,
budgets, take-on history, variations, forecasts, work in progress, retention releases).

Revision ID: 0006_day6_project_finance
Revises: 0005_day5_fx_treasury

UPGRADE (one transaction, as 0003-0005; nothing is rebuilt, so every Day 1-5 row, index and trigger
is untouched)
  ALTER TABLE ... ADD COLUMN on four existing tables, every new column NULL or defaulted so existing
  rows read as Day 5. SQLite accepts a named column CHECK / REFERENCES in ADD COLUMN, so the value
  lists are real CHECK constraints (no emulating triggers are needed).
    projects             + start_on, planned_completion_on, client_customer_id, project_manager_user_id,
                           description
    contracts            + billing_basis ('milestones'), retention_rate ('0.00'),
                           retention_release_1_share ('50.00'), defects_period_months (12),
                           expected_completion_on
    contract_milestones  + planned_on
    customer_invoices    + invoice_kind ('standard')
  new tables  project_budgets, project_budget_lines, project_take_ons, project_costs,
              project_revenue, project_variations, project_forecasts, project_forecast_lines,
              work_in_progress, project_retention, with their CHECKs, partial unique indexes and
              triggers:
    - every workflow record is inserted pending (pending_approval); a decided record (approved,
      posted, rejected) is frozen and never deleted; the segregation-of-duties CHECKs
      (approver and rejector differ from the preparer) are on the tables;
    - the lines of a budget, forecast or take-on (budget lines, forecast lines, project costs,
      project revenue) can only be inserted, changed or deleted while the parent is pending;
    - a take-on is dated in a closed period of the project's company and its lines carry the
      take-on's project;
    - budget total = sum of its lines is enforced when the budget goes pending -> approved (a check
      at the decision, so the engine's insert order, header then lines, is not constrained);
    - a variation number is VO-{project code}-{NNN} and its contract belongs to the project;
    - a WIP valuation's period belongs to the project's company and contains the valuation date;
    - a retention release matches its contract's customer and project, and is posted only against
      its approved retention_release invoice (same number, date, customer, project, company, gross);
    - a project's client customer belongs to the project's company;
    - invoice_kind never changes; a retention_release invoice has no retention and a project, and
      its single line (number 1) is on account 1110 with the invoice's project. Day 3 has no
      trigger or CHECK that refuses a customer invoice line on a non-income account, so nothing
      had to be relaxed for release invoices.

DOWNGRADE to 0005
  Refuses (RuntimeError, nothing changed) when any Day 6 row exists: a row in a new table, a contract
  with non-default Day 6 terms, a milestone with a planned date, or a retention_release invoice.
  Otherwise the Day 6 triggers and tables are dropped and the four extended tables are rebuilt
  without the added columns, so the 0005 schema is restored exactly (compare sqlite_master). The new
  project master columns (dates, client, manager, description) are dropped with their values: they
  are demo master data the seed writes, not a Day 6 record.
"""

from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_day6_project_finance"
down_revision: str | None = "0005_day5_fx_treasury"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_TABLE_NAMES = (
    "project_budgets",
    "project_budget_lines",
    "project_take_ons",
    "project_costs",
    "project_revenue",
    "project_variations",
    "project_forecasts",
    "project_forecast_lines",
    "work_in_progress",
    "project_retention",
)

# Column definitions exactly as appended by ALTER TABLE ... ADD COLUMN (and cut again by the
# downgrade rebuild: SQLite stores the text verbatim after the last column of the table).
_RATE_CHECK = (
    "retention_rate GLOB '[0-9]*' AND retention_rate NOT GLOB '*[^0-9.]*' "
    "AND retention_rate NOT GLOB '*.*.*' AND retention_rate GLOB '*[0-9].[0-9][0-9]' "
    "AND CAST(retention_rate AS REAL) >= 0 AND CAST(retention_rate AS REAL) <= 20"
)
_SHARE_CHECK = (
    "retention_release_1_share GLOB '[0-9]*' AND retention_release_1_share NOT GLOB '*[^0-9.]*' "
    "AND retention_release_1_share NOT GLOB '*.*.*' "
    "AND retention_release_1_share GLOB '*[0-9].[0-9][0-9]' "
    "AND CAST(retention_release_1_share AS REAL) > 0 "
    "AND CAST(retention_release_1_share AS REAL) < 100"
)
_ADDED_COLUMNS: dict[str, tuple[str, ...]] = {
    "projects": (
        "start_on DATE",
        "planned_completion_on DATE CONSTRAINT ck_projects_completion_after_start CHECK "
        "(planned_completion_on IS NULL OR start_on IS NULL OR planned_completion_on >= start_on)",
        "client_customer_id INTEGER CONSTRAINT fk_projects_client_customer_id_customers "
        "REFERENCES customers (id)",
        "project_manager_user_id INTEGER CONSTRAINT fk_projects_project_manager_user_id_users "
        "REFERENCES users (id)",
        "description VARCHAR(500)",
    ),
    "contracts": (
        "billing_basis VARCHAR(12) DEFAULT 'milestones' NOT NULL CONSTRAINT "
        "ck_contracts_billing_basis_values CHECK (billing_basis IN ('milestones', 'applications'))",
        "retention_rate VARCHAR(6) DEFAULT '0.00' NOT NULL CONSTRAINT "
        f"ck_contracts_retention_rate_format CHECK ({_RATE_CHECK})",
        "retention_release_1_share VARCHAR(6) DEFAULT '50.00' NOT NULL CONSTRAINT "
        f"ck_contracts_retention_release_1_share_format CHECK ({_SHARE_CHECK})",
        "defects_period_months INTEGER DEFAULT '12' NOT NULL CONSTRAINT "
        "ck_contracts_defects_period_range CHECK (defects_period_months BETWEEN 0 AND 60)",
        "expected_completion_on DATE",
    ),
    "contract_milestones": ("planned_on DATE",),
    "customer_invoices": (
        "invoice_kind VARCHAR(20) DEFAULT 'standard' NOT NULL CONSTRAINT "
        "ck_customer_invoices_invoice_kind_values CHECK "
        "(invoice_kind IN ('standard', 'retention_release'))",
    ),
}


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


def _rebuild(table: str, *, edit_table: Callable[[str], str]) -> None:
    """Recreate `table` from its edited CREATE statement, keeping rows, indexes and triggers.

    Rows are copied through a scratch table with their ids; the columns the edited table lacks
    are not copied. Indexes and triggers are read from sqlite_master before the drop and recreated
    verbatim.
    """
    objects = _sql(
        "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = ? AND sql IS NOT NULL",
        (table,),
    ).all()
    create = next(sql for kind, _name, sql in objects if kind == "table")
    indexes = [s for kind, _n, s in objects if kind == "index"]
    triggers = [s for kind, _n, s in objects if kind == "trigger"]
    _sql(f"CREATE TABLE _old_{table} AS SELECT * FROM {table}")
    _sql(f"DROP TABLE {table}")
    _sql(edit_table(create))
    columns = ", ".join(row[1] for row in _sql(f"PRAGMA table_info({table})").all())
    _sql(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM _old_{table} ORDER BY id")
    _sql(f"DROP TABLE _old_{table}")
    for statement in (*indexes, *triggers):
        _sql(statement)


def _without_added_columns(table: str) -> Callable[[str], str]:
    def edit(sql: str) -> str:
        for definition in _ADDED_COLUMNS[table]:
            sql = _replace_once(sql, f", {definition}", "")
        return sql

    return edit


def _trigger(name: str, event: str, table: str, when: str, message: str) -> tuple[str, str]:
    return (
        name,
        f"CREATE TRIGGER {name} BEFORE {event} ON {table}\n"
        f"WHEN {when}\nBEGIN SELECT RAISE(ABORT, '{message}'); END",
    )


# --- new tables -------------------------------------------------------------------------------
#
# Tables are the DDL of the Day 6 models (CREATE TABLE as SQLAlchemy emits it for SQLite), written
# out so the migration never depends on the models.

_NEW_TABLES = (
    (
        "project_budgets",
        """CREATE TABLE project_budgets (
    id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    budget_type VARCHAR(10) NOT NULL,
    total_minor INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    notes VARCHAR(500),
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_project_budgets PRIMARY KEY (id),
    CONSTRAINT ck_project_budgets_budget_type_values CHECK (budget_type IN ('original')),
    CONSTRAINT ck_project_budgets_status_values CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_project_budgets_total_positive CHECK (total_minor > 0),
    CONSTRAINT ck_project_budgets_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_budgets_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_budgets_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_project_budgets_approver_only_when_approved CHECK (status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_project_budgets_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_project_budgets_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_project_budgets_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_project_budgets_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_budgets_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_budgets_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "project_budget_lines",
        """CREATE TABLE project_budget_lines (
    id INTEGER NOT NULL,
    budget_id INTEGER NOT NULL,
    category VARCHAR(25) NOT NULL,
    amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_project_budget_lines PRIMARY KEY (id),
    CONSTRAINT uq_project_budget_lines_budget_id_category UNIQUE (budget_id, category),
    CONSTRAINT ck_project_budget_lines_category_values CHECK (category IN ('materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other', 'contingency')),
    CONSTRAINT ck_project_budget_lines_amount_non_negative CHECK (amount_minor >= 0),
    CONSTRAINT fk_project_budget_lines_budget_id_project_budgets FOREIGN KEY(budget_id) REFERENCES project_budgets (id)
)""",
    ),
    (
        "project_take_ons",
        """CREATE TABLE project_take_ons (
    id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    take_on_date DATE NOT NULL,
    reference VARCHAR(50) NOT NULL,
    notes VARCHAR(500),
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_project_take_ons PRIMARY KEY (id),
    CONSTRAINT ck_project_take_ons_status_values CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_project_take_ons_reference_not_blank CHECK (length(trim(reference)) > 0),
    CONSTRAINT ck_project_take_ons_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_take_ons_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_take_ons_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_project_take_ons_approver_only_when_approved CHECK (status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_project_take_ons_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_project_take_ons_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_project_take_ons_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_project_take_ons_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_take_ons_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_take_ons_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "project_costs",
        """CREATE TABLE project_costs (
    id INTEGER NOT NULL,
    take_on_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    category VARCHAR(25) NOT NULL,
    amount_minor INTEGER NOT NULL,
    description VARCHAR(200),
    CONSTRAINT pk_project_costs PRIMARY KEY (id),
    CONSTRAINT ck_project_costs_category_values CHECK (category IN ('materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other')),
    CONSTRAINT ck_project_costs_amount_non_negative CHECK (amount_minor >= 0),
    CONSTRAINT fk_project_costs_take_on_id_project_take_ons FOREIGN KEY(take_on_id) REFERENCES project_take_ons (id),
    CONSTRAINT fk_project_costs_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id)
)""",
    ),
    (
        "project_revenue",
        """CREATE TABLE project_revenue (
    id INTEGER NOT NULL,
    take_on_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    kind VARCHAR(10) NOT NULL,
    amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_project_revenue PRIMARY KEY (id),
    CONSTRAINT ck_project_revenue_kind_values CHECK (kind IN ('billed')),
    CONSTRAINT ck_project_revenue_amount_non_negative CHECK (amount_minor >= 0),
    CONSTRAINT fk_project_revenue_take_on_id_project_take_ons FOREIGN KEY(take_on_id) REFERENCES project_take_ons (id),
    CONSTRAINT fk_project_revenue_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id)
)""",
    ),
    (
        "project_variations",
        """CREATE TABLE project_variations (
    id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    contract_id INTEGER,
    variation_number VARCHAR(30) NOT NULL,
    description VARCHAR(300) NOT NULL,
    revenue_change_minor INTEGER NOT NULL,
    cost_change_minor INTEGER NOT NULL,
    effective_on DATE NOT NULL,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_project_variations PRIMARY KEY (id),
    CONSTRAINT ck_project_variations_status_values CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_project_variations_number_format CHECK (variation_number GLOB 'VO-*-[0-9][0-9][0-9]'),
    CONSTRAINT ck_project_variations_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT ck_project_variations_not_both_zero CHECK (revenue_change_minor <> 0 OR cost_change_minor <> 0),
    CONSTRAINT ck_project_variations_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_variations_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_variations_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_project_variations_approver_only_when_approved CHECK (status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_project_variations_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_project_variations_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_project_variations_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_project_variations_contract_id_contracts FOREIGN KEY(contract_id) REFERENCES contracts (id),
    CONSTRAINT uq_project_variations_variation_number UNIQUE (variation_number),
    CONSTRAINT fk_project_variations_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_variations_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_variations_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "project_forecasts",
        """CREATE TABLE project_forecasts (
    id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    forecast_date DATE NOT NULL,
    commentary VARCHAR(1000),
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    actual_minor INTEGER,
    committed_minor INTEGER,
    uncommitted_minor INTEGER,
    eac_minor INTEGER,
    revised_margin_minor INTEGER,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_project_forecasts PRIMARY KEY (id),
    CONSTRAINT ck_project_forecasts_status_values CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_project_forecasts_approved_has_snapshot CHECK (status <> 'approved' OR (actual_minor IS NOT NULL AND committed_minor IS NOT NULL AND uncommitted_minor IS NOT NULL AND eac_minor IS NOT NULL AND revised_margin_minor IS NOT NULL)),
    CONSTRAINT ck_project_forecasts_snapshot_non_negative CHECK ((committed_minor IS NULL OR committed_minor >= 0) AND (uncommitted_minor IS NULL OR uncommitted_minor >= 0)),
    CONSTRAINT ck_project_forecasts_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_forecasts_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_forecasts_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_project_forecasts_approver_only_when_approved CHECK (status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_project_forecasts_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_project_forecasts_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_project_forecasts_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_project_forecasts_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_forecasts_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_forecasts_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "project_forecast_lines",
        """CREATE TABLE project_forecast_lines (
    id INTEGER NOT NULL,
    forecast_id INTEGER NOT NULL,
    category VARCHAR(25) NOT NULL,
    uncommitted_minor INTEGER NOT NULL,
    CONSTRAINT pk_project_forecast_lines PRIMARY KEY (id),
    CONSTRAINT uq_project_forecast_lines_forecast_id_category UNIQUE (forecast_id, category),
    CONSTRAINT ck_project_forecast_lines_category_values CHECK (category IN ('materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other', 'contingency')),
    CONSTRAINT ck_project_forecast_lines_uncommitted_non_negative CHECK (uncommitted_minor >= 0),
    CONSTRAINT fk_project_forecast_lines_forecast_id_project_forecasts FOREIGN KEY(forecast_id) REFERENCES project_forecasts (id)
)""",
    ),
    (
        "work_in_progress",
        """CREATE TABLE work_in_progress (
    id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    valuation_date DATE NOT NULL,
    contract_value_minor INTEGER NOT NULL,
    actual_minor INTEGER NOT NULL,
    eac_minor INTEGER NOT NULL,
    percent_complete VARCHAR(6),
    earned_revenue_minor INTEGER NOT NULL,
    billed_minor INTEGER NOT NULL,
    contract_position_minor INTEGER NOT NULL,
    onerous_provision_minor INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    journal_id INTEGER,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_work_in_progress PRIMARY KEY (id),
    CONSTRAINT ck_work_in_progress_status_values CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_work_in_progress_amounts_non_negative CHECK (contract_value_minor >= 0 AND actual_minor >= 0 AND eac_minor >= 0 AND earned_revenue_minor >= 0 AND billed_minor >= 0 AND onerous_provision_minor >= 0),
    CONSTRAINT ck_work_in_progress_percent_complete_format CHECK (percent_complete IS NULL OR (percent_complete GLOB '[0-9]*' AND percent_complete NOT GLOB '*[^0-9.]*' AND percent_complete NOT GLOB '*.*.*' AND percent_complete GLOB '*[0-9].[0-9][0-9]' AND CAST(percent_complete AS REAL) >= 0 AND CAST(percent_complete AS REAL) <= 100)),
    CONSTRAINT ck_work_in_progress_position_equals_earned_less_billed CHECK (contract_position_minor = earned_revenue_minor - billed_minor),
    CONSTRAINT ck_work_in_progress_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_work_in_progress_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_work_in_progress_approved_has_approver CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_work_in_progress_approver_only_when_approved CHECK (status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_work_in_progress_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_work_in_progress_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_work_in_progress_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_work_in_progress_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_work_in_progress_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id),
    CONSTRAINT fk_work_in_progress_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_work_in_progress_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_work_in_progress_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "project_retention",
        """CREATE TABLE project_retention (
    id INTEGER NOT NULL,
    contract_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    customer_id INTEGER NOT NULL,
    certificate_type VARCHAR(25) NOT NULL,
    certificate_number VARCHAR(50) NOT NULL,
    certificate_date DATE NOT NULL,
    held_before_minor INTEGER NOT NULL,
    release_minor INTEGER NOT NULL,
    release_invoice_number VARCHAR(30) NOT NULL,
    customer_invoice_id INTEGER,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_project_retention PRIMARY KEY (id),
    CONSTRAINT ck_project_retention_certificate_type CHECK (certificate_type IN ('practical_completion', 'making_good_defects')),
    CONSTRAINT ck_project_retention_status_values CHECK (status IN ('pending_approval', 'posted', 'rejected')),
    CONSTRAINT ck_project_retention_certificate_not_blank CHECK (length(trim(certificate_number)) > 0),
    CONSTRAINT ck_project_retention_invoice_not_blank CHECK (length(trim(release_invoice_number)) > 0),
    CONSTRAINT ck_project_retention_release_positive CHECK (release_minor > 0),
    CONSTRAINT ck_project_retention_release_within_held CHECK (held_before_minor >= release_minor),
    CONSTRAINT ck_project_retention_posted_has_invoice CHECK (status <> 'posted' OR customer_invoice_id IS NOT NULL),
    CONSTRAINT ck_project_retention_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_retention_rejector_not_preparer CHECK (rejected_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_project_retention_posted_has_approver CHECK (status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_project_retention_approver_only_when_posted CHECK (status = 'posted' OR (approved_by_user_id IS NULL AND approved_at IS NULL)),
    CONSTRAINT ck_project_retention_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_project_retention_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_project_retention_contract_id_contracts FOREIGN KEY(contract_id) REFERENCES contracts (id),
    CONSTRAINT fk_project_retention_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_project_retention_customer_id_customers FOREIGN KEY(customer_id) REFERENCES customers (id),
    CONSTRAINT uq_project_retention_customer_invoice_id UNIQUE (customer_invoice_id),
    CONSTRAINT fk_project_retention_customer_invoice_id_customer_invoices FOREIGN KEY(customer_invoice_id) REFERENCES customer_invoices (id),
    CONSTRAINT fk_project_retention_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_retention_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_project_retention_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
)

_NEW_INDEXES = (
    "CREATE INDEX ix_project_budgets_project_id_status ON project_budgets (project_id, status)",
    "CREATE UNIQUE INDEX uq_project_budgets_project_id_budget_type_live ON project_budgets (project_id, budget_type) WHERE status <> 'rejected'",
    "CREATE INDEX ix_project_take_ons_project_id_status ON project_take_ons (project_id, status)",
    "CREATE UNIQUE INDEX uq_project_take_ons_project_id_live ON project_take_ons (project_id) WHERE status <> 'rejected'",
    "CREATE INDEX ix_project_costs_project_id ON project_costs (project_id)",
    "CREATE INDEX ix_project_costs_take_on_id ON project_costs (take_on_id)",
    "CREATE INDEX ix_project_revenue_project_id ON project_revenue (project_id)",
    "CREATE INDEX ix_project_revenue_take_on_id ON project_revenue (take_on_id)",
    "CREATE INDEX ix_project_variations_project_id_status ON project_variations (project_id, status)",
    "CREATE INDEX ix_project_forecasts_project_id_forecast_date ON project_forecasts (project_id, forecast_date)",
    "CREATE INDEX ix_project_forecasts_project_id_status ON project_forecasts (project_id, status)",
    "CREATE INDEX ix_work_in_progress_period_id ON work_in_progress (period_id)",
    "CREATE INDEX ix_work_in_progress_project_id_status ON work_in_progress (project_id, status)",
    "CREATE UNIQUE INDEX uq_work_in_progress_project_id_period_id_live ON work_in_progress (project_id, period_id) WHERE status <> 'rejected'",
    "CREATE INDEX ix_project_retention_customer_id ON project_retention (customer_id)",
    "CREATE INDEX ix_project_retention_project_id_status ON project_retention (project_id, status)",
    "CREATE UNIQUE INDEX uq_project_retention_contract_id_certificate_type_live ON project_retention (contract_id, certificate_type) WHERE status <> 'rejected'",
    "CREATE UNIQUE INDEX uq_project_retention_release_invoice_number_live ON project_retention (release_invoice_number) WHERE status <> 'rejected'",
)

# --- triggers ---------------------------------------------------------------------------------

# header table -> (noun, the success status that freezes it besides rejected)
_WORKFLOW_HEADERS = {
    "project_budgets": ("budget", "approved"),
    "project_take_ons": ("take-on", "approved"),
    "project_variations": ("variation", "approved"),
    "project_forecasts": ("forecast", "approved"),
    "work_in_progress": ("WIP valuation", "approved"),
    "project_retention": ("retention release", "posted"),
}
# lines table -> (parent table, foreign key column, noun)
_LINE_TABLES = {
    "project_budget_lines": ("project_budgets", "budget_id", "budget lines"),
    "project_forecast_lines": ("project_forecasts", "forecast_id", "forecast lines"),
    "project_costs": ("project_take_ons", "take_on_id", "take-on costs"),
    "project_revenue": ("project_take_ons", "take_on_id", "take-on revenue lines"),
}
_PENDING = "'pending_approval'"


def _decided(final: str) -> str:
    return ("an " if final == "approved" else "a ") + f"{final} or rejected"


def _workflow_triggers() -> list[tuple[str, str]]:
    triggers = []
    for table, (noun, final) in _WORKFLOW_HEADERS.items():
        triggers.append(
            _trigger(
                f"trg_{table}_insert_pending",
                "INSERT",
                table,
                f"NEW.status <> {_PENDING}",
                f"a {noun} can only be inserted as pending_approval",
            )
        )
        triggers.append(
            _trigger(
                f"trg_{table}_decided_no_update",
                "UPDATE",
                table,
                f"OLD.status <> {_PENDING}",
                f"{_decided(final)} {noun} cannot be changed",
            )
        )
        triggers.append(
            _trigger(
                f"trg_{table}_decided_no_delete",
                "DELETE",
                table,
                f"OLD.status <> {_PENDING}",
                f"{_decided(final)} {noun} cannot be deleted",
            )
        )
    for table, (parent, fk, noun) in _LINE_TABLES.items():
        status = (
            "(SELECT status FROM " + parent + " WHERE id = {row}." + fk + ") IS NOT " + _PENDING
        )
        triggers.append(
            _trigger(
                f"trg_{table}_insert_while_pending",
                "INSERT",
                table,
                status.format(row="NEW"),
                f"{noun} can only be added while the parent record is pending_approval",
            )
        )
        triggers.append(
            _trigger(
                f"trg_{table}_update_while_pending",
                "UPDATE",
                table,
                f"{status.format(row='OLD')} OR {status.format(row='NEW')}",
                f"{noun} can only be changed while the parent record is pending_approval",
            )
        )
        triggers.append(
            _trigger(
                f"trg_{table}_delete_while_pending",
                "DELETE",
                table,
                status.format(row="OLD"),
                f"{noun} can only be deleted while the parent record is pending_approval",
            )
        )
    return triggers


def _rule_triggers() -> list[tuple[str, str]]:
    triggers = []

    # Budget: the total equals the lines when the budget is approved.
    triggers.append(
        _trigger(
            "trg_project_budgets_total_matches_lines",
            "UPDATE",
            "project_budgets",
            f"OLD.status = {_PENDING} AND NEW.status = 'approved' AND "
            "(SELECT COALESCE(SUM(amount_minor), 0) FROM project_budget_lines "
            "WHERE budget_id = NEW.id) <> NEW.total_minor",
            "the budget total must equal the sum of its lines when it is approved",
        )
    )

    # Take-on: dated in a closed period of the project's company; its lines carry its project.
    closed_period = (
        "NOT EXISTS (SELECT 1 FROM financial_periods f JOIN projects p ON p.company_id = "
        "f.company_id WHERE p.id = NEW.project_id AND f.status = 'closed' "
        "AND NEW.take_on_date BETWEEN f.start_date AND f.end_date)"
    )
    closed_message = "a take-on must be dated in a closed period of the project company"
    triggers.append(
        _trigger(
            "trg_project_take_ons_closed_period_insert",
            "INSERT",
            "project_take_ons",
            closed_period,
            closed_message,
        )
    )
    triggers.append(
        _trigger(
            "trg_project_take_ons_closed_period_update",
            "UPDATE",
            "project_take_ons",
            "(NEW.take_on_date IS NOT OLD.take_on_date OR NEW.project_id IS NOT OLD.project_id) "
            f"AND {closed_period}",
            closed_message,
        )
    )
    for table in ("project_costs", "project_revenue"):
        mismatch = (
            "NEW.project_id IS NOT (SELECT project_id FROM project_take_ons "
            "WHERE id = NEW.take_on_id)"
        )
        message = "a take-on line must carry the project of its take-on"
        triggers.append(_trigger(f"trg_{table}_project_insert", "INSERT", table, mismatch, message))
        triggers.append(_trigger(f"trg_{table}_project_update", "UPDATE", table, mismatch, message))

    # Variation: VO-{project code}-{NNN}; the contract (if any) belongs to the project.
    for event in ("INSERT", "UPDATE"):
        suffix = event.lower()
        triggers.append(
            _trigger(
                f"trg_project_variations_number_matches_project_{suffix}",
                event,
                "project_variations",
                "NOT EXISTS (SELECT 1 FROM projects p WHERE p.id = NEW.project_id AND "
                "substr(NEW.variation_number, 1, length('VO-' || p.code || '-')) = "
                "'VO-' || p.code || '-' "
                "AND length(NEW.variation_number) = length('VO-' || p.code || '-') + 3)",
                "the variation number must be VO-{project code}-{NNN} for the variation project",
            )
        )
        triggers.append(
            _trigger(
                f"trg_project_variations_contract_matches_project_{suffix}",
                event,
                "project_variations",
                "NEW.contract_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM contracts c "
                "WHERE c.id = NEW.contract_id AND c.project_id = NEW.project_id)",
                "the variation contract must belong to the variation project",
            )
        )

    # WIP: the period belongs to the project's company and contains the valuation date.
    triggers.append(
        _trigger(
            "trg_work_in_progress_period_matches_project",
            "INSERT",
            "work_in_progress",
            "NOT EXISTS (SELECT 1 FROM financial_periods f JOIN projects p ON p.company_id = "
            "f.company_id WHERE p.id = NEW.project_id AND f.id = NEW.period_id "
            "AND NEW.valuation_date BETWEEN f.start_date AND f.end_date)",
            "the WIP period must belong to the project company and contain the valuation date",
        )
    )

    # Retention release: customer and project of its contract; posted only with its invoice.
    triggers.append(
        _trigger(
            "trg_project_retention_contract_matches",
            "INSERT",
            "project_retention",
            "NOT EXISTS (SELECT 1 FROM contracts c WHERE c.id = NEW.contract_id "
            "AND c.customer_id = NEW.customer_id AND c.project_id = NEW.project_id)",
            "a retention release must carry the customer and project of its contract",
        )
    )
    triggers.append(
        _trigger(
            "trg_project_retention_posted_needs_release_invoice",
            "UPDATE",
            "project_retention",
            "NEW.status = 'posted' AND NOT EXISTS (SELECT 1 FROM customer_invoices i "
            "JOIN contracts c ON c.id = NEW.contract_id WHERE i.id = NEW.customer_invoice_id "
            "AND i.invoice_kind = 'retention_release' AND i.status = 'approved' "
            "AND i.company_id = c.company_id AND i.customer_id = NEW.customer_id "
            "AND i.project_id = NEW.project_id AND i.gross_minor = NEW.release_minor "
            "AND i.invoice_number = NEW.release_invoice_number "
            "AND i.invoice_date = NEW.certificate_date)",
            "a retention release is posted only against its approved release invoice",
        )
    )

    # Projects: the client customer belongs to the project's company.
    client = (
        "NEW.client_customer_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customers c "
        "WHERE c.id = NEW.client_customer_id AND c.company_id = NEW.company_id)"
    )
    message = "the project client must be a customer of the project company"
    triggers.append(_trigger("trg_projects_client_insert", "INSERT", "projects", client, message))
    triggers.append(_trigger("trg_projects_client_update", "UPDATE", "projects", client, message))

    # Customer invoices: the kind is fixed; a release invoice has no retention and a project; its
    # one line is on 1110 with the invoice's project.
    triggers.append(
        _trigger(
            "trg_customer_invoices_kind_fixed",
            "UPDATE",
            "customer_invoices",
            "NEW.invoice_kind IS NOT OLD.invoice_kind",
            "the invoice kind cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_customer_invoices_release_shape",
            "INSERT",
            "customer_invoices",
            "NEW.invoice_kind = 'retention_release' AND "
            "(NEW.retention_minor <> 0 OR NEW.project_id IS NULL)",
            "a retention release invoice carries no retention and has a project",
        )
    )
    line_bad = (
        "(SELECT invoice_kind FROM customer_invoices WHERE id = NEW.customer_invoice_id) "
        "= 'retention_release' AND (NEW.line_number <> 1 OR NEW.account_id IS NOT "
        "(SELECT id FROM chart_of_accounts WHERE code = '1110') OR NEW.project_id IS NOT "
        "(SELECT project_id FROM customer_invoices WHERE id = NEW.customer_invoice_id))"
    )
    line_message = "a retention release invoice has one line, on account 1110, with its project"
    triggers.append(
        _trigger(
            "trg_customer_invoice_lines_release_insert",
            "INSERT",
            "customer_invoice_lines",
            line_bad,
            line_message,
        )
    )
    triggers.append(
        _trigger(
            "trg_customer_invoice_lines_release_update",
            "UPDATE",
            "customer_invoice_lines",
            line_bad,
            line_message,
        )
    )
    return triggers


def _new_triggers() -> tuple[tuple[str, str], ...]:
    return tuple(_workflow_triggers() + _rule_triggers())


def _new_trigger_names() -> tuple[str, ...]:
    return tuple(name for name, _ in _new_triggers())


# --- upgrade / downgrade ----------------------------------------------------------------------


def upgrade() -> None:
    _begin_atomic()
    for table, definitions in _ADDED_COLUMNS.items():
        for definition in definitions:
            _sql(f"ALTER TABLE {table} ADD COLUMN {definition}")
    for _name, statement in _NEW_TABLES:
        _sql(statement)
    for statement in _NEW_INDEXES:
        _sql(statement)
    for _name, statement in _new_triggers():
        _sql(statement)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 6 data."""
    connection = op.get_bind()
    held = {
        table: count
        for table in _NEW_TABLE_NAMES
        if (count := connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar())
    }
    contracts = connection.execute(
        sa.text(
            "SELECT count(*) FROM contracts WHERE billing_basis <> 'milestones' "
            "OR retention_rate <> '0.00' OR retention_release_1_share <> '50.00' "
            "OR defects_period_months <> 12 OR expected_completion_on IS NOT NULL"
        )
    ).scalar()
    milestones = connection.execute(
        sa.text("SELECT count(*) FROM contract_milestones WHERE planned_on IS NOT NULL")
    ).scalar()
    release_invoices = connection.execute(
        sa.text("SELECT count(*) FROM customer_invoices WHERE invoice_kind <> 'standard'")
    ).scalar()
    if held or contracts or milestones or release_invoices:
        listing = ", ".join(f"{table}: {count}" for table, count in held.items())
        raise RuntimeError(
            "Cannot downgrade 0006_day6_project_finance to 0005_day5_fx_treasury: "
            f"the database holds Day 6 data ({listing or 'no Day 6 table rows'}; "
            f"{contracts} contract(s) with Day 6 retention or billing terms; "
            f"{milestones} milestone(s) with a planned date; "
            f"{release_invoices} retention release invoice(s)). "
            "Downgrading would destroy it. Restore a Day 5 backup instead."
        )


def downgrade() -> None:
    _check_downgrade_allowed()
    _begin_atomic()
    for name in _new_trigger_names():
        _sql(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_NEW_TABLE_NAMES):
        _sql(f"DROP TABLE {table}")
    for table in ("customer_invoices", "contract_milestones", "contracts", "projects"):
        _rebuild(table, edit_table=_without_added_columns(table))
