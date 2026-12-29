"""Day 8 reporting tables: statement definitions (the mapping of chart accounts to statement
lines is data), the management accounts pack and its commentary, and the report-run log
(migration 0008, docs/architecture/day-08-plan.md).

No table here holds a balance or a statement figure (plan D4): statements, KPIs and packs are
computed from `ledger_entries` when asked. `report_runs` records only the parameters (JSON text),
who and when, the format and a ledger fingerprint (count, max id and sum of debits up to the
report date), and is insert-only. Not built, by decision D4: `financial_kpis`,
`reporting_snapshots` (a snapshot would be a second source of balances) and `export_jobs`
(exports are synchronous; `report_runs` logs them).

The rules a model cannot express are triggers written out in migration 0008: a line account row
belongs to a line of the same definition; a pack is inserted as a draft, moves only along legal
status steps, is frozen once issued (the issuer differs from the preparer, also as a CHECK) and
its commentary is frozen with it; `report_runs` rows are never updated or deleted.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, values_in

STATEMENTS = ("pl", "bs", "cf")
LINE_TYPES = ("accounts", "group", "subtotal", "fixed", "note")
PACK_STATUSES = ("draft", "in_review", "issued", "returned")
REPORT_FORMATS = ("csv", "zip", "screen")


class ReportDefinition(Base):
    """A statement definition (P&L, balance sheet or cash flow). Seeded data."""

    __tablename__ = "report_definitions"
    __table_args__ = (
        CheckConstraint(values_in("statement", STATEMENTS), name="statement_values"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    statement: Mapped[str] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ReportLine(Base):
    """A line of a definition. `components` is a JSON array of subtotal line codes."""

    __tablename__ = "report_lines"
    __table_args__ = (
        UniqueConstraint("definition_id", "code"),
        CheckConstraint(values_in("line_type", LINE_TYPES), name="line_type_values"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("label"), name="label_not_blank"),
        CheckConstraint("components IS NULL OR json_valid(components)", name="components_json"),
        Index("ix_report_lines_definition_id_sort_order", "definition_id", "sort_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("report_definitions.id"))
    code: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(150))
    line_type: Mapped[str] = mapped_column(String(10))
    sort_order: Mapped[int]
    components: Mapped[str | None] = mapped_column(Text)
    always_show: Mapped[bool] = mapped_column(default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ReportLineAccount(Base):
    """A chart account mapped to a line of a definition (once per definition); on a balance sheet
    account `cash_flow_role` names its role in the cash-flow statement."""

    __tablename__ = "report_line_accounts"
    __table_args__ = (
        UniqueConstraint("definition_id", "account_id"),
        CheckConstraint(
            "cash_flow_role IS NULL OR length(trim(cash_flow_role)) > 0",
            name="cash_flow_role_not_blank",
        ),
        Index("ix_report_line_accounts_line_id", "line_id"),
        Index("ix_report_line_accounts_account_id", "account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("report_definitions.id"))
    line_id: Mapped[int] = mapped_column(ForeignKey("report_lines.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    cash_flow_role: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ManagementAccount(Base):
    """The monthly management accounts pack of a company: workflow state only. The figures are
    composed live from the ledger; `issued_fingerprint` is the ledger fingerprint at issue."""

    __tablename__ = "management_accounts"
    __table_args__ = (
        CheckConstraint(values_in("status", PACK_STATUSES), name="status_values"),
        CheckConstraint("issued_by_user_id <> prepared_by_user_id", name="issuer_not_preparer"),
        CheckConstraint(
            "status <> 'issued' OR (issued_by_user_id IS NOT NULL AND issued_at IS NOT NULL "
            "AND issued_fingerprint IS NOT NULL)",
            name="issued_has_issuer_and_fingerprint",
        ),
        CheckConstraint(
            "status <> 'returned' OR (returned_by_user_id IS NOT NULL AND returned_at IS NOT NULL "
            "AND return_reason IS NOT NULL AND length(trim(return_reason)) > 0)",
            name="returned_has_who_and_why",
        ),
        Index(
            "uq_management_accounts_company_id_period_id_live",
            "company_id",
            "period_id",
            unique=True,
            sqlite_where=text("status <> 'returned'"),
        ),
        Index("ix_management_accounts_company_id_status", "company_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    status: Mapped[str] = mapped_column(String(10), default="draft", server_default="draft")
    budget_id: Mapped[int | None] = mapped_column(ForeignKey("budgets.id"))
    forecast_version_id: Mapped[int | None] = mapped_column(ForeignKey("forecast_versions.id"))
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    issued_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime | None]
    returned_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    returned_at: Mapped[datetime | None]
    return_reason: Mapped[str | None] = mapped_column(String(500))
    issued_fingerprint: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ManagementAccountComment(Base):
    """Commentary on a section (optionally a line) of a pack. Frozen once the pack is issued."""

    __tablename__ = "management_account_comments"
    __table_args__ = (
        CheckConstraint(not_blank("section"), name="section_not_blank"),
        CheckConstraint(not_blank("body"), name="body_not_blank"),
        Index("ix_management_account_comments_pack_id_section", "pack_id", "section"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("management_accounts.id"))
    section: Mapped[str] = mapped_column(String(40))
    line_code: Mapped[str | None] = mapped_column(String(60))
    body: Mapped[str] = mapped_column(Text)
    author_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ReportRun(Base):
    """A log row for a report or export: parameters, who, when, format and the ledger fingerprint.
    Insert-only and figure-free (plan D4). Serves `GET /exports`."""

    __tablename__ = "report_runs"
    __table_args__ = (
        CheckConstraint(values_in("format", REPORT_FORMATS), name="format_values"),
        CheckConstraint(not_blank("kind"), name="kind_not_blank"),
        CheckConstraint("json_valid(parameters)", name="parameters_json"),
        Index("ix_report_runs_company_id_generated_at", "company_id", "generated_at"),
        Index("ix_report_runs_management_account_id", "management_account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    kind: Mapped[str] = mapped_column(String(40))
    parameters: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(10))
    ledger_fingerprint: Mapped[str] = mapped_column(String(200))
    management_account_id: Mapped[int | None] = mapped_column(ForeignKey("management_accounts.id"))
    generated_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    generated_at: Mapped[datetime] = mapped_column(default=utc_now)
