from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

import app.models  # noqa: F401
from app.database.base import Base
from app.database.session import create_db_engine

DAY1_TABLES = {
    "audit_logs",
    "companies",
    "cost_centres",
    "currencies",
    "departments",
    "financial_periods",
    "permissions",
    "role_permissions",
    "roles",
    "system_settings",
    "user_roles",
    "user_sessions",
    "users",
}

DAY2_TABLES = {
    "chart_of_accounts",
    "journal_headers",
    "journal_lines",
    "journal_sequences",
    "ledger_entries",
    "projects",
}
DAY3_TABLES = {
    "exchange_rates",
    "suppliers",
    "customers",
    "contractors",
    "contractor_assignments",
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
    "supplier_invoices",
    "supplier_invoice_lines",
    "supplier_credit_notes",
    "payment_batches",
    "supplier_payments",
    "payment_batch_lines",
    "customer_invoices",
    "customer_invoice_lines",
    "customer_receipts",
    "receipt_allocations",
    "timesheets",
    "timesheet_lines",
}
DAY4_TABLES = {
    "bank_accounts",
    "reconciliation_rules",
    "statement_import_mappings",
    "bank_statements",
    "bank_transactions",
    "reconciliation_sessions",
    "reconciliation_matches",
    "reconciliation_match_items",
    "reconciliation_adjustments",
    "reconciliation_exceptions",
    "suspense_items",
    "balance_sheet_reconciliations",
}
DAY5_TABLES = {
    "fx_revaluations",
    "fx_revaluation_lines",
    "contracts",
    "contract_milestones",
    "fx_transactions",
    "intercompany_transactions",
}
DAY7_TABLES = {
    "employees",
    "employee_salaries",
    "employee_pay_elements",
    "employee_loans",
    "employee_cost_allocations",
    "payroll_rule_sets",
    "payroll_runs",
    "payroll_employees",
    "payroll_components",
    "payroll_cost_allocations",
    "expense_categories",
    "expense_reports",
    "expense_lines",
    "expense_approvals",
    "expense_reimbursement_batches",
    "purchase_requisitions",
    "purchase_requisition_lines",
}
DAY8_TABLES = {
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
}
DAY9_TABLES = {
    "attachments",
    "control_register",
    "period_close_attempts",
    "control_tests",
    "control_signoffs",
    "control_evidence",
    "period_close_signoffs",
    "approval_matrix",
    "sod_rules",
    "compliance_obligations",
    "compliance_calendar",
    "audit_findings",
    "audit_actions",
    "audit_evidence",
    "backup_history",
}
DAY6_TABLES = {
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
}


def _tables(database_url: str) -> set[str]:
    engine = create_db_engine(database_url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_creates_exactly_the_day1_to_day9_tables(database_url, alembic_config):
    command.upgrade(alembic_config, "head")
    assert _tables(database_url) == (
        DAY1_TABLES
        | DAY2_TABLES
        | DAY3_TABLES
        | DAY4_TABLES
        | DAY5_TABLES
        | DAY6_TABLES
        | DAY7_TABLES
        | DAY8_TABLES
        | DAY9_TABLES
        | {"alembic_version"}
    )


def test_upgrade_records_the_head_revision(engine):
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version == "0009_day9_audit_controls_close"


def test_downgrade_to_base_removes_all_tables(database_url, alembic_config):
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    assert _tables(database_url) <= {"alembic_version"}


def test_migration_matches_models(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"render_as_batch": True})
        assert compare_metadata(context, Base.metadata) == []


def test_user_roles_has_partial_unique_index_for_group_scope(engine):
    with engine.connect() as connection:
        sql = connection.execute(
            text(
                "SELECT sql FROM sqlite_master WHERE name = 'uq_user_roles_user_id_role_id_group_scope'"  # noqa: E501
            )
        ).scalar()
    assert sql is not None
    assert "WHERE company_id IS NULL" in sql


def test_foreign_keys_pragma_is_on_for_new_connections(engine):
    for _ in range(2):
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_file_database_uses_wal(engine):
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
