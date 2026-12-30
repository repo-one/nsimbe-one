"""Day 9: audit, controls and period close schema (control register and tests, evidence, close
attempts and sign-offs, approval matrix, SoD rules, compliance calendar, audit findings, backup
history) and the DB-level protection of the ledger and the audit trail.

Revision ID: 0009_day9_audit_controls_close
Revises: 0008_day8_reporting_fpa

UPGRADE (one transaction, as 0003-0008)
  new tables  attachments, control_register, period_close_attempts, control_tests,
              control_signoffs, control_evidence, period_close_signoffs, approval_matrix,
              sod_rules, compliance_obligations, compliance_calendar, audit_findings,
              audit_actions, audit_evidence, backup_history, with their CHECKs, UNIQUEs and
              indexes, and these triggers (plan D7 and the table notes):
    - ledger_entries: an INSERT is refused ("period is not open") when the entry's financial
      period is not `open`, except for a journal whose source is `opening_balance` (Day 4's
      take-on waiver into the last closed period). Nothing is added on `financial_periods`
      status transitions (plan D7: the engine and API enforce and audit them);
    - insert-only (UPDATE and DELETE refused): audit_logs (an existing Day 1 table),
      period_close_attempts, period_close_signoffs, attachments, control_signoffs,
      audit_evidence, and the `automated` rows of control_tests;
    - control_tests (manual): inserted as draft; status steps draft -> submitted -> signed_off /
      returned, returned -> submitted; identity columns fixed; content frozen while submitted;
      a signed_off row is frozen; only a draft is deleted; signed_off / returned need a
      control_signoffs row of that decision made after the submission;
    - control_signoffs: the signer differs from the tester, and the test must be a manual one in
      status submitted;
    - control_evidence: only on a manual test that is a draft or returned, never updated, deleted
      only while draft or returned; the attachment belongs to the control's company;
    - period_close_attempts: the period belongs to the company and attempt numbers are gapless
      per period; period_close_signoffs: period and passed attempt belong to the company and
      period, and a reopener differs from the user who last closed the period (plan D8);
    - approval_matrix: the bands of one (company, document type) do not overlap (both ends of a
      band are inclusive; a NULL maximum is open-ended);
    - compliance_calendar: the obligation and attachment belong to the row's company; completed
      rows are frozen and are not deleted;
    - audit_findings: inserted open; status steps open -> responded -> remediated -> closed;
      responded needs an action, remediated needs every action done; a closed row is frozen;
      only an open finding is deleted; links to a control, test or close attempt stay in the
      finding's company; identity columns fixed;
    - audit_actions: inserted open, only while the finding is open or responded, a done action
      is frozen, only an open action is deleted; audit_evidence: the finding is not closed, the
      action belongs to the finding, the attachment belongs to the company;
    - backup_history: identity columns (file_name, size_bytes, sha256, alembic_revision,
      table_counts, ledger_fingerprint, created_by, created_at) are frozen, the verify columns
      change only once and only from `not_verified`, and a row is never deleted.
  Segregation of duties is also a CHECK where one table can express it (a finding's closer
  differs from its owner). NOT BUILT (plan D13): period_close_tasks, approval_requests,
  document_register. No ledger table is rebuilt, no journal source is added and no chart account
  is created. Added beyond the plan's column list (stated): created_at on control_register,
  approval_matrix, sod_rules and compliance_obligations; UNIQUE(file_name) and UNIQUE(code) /
  (permission_a, permission_b) where named; the extra CHECKs and triggers above.

DOWNGRADE to 0008
  Refuses (RuntimeError, nothing changed) when any Day 9 activity row exists (attachments, close
  attempts and sign-offs, control tests/sign-offs/evidence, findings/actions/evidence, backup
  history, or a completed compliance_calendar row). Seed-owned configuration (control_register,
  approval_matrix, sod_rules, compliance_obligations, open calendar rows) is dropped. Otherwise the Day 9
  triggers (including those on ledger_entries and audit_logs) and tables (and with them their
  indexes) are dropped, so the 0008 schema is restored exactly (compare sqlite_master).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_day9_audit_controls_close"
down_revision: str | None = "0008_day8_reporting_fpa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Creation order; the downgrade drops them in reverse (children first).
_NEW_TABLE_NAMES = (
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
# The DDL of the Day 9 models (CREATE TABLE as SQLAlchemy emits it for SQLite), written out so the
# migration never depends on the models.

_NEW_TABLES = (
    (
        "attachments",
        """CREATE TABLE attachments (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    filename VARCHAR(255) NOT NULL,
    content_type VARCHAR(100) NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    storage_key VARCHAR(200) NOT NULL,
    uploaded_by INTEGER NOT NULL,
    uploaded_at DATETIME NOT NULL,
    CONSTRAINT pk_attachments PRIMARY KEY (id),
    CONSTRAINT ck_attachments_filename_not_blank CHECK (length(trim(filename)) > 0),
    CONSTRAINT ck_attachments_content_type_not_blank CHECK (length(trim(content_type)) > 0),
    CONSTRAINT ck_attachments_storage_key_not_blank CHECK (length(trim(storage_key)) > 0),
    CONSTRAINT ck_attachments_size_range CHECK (size_bytes BETWEEN 1 AND 2097152),
    CONSTRAINT ck_attachments_sha256_hex CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT fk_attachments_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_attachments_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id)
)""",
    ),
    (
        "control_register",
        """CREATE TABLE control_register (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(20) NOT NULL,
    name VARCHAR(200) NOT NULL,
    pass_condition TEXT NOT NULL,
    description TEXT,
    control_type VARCHAR(10) NOT NULL,
    category VARCHAR(10) NOT NULL,
    evaluator VARCHAR(40),
    parameters TEXT DEFAULT '{}' NOT NULL,
    owner_role_code VARCHAR(30) NOT NULL,
    due_working_day INTEGER,
    frequency VARCHAR(20) NOT NULL,
    risk VARCHAR(500) NOT NULL,
    sort_order INTEGER NOT NULL,
    is_active BOOLEAN DEFAULT '1' NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_control_register PRIMARY KEY (id),
    CONSTRAINT uq_control_register_company_id_code UNIQUE (company_id, code),
    CONSTRAINT ck_control_register_control_type_values CHECK (control_type IN ('automated', 'manual')),
    CONSTRAINT ck_control_register_category_values CHECK (category IN ('close', 'key')),
    CONSTRAINT ck_control_register_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_control_register_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_control_register_pass_condition_not_blank CHECK (length(trim(pass_condition)) > 0),
    CONSTRAINT ck_control_register_owner_role_code_not_blank CHECK (length(trim(owner_role_code)) > 0),
    CONSTRAINT ck_control_register_frequency_not_blank CHECK (length(trim(frequency)) > 0),
    CONSTRAINT ck_control_register_risk_not_blank CHECK (length(trim(risk)) > 0),
    CONSTRAINT ck_control_register_automated_iff_evaluator CHECK ((control_type = 'automated') = (evaluator IS NOT NULL)),
    CONSTRAINT ck_control_register_evaluator_not_blank CHECK (evaluator IS NULL OR length(trim(evaluator)) > 0),
    CONSTRAINT ck_control_register_parameters_json CHECK (CASE WHEN json_valid(parameters) THEN json_type(parameters) = 'object' ELSE 0 END),
    CONSTRAINT ck_control_register_due_working_day_range CHECK (due_working_day IS NULL OR due_working_day BETWEEN 1 AND 31),
    CONSTRAINT fk_control_register_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
)""",
    ),
    (
        "period_close_attempts",
        """CREATE TABLE period_close_attempts (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    attempt_number INTEGER NOT NULL,
    result VARCHAR(10) NOT NULL,
    failing_controls TEXT NOT NULL,
    attempted_by INTEGER NOT NULL,
    attempted_at DATETIME NOT NULL,
    CONSTRAINT pk_period_close_attempts PRIMARY KEY (id),
    CONSTRAINT uq_period_close_attempts_period_id_attempt_number UNIQUE (period_id, attempt_number),
    CONSTRAINT ck_period_close_attempts_result_values CHECK (result IN ('blocked', 'passed')),
    CONSTRAINT ck_period_close_attempts_attempt_number_positive CHECK (attempt_number >= 1),
    CONSTRAINT ck_period_close_attempts_failing_controls_json CHECK (CASE WHEN json_valid(failing_controls) THEN json_type(failing_controls) = 'array' ELSE 0 END),
    CONSTRAINT ck_period_close_attempts_result_matches_failing CHECK (CASE WHEN json_valid(failing_controls) THEN CASE WHEN json_type(failing_controls) = 'array' THEN (result = 'passed') = (json_array_length(failing_controls) = 0) ELSE 0 END ELSE 0 END),
    CONSTRAINT fk_period_close_attempts_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_period_close_attempts_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_period_close_attempts_attempted_by_users FOREIGN KEY(attempted_by) REFERENCES users (id)
)""",
    ),
    (
        "control_tests",
        """CREATE TABLE control_tests (
    id INTEGER NOT NULL,
    control_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    close_attempt_id INTEGER,
    kind VARCHAR(10) NOT NULL,
    result VARCHAR(10) NOT NULL,
    measured TEXT,
    sample_description TEXT,
    steps TEXT,
    status VARCHAR(10) NOT NULL,
    tested_by INTEGER NOT NULL,
    tested_at DATETIME NOT NULL,
    submitted_at DATETIME,
    CONSTRAINT pk_control_tests PRIMARY KEY (id),
    CONSTRAINT ck_control_tests_kind_values CHECK (kind IN ('automated', 'manual')),
    CONSTRAINT ck_control_tests_result_values CHECK (result IN ('pass', 'fail', 'effective', 'deficient')),
    CONSTRAINT ck_control_tests_status_values CHECK (status IN ('recorded', 'draft', 'submitted', 'signed_off', 'returned')),
    CONSTRAINT ck_control_tests_kind_matches_result CHECK ((kind = 'automated' AND result IN ('pass', 'fail')) OR (kind = 'manual' AND result IN ('effective', 'deficient'))),
    CONSTRAINT ck_control_tests_kind_matches_status CHECK ((kind = 'automated' AND status = 'recorded') OR (kind = 'manual' AND status IN ('draft', 'submitted', 'signed_off', 'returned'))),
    CONSTRAINT ck_control_tests_measured_json CHECK (measured IS NULL OR json_valid(measured)),
    CONSTRAINT ck_control_tests_automated_has_measured CHECK (kind <> 'automated' OR measured IS NOT NULL),
    CONSTRAINT ck_control_tests_manual_has_no_attempt CHECK (kind = 'automated' OR close_attempt_id IS NULL),
    CONSTRAINT ck_control_tests_submitted_has_time CHECK (status NOT IN ('submitted', 'signed_off') OR submitted_at IS NOT NULL),
    CONSTRAINT ck_control_tests_submitted_has_sample_and_steps CHECK (status NOT IN ('submitted', 'signed_off') OR (sample_description IS NOT NULL AND length(trim(sample_description)) > 0 AND steps IS NOT NULL AND length(trim(steps)) > 0)),
    CONSTRAINT fk_control_tests_control_id_control_register FOREIGN KEY(control_id) REFERENCES control_register (id),
    CONSTRAINT fk_control_tests_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_control_tests_close_attempt_id_period_close_attempts FOREIGN KEY(close_attempt_id) REFERENCES period_close_attempts (id),
    CONSTRAINT fk_control_tests_tested_by_users FOREIGN KEY(tested_by) REFERENCES users (id)
)""",
    ),
    (
        "control_signoffs",
        """CREATE TABLE control_signoffs (
    id INTEGER NOT NULL,
    control_test_id INTEGER NOT NULL,
    decision VARCHAR(10) NOT NULL,
    comment TEXT,
    signed_by INTEGER NOT NULL,
    signed_at DATETIME NOT NULL,
    CONSTRAINT pk_control_signoffs PRIMARY KEY (id),
    CONSTRAINT ck_control_signoffs_decision_values CHECK (decision IN ('accepted', 'returned')),
    CONSTRAINT ck_control_signoffs_returned_has_comment CHECK (decision <> 'returned' OR (comment IS NOT NULL AND length(trim(comment)) > 0)),
    CONSTRAINT fk_control_signoffs_control_test_id_control_tests FOREIGN KEY(control_test_id) REFERENCES control_tests (id),
    CONSTRAINT fk_control_signoffs_signed_by_users FOREIGN KEY(signed_by) REFERENCES users (id)
)""",
    ),
    (
        "control_evidence",
        """CREATE TABLE control_evidence (
    id INTEGER NOT NULL,
    control_test_id INTEGER NOT NULL,
    attachment_id INTEGER,
    description TEXT NOT NULL,
    added_by INTEGER NOT NULL,
    added_at DATETIME NOT NULL,
    CONSTRAINT pk_control_evidence PRIMARY KEY (id),
    CONSTRAINT ck_control_evidence_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT fk_control_evidence_control_test_id_control_tests FOREIGN KEY(control_test_id) REFERENCES control_tests (id),
    CONSTRAINT fk_control_evidence_attachment_id_attachments FOREIGN KEY(attachment_id) REFERENCES attachments (id),
    CONSTRAINT fk_control_evidence_added_by_users FOREIGN KEY(added_by) REFERENCES users (id)
)""",
    ),
    (
        "period_close_signoffs",
        """CREATE TABLE period_close_signoffs (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    action VARCHAR(10) NOT NULL,
    close_attempt_id INTEGER,
    reason TEXT,
    by_user_id INTEGER NOT NULL,
    at DATETIME NOT NULL,
    CONSTRAINT pk_period_close_signoffs PRIMARY KEY (id),
    CONSTRAINT ck_period_close_signoffs_action_values CHECK (action IN ('closed', 'reopened')),
    CONSTRAINT ck_period_close_signoffs_closed_has_attempt CHECK (action <> 'closed' OR close_attempt_id IS NOT NULL),
    CONSTRAINT ck_period_close_signoffs_reopened_has_reason CHECK (action <> 'reopened' OR (reason IS NOT NULL AND length(trim(reason)) > 0)),
    CONSTRAINT fk_period_close_signoffs_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_period_close_signoffs_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_period_close_signoffs_close_attempt_id_period_close_attempts FOREIGN KEY(close_attempt_id) REFERENCES period_close_attempts (id),
    CONSTRAINT fk_period_close_signoffs_by_user_id_users FOREIGN KEY(by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "approval_matrix",
        """CREATE TABLE approval_matrix (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    document_type VARCHAR(40) NOT NULL,
    min_amount_minor INTEGER NOT NULL,
    max_amount_minor INTEGER,
    approver_roles TEXT NOT NULL,
    note VARCHAR(500) NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_approval_matrix PRIMARY KEY (id),
    CONSTRAINT uq_approval_matrix_company_id_document_type_min_amount_minor UNIQUE (company_id, document_type, min_amount_minor),
    CONSTRAINT ck_approval_matrix_document_type_not_blank CHECK (length(trim(document_type)) > 0),
    CONSTRAINT ck_approval_matrix_min_amount_non_negative CHECK (min_amount_minor >= 0),
    CONSTRAINT ck_approval_matrix_max_not_below_min CHECK (max_amount_minor IS NULL OR max_amount_minor >= min_amount_minor),
    CONSTRAINT ck_approval_matrix_approver_roles_json CHECK (CASE WHEN json_valid(approver_roles) THEN json_type(approver_roles) = 'array' AND json_array_length(approver_roles) > 0 ELSE 0 END),
    CONSTRAINT fk_approval_matrix_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
)""",
    ),
    (
        "sod_rules",
        """CREATE TABLE sod_rules (
    id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(200) NOT NULL,
    permission_a VARCHAR(80) NOT NULL,
    permission_b VARCHAR(80) NOT NULL,
    risk VARCHAR(500) NOT NULL,
    mitigation_document_check VARCHAR(300),
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_sod_rules PRIMARY KEY (id),
    CONSTRAINT uq_sod_rules_code UNIQUE (code),
    CONSTRAINT uq_sod_rules_permission_a_permission_b UNIQUE (permission_a, permission_b),
    CONSTRAINT ck_sod_rules_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_sod_rules_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_sod_rules_permissions_differ CHECK (permission_a <> permission_b),
    CONSTRAINT ck_sod_rules_permissions_not_blank CHECK (length(trim(permission_a)) > 0 AND length(trim(permission_b)) > 0),
    CONSTRAINT ck_sod_rules_risk_not_blank CHECK (length(trim(risk)) > 0),
    CONSTRAINT ck_sod_rules_mitigation_not_blank CHECK (mitigation_document_check IS NULL OR length(trim(mitigation_document_check)) > 0)
)""",
    ),
    (
        "compliance_obligations",
        """CREATE TABLE compliance_obligations (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(200) NOT NULL,
    authority VARCHAR(100) NOT NULL,
    frequency VARCHAR(20) NOT NULL,
    due_rule VARCHAR(300) NOT NULL,
    owner_role_code VARCHAR(30) NOT NULL,
    note VARCHAR(500) NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_compliance_obligations PRIMARY KEY (id),
    CONSTRAINT uq_compliance_obligations_company_id_code UNIQUE (company_id, code),
    CONSTRAINT ck_compliance_obligations_code_not_blank CHECK (length(trim(code)) > 0),
    CONSTRAINT ck_compliance_obligations_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_compliance_obligations_authority_not_blank CHECK (length(trim(authority)) > 0),
    CONSTRAINT ck_compliance_obligations_frequency_not_blank CHECK (length(trim(frequency)) > 0),
    CONSTRAINT ck_compliance_obligations_due_rule_not_blank CHECK (length(trim(due_rule)) > 0),
    CONSTRAINT ck_compliance_obligations_owner_role_code_not_blank CHECK (length(trim(owner_role_code)) > 0),
    CONSTRAINT fk_compliance_obligations_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
)""",
    ),
    (
        "compliance_calendar",
        """CREATE TABLE compliance_calendar (
    id INTEGER NOT NULL,
    obligation_id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    period_label VARCHAR(30) NOT NULL,
    due_date DATE NOT NULL,
    status VARCHAR(10) DEFAULT 'open' NOT NULL,
    completed_by INTEGER,
    completed_at DATETIME,
    reference VARCHAR(200),
    attachment_id INTEGER,
    CONSTRAINT pk_compliance_calendar PRIMARY KEY (id),
    CONSTRAINT uq_compliance_calendar_obligation_id_period_label UNIQUE (obligation_id, period_label),
    CONSTRAINT ck_compliance_calendar_status_values CHECK (status IN ('open', 'completed')),
    CONSTRAINT ck_compliance_calendar_period_label_not_blank CHECK (length(trim(period_label)) > 0),
    CONSTRAINT ck_compliance_calendar_completed_has_who CHECK (status <> 'completed' OR (completed_by IS NOT NULL AND completed_at IS NOT NULL)),
    CONSTRAINT ck_compliance_calendar_completed_has_reference_or_evidence CHECK (status <> 'completed' OR attachment_id IS NOT NULL OR (reference IS NOT NULL AND length(trim(reference)) > 0)),
    CONSTRAINT ck_compliance_calendar_open_has_no_completion CHECK (status <> 'open' OR (completed_by IS NULL AND completed_at IS NULL)),
    CONSTRAINT fk_compliance_calendar_obligation_id_compliance_obligations FOREIGN KEY(obligation_id) REFERENCES compliance_obligations (id),
    CONSTRAINT fk_compliance_calendar_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_compliance_calendar_completed_by_users FOREIGN KEY(completed_by) REFERENCES users (id),
    CONSTRAINT fk_compliance_calendar_attachment_id_attachments FOREIGN KEY(attachment_id) REFERENCES attachments (id)
)""",
    ),
    (
        "audit_findings",
        """CREATE TABLE audit_findings (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    reference VARCHAR(30) NOT NULL,
    title VARCHAR(200) NOT NULL,
    severity VARCHAR(10) NOT NULL,
    description TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    control_id INTEGER,
    control_test_id INTEGER,
    close_attempt_id INTEGER,
    owner_user_id INTEGER NOT NULL,
    status VARCHAR(10) DEFAULT 'open' NOT NULL,
    raised_by INTEGER NOT NULL,
    raised_at DATETIME NOT NULL,
    closed_by INTEGER,
    closed_at DATETIME,
    CONSTRAINT pk_audit_findings PRIMARY KEY (id),
    CONSTRAINT uq_audit_findings_reference UNIQUE (reference),
    CONSTRAINT ck_audit_findings_severity_values CHECK (severity IN ('low', 'medium', 'high')),
    CONSTRAINT ck_audit_findings_status_values CHECK (status IN ('open', 'responded', 'remediated', 'closed')),
    CONSTRAINT ck_audit_findings_reference_not_blank CHECK (length(trim(reference)) > 0),
    CONSTRAINT ck_audit_findings_title_not_blank CHECK (length(trim(title)) > 0),
    CONSTRAINT ck_audit_findings_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT ck_audit_findings_recommendation_not_blank CHECK (length(trim(recommendation)) > 0),
    CONSTRAINT ck_audit_findings_closer_not_owner CHECK (closed_by <> owner_user_id),
    CONSTRAINT ck_audit_findings_closed_has_closer CHECK ((status = 'closed') = (closed_by IS NOT NULL AND closed_at IS NOT NULL)),
    CONSTRAINT ck_audit_findings_closer_and_time_together CHECK ((closed_by IS NULL) = (closed_at IS NULL)),
    CONSTRAINT fk_audit_findings_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_audit_findings_control_id_control_register FOREIGN KEY(control_id) REFERENCES control_register (id),
    CONSTRAINT fk_audit_findings_control_test_id_control_tests FOREIGN KEY(control_test_id) REFERENCES control_tests (id),
    CONSTRAINT fk_audit_findings_close_attempt_id_period_close_attempts FOREIGN KEY(close_attempt_id) REFERENCES period_close_attempts (id),
    CONSTRAINT fk_audit_findings_owner_user_id_users FOREIGN KEY(owner_user_id) REFERENCES users (id),
    CONSTRAINT fk_audit_findings_raised_by_users FOREIGN KEY(raised_by) REFERENCES users (id),
    CONSTRAINT fk_audit_findings_closed_by_users FOREIGN KEY(closed_by) REFERENCES users (id)
)""",
    ),
    (
        "audit_actions",
        """CREATE TABLE audit_actions (
    id INTEGER NOT NULL,
    finding_id INTEGER NOT NULL,
    description TEXT NOT NULL,
    owner_user_id INTEGER NOT NULL,
    due_date DATE NOT NULL,
    status VARCHAR(10) DEFAULT 'open' NOT NULL,
    completed_by INTEGER,
    completed_at DATETIME,
    CONSTRAINT pk_audit_actions PRIMARY KEY (id),
    CONSTRAINT ck_audit_actions_status_values CHECK (status IN ('open', 'done')),
    CONSTRAINT ck_audit_actions_description_not_blank CHECK (length(trim(description)) > 0),
    CONSTRAINT ck_audit_actions_done_has_who CHECK ((status = 'done') = (completed_by IS NOT NULL AND completed_at IS NOT NULL)),
    CONSTRAINT ck_audit_actions_completer_and_time_together CHECK ((completed_by IS NULL) = (completed_at IS NULL)),
    CONSTRAINT fk_audit_actions_finding_id_audit_findings FOREIGN KEY(finding_id) REFERENCES audit_findings (id),
    CONSTRAINT fk_audit_actions_owner_user_id_users FOREIGN KEY(owner_user_id) REFERENCES users (id),
    CONSTRAINT fk_audit_actions_completed_by_users FOREIGN KEY(completed_by) REFERENCES users (id)
)""",
    ),
    (
        "audit_evidence",
        """CREATE TABLE audit_evidence (
    id INTEGER NOT NULL,
    finding_id INTEGER NOT NULL,
    action_id INTEGER,
    attachment_id INTEGER NOT NULL,
    added_by INTEGER NOT NULL,
    added_at DATETIME NOT NULL,
    CONSTRAINT pk_audit_evidence PRIMARY KEY (id),
    CONSTRAINT fk_audit_evidence_finding_id_audit_findings FOREIGN KEY(finding_id) REFERENCES audit_findings (id),
    CONSTRAINT fk_audit_evidence_action_id_audit_actions FOREIGN KEY(action_id) REFERENCES audit_actions (id),
    CONSTRAINT fk_audit_evidence_attachment_id_attachments FOREIGN KEY(attachment_id) REFERENCES attachments (id),
    CONSTRAINT fk_audit_evidence_added_by_users FOREIGN KEY(added_by) REFERENCES users (id)
)""",
    ),
    (
        "backup_history",
        """CREATE TABLE backup_history (
    id INTEGER NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    alembic_revision VARCHAR(100) NOT NULL,
    table_counts TEXT NOT NULL,
    ledger_fingerprint VARCHAR(200) NOT NULL,
    created_by INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    verify_status VARCHAR(12) DEFAULT 'not_verified' NOT NULL,
    verified_by INTEGER,
    verified_at DATETIME,
    verify_detail TEXT,
    CONSTRAINT pk_backup_history PRIMARY KEY (id),
    CONSTRAINT uq_backup_history_file_name UNIQUE (file_name),
    CONSTRAINT ck_backup_history_verify_status_values CHECK (verify_status IN ('not_verified', 'verified', 'failed')),
    CONSTRAINT ck_backup_history_file_name_not_blank CHECK (length(trim(file_name)) > 0),
    CONSTRAINT ck_backup_history_size_positive CHECK (size_bytes > 0),
    CONSTRAINT ck_backup_history_sha256_hex CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT ck_backup_history_alembic_revision_not_blank CHECK (length(trim(alembic_revision)) > 0),
    CONSTRAINT ck_backup_history_table_counts_json CHECK (CASE WHEN json_valid(table_counts) THEN json_type(table_counts) = 'object' ELSE 0 END),
    CONSTRAINT ck_backup_history_verified_has_who CHECK ((verify_status = 'not_verified') = (verified_by IS NULL AND verified_at IS NULL)),
    CONSTRAINT ck_backup_history_verifier_and_time_together CHECK ((verified_by IS NULL) = (verified_at IS NULL)),
    CONSTRAINT fk_backup_history_created_by_users FOREIGN KEY(created_by) REFERENCES users (id),
    CONSTRAINT fk_backup_history_verified_by_users FOREIGN KEY(verified_by) REFERENCES users (id)
)""",
    ),
)

_NEW_INDEXES = (
    "CREATE INDEX ix_attachments_company_id_sha256 ON attachments (company_id, sha256)",
    "CREATE INDEX ix_attachments_uploaded_by ON attachments (uploaded_by)",
    "CREATE INDEX ix_control_register_company_id_category_sort_order ON control_register (company_id, category, sort_order)",
    "CREATE INDEX ix_period_close_attempts_company_id_period_id ON period_close_attempts (company_id, period_id)",
    "CREATE INDEX ix_control_tests_control_id_period_id ON control_tests (control_id, period_id)",
    "CREATE INDEX ix_control_tests_period_id ON control_tests (period_id)",
    "CREATE INDEX ix_control_tests_close_attempt_id ON control_tests (close_attempt_id)",
    "CREATE INDEX ix_control_tests_status ON control_tests (status)",
    "CREATE INDEX ix_control_signoffs_control_test_id ON control_signoffs (control_test_id)",
    "CREATE INDEX ix_control_evidence_control_test_id ON control_evidence (control_test_id)",
    "CREATE INDEX ix_control_evidence_attachment_id ON control_evidence (attachment_id)",
    "CREATE INDEX ix_period_close_signoffs_period_id_at ON period_close_signoffs (period_id, at)",
    "CREATE INDEX ix_period_close_signoffs_close_attempt_id ON period_close_signoffs (close_attempt_id)",
    "CREATE INDEX ix_compliance_calendar_company_id_due_date ON compliance_calendar (company_id, due_date)",
    "CREATE INDEX ix_compliance_calendar_attachment_id ON compliance_calendar (attachment_id)",
    "CREATE INDEX ix_audit_findings_company_id_status ON audit_findings (company_id, status)",
    "CREATE INDEX ix_audit_findings_owner_user_id ON audit_findings (owner_user_id)",
    "CREATE INDEX ix_audit_findings_control_id ON audit_findings (control_id)",
    "CREATE INDEX ix_audit_findings_control_test_id ON audit_findings (control_test_id)",
    "CREATE INDEX ix_audit_findings_close_attempt_id ON audit_findings (close_attempt_id)",
    "CREATE INDEX ix_audit_actions_finding_id_status ON audit_actions (finding_id, status)",
    "CREATE INDEX ix_audit_actions_owner_user_id ON audit_actions (owner_user_id)",
    "CREATE INDEX ix_audit_evidence_finding_id ON audit_evidence (finding_id)",
    "CREATE INDEX ix_audit_evidence_action_id ON audit_evidence (action_id)",
    "CREATE INDEX ix_audit_evidence_attachment_id ON audit_evidence (attachment_id)",
    "CREATE INDEX ix_backup_history_created_at ON backup_history (created_at)",
)

# --- triggers ---------------------------------------------------------------------------------


def _insert_only(table: str, noun: str, *, when: str = "1") -> list[tuple[str, str]]:
    """UPDATE and DELETE refused (optionally only for the rows matching `when`)."""
    return [
        _trigger(
            f"trg_{table}_no_{event.lower()}",
            event,
            table,
            when,
            f"{noun} are insert-only: a row cannot be {'changed' if event == 'UPDATE' else 'deleted'}",
        )
        for event in ("UPDATE", "DELETE")
    ]


def _ledger_triggers() -> list[tuple[str, str]]:
    # Day 4's take-on waiver: an opening_balance journal posts into the last closed period.
    return [
        _trigger(
            "trg_ledger_entries_period_open",
            "INSERT",
            "ledger_entries",
            "(SELECT status FROM financial_periods WHERE id = NEW.period_id) IS NOT 'open' "
            "AND (SELECT source FROM journal_headers WHERE id = NEW.journal_id) "
            "IS NOT 'opening_balance'",
            "ledger entry refused: the financial period is not open",
        )
    ]


def _close_triggers() -> list[tuple[str, str]]:
    triggers = _insert_only("period_close_attempts", "close attempts")
    triggers.append(
        _trigger(
            "trg_period_close_attempts_references",
            "INSERT",
            "period_close_attempts",
            "NOT EXISTS (SELECT 1 FROM financial_periods p WHERE p.id = NEW.period_id "
            "AND p.company_id = NEW.company_id)",
            "the close attempt period must belong to the attempt company",
        )
    )
    triggers.append(
        _trigger(
            "trg_period_close_attempts_number_next",
            "INSERT",
            "period_close_attempts",
            "NEW.attempt_number IS NOT (SELECT COALESCE(MAX(a.attempt_number), 0) + 1 "
            "FROM period_close_attempts a WHERE a.period_id = NEW.period_id)",
            "close attempt numbers run 1, 2, 3 without gaps for a period",
        )
    )
    triggers += _insert_only("period_close_signoffs", "period close sign-offs")
    triggers.append(
        _trigger(
            "trg_period_close_signoffs_references",
            "INSERT",
            "period_close_signoffs",
            "NOT EXISTS (SELECT 1 FROM financial_periods p WHERE p.id = NEW.period_id "
            "AND p.company_id = NEW.company_id) "
            "OR (NEW.close_attempt_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
            "period_close_attempts a WHERE a.id = NEW.close_attempt_id "
            "AND a.period_id = NEW.period_id AND a.company_id = NEW.company_id "
            "AND a.result = 'passed'))",
            "the sign-off period and passed close attempt must belong to the sign-off "
            "company and period",
        )
    )
    triggers.append(
        _trigger(
            "trg_period_close_signoffs_reopener_not_closer",
            "INSERT",
            "period_close_signoffs",
            "NEW.action = 'reopened' AND NEW.by_user_id IS (SELECT s.by_user_id FROM "
            "period_close_signoffs s WHERE s.period_id = NEW.period_id AND s.action = 'closed' "
            "ORDER BY s.id DESC LIMIT 1)",
            "a period cannot be reopened by the user who closed it",
        )
    )
    return triggers


def _control_triggers() -> list[tuple[str, str]]:
    triggers = _insert_only("attachments", "attachments")
    steps = {
        "draft": ("submitted",),
        "submitted": ("signed_off", "returned"),
        "returned": ("submitted",),
    }
    triggers += [
        _trigger(
            "trg_control_tests_references",
            "INSERT",
            "control_tests",
            "NOT EXISTS (SELECT 1 FROM control_register c JOIN financial_periods p "
            "ON p.company_id = c.company_id WHERE c.id = NEW.control_id "
            "AND p.id = NEW.period_id AND c.control_type = NEW.kind) "
            "OR (NEW.close_attempt_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
            "period_close_attempts a WHERE a.id = NEW.close_attempt_id "
            "AND a.period_id = NEW.period_id))",
            "the control test period, close attempt and kind must match its control",
        ),
        _trigger(
            "trg_control_tests_manual_insert_draft",
            "INSERT",
            "control_tests",
            "NEW.kind = 'manual' AND NEW.status <> 'draft'",
            "a manual control test can only be inserted as a draft",
        ),
        _trigger(
            "trg_control_tests_automated_no_update",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'automated'",
            "automated control test results are insert-only: a row cannot be changed",
        ),
        _trigger(
            "trg_control_tests_automated_no_delete",
            "DELETE",
            "control_tests",
            "OLD.kind = 'automated'",
            "automated control test results are insert-only: a row cannot be deleted",
        ),
        _trigger(
            "trg_control_tests_identity_fixed",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'manual' AND (NEW.control_id IS NOT OLD.control_id "
            "OR NEW.period_id IS NOT OLD.period_id OR NEW.kind IS NOT OLD.kind "
            "OR NEW.close_attempt_id IS NOT OLD.close_attempt_id "
            "OR NEW.tested_by IS NOT OLD.tested_by OR NEW.tested_at IS NOT OLD.tested_at)",
            "the control, period, kind and tester of a control test cannot change",
        ),
        _trigger(
            "trg_control_tests_signed_off_frozen",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'manual' AND OLD.status = 'signed_off'",
            "a signed-off control test cannot be changed",
        ),
        _trigger(
            "trg_control_tests_status_steps",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'manual' AND OLD.status <> 'signed_off' "
            f"AND NEW.status <> OLD.status AND NOT ({_legal(steps)})",
            "illegal control test status step",
        ),
        _trigger(
            "trg_control_tests_submitted_content_frozen",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'manual' AND OLD.status = 'submitted' "
            "AND (NEW.result IS NOT OLD.result OR NEW.measured IS NOT OLD.measured "
            "OR NEW.sample_description IS NOT OLD.sample_description "
            "OR NEW.steps IS NOT OLD.steps)",
            "a submitted control test cannot change its result, sample or steps",
        ),
        _trigger(
            "trg_control_tests_signed_off_needs_signoff",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'manual' AND OLD.status = 'submitted' AND NEW.status = 'signed_off' "
            "AND (SELECT s.decision FROM control_signoffs s WHERE s.control_test_id = OLD.id "
            "ORDER BY s.id DESC LIMIT 1) IS NOT 'accepted'",
            "a control test is signed off only after an accepting sign-off row is recorded",
        ),
        _trigger(
            "trg_control_tests_returned_needs_signoff",
            "UPDATE",
            "control_tests",
            "OLD.kind = 'manual' AND OLD.status = 'submitted' AND NEW.status = 'returned' "
            "AND (SELECT s.decision FROM control_signoffs s WHERE s.control_test_id = OLD.id "
            "ORDER BY s.id DESC LIMIT 1) IS NOT 'returned'",
            "a control test is returned only after a returning sign-off row is recorded",
        ),
        _trigger(
            "trg_control_tests_manual_delete_draft_only",
            "DELETE",
            "control_tests",
            "OLD.kind = 'manual' AND OLD.status <> 'draft'",
            "only a draft manual control test can be deleted",
        ),
    ]
    triggers += _insert_only("control_signoffs", "control sign-offs")
    triggers += [
        _trigger(
            "trg_control_signoffs_test_submitted",
            "INSERT",
            "control_signoffs",
            "NOT EXISTS (SELECT 1 FROM control_tests t WHERE t.id = NEW.control_test_id "
            "AND t.kind = 'manual' AND t.status = 'submitted')",
            "only a submitted manual control test can be signed off or returned",
        ),
        _trigger(
            "trg_control_signoffs_signer_not_tester",
            "INSERT",
            "control_signoffs",
            "NEW.signed_by IS (SELECT t.tested_by FROM control_tests t "
            "WHERE t.id = NEW.control_test_id)",
            "the signer of a control test must differ from the tester",
        ),
    ]
    open_test = (
        "NOT EXISTS (SELECT 1 FROM control_tests t WHERE t.id = NEW.control_test_id "
        "AND t.kind = 'manual' AND t.status IN ('draft', 'returned'))"
    )
    triggers += [
        _trigger(
            "trg_control_evidence_test_open",
            "INSERT",
            "control_evidence",
            open_test,
            "evidence is added only to a manual control test that is a draft or returned",
        ),
        _trigger(
            "trg_control_evidence_attachment_company",
            "INSERT",
            "control_evidence",
            "NEW.attachment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM attachments a "
            "JOIN control_tests t ON t.id = NEW.control_test_id "
            "JOIN control_register c ON c.id = t.control_id "
            "WHERE a.id = NEW.attachment_id AND a.company_id = c.company_id)",
            "the evidence attachment must belong to the control company",
        ),
        _trigger(
            "trg_control_evidence_no_update",
            "UPDATE",
            "control_evidence",
            "1",
            "control evidence is insert-only: a row cannot be changed",
        ),
        _trigger(
            "trg_control_evidence_delete_open_only",
            "DELETE",
            "control_evidence",
            "NOT EXISTS (SELECT 1 FROM control_tests t WHERE t.id = OLD.control_test_id "
            "AND t.status IN ('draft', 'returned'))",
            "evidence can be deleted only while its control test is a draft or returned",
        ),
    ]
    return triggers


def _assurance_triggers() -> list[tuple[str, str]]:
    triggers = [
        _trigger(
            f"trg_approval_matrix_band_overlap_{event.lower()}",
            event,
            "approval_matrix",
            "EXISTS (SELECT 1 FROM approval_matrix m WHERE m.company_id = NEW.company_id "
            "AND m.document_type = NEW.document_type "
            + ("AND m.id <> NEW.id " if event == "UPDATE" else "")
            + "AND m.min_amount_minor <= COALESCE(NEW.max_amount_minor, 9223372036854775807) "
            "AND NEW.min_amount_minor <= COALESCE(m.max_amount_minor, 9223372036854775807))",
            "approval bands of one company and document type must not overlap",
        )
        for event in ("INSERT", "UPDATE")
    ]
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_compliance_calendar_references_{event.lower()}",
                event,
                "compliance_calendar",
                "NOT EXISTS (SELECT 1 FROM compliance_obligations o "
                "WHERE o.id = NEW.obligation_id AND o.company_id = NEW.company_id) "
                "OR (NEW.attachment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM attachments a "
                "WHERE a.id = NEW.attachment_id AND a.company_id = NEW.company_id))",
                "the compliance obligation and attachment must belong to the calendar company",
            )
        )
    triggers += [
        _trigger(
            "trg_compliance_calendar_completed_frozen",
            "UPDATE",
            "compliance_calendar",
            "OLD.status = 'completed'",
            "a completed compliance item cannot be changed",
        ),
        _trigger(
            "trg_compliance_calendar_delete_not_completed",
            "DELETE",
            "compliance_calendar",
            "OLD.status = 'completed'",
            "a completed compliance item cannot be deleted",
        ),
    ]
    finding_steps = {
        "open": ("responded",),
        "responded": ("remediated",),
        "remediated": ("closed",),
    }
    links = (
        "(NEW.control_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM control_register c "
        "WHERE c.id = NEW.control_id AND c.company_id = NEW.company_id)) "
        "OR (NEW.control_test_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM control_tests t "
        "JOIN control_register c ON c.id = t.control_id WHERE t.id = NEW.control_test_id "
        "AND c.company_id = NEW.company_id "
        "AND (NEW.control_id IS NULL OR t.control_id = NEW.control_id))) "
        "OR (NEW.close_attempt_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
        "period_close_attempts a WHERE a.id = NEW.close_attempt_id "
        "AND a.company_id = NEW.company_id))"
    )
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _trigger(
                f"trg_audit_findings_links_{event.lower()}",
                event,
                "audit_findings",
                links,
                "the finding control, control test and close attempt must belong to the "
                "finding company",
            )
        )
    triggers += [
        _trigger(
            "trg_audit_findings_insert_open",
            "INSERT",
            "audit_findings",
            "NEW.status <> 'open'",
            "a finding can only be inserted as open",
        ),
        _trigger(
            "trg_audit_findings_status_steps",
            "UPDATE",
            "audit_findings",
            "OLD.status <> 'closed' AND NEW.status <> OLD.status "
            f"AND NOT ({_legal(finding_steps)})",
            "illegal finding status step",
        ),
        _trigger(
            "trg_audit_findings_closed_frozen",
            "UPDATE",
            "audit_findings",
            "OLD.status = 'closed'",
            "a closed finding cannot be changed",
        ),
        _trigger(
            "trg_audit_findings_identity_fixed",
            "UPDATE",
            "audit_findings",
            "OLD.status <> 'closed' AND (NEW.company_id IS NOT OLD.company_id "
            "OR NEW.reference IS NOT OLD.reference OR NEW.raised_by IS NOT OLD.raised_by "
            "OR NEW.raised_at IS NOT OLD.raised_at)",
            "the company, reference and raiser of a finding cannot change",
        ),
        _trigger(
            "trg_audit_findings_responded_needs_action",
            "UPDATE",
            "audit_findings",
            "OLD.status = 'open' AND NEW.status = 'responded' "
            "AND NOT EXISTS (SELECT 1 FROM audit_actions a WHERE a.finding_id = OLD.id)",
            "a finding is responded to only when it has at least one action",
        ),
        _trigger(
            "trg_audit_findings_remediated_needs_done_actions",
            "UPDATE",
            "audit_findings",
            "OLD.status = 'responded' AND NEW.status = 'remediated' "
            "AND (NOT EXISTS (SELECT 1 FROM audit_actions a WHERE a.finding_id = OLD.id) "
            "OR EXISTS (SELECT 1 FROM audit_actions a WHERE a.finding_id = OLD.id "
            "AND a.status <> 'done'))",
            "a finding is remediated only when every action is done",
        ),
        _trigger(
            "trg_audit_findings_delete_open_only",
            "DELETE",
            "audit_findings",
            "OLD.status <> 'open'",
            "only an open finding can be deleted",
        ),
        _trigger(
            "trg_audit_actions_insert_open",
            "INSERT",
            "audit_actions",
            "NEW.status <> 'open'",
            "an audit action can only be inserted as open",
        ),
        _trigger(
            "trg_audit_actions_finding_open",
            "INSERT",
            "audit_actions",
            "(SELECT status FROM audit_findings WHERE id = NEW.finding_id) "
            "IN ('remediated', 'closed')",
            "actions cannot be added to a remediated or closed finding",
        ),
        _trigger(
            "trg_audit_actions_done_frozen",
            "UPDATE",
            "audit_actions",
            "OLD.status = 'done'",
            "a done audit action cannot be changed",
        ),
        _trigger(
            "trg_audit_actions_finding_fixed",
            "UPDATE",
            "audit_actions",
            "NEW.finding_id IS NOT OLD.finding_id",
            "an audit action cannot move to another finding",
        ),
        _trigger(
            "trg_audit_actions_delete_open_only",
            "DELETE",
            "audit_actions",
            "OLD.status = 'done'",
            "a done audit action cannot be deleted",
        ),
        _trigger(
            "trg_audit_evidence_finding_open",
            "INSERT",
            "audit_evidence",
            "(SELECT status FROM audit_findings WHERE id = NEW.finding_id) = 'closed'",
            "evidence cannot be added to a closed finding",
        ),
        _trigger(
            "trg_audit_evidence_references",
            "INSERT",
            "audit_evidence",
            "(NEW.action_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM audit_actions a "
            "WHERE a.id = NEW.action_id AND a.finding_id = NEW.finding_id)) "
            "OR NOT EXISTS (SELECT 1 FROM attachments t JOIN audit_findings f "
            "ON f.id = NEW.finding_id WHERE t.id = NEW.attachment_id "
            "AND t.company_id = f.company_id)",
            "the evidence action must belong to the finding and the attachment to its company",
        ),
    ]
    triggers += _insert_only("audit_evidence", "audit evidence")
    return triggers


def _backup_triggers() -> list[tuple[str, str]]:
    identity = (
        "NEW.file_name IS NOT OLD.file_name OR NEW.size_bytes IS NOT OLD.size_bytes "
        "OR NEW.sha256 IS NOT OLD.sha256 OR NEW.alembic_revision IS NOT OLD.alembic_revision "
        "OR NEW.table_counts IS NOT OLD.table_counts "
        "OR NEW.ledger_fingerprint IS NOT OLD.ledger_fingerprint "
        "OR NEW.created_by IS NOT OLD.created_by OR NEW.created_at IS NOT OLD.created_at"
    )
    return [
        _trigger(
            "trg_backup_history_identity_frozen",
            "UPDATE",
            "backup_history",
            identity,
            "the identity of a backup (file, size, hash, revision, counts, fingerprint, "
            "creator, time) cannot change",
        ),
        _trigger(
            "trg_backup_history_verify_once",
            "UPDATE",
            "backup_history",
            f"NOT ({identity}) AND (OLD.verify_status <> 'not_verified' "
            "OR NEW.verify_status = 'not_verified')",
            "a backup is verified once: only a not_verified backup can become verified or failed",
        ),
        _trigger(
            "trg_backup_history_no_delete",
            "DELETE",
            "backup_history",
            "1",
            "backup history is never deleted",
        ),
    ]


def _audit_log_triggers() -> list[tuple[str, str]]:
    return _insert_only("audit_logs", "audit log rows")


def _new_triggers() -> tuple[tuple[str, str], ...]:
    return tuple(
        _ledger_triggers()
        + _audit_log_triggers()
        + _close_triggers()
        + _control_triggers()
        + _assurance_triggers()
        + _backup_triggers()
    )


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


_DOWNGRADE_DROPS_CONFIG = frozenset(
    {"control_register", "approval_matrix", "sod_rules", "compliance_obligations"}
)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 9 activity.

    Seed-owned configuration that no Day 9 route edits (control_register, approval_matrix,
    sod_rules, compliance_obligations and still-open compliance_calendar rows) is dropped
    without refusal, as Day 5 keeps synthetic rates and Day 6 keeps default contracts.
    """
    connection = op.get_bind()
    held = {}
    for table in _NEW_TABLE_NAMES:
        if table in _DOWNGRADE_DROPS_CONFIG:
            continue
        where = " WHERE status = 'completed'" if table == "compliance_calendar" else ""
        count = connection.execute(sa.text(f"SELECT count(*) FROM {table}{where}")).scalar()
        if count:
            held[table] = count
    if held:
        listing = ", ".join(f"{table}: {count}" for table, count in held.items())
        raise RuntimeError(
            "Cannot downgrade 0009_day9_audit_controls_close to 0008_day8_reporting_fpa: "
            f"the database holds Day 9 data ({listing}). Downgrading would destroy it. "
            "Restore a Day 8 backup instead."
        )


def downgrade() -> None:
    _check_downgrade_allowed()
    _begin_atomic()
    for name in _new_trigger_names():
        _sql(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_NEW_TABLE_NAMES):
        _sql(f"DROP TABLE {table}")
