"""Day 7: workforce finance schema (employees, payroll, expenses, requisitions, the ledger sources
and the employee counterparty).

Revision ID: 0007_day7_workforce_finance
Revises: 0006_day6_project_finance

UPGRADE (one transaction, FK checks deferred to commit, as 0003-0006)
  journal_headers   rebuilt: the source CHECK adds payroll, expense_claim, expense_reimbursement.
  journal_lines,    rebuilt: the counterparty_type CHECK adds 'employee'. For all three tables every
  ledger_entries    index and trigger is read from sqlite_master and recreated verbatim, so every
                    Day 2-5 ledger rule is kept exactly as it was.
  purchase_orders   + requisition_id (NULL, FK purchase_requisitions, unique when set), ADD COLUMN.
  new tables        employees, employee_salaries, employee_pay_elements, employee_loans,
                    employee_cost_allocations, payroll_rule_sets, payroll_runs, payroll_employees,
                    payroll_components, payroll_cost_allocations, expense_categories,
                    expense_reports, expense_lines, expense_approvals,
                    expense_reimbursement_batches, purchase_requisitions,
                    purchase_requisition_lines, with their CHECKs, UNIQUEs, the partial unique
                    index of live payroll runs and these triggers:
    - workflow records are inserted as drafts / pending; an approved, posted or paid record is
      frozen (a payroll run and an expense claim only take the legal next step: net pay linked and
      paid, claim paid with its batch) and an approved record is never deleted;
    - payslip components, run inputs and run cost allocations, expense lines and requisition lines
      change only while their parent is still open (run draft / calculated, claim or requisition
      draft); a rule set used by a run is immutable; salary history is insert-only;
    - the approval of a run, claim or reimbursement batch needs a posted journal of its company
      and the right source (payroll, expense_claim, expense_reimbursement);
    - segregation of duties as CHECKs (run approver and batch approver differ from the preparer,
      claim: manager approver and finance approver differ from the claimant and from each other,
      requisition approver differs from the requester) and, because the claimant is only known
      through the employee, as triggers on expense_approvals;
    - 2240 RULE (day-07-plan.md "Phase B adjustments"): the chart's control_type CHECK allows only
      customer / supplier and the chart table is not rebuilt, so 2240 has control_type NULL and
      four triggers on journal_lines and ledger_entries (insert and update) require every line on
      account 2240 to carry counterparty_type 'employee' and a counterparty_code, and refuse
      'employee' on any account other than 2240 and 1190. The accounts are seed data, so the
      triggers look the code up in chart_of_accounts.
  EMPLOYEE COUNTERPARTY: like supplier, customer and contractor, the counterparty is identified
  by `counterparty_code` (the employee number, EMP-{CC}-{NNNN}), not by an id. There is no foreign
  key on a counterparty code for any type; the ledger engine's `check_counterparty` validates it
  against `employees.employee_number` of the journal's company (422 unknown_counterparty), and an
  employee row referenced by a ledger entry cannot be deleted (trigger).

DOWNGRADE to 0006
  Refuses (RuntimeError, nothing changed) when any Day 7 row exists: a row in a new table, a journal
  with a Day 7 source, a journal line or ledger entry with counterparty type employee, or a
  purchase order with a requisition. Otherwise the Day 7 triggers and tables are dropped,
  purchase_orders is rebuilt without requisition_id and the three ledger tables are rebuilt with
  the 0006 CHECKs, so the 0006 schema is restored exactly (compare sqlite_master).
"""

from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_day7_workforce_finance"
down_revision: str | None = "0006_day6_project_finance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DAY6_SOURCES_TAIL = "'suspense_clearance', 'fx_revaluation', 'fx_conversion', 'intercompany')"
DAY7_SOURCES_TAIL = (
    "'suspense_clearance', 'fx_revaluation', 'fx_conversion', 'intercompany', "
    "'payroll', 'expense_claim', 'expense_reimbursement')"
)
NEW_SOURCES = "'payroll', 'expense_claim', 'expense_reimbursement'"
DAY6_COUNTERPARTY = (
    "counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor')"
)
DAY7_COUNTERPARTY = (
    "counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor', "
    "'employee')"
)
_PO_COLUMN = (
    "requisition_id INTEGER CONSTRAINT fk_purchase_orders_requisition_id_purchase_requisitions "
    "REFERENCES purchase_requisitions (id)"
)
_PO_INDEX = "uq_purchase_orders_requisition_id"

# Creation order; the downgrade drops them in reverse (children first).
_NEW_TABLE_NAMES = (
    "employees",
    "employee_salaries",
    "employee_loans",
    "employee_pay_elements",
    "employee_cost_allocations",
    "payroll_rule_sets",
    "payroll_runs",
    "payroll_employees",
    "payroll_components",
    "payroll_cost_allocations",
    "expense_categories",
    "expense_reimbursement_batches",
    "expense_reports",
    "expense_lines",
    "expense_approvals",
    "purchase_requisitions",
    "purchase_requisition_lines",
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
    drop_indexes: Sequence[str] = (),
    drop_triggers: Sequence[str] = (),
) -> None:
    """Recreate `table` from its edited CREATE statement, keeping rows, indexes and triggers.

    Rows are copied through a scratch table with their ids (a column the edited table lacks is not
    copied). Indexes and triggers are read from sqlite_master before the drop and recreated
    verbatim; the ones named in `drop_indexes` / `drop_triggers` are not recreated.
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
    columns = ", ".join(row[1] for row in _sql(f"PRAGMA table_info({table})").all())
    _sql(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM _old_{table} ORDER BY id")
    _sql(f"DROP TABLE _old_{table}")
    for _name, statement in (*indexes, *triggers):
        _sql(statement)


def _journal_headers_up(sql: str) -> str:
    return _replace_once(sql, DAY6_SOURCES_TAIL, DAY7_SOURCES_TAIL)


def _journal_headers_down(sql: str) -> str:
    return _replace_once(sql, DAY7_SOURCES_TAIL, DAY6_SOURCES_TAIL)


def _counterparty_up(sql: str) -> str:
    return _replace_once(sql, DAY6_COUNTERPARTY, DAY7_COUNTERPARTY)


def _counterparty_down(sql: str) -> str:
    return _replace_once(sql, DAY7_COUNTERPARTY, DAY6_COUNTERPARTY)


def _without_po_column(sql: str) -> str:
    return _replace_once(sql, f", {_PO_COLUMN}", "")


def _trigger(name: str, event: str, table: str, when: str, message: str) -> tuple[str, str]:
    return (
        name,
        f"CREATE TRIGGER {name} BEFORE {event} ON {table}\n"
        f"WHEN {when}\nBEGIN SELECT RAISE(ABORT, '{message}'); END",
    )


def _changed(columns: Sequence[str]) -> str:
    return " OR ".join(f"NEW.{column} IS NOT OLD.{column}" for column in columns)


def _others(all_columns: Sequence[str], *free: str) -> list[str]:
    unknown = set(free) - set(all_columns)
    if unknown:
        raise RuntimeError(f"unknown columns {sorted(unknown)}")
    return [column for column in all_columns if column not in free]


# --- new tables -------------------------------------------------------------------------------
#
# The DDL of the Day 7 models (CREATE TABLE as SQLAlchemy emits it for SQLite), written out so the
# migration never depends on the models.

_NEW_TABLES = (
    (
        "employees",
        """CREATE TABLE employees (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    employee_number VARCHAR(20) NOT NULL,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    job_title VARCHAR(150) NOT NULL,
    department_id INTEGER NOT NULL,
    cost_centre_id INTEGER NOT NULL,
    employment_type VARCHAR(12) NOT NULL,
    pay_group VARCHAR(30) NOT NULL,
    start_date DATE NOT NULL,
    leave_date DATE,
    status VARCHAR(10) DEFAULT 'active' NOT NULL,
    line_manager_employee_id INTEGER,
    user_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_employees PRIMARY KEY (id),
    CONSTRAINT ck_employees_number_format CHECK (employee_number GLOB 'EMP-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]'),
    CONSTRAINT ck_employees_employment_values CHECK (employment_type IN ('permanent', 'fixed_term')),
    CONSTRAINT ck_employees_status_values CHECK (status IN ('active', 'leaver')),
    CONSTRAINT ck_employees_first_name_not_blank CHECK (length(trim(first_name)) > 0),
    CONSTRAINT ck_employees_last_name_not_blank CHECK (length(trim(last_name)) > 0),
    CONSTRAINT ck_employees_pay_group_not_blank CHECK (length(trim(pay_group)) > 0),
    CONSTRAINT ck_employees_leave_after_start CHECK (leave_date IS NULL OR leave_date >= start_date),
    CONSTRAINT ck_employees_leaver_has_date CHECK (status <> 'leaver' OR leave_date IS NOT NULL),
    CONSTRAINT ck_employees_not_own_manager CHECK (line_manager_employee_id IS NULL OR line_manager_employee_id <> id),
    CONSTRAINT fk_employees_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_employees_employee_number UNIQUE (employee_number),
    CONSTRAINT fk_employees_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id),
    CONSTRAINT fk_employees_cost_centre_id_cost_centres FOREIGN KEY(cost_centre_id) REFERENCES cost_centres (id),
    CONSTRAINT fk_employees_line_manager_employee_id_employees FOREIGN KEY(line_manager_employee_id) REFERENCES employees (id),
    CONSTRAINT uq_employees_user_id UNIQUE (user_id),
    CONSTRAINT fk_employees_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
)""",
    ),
    (
        "employee_salaries",
        """CREATE TABLE employee_salaries (
    id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    annual_salary_minor INTEGER NOT NULL,
    effective_from DATE NOT NULL,
    created_by_user_id INTEGER,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_employee_salaries PRIMARY KEY (id),
    CONSTRAINT uq_employee_salaries_employee_id_effective_from UNIQUE (employee_id, effective_from),
    CONSTRAINT ck_employee_salaries_salary_positive CHECK (annual_salary_minor > 0),
    CONSTRAINT fk_employee_salaries_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id),
    CONSTRAINT fk_employee_salaries_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "employee_loans",
        """CREATE TABLE employee_loans (
    id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    balance_bf_minor INTEGER NOT NULL,
    bf_date DATE NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_employee_loans PRIMARY KEY (id),
    CONSTRAINT ck_employee_loans_balance_bf_non_negative CHECK (balance_bf_minor >= 0),
    CONSTRAINT ck_employee_loans_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT fk_employee_loans_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id)
)""",
    ),
    (
        "employee_pay_elements",
        """CREATE TABLE employee_pay_elements (
    id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    kind VARCHAR(20) NOT NULL,
    name VARCHAR(100) NOT NULL,
    monthly_minor INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    employee_loan_id INTEGER,
    effective_from DATE NOT NULL,
    effective_to DATE,
    CONSTRAINT pk_employee_pay_elements PRIMARY KEY (id),
    CONSTRAINT ck_employee_pay_elements_kind_values CHECK (kind IN ('allowance', 'post_tax_deduction')),
    CONSTRAINT ck_employee_pay_elements_monthly_positive CHECK (monthly_minor > 0),
    CONSTRAINT ck_employee_pay_elements_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_employee_pay_elements_to_after_from CHECK (effective_to IS NULL OR effective_to >= effective_from),
    CONSTRAINT ck_employee_pay_elements_loan_only_on_deductions CHECK (employee_loan_id IS NULL OR kind = 'post_tax_deduction'),
    CONSTRAINT fk_employee_pay_elements_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id),
    CONSTRAINT fk_employee_pay_elements_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_employee_pay_elements_employee_loan_id_employee_loans FOREIGN KEY(employee_loan_id) REFERENCES employee_loans (id)
)""",
    ),
    (
        "employee_cost_allocations",
        """CREATE TABLE employee_cost_allocations (
    id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    cost_centre_id INTEGER NOT NULL,
    project_id INTEGER,
    share VARCHAR(6) NOT NULL,
    effective_from DATE NOT NULL,
    CONSTRAINT pk_employee_cost_allocations PRIMARY KEY (id),
    CONSTRAINT ck_employee_cost_allocations_share_format CHECK (share GLOB '[0-9]*' AND share NOT GLOB '*[^0-9.]*' AND share NOT GLOB '*.*.*' AND share GLOB '*[0-9].[0-9][0-9]' AND CAST(share AS REAL) > 0 AND CAST(share AS REAL) <= 100),
    CONSTRAINT fk_employee_cost_allocations_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id),
    CONSTRAINT fk_employee_cost_allocations_cost_centre_id_cost_centres FOREIGN KEY(cost_centre_id) REFERENCES cost_centres (id),
    CONSTRAINT fk_employee_cost_allocations_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id)
)""",
    ),
    (
        "payroll_rule_sets",
        """CREATE TABLE payroll_rule_sets (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    label VARCHAR(150) NOT NULL,
    is_illustrative BOOLEAN DEFAULT '1' NOT NULL,
    effective_from DATE NOT NULL,
    hours_divisor INTEGER NOT NULL,
    overtime_multiplier VARCHAR(10) NOT NULL,
    employee_pension_pct VARCHAR(6) NOT NULL,
    employer_pension_pct VARCHAR(6) NOT NULL,
    income_tax_pct VARCHAR(6) NOT NULL,
    income_tax_threshold_minor INTEGER NOT NULL,
    employee_nic_pct VARCHAR(6) NOT NULL,
    employee_nic_threshold_minor INTEGER NOT NULL,
    employer_nic_pct VARCHAR(6) NOT NULL,
    employer_nic_threshold_minor INTEGER NOT NULL,
    scope_warning TEXT NOT NULL,
    CONSTRAINT pk_payroll_rule_sets PRIMARY KEY (id),
    CONSTRAINT ck_payroll_rule_sets_is_illustrative_only CHECK (is_illustrative = 1),
    CONSTRAINT ck_payroll_rule_sets_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_payroll_rule_sets_label_not_blank CHECK (length(trim(label)) > 0),
    CONSTRAINT ck_payroll_rule_sets_scope_warning_not_blank CHECK (length(trim(scope_warning)) > 0),
    CONSTRAINT ck_payroll_rule_sets_hours_divisor_positive CHECK (hours_divisor > 0),
    CONSTRAINT ck_payroll_rule_sets_multiplier_format CHECK (overtime_multiplier GLOB '[0-9]*' AND overtime_multiplier NOT GLOB '*[^0-9.]*' AND overtime_multiplier NOT GLOB '*.*.*' AND overtime_multiplier NOT GLOB '*.' AND CAST(overtime_multiplier AS REAL) > 0 AND CAST(overtime_multiplier AS REAL) <= 10),
    CONSTRAINT ck_payroll_rule_sets_employee_pension_pct_format CHECK (employee_pension_pct GLOB '[0-9]*' AND employee_pension_pct NOT GLOB '*[^0-9.]*' AND employee_pension_pct NOT GLOB '*.*.*' AND employee_pension_pct NOT GLOB '*.' AND employee_pension_pct NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(employee_pension_pct AS REAL) BETWEEN 0 AND 100),
    CONSTRAINT ck_payroll_rule_sets_employer_pension_pct_format CHECK (employer_pension_pct GLOB '[0-9]*' AND employer_pension_pct NOT GLOB '*[^0-9.]*' AND employer_pension_pct NOT GLOB '*.*.*' AND employer_pension_pct NOT GLOB '*.' AND employer_pension_pct NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(employer_pension_pct AS REAL) BETWEEN 0 AND 100),
    CONSTRAINT ck_payroll_rule_sets_income_tax_pct_format CHECK (income_tax_pct GLOB '[0-9]*' AND income_tax_pct NOT GLOB '*[^0-9.]*' AND income_tax_pct NOT GLOB '*.*.*' AND income_tax_pct NOT GLOB '*.' AND income_tax_pct NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(income_tax_pct AS REAL) BETWEEN 0 AND 100),
    CONSTRAINT ck_payroll_rule_sets_employee_nic_pct_format CHECK (employee_nic_pct GLOB '[0-9]*' AND employee_nic_pct NOT GLOB '*[^0-9.]*' AND employee_nic_pct NOT GLOB '*.*.*' AND employee_nic_pct NOT GLOB '*.' AND employee_nic_pct NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(employee_nic_pct AS REAL) BETWEEN 0 AND 100),
    CONSTRAINT ck_payroll_rule_sets_employer_nic_pct_format CHECK (employer_nic_pct GLOB '[0-9]*' AND employer_nic_pct NOT GLOB '*[^0-9.]*' AND employer_nic_pct NOT GLOB '*.*.*' AND employer_nic_pct NOT GLOB '*.' AND employer_nic_pct NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(employer_nic_pct AS REAL) BETWEEN 0 AND 100),
    CONSTRAINT ck_payroll_rule_sets_income_tax_threshold_minor_non_negative CHECK (income_tax_threshold_minor >= 0),
    CONSTRAINT ck_payroll_rule_sets_employee_nic_threshold_minor_non_negative CHECK (employee_nic_threshold_minor >= 0),
    CONSTRAINT ck_payroll_rule_sets_employer_nic_threshold_minor_non_negative CHECK (employer_nic_threshold_minor >= 0),
    CONSTRAINT fk_payroll_rule_sets_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_payroll_rule_sets_code UNIQUE (code)
)""",
    ),
    (
        "payroll_runs",
        """CREATE TABLE payroll_runs (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    run_number VARCHAR(30) NOT NULL,
    pay_group VARCHAR(30) NOT NULL,
    period_id INTEGER NOT NULL,
    pay_period_start DATE NOT NULL,
    pay_period_end DATE NOT NULL,
    pay_date DATE NOT NULL,
    gl_date DATE NOT NULL,
    bank_account_id INTEGER NOT NULL,
    rule_set_id INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    employee_count INTEGER DEFAULT '0' NOT NULL,
    total_gross_minor INTEGER DEFAULT '0' NOT NULL,
    total_overtime_minor INTEGER DEFAULT '0' NOT NULL,
    total_allowances_minor INTEGER DEFAULT '0' NOT NULL,
    total_employee_deductions_minor INTEGER DEFAULT '0' NOT NULL,
    total_net_pay_minor INTEGER DEFAULT '0' NOT NULL,
    total_employer_nic_minor INTEGER DEFAULT '0' NOT NULL,
    total_employer_pension_minor INTEGER DEFAULT '0' NOT NULL,
    total_employer_cost_minor INTEGER DEFAULT '0' NOT NULL,
    journal_id INTEGER,
    net_pay_journal_id INTEGER,
    net_pay_mode VARCHAR(10),
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    calculated_at DATETIME,
    submitted_by_user_id INTEGER,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    adopted_by_user_id INTEGER,
    adopted_at DATETIME,
    paid_at DATETIME,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_payroll_runs PRIMARY KEY (id),
    CONSTRAINT ck_payroll_runs_status_values CHECK (status IN ('draft', 'calculated', 'pending_approval', 'approved', 'paid', 'rejected')),
    CONSTRAINT ck_payroll_runs_net_pay_mode_values CHECK (net_pay_mode IS NULL OR net_pay_mode IN ('posted', 'adopted')),
    CONSTRAINT ck_payroll_runs_run_number_not_blank CHECK (length(trim(run_number)) > 0),
    CONSTRAINT ck_payroll_runs_pay_group_not_blank CHECK (length(trim(pay_group)) > 0),
    CONSTRAINT ck_payroll_runs_period_end_after_start CHECK (pay_period_end >= pay_period_start),
    CONSTRAINT ck_payroll_runs_totals_non_negative CHECK (employee_count >= 0 AND total_gross_minor >= 0 AND total_overtime_minor >= 0 AND total_allowances_minor >= 0 AND total_employee_deductions_minor >= 0 AND total_net_pay_minor >= 0 AND total_employer_nic_minor >= 0 AND total_employer_pension_minor >= 0 AND total_employer_cost_minor >= 0),
    CONSTRAINT ck_payroll_runs_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_payroll_runs_approved_has_approver_and_journal CHECK (status NOT IN ('approved', 'paid') OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_payroll_runs_paid_has_net_pay_journal CHECK (status <> 'paid' OR (net_pay_journal_id IS NOT NULL AND net_pay_mode IS NOT NULL)),
    CONSTRAINT ck_payroll_runs_net_pay_mode_with_journal CHECK ((net_pay_journal_id IS NULL) = (net_pay_mode IS NULL)),
    CONSTRAINT ck_payroll_runs_adopter_only_when_adopted CHECK (adopted_by_user_id IS NULL OR net_pay_mode = 'adopted'),
    CONSTRAINT ck_payroll_runs_adopted_has_adopter CHECK (net_pay_mode IS NOT 'adopted' OR (adopted_by_user_id IS NOT NULL AND adopted_at IS NOT NULL)),
    CONSTRAINT ck_payroll_runs_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_payroll_runs_journals_differ CHECK (journal_id IS NULL OR net_pay_journal_id IS NULL OR journal_id <> net_pay_journal_id),
    CONSTRAINT fk_payroll_runs_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_payroll_runs_run_number UNIQUE (run_number),
    CONSTRAINT fk_payroll_runs_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_payroll_runs_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_payroll_runs_rule_set_id_payroll_rule_sets FOREIGN KEY(rule_set_id) REFERENCES payroll_rule_sets (id),
    CONSTRAINT uq_payroll_runs_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_payroll_runs_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id),
    CONSTRAINT uq_payroll_runs_net_pay_journal_id UNIQUE (net_pay_journal_id),
    CONSTRAINT fk_payroll_runs_net_pay_journal_id_journal_headers FOREIGN KEY(net_pay_journal_id) REFERENCES journal_headers (id),
    CONSTRAINT fk_payroll_runs_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payroll_runs_submitted_by_user_id_users FOREIGN KEY(submitted_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payroll_runs_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payroll_runs_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payroll_runs_adopted_by_user_id_users FOREIGN KEY(adopted_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "payroll_employees",
        """CREATE TABLE payroll_employees (
    id INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    overtime_hours_centi INTEGER DEFAULT '0' NOT NULL,
    CONSTRAINT pk_payroll_employees PRIMARY KEY (id),
    CONSTRAINT uq_payroll_employees_run_id_employee_id UNIQUE (run_id, employee_id),
    CONSTRAINT ck_payroll_employees_overtime_non_negative CHECK (overtime_hours_centi >= 0),
    CONSTRAINT fk_payroll_employees_run_id_payroll_runs FOREIGN KEY(run_id) REFERENCES payroll_runs (id),
    CONSTRAINT fk_payroll_employees_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id)
)""",
    ),
    (
        "payroll_components",
        """CREATE TABLE payroll_components (
    id INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    component VARCHAR(40) NOT NULL,
    amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_payroll_components PRIMARY KEY (id),
    CONSTRAINT uq_payroll_components_run_id_employee_id_component UNIQUE (run_id, employee_id, component),
    CONSTRAINT ck_payroll_components_component_format CHECK (component GLOB '[a-z]*' AND component NOT GLOB '*[^a-z_]*'),
    CONSTRAINT ck_payroll_components_amount_non_negative CHECK (amount_minor >= 0),
    CONSTRAINT fk_payroll_components_run_id_payroll_runs FOREIGN KEY(run_id) REFERENCES payroll_runs (id),
    CONSTRAINT fk_payroll_components_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id)
)""",
    ),
    (
        "payroll_cost_allocations",
        """CREATE TABLE payroll_cost_allocations (
    id INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    cost_centre_id INTEGER NOT NULL,
    project_id INTEGER,
    share VARCHAR(6) NOT NULL,
    amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_payroll_cost_allocations PRIMARY KEY (id),
    CONSTRAINT ck_payroll_cost_allocations_share_format CHECK (share GLOB '[0-9]*' AND share NOT GLOB '*[^0-9.]*' AND share NOT GLOB '*.*.*' AND share GLOB '*[0-9].[0-9][0-9]' AND CAST(share AS REAL) > 0 AND CAST(share AS REAL) <= 100),
    CONSTRAINT ck_payroll_cost_allocations_amount_non_negative CHECK (amount_minor >= 0),
    CONSTRAINT fk_payroll_cost_allocations_run_id_payroll_runs FOREIGN KEY(run_id) REFERENCES payroll_runs (id),
    CONSTRAINT fk_payroll_cost_allocations_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id),
    CONSTRAINT fk_payroll_cost_allocations_cost_centre_id_cost_centres FOREIGN KEY(cost_centre_id) REFERENCES cost_centres (id),
    CONSTRAINT fk_payroll_cost_allocations_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id)
)""",
    ),
    (
        "expense_categories",
        """CREATE TABLE expense_categories (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(100) NOT NULL,
    account_id INTEGER NOT NULL,
    policy_limit_minor INTEGER,
    per VARCHAR(5) DEFAULT 'item' NOT NULL,
    mileage_rate_minor INTEGER,
    is_illustrative BOOLEAN DEFAULT '1' NOT NULL,
    is_active BOOLEAN DEFAULT '1' NOT NULL,
    CONSTRAINT pk_expense_categories PRIMARY KEY (id),
    CONSTRAINT uq_expense_categories_company_id_code UNIQUE (company_id, code),
    CONSTRAINT ck_expense_categories_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_expense_categories_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_expense_categories_per_values CHECK (per IN ('item', 'day', 'mile')),
    CONSTRAINT ck_expense_categories_policy_limit_positive CHECK (policy_limit_minor IS NULL OR policy_limit_minor > 0),
    CONSTRAINT ck_expense_categories_mileage_rate_positive CHECK (mileage_rate_minor IS NULL OR mileage_rate_minor > 0),
    CONSTRAINT ck_expense_categories_mileage_rate_iff_per_mile CHECK ((per = 'mile') = (mileage_rate_minor IS NOT NULL)),
    CONSTRAINT fk_expense_categories_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_expense_categories_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id)
)""",
    ),
    (
        "expense_reimbursement_batches",
        """CREATE TABLE expense_reimbursement_batches (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    batch_number VARCHAR(30) NOT NULL,
    bank_account_id INTEGER NOT NULL,
    payment_date DATE NOT NULL,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    total_minor INTEGER NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    journal_id INTEGER,
    CONSTRAINT pk_expense_reimbursement_batches PRIMARY KEY (id),
    CONSTRAINT ck_expense_reimbursement_batches_batch_number_not_blank CHECK (length(trim(batch_number)) > 0),
    CONSTRAINT ck_expense_reimbursement_batches_status_values CHECK (status IN ('pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_expense_reimbursement_batches_total_positive CHECK (total_minor > 0),
    CONSTRAINT ck_expense_reimbursement_batches_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_expense_reimbursement_batches_approved_has_approver_and_journal CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_expense_reimbursement_batches_approver_only_when_approved CHECK (status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL AND journal_id IS NULL)),
    CONSTRAINT ck_expense_reimbursement_batches_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_expense_reimbursement_batches_rejector_only_when_rejected CHECK (status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)),
    CONSTRAINT fk_expense_reimbursement_batches_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_expense_reimbursement_batches_batch_number UNIQUE (batch_number),
    CONSTRAINT fk_expense_reimbursement_batches_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_expense_reimbursement_batches_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reimbursement_batches_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reimbursement_batches_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_expense_reimbursement_batches_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_expense_reimbursement_batches_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "expense_reports",
        """CREATE TABLE expense_reports (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    claim_number VARCHAR(30) NOT NULL,
    employee_id INTEGER NOT NULL,
    claimant_user_id INTEGER,
    purpose VARCHAR(300) NOT NULL,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    total_minor INTEGER DEFAULT '0' NOT NULL,
    created_by_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    submitted_by_user_id INTEGER,
    submitted_at DATETIME,
    manager_approved_by_user_id INTEGER,
    manager_approved_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    journal_id INTEGER,
    reimbursement_batch_id INTEGER,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_expense_reports PRIMARY KEY (id),
    CONSTRAINT ck_expense_reports_number_format CHECK (claim_number GLOB 'EXP-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'),
    CONSTRAINT ck_expense_reports_status_values CHECK (status IN ('draft', 'submitted', 'manager_approved', 'approved', 'rejected', 'paid')),
    CONSTRAINT ck_expense_reports_purpose_not_blank CHECK (length(trim(purpose)) > 0),
    CONSTRAINT ck_expense_reports_total_non_negative CHECK (total_minor >= 0),
    CONSTRAINT ck_expense_reports_manager_not_claimant CHECK (manager_approved_by_user_id <> claimant_user_id),
    CONSTRAINT ck_expense_reports_finance_not_claimant CHECK (approved_by_user_id <> claimant_user_id),
    CONSTRAINT ck_expense_reports_finance_not_manager CHECK (approved_by_user_id <> manager_approved_by_user_id),
    CONSTRAINT ck_expense_reports_manager_approved_has_approver CHECK (status NOT IN ('manager_approved', 'approved', 'paid') OR (manager_approved_by_user_id IS NOT NULL AND manager_approved_at IS NOT NULL)),
    CONSTRAINT ck_expense_reports_approved_has_approver_and_journal CHECK (status NOT IN ('approved', 'paid') OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_expense_reports_paid_has_batch CHECK (status <> 'paid' OR reimbursement_batch_id IS NOT NULL),
    CONSTRAINT ck_expense_reports_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT fk_expense_reports_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_expense_reports_claim_number UNIQUE (claim_number),
    CONSTRAINT fk_expense_reports_employee_id_employees FOREIGN KEY(employee_id) REFERENCES employees (id),
    CONSTRAINT fk_expense_reports_claimant_user_id_users FOREIGN KEY(claimant_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reports_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reports_submitted_by_user_id_users FOREIGN KEY(submitted_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reports_manager_approved_by_user_id_users FOREIGN KEY(manager_approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reports_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_expense_reports_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_expense_reports_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_expense_reports_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id),
    CONSTRAINT fk_expense_reports_reimbursement_batch_id_expense_reimbursement_batches FOREIGN KEY(reimbursement_batch_id) REFERENCES expense_reimbursement_batches (id)
)""",
    ),
    (
        "expense_lines",
        """CREATE TABLE expense_lines (
    id INTEGER NOT NULL,
    report_id INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    expense_date DATE NOT NULL,
    category_id INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    amount_minor INTEGER NOT NULL,
    miles_centi INTEGER,
    project_id INTEGER,
    cost_centre_id INTEGER NOT NULL,
    receipt_reference VARCHAR(100),
    over_policy BOOLEAN DEFAULT '0' NOT NULL,
    justification VARCHAR(500),
    CONSTRAINT pk_expense_lines PRIMARY KEY (id),
    CONSTRAINT uq_expense_lines_report_id_line_number UNIQUE (report_id, line_number),
    CONSTRAINT ck_expense_lines_line_number_positive CHECK (line_number > 0),
    CONSTRAINT ck_expense_lines_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_expense_lines_miles_positive CHECK (miles_centi IS NULL OR miles_centi > 0),
    CONSTRAINT ck_expense_lines_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT ck_expense_lines_over_policy_has_justification CHECK (over_policy = 0 OR (justification IS NOT NULL AND length(trim(justification)) > 0)),
    CONSTRAINT fk_expense_lines_report_id_expense_reports FOREIGN KEY(report_id) REFERENCES expense_reports (id),
    CONSTRAINT fk_expense_lines_category_id_expense_categories FOREIGN KEY(category_id) REFERENCES expense_categories (id),
    CONSTRAINT fk_expense_lines_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_expense_lines_cost_centre_id_cost_centres FOREIGN KEY(cost_centre_id) REFERENCES cost_centres (id)
)""",
    ),
    (
        "expense_approvals",
        """CREATE TABLE expense_approvals (
    id INTEGER NOT NULL,
    report_id INTEGER NOT NULL,
    stage VARCHAR(10) NOT NULL,
    decision VARCHAR(10) NOT NULL,
    decided_by_user_id INTEGER NOT NULL,
    decided_at DATETIME NOT NULL,
    reason VARCHAR(500),
    CONSTRAINT pk_expense_approvals PRIMARY KEY (id),
    CONSTRAINT ck_expense_approvals_stage_values CHECK (stage IN ('manager', 'finance')),
    CONSTRAINT ck_expense_approvals_decision_values CHECK (decision IN ('approved', 'rejected')),
    CONSTRAINT ck_expense_approvals_rejection_has_reason CHECK (decision <> 'rejected' OR (reason IS NOT NULL AND length(trim(reason)) > 0)),
    CONSTRAINT fk_expense_approvals_report_id_expense_reports FOREIGN KEY(report_id) REFERENCES expense_reports (id),
    CONSTRAINT fk_expense_approvals_decided_by_user_id_users FOREIGN KEY(decided_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "purchase_requisitions",
        """CREATE TABLE purchase_requisitions (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    requisition_number VARCHAR(30) NOT NULL,
    requested_by_user_id INTEGER NOT NULL,
    needed_by DATE,
    description VARCHAR(500),
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    total_minor INTEGER DEFAULT '0' NOT NULL,
    created_at DATETIME NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    converted_by_user_id INTEGER,
    converted_at DATETIME,
    cancelled_at DATETIME,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_purchase_requisitions PRIMARY KEY (id),
    CONSTRAINT ck_purchase_requisitions_number_format CHECK (requisition_number GLOB 'REQ-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'),
    CONSTRAINT ck_purchase_requisitions_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected', 'converted', 'cancelled')),
    CONSTRAINT ck_purchase_requisitions_total_non_negative CHECK (total_minor >= 0),
    CONSTRAINT ck_purchase_requisitions_approver_not_requester CHECK (approved_by_user_id <> requested_by_user_id),
    CONSTRAINT ck_purchase_requisitions_approved_has_approver CHECK (status NOT IN ('approved', 'converted') OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_purchase_requisitions_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_purchase_requisitions_converted_has_who CHECK (status <> 'converted' OR (converted_by_user_id IS NOT NULL AND converted_at IS NOT NULL)),
    CONSTRAINT fk_purchase_requisitions_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_purchase_requisitions_requisition_number UNIQUE (requisition_number),
    CONSTRAINT fk_purchase_requisitions_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_purchase_requisitions_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_purchase_requisitions_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_purchase_requisitions_converted_by_user_id_users FOREIGN KEY(converted_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "purchase_requisition_lines",
        """CREATE TABLE purchase_requisition_lines (
    id INTEGER NOT NULL,
    requisition_id INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    account_id INTEGER NOT NULL,
    project_id INTEGER,
    quantity_centi INTEGER NOT NULL,
    unit VARCHAR(10) NOT NULL,
    unit_price_minor INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    suggested_supplier_id INTEGER,
    CONSTRAINT pk_purchase_requisition_lines PRIMARY KEY (id),
    CONSTRAINT uq_purchase_requisition_lines_requisition_id_line_number UNIQUE (requisition_id, line_number),
    CONSTRAINT ck_purchase_requisition_lines_line_number_positive CHECK (line_number > 0),
    CONSTRAINT ck_purchase_requisition_lines_quantity_positive CHECK (quantity_centi > 0),
    CONSTRAINT ck_purchase_requisition_lines_unit_price_positive CHECK (unit_price_minor > 0),
    CONSTRAINT ck_purchase_requisition_lines_unit_values CHECK (unit IN ('tonne', 'm3', 'each', 'hour', 'day', 'lot')),
    CONSTRAINT ck_purchase_requisition_lines_amount_matches CHECK (amount_minor = (quantity_centi * unit_price_minor + 50) / 100),
    CONSTRAINT fk_purchase_requisition_lines_requisition_id_purchase_requisitions FOREIGN KEY(requisition_id) REFERENCES purchase_requisitions (id),
    CONSTRAINT fk_purchase_requisition_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_purchase_requisition_lines_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_purchase_requisition_lines_suggested_supplier_id_suppliers FOREIGN KEY(suggested_supplier_id) REFERENCES suppliers (id)
)""",
    ),
)

_NEW_INDEXES = (
    "CREATE INDEX ix_employees_company_id_pay_group ON employees (company_id, pay_group)",
    "CREATE INDEX ix_employees_company_id_status ON employees (company_id, status)",
    "CREATE INDEX ix_employees_line_manager_employee_id ON employees (line_manager_employee_id)",
    "CREATE INDEX ix_employee_salaries_employee_id ON employee_salaries (employee_id)",
    "CREATE INDEX ix_employee_loans_employee_id ON employee_loans (employee_id)",
    "CREATE INDEX ix_employee_pay_elements_employee_id ON employee_pay_elements (employee_id)",
    "CREATE INDEX ix_employee_cost_allocations_employee_id_effective_from ON employee_cost_allocations (employee_id, effective_from)",
    "CREATE INDEX ix_employee_cost_allocations_project_id ON employee_cost_allocations (project_id) WHERE project_id IS NOT NULL",
    "CREATE INDEX ix_payroll_rule_sets_company_id ON payroll_rule_sets (company_id)",
    "CREATE INDEX ix_payroll_runs_company_id_status ON payroll_runs (company_id, status)",
    "CREATE INDEX ix_payroll_runs_period_id ON payroll_runs (period_id)",
    "CREATE UNIQUE INDEX uq_payroll_runs_company_id_pay_group_period_id_live ON payroll_runs (company_id, pay_group, period_id) WHERE status <> 'rejected'",
    "CREATE INDEX ix_payroll_employees_employee_id ON payroll_employees (employee_id)",
    "CREATE INDEX ix_payroll_components_employee_id ON payroll_components (employee_id)",
    "CREATE INDEX ix_payroll_cost_allocations_employee_id ON payroll_cost_allocations (employee_id)",
    "CREATE INDEX ix_payroll_cost_allocations_run_id ON payroll_cost_allocations (run_id)",
    "CREATE INDEX ix_expense_categories_company_id ON expense_categories (company_id)",
    "CREATE INDEX ix_expense_reimbursement_batches_bank_account_id ON expense_reimbursement_batches (bank_account_id)",
    "CREATE INDEX ix_expense_reimbursement_batches_company_id_status ON expense_reimbursement_batches (company_id, status)",
    "CREATE INDEX ix_expense_reports_company_id_status ON expense_reports (company_id, status)",
    "CREATE INDEX ix_expense_reports_employee_id ON expense_reports (employee_id)",
    "CREATE INDEX ix_expense_reports_reimbursement_batch_id ON expense_reports (reimbursement_batch_id)",
    "CREATE INDEX ix_expense_lines_category_id ON expense_lines (category_id)",
    "CREATE INDEX ix_expense_lines_project_id ON expense_lines (project_id)",
    "CREATE INDEX ix_expense_approvals_report_id ON expense_approvals (report_id)",
    "CREATE INDEX ix_purchase_requisitions_company_id_status ON purchase_requisitions (company_id, status)",
    "CREATE INDEX ix_purchase_requisitions_requested_by_user_id ON purchase_requisitions (requested_by_user_id)",
    "CREATE INDEX ix_purchase_requisition_lines_project_id ON purchase_requisition_lines (project_id)",
    "CREATE UNIQUE INDEX uq_purchase_orders_requisition_id ON purchase_orders (requisition_id)",
)

# --- triggers ---------------------------------------------------------------------------------

# Every column of the tables whose frozen columns are listed below (a test pins that the lists
# cover the real columns).
RUN_COLUMNS = (
    "id",
    "company_id",
    "run_number",
    "pay_group",
    "period_id",
    "pay_period_start",
    "pay_period_end",
    "pay_date",
    "gl_date",
    "bank_account_id",
    "rule_set_id",
    "status",
    "employee_count",
    "total_gross_minor",
    "total_overtime_minor",
    "total_allowances_minor",
    "total_employee_deductions_minor",
    "total_net_pay_minor",
    "total_employer_nic_minor",
    "total_employer_pension_minor",
    "total_employer_cost_minor",
    "journal_id",
    "net_pay_journal_id",
    "net_pay_mode",
    "prepared_by_user_id",
    "prepared_at",
    "calculated_at",
    "submitted_by_user_id",
    "submitted_at",
    "approved_by_user_id",
    "approved_at",
    "rejected_by_user_id",
    "rejected_at",
    "rejection_reason",
    "adopted_by_user_id",
    "adopted_at",
    "paid_at",
    "created_at",
    "updated_at",
)
REPORT_COLUMNS = (
    "id",
    "company_id",
    "claim_number",
    "employee_id",
    "claimant_user_id",
    "purpose",
    "status",
    "total_minor",
    "created_by_user_id",
    "created_at",
    "submitted_by_user_id",
    "submitted_at",
    "manager_approved_by_user_id",
    "manager_approved_at",
    "approved_by_user_id",
    "approved_at",
    "rejected_by_user_id",
    "rejected_at",
    "rejection_reason",
    "journal_id",
    "reimbursement_batch_id",
    "updated_at",
)
REQUISITION_COLUMNS = (
    "id",
    "company_id",
    "requisition_number",
    "requested_by_user_id",
    "needed_by",
    "description",
    "status",
    "total_minor",
    "created_at",
    "submitted_at",
    "approved_by_user_id",
    "approved_at",
    "rejected_by_user_id",
    "rejected_at",
    "rejection_reason",
    "converted_by_user_id",
    "converted_at",
    "cancelled_at",
    "updated_at",
)
BATCH_COLUMNS = (
    "id",
    "company_id",
    "batch_number",
    "bank_account_id",
    "payment_date",
    "status",
    "total_minor",
    "prepared_by_user_id",
    "prepared_at",
    "approved_by_user_id",
    "approved_at",
    "rejected_by_user_id",
    "rejected_at",
    "rejection_reason",
    "journal_id",
)

_ACCOUNT_CODE = "(SELECT code FROM chart_of_accounts WHERE id = NEW.account_id)"


def _legal(rows: dict[str, tuple[str, ...]]) -> str:
    """SQL for a legal status step `OLD.status -> NEW.status` (a step to the same status is no step)."""
    return " OR ".join(
        f"(OLD.status = '{old}' AND NEW.status IN ({', '.join(repr(n) for n in new)}))"
        for old, new in rows.items()
    )


def _posted_journal(column: str, source: str, company: str = "NEW.company_id") -> str:
    return (
        f"NOT EXISTS (SELECT 1 FROM journal_headers h WHERE h.id = NEW.{column} "
        f"AND h.status = 'posted' AND h.company_id = {company} AND h.source = '{source}')"
    )


def _ledger_triggers() -> list[tuple[str, str]]:
    """The 2240 rule (see the module text): on journal lines and on ledger entries."""
    bad = (
        f"({_ACCOUNT_CODE} = '2240' AND "
        "(NEW.counterparty_type IS NOT 'employee' OR NEW.counterparty_code IS NULL)) "
        f"OR (NEW.counterparty_type = 'employee' AND {_ACCOUNT_CODE} NOT IN ('2240', '1190'))"
    )
    message = (
        "a line on account 2240 must carry an employee counterparty and code, and an employee "
        "counterparty is only allowed on accounts 2240 and 1190"
    )
    return [
        _trigger(f"trg_{table}_employee_control_{event.lower()}", event, table, bad, message)
        for table in ("journal_lines", "ledger_entries")
        for event in ("INSERT", "UPDATE")
    ]


def _workforce_triggers() -> list[tuple[str, str]]:
    triggers = []
    for event in ("INSERT", "UPDATE"):
        suffix = event.lower()
        triggers.append(
            _trigger(
                f"trg_employees_cost_centre_company_{suffix}",
                event,
                "employees",
                "NOT EXISTS (SELECT 1 FROM cost_centres c WHERE c.id = NEW.cost_centre_id "
                "AND c.company_id = NEW.company_id)",
                "the employee cost centre must belong to the employee company",
            )
        )
        triggers.append(
            _trigger(
                f"trg_employees_manager_company_{suffix}",
                event,
                "employees",
                "NEW.line_manager_employee_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
                "employees m WHERE m.id = NEW.line_manager_employee_id "
                "AND m.company_id = NEW.company_id)",
                "the line manager must be an employee of the same company",
            )
        )
    triggers.append(
        _trigger(
            "trg_employees_identity_fixed",
            "UPDATE",
            "employees",
            "NEW.company_id IS NOT OLD.company_id OR NEW.employee_number IS NOT OLD.employee_number",
            "an employee company and number cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_employees_no_delete_with_ledger",
            "DELETE",
            "employees",
            "EXISTS (SELECT 1 FROM ledger_entries e WHERE e.counterparty_type = 'employee' "
            "AND e.counterparty_code = OLD.employee_number AND e.company_id = OLD.company_id)",
            "an employee with ledger entries cannot be deleted",
        )
    )
    triggers.append(
        _trigger(
            "trg_employee_salaries_no_update",
            "UPDATE",
            "employee_salaries",
            "1",
            "salary history is insert-only: add a row with a new effective date",
        )
    )
    triggers.append(
        _trigger(
            "trg_employee_salaries_no_delete",
            "DELETE",
            "employee_salaries",
            "1",
            "salary history is insert-only: a row cannot be deleted",
        )
    )
    for event in ("INSERT", "UPDATE"):
        suffix = event.lower()
        triggers.append(
            _trigger(
                f"trg_employee_pay_elements_account_{suffix}",
                event,
                "employee_pay_elements",
                "NOT EXISTS (SELECT 1 FROM chart_of_accounts a WHERE a.id = NEW.account_id AND "
                "((NEW.kind = 'allowance' AND a.code = '6020') OR (NEW.kind = "
                "'post_tax_deduction' AND (a.code = '1190' OR a.code GLOB '2[0-9][0-9][0-9]'))))",
                "an allowance is on account 6020 and a post-tax deduction on 1190 or a 2xxx account",
            )
        )
        triggers.append(
            _trigger(
                f"trg_employee_pay_elements_loan_{suffix}",
                event,
                "employee_pay_elements",
                "NEW.employee_loan_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM employee_loans l "
                "WHERE l.id = NEW.employee_loan_id AND l.employee_id = NEW.employee_id)",
                "the loan of a pay element must be a loan of the same employee",
            )
        )
        triggers.append(
            _trigger(
                f"trg_employee_cost_allocations_dimensions_{suffix}",
                event,
                "employee_cost_allocations",
                "NOT EXISTS (SELECT 1 FROM employees e JOIN cost_centres c ON c.id = "
                "NEW.cost_centre_id AND c.company_id = e.company_id WHERE e.id = NEW.employee_id)"
                " OR (NEW.project_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM employees e "
                "JOIN projects p ON p.id = NEW.project_id AND p.company_id = e.company_id "
                "WHERE e.id = NEW.employee_id))",
                "the allocation cost centre and project must belong to the employee company",
            )
        )
        triggers.append(
            _trigger(
                f"trg_employee_cost_allocations_shares_{suffix}",
                event,
                "employee_cost_allocations",
                "(SELECT COALESCE(SUM(CAST(REPLACE(a.share, '.', '') AS INTEGER)), 0) "
                "FROM employee_cost_allocations a WHERE a.employee_id = NEW.employee_id "
                "AND a.effective_from = NEW.effective_from AND a.id IS NOT NEW.id) "
                "+ CAST(REPLACE(NEW.share, '.', '') AS INTEGER) > 10000",
                "the allocation shares of an employee and date cannot add up to more than 100.00",
            )
        )
    return triggers


def _payroll_triggers() -> list[tuple[str, str]]:
    triggers = []
    used = "EXISTS (SELECT 1 FROM payroll_runs r WHERE r.rule_set_id = OLD.id)"
    triggers.append(
        _trigger(
            "trg_payroll_rule_sets_used_no_update",
            "UPDATE",
            "payroll_rule_sets",
            used,
            "a payroll rule set used by a run cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_rule_sets_used_no_delete",
            "DELETE",
            "payroll_rule_sets",
            used,
            "a payroll rule set used by a run cannot be deleted",
        )
    )

    # --- runs
    triggers.append(
        _trigger(
            "trg_payroll_runs_insert_draft",
            "INSERT",
            "payroll_runs",
            "NEW.status <> 'draft'",
            "a payroll run can only be inserted as a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_references_company",
            "INSERT",
            "payroll_runs",
            "NOT EXISTS (SELECT 1 FROM bank_accounts b WHERE b.id = NEW.bank_account_id "
            "AND b.company_id = NEW.company_id) OR NOT EXISTS (SELECT 1 FROM payroll_rule_sets "
            "s WHERE s.id = NEW.rule_set_id AND s.company_id = NEW.company_id)",
            "the run bank account and rule set must belong to the run company",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_period_matches",
            "INSERT",
            "payroll_runs",
            "NOT EXISTS (SELECT 1 FROM financial_periods f WHERE f.id = NEW.period_id "
            "AND f.company_id = NEW.company_id AND NEW.gl_date BETWEEN f.start_date AND f.end_date)",
            "the run period must belong to the run company and contain the GL date",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_status_steps",
            "UPDATE",
            "payroll_runs",
            "NEW.status <> OLD.status AND NOT ("
            + _legal(
                {
                    "draft": ("calculated",),
                    "calculated": ("draft", "pending_approval"),
                    "pending_approval": ("approved", "rejected"),
                    "approved": ("paid",),
                    "rejected": ("draft",),
                }
            )
            + ")",
            "illegal payroll run status step",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_paid_frozen",
            "UPDATE",
            "payroll_runs",
            "OLD.status = 'paid'",
            "a paid payroll run cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_approved_frozen",
            "UPDATE",
            "payroll_runs",
            "OLD.status = 'approved' AND ("
            + _changed(
                _others(
                    RUN_COLUMNS,
                    "status",
                    "net_pay_journal_id",
                    "net_pay_mode",
                    "adopted_by_user_id",
                    "adopted_at",
                    "paid_at",
                    "updated_at",
                )
            )
            + ")",
            "an approved payroll run can only take its net pay link and become paid",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_pending_frozen",
            "UPDATE",
            "payroll_runs",
            "OLD.status = 'pending_approval' AND ("
            + _changed(
                _others(
                    RUN_COLUMNS,
                    "status",
                    "journal_id",
                    "approved_by_user_id",
                    "approved_at",
                    "rejected_by_user_id",
                    "rejected_at",
                    "rejection_reason",
                    "updated_at",
                )
            )
            + ")",
            "a payroll run pending approval can only be approved or rejected",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_approved_needs_journal",
            "UPDATE",
            "payroll_runs",
            "NEW.status IN ('approved', 'paid') AND " + _posted_journal("journal_id", "payroll"),
            "an approved payroll run needs its posted payroll journal of the same company",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_net_pay_journal",
            "UPDATE",
            "payroll_runs",
            "NEW.net_pay_journal_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM journal_headers h "
            "WHERE h.id = NEW.net_pay_journal_id AND h.status = 'posted' "
            "AND h.company_id = NEW.company_id "
            "AND (NEW.net_pay_mode <> 'posted' OR h.source = 'payroll'))",
            "the net pay journal must be posted in the run company (source payroll when posted)",
        )
    )
    triggers.append(
        _trigger(
            "trg_payroll_runs_no_delete",
            "DELETE",
            "payroll_runs",
            "OLD.status NOT IN ('draft', 'calculated', 'rejected')",
            "only a draft, calculated or rejected payroll run can be deleted",
        )
    )

    # --- inputs, payslip lines and memo allocation: open while the run is draft / calculated
    open_run = (
        "(SELECT status FROM payroll_runs WHERE id = {row}.run_id) NOT IN ('draft', 'calculated')"
    )
    for table, noun in (
        ("payroll_employees", "run inputs"),
        ("payroll_components", "payslip components"),
        ("payroll_cost_allocations", "run cost allocations"),
    ):
        triggers.append(
            _trigger(
                f"trg_{table}_insert_while_open",
                "INSERT",
                table,
                open_run.format(row="NEW"),
                f"{noun} can only be added while the run is draft or calculated",
            )
        )
        triggers.append(
            _trigger(
                f"trg_{table}_update_while_open",
                "UPDATE",
                table,
                f"{open_run.format(row='OLD')} OR {open_run.format(row='NEW')}",
                f"{noun} can only be changed while the run is draft or calculated",
            )
        )
        triggers.append(
            _trigger(
                f"trg_{table}_delete_while_open",
                "DELETE",
                table,
                open_run.format(row="OLD"),
                f"{noun} can only be deleted while the run is draft or calculated",
            )
        )
    triggers.append(
        _trigger(
            "trg_payroll_employees_member_matches_run",
            "INSERT",
            "payroll_employees",
            "NOT EXISTS (SELECT 1 FROM payroll_runs r JOIN employees e ON e.company_id = "
            "r.company_id AND e.pay_group = r.pay_group WHERE r.id = NEW.run_id "
            "AND e.id = NEW.employee_id)",
            "a run employee must belong to the run company and pay group",
        )
    )
    for table in ("payroll_components", "payroll_cost_allocations"):
        triggers.append(
            _trigger(
                f"trg_{table}_employee_in_run",
                "INSERT",
                table,
                "NOT EXISTS (SELECT 1 FROM payroll_employees m WHERE m.run_id = NEW.run_id "
                "AND m.employee_id = NEW.employee_id)",
                "the employee must be a member of the run",
            )
        )
    return triggers


def _expense_triggers() -> list[tuple[str, str]]:
    triggers = []
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_expense_categories_account_{event.lower()}",
                event,
                "expense_categories",
                "NOT EXISTS (SELECT 1 FROM chart_of_accounts a WHERE a.id = NEW.account_id "
                "AND a.account_type IN ('expense', 'cost_of_sales'))",
                "an expense category must map to an expense account",
            )
        )

    # --- claims
    triggers.append(
        _trigger(
            "trg_expense_reports_insert_draft",
            "INSERT",
            "expense_reports",
            "NEW.status <> 'draft'",
            "an expense claim can only be inserted as a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_claimant_matches_employee",
            "INSERT",
            "expense_reports",
            "NOT EXISTS (SELECT 1 FROM employees e WHERE e.id = NEW.employee_id "
            "AND e.company_id = NEW.company_id AND e.user_id IS NEW.claimant_user_id)",
            "the claimant must be the claim employee, of the claim company, with that linked user",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_identity_fixed",
            "UPDATE",
            "expense_reports",
            _changed(
                (
                    "company_id",
                    "claim_number",
                    "employee_id",
                    "claimant_user_id",
                    "created_by_user_id",
                    "created_at",
                )
            ),
            "the company, number, employee and creator of a claim cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_status_steps",
            "UPDATE",
            "expense_reports",
            "NEW.status <> OLD.status AND NOT ("
            + _legal(
                {
                    "draft": ("submitted",),
                    "submitted": ("manager_approved", "rejected"),
                    "manager_approved": ("approved", "rejected"),
                    "approved": ("paid",),
                    "rejected": ("draft",),
                }
            )
            + ")",
            "illegal expense claim status step",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_paid_frozen",
            "UPDATE",
            "expense_reports",
            "OLD.status = 'paid'",
            "a paid expense claim cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_approved_frozen",
            "UPDATE",
            "expense_reports",
            "OLD.status = 'approved' AND ("
            + _changed(_others(REPORT_COLUMNS, "status", "reimbursement_batch_id", "updated_at"))
            + ")",
            "an approved expense claim can only be attached to a batch and become paid",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_submitted_frozen",
            "UPDATE",
            "expense_reports",
            "OLD.status IN ('submitted', 'manager_approved') AND ("
            + _changed(
                _others(
                    REPORT_COLUMNS,
                    "status",
                    "manager_approved_by_user_id",
                    "manager_approved_at",
                    "approved_by_user_id",
                    "approved_at",
                    "rejected_by_user_id",
                    "rejected_at",
                    "rejection_reason",
                    "journal_id",
                    "updated_at",
                )
            )
            + ")",
            "a submitted expense claim can only be approved or rejected",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_total_matches_lines",
            "UPDATE",
            "expense_reports",
            "OLD.status = 'draft' AND NEW.status = 'submitted' AND ((SELECT COUNT(*) FROM "
            "expense_lines WHERE report_id = NEW.id) = 0 OR (SELECT SUM(amount_minor) FROM "
            "expense_lines WHERE report_id = NEW.id) <> NEW.total_minor)",
            "a submitted claim needs lines that add up to its total",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_approved_needs_journal",
            "UPDATE",
            "expense_reports",
            "NEW.status IN ('approved', 'paid') AND "
            + _posted_journal("journal_id", "expense_claim"),
            "an approved expense claim needs its posted expense_claim journal of the same company",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_batch_company",
            "UPDATE",
            "expense_reports",
            "NEW.reimbursement_batch_id IS NOT NULL AND (NEW.status NOT IN ('approved', 'paid') "
            "OR NOT EXISTS (SELECT 1 FROM expense_reimbursement_batches b WHERE b.id = "
            "NEW.reimbursement_batch_id AND b.company_id = NEW.company_id))",
            "an approved claim can only join a reimbursement batch of its company",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_paid_needs_approved_batch",
            "UPDATE",
            "expense_reports",
            "NEW.status = 'paid' AND NOT EXISTS (SELECT 1 FROM expense_reimbursement_batches b "
            "WHERE b.id = NEW.reimbursement_batch_id AND b.status = 'approved')",
            "a claim is paid only with its approved reimbursement batch",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reports_no_delete",
            "DELETE",
            "expense_reports",
            "OLD.status NOT IN ('draft', 'rejected')",
            "only a draft or rejected expense claim can be deleted",
        )
    )

    # --- lines: only while the claim is a draft; dimensions of the claim company
    parent = "(SELECT status FROM expense_reports WHERE id = {row}.report_id) IS NOT 'draft'"
    triggers.append(
        _trigger(
            "trg_expense_lines_insert_while_draft",
            "INSERT",
            "expense_lines",
            parent.format(row="NEW"),
            "expense lines can only be added while the claim is a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_lines_update_while_draft",
            "UPDATE",
            "expense_lines",
            f"{parent.format(row='OLD')} OR {parent.format(row='NEW')}",
            "expense lines can only be changed while the claim is a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_lines_delete_while_draft",
            "DELETE",
            "expense_lines",
            parent.format(row="OLD"),
            "expense lines can only be deleted while the claim is a draft",
        )
    )
    company = "(SELECT company_id FROM expense_reports WHERE id = NEW.report_id)"
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_expense_lines_dimensions_{event.lower()}",
                event,
                "expense_lines",
                f"NOT EXISTS (SELECT 1 FROM cost_centres c WHERE c.id = NEW.cost_centre_id "
                f"AND c.company_id = {company}) OR NOT EXISTS (SELECT 1 FROM expense_categories "
                f"k WHERE k.id = NEW.category_id AND k.company_id = {company}) "
                f"OR (NEW.project_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM projects p "
                f"WHERE p.id = NEW.project_id AND p.company_id = {company}))",
                "the line cost centre, category and project must belong to the claim company",
            )
        )

    # --- decisions: insert-only; the claimant never decides, finance is not the manager approver
    triggers.append(
        _trigger(
            "trg_expense_approvals_no_update",
            "UPDATE",
            "expense_approvals",
            "1",
            "an expense approval record cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_approvals_no_delete",
            "DELETE",
            "expense_approvals",
            "1",
            "an expense approval record cannot be deleted",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_approvals_not_claimant",
            "INSERT",
            "expense_approvals",
            "NEW.decided_by_user_id IS (SELECT claimant_user_id FROM expense_reports "
            "WHERE id = NEW.report_id)",
            "the claimant cannot decide their own claim",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_approvals_finance_not_manager",
            "INSERT",
            "expense_approvals",
            "NEW.stage = 'finance' AND EXISTS (SELECT 1 FROM expense_approvals a "
            "WHERE a.report_id = NEW.report_id AND a.stage = 'manager' "
            "AND a.decision = 'approved' AND a.decided_by_user_id = NEW.decided_by_user_id)",
            "the finance approver cannot be the manager approver of the same claim",
        )
    )

    # --- reimbursement batches
    triggers.append(
        _trigger(
            "trg_expense_reimbursement_batches_insert_pending",
            "INSERT",
            "expense_reimbursement_batches",
            "NEW.status <> 'pending_approval'",
            "a reimbursement batch can only be inserted as pending_approval",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reimbursement_batches_decided_no_update",
            "UPDATE",
            "expense_reimbursement_batches",
            "OLD.status <> 'pending_approval'",
            "an approved or rejected reimbursement batch cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reimbursement_batches_decided_no_delete",
            "DELETE",
            "expense_reimbursement_batches",
            "OLD.status <> 'pending_approval'",
            "an approved or rejected reimbursement batch cannot be deleted",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reimbursement_batches_bank_company",
            "INSERT",
            "expense_reimbursement_batches",
            "NOT EXISTS (SELECT 1 FROM bank_accounts b WHERE b.id = NEW.bank_account_id "
            "AND b.company_id = NEW.company_id)",
            "the batch bank account must belong to the batch company",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reimbursement_batches_total_matches_claims",
            "UPDATE",
            "expense_reimbursement_batches",
            "OLD.status = 'pending_approval' AND NEW.status = 'approved' AND "
            "(SELECT COALESCE(SUM(total_minor), 0) FROM expense_reports "
            "WHERE reimbursement_batch_id = NEW.id) <> NEW.total_minor",
            "the batch total must equal the sum of its claims when it is approved",
        )
    )
    triggers.append(
        _trigger(
            "trg_expense_reimbursement_batches_approved_needs_journal",
            "UPDATE",
            "expense_reimbursement_batches",
            "NEW.status = 'approved' AND " + _posted_journal("journal_id", "expense_reimbursement"),
            "an approved batch needs its posted expense_reimbursement journal of the same company",
        )
    )
    return triggers


def _requisition_triggers() -> list[tuple[str, str]]:
    triggers = []
    triggers.append(
        _trigger(
            "trg_purchase_requisitions_insert_draft",
            "INSERT",
            "purchase_requisitions",
            "NEW.status <> 'draft'",
            "a requisition can only be inserted as a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisitions_status_steps",
            "UPDATE",
            "purchase_requisitions",
            "NEW.status <> OLD.status AND NOT ("
            + _legal(
                {
                    "draft": ("pending_approval", "cancelled"),
                    "pending_approval": ("approved", "rejected", "cancelled"),
                    "approved": ("converted",),
                }
            )
            + ")",
            "illegal requisition status step",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisitions_decided_frozen",
            "UPDATE",
            "purchase_requisitions",
            "OLD.status IN ('rejected', 'converted', 'cancelled') OR (OLD.status = 'approved' AND ("
            + _changed(
                _others(
                    REQUISITION_COLUMNS,
                    "status",
                    "converted_by_user_id",
                    "converted_at",
                    "updated_at",
                )
            )
            + "))",
            "an approved, converted, rejected or cancelled requisition cannot be changed",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisitions_pending_frozen",
            "UPDATE",
            "purchase_requisitions",
            "OLD.status = 'pending_approval' AND ("
            + _changed(
                _others(
                    REQUISITION_COLUMNS,
                    "status",
                    "approved_by_user_id",
                    "approved_at",
                    "rejected_by_user_id",
                    "rejected_at",
                    "rejection_reason",
                    "cancelled_at",
                    "updated_at",
                )
            )
            + ")",
            "a requisition pending approval can only be approved, rejected or cancelled",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisitions_total_matches_lines",
            "UPDATE",
            "purchase_requisitions",
            "OLD.status = 'draft' AND NEW.status = 'pending_approval' AND "
            "((SELECT COUNT(*) FROM purchase_requisition_lines WHERE requisition_id = NEW.id) = 0 "
            "OR (SELECT SUM(amount_minor) FROM purchase_requisition_lines "
            "WHERE requisition_id = NEW.id) <> NEW.total_minor)",
            "a submitted requisition needs lines that add up to its total",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisitions_no_delete",
            "DELETE",
            "purchase_requisitions",
            "OLD.status NOT IN ('draft', 'cancelled')",
            "only a draft or cancelled requisition can be deleted",
        )
    )
    parent = (
        "(SELECT status FROM purchase_requisitions WHERE id = {row}.requisition_id) IS NOT 'draft'"
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisition_lines_insert_while_draft",
            "INSERT",
            "purchase_requisition_lines",
            parent.format(row="NEW"),
            "requisition lines can only be added while the requisition is a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisition_lines_update_while_draft",
            "UPDATE",
            "purchase_requisition_lines",
            f"{parent.format(row='OLD')} OR {parent.format(row='NEW')}",
            "requisition lines can only be changed while the requisition is a draft",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_requisition_lines_delete_while_draft",
            "DELETE",
            "purchase_requisition_lines",
            parent.format(row="OLD"),
            "requisition lines can only be deleted while the requisition is a draft",
        )
    )
    company = "(SELECT company_id FROM purchase_requisitions WHERE id = NEW.requisition_id)"
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_purchase_requisition_lines_dimensions_{event.lower()}",
                event,
                "purchase_requisition_lines",
                f"(NEW.project_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM projects p "
                f"WHERE p.id = NEW.project_id AND p.company_id = {company})) "
                f"OR (NEW.suggested_supplier_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
                f"suppliers s WHERE s.id = NEW.suggested_supplier_id AND s.company_id = {company}))",
                "the line project and suggested supplier must belong to the requisition company",
            )
        )
    # purchase_orders.requisition_id: an approved or converted requisition of the PO's company,
    # set when the PO is created and never changed.
    triggers.append(
        _trigger(
            "trg_purchase_orders_requisition_insert",
            "INSERT",
            "purchase_orders",
            "NEW.requisition_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM purchase_requisitions "
            "r WHERE r.id = NEW.requisition_id AND r.company_id = NEW.company_id "
            "AND r.status IN ('approved', 'converted'))",
            "a purchase order can only come from an approved requisition of its company",
        )
    )
    triggers.append(
        _trigger(
            "trg_purchase_orders_requisition_fixed",
            "UPDATE",
            "purchase_orders",
            "NEW.requisition_id IS NOT OLD.requisition_id",
            "the requisition of a purchase order cannot be changed",
        )
    )
    return triggers


def _new_triggers() -> tuple[tuple[str, str], ...]:
    return tuple(
        _ledger_triggers()
        + _workforce_triggers()
        + _payroll_triggers()
        + _expense_triggers()
        + _requisition_triggers()
    )


def _new_trigger_names() -> tuple[str, ...]:
    return tuple(name for name, _ in _new_triggers())


# --- upgrade / downgrade ----------------------------------------------------------------------


def upgrade() -> None:
    _begin_atomic()
    _rebuild("journal_headers", edit_table=_journal_headers_up)
    _rebuild("journal_lines", edit_table=_counterparty_up)
    _rebuild("ledger_entries", edit_table=_counterparty_up)
    _sql(f"ALTER TABLE purchase_orders ADD COLUMN {_PO_COLUMN}")
    for _name, statement in _NEW_TABLES:
        _sql(statement)
    for statement in _NEW_INDEXES:
        _sql(statement)
    for _name, statement in _new_triggers():
        _sql(statement)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 7 data."""
    connection = op.get_bind()
    held = {
        table: count
        for table in _NEW_TABLE_NAMES
        if (count := connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar())
    }
    journals = connection.execute(
        sa.text(f"SELECT count(*) FROM journal_headers WHERE source IN ({NEW_SOURCES})")
    ).scalar()
    employee_lines = connection.execute(
        sa.text(
            "SELECT (SELECT count(*) FROM journal_lines WHERE counterparty_type = 'employee') "
            "+ (SELECT count(*) FROM ledger_entries WHERE counterparty_type = 'employee')"
        )
    ).scalar()
    purchase_orders = connection.execute(
        sa.text("SELECT count(*) FROM purchase_orders WHERE requisition_id IS NOT NULL")
    ).scalar()
    if held or journals or employee_lines or purchase_orders:
        listing = ", ".join(f"{table}: {count}" for table, count in held.items())
        raise RuntimeError(
            "Cannot downgrade 0007_day7_workforce_finance to 0006_day6_project_finance: "
            f"the database holds Day 7 data ({listing or 'no Day 7 table rows'}; "
            f"{journals} payroll / expense journal(s); {employee_lines} journal line(s) or ledger "
            f"entr(ies) with an employee counterparty; {purchase_orders} purchase order(s) from a "
            "requisition). Downgrading would destroy it. Restore a Day 6 backup instead."
        )


def downgrade() -> None:
    _check_downgrade_allowed()
    _begin_atomic()
    ledger_triggers = tuple(name for name, _ in _ledger_triggers())
    for name in _new_trigger_names():
        _sql(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_NEW_TABLE_NAMES):
        _sql(f"DROP TABLE {table}")
    _rebuild("purchase_orders", edit_table=_without_po_column, drop_indexes=(_PO_INDEX,))
    _rebuild("ledger_entries", edit_table=_counterparty_down, drop_triggers=ledger_triggers)
    _rebuild("journal_lines", edit_table=_counterparty_down, drop_triggers=ledger_triggers)
    _rebuild("journal_headers", edit_table=_journal_headers_down)
