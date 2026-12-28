"""Day 7 expense tables: categories, claims (expense reports), claim lines, approval decisions and
reimbursement batches (migration 0007, docs/architecture/day-07-plan.md).

Money is integer minor units in the company's currency (multi-currency claims are not built);
mileage is in centi-miles. The rules a model cannot express are triggers written out in migration
0007: the claim lines change only while the claim is a draft; the claim total equals its lines when
it is submitted; manager and finance approvals follow the legal status steps; an approved or paid
claim is frozen (only `paid` and its batch link may follow); finance approval needs a posted
`expense_claim` journal of the company; a batch total equals its claims when it is approved and an
approved batch needs a posted `expense_reimbursement` journal; the claimant, manager and finance
approver are three different users (also as CHECKs on the claim); decisions are insert-only.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, values_in

EXPENSE_POLICY_UNITS = ("item", "day", "mile")
EXPENSE_REPORT_STATUSES = (
    "draft",
    "submitted",
    "manager_approved",
    "approved",
    "rejected",
    "paid",
)
EXPENSE_APPROVAL_STAGES = ("manager", "finance")
EXPENSE_DECISIONS = ("approved", "rejected")
REIMBURSEMENT_STATUSES = ("pending_approval", "approved", "rejected")


class ExpenseCategory(Base):
    """A claim category and its GL account. The policy limit and mileage rate are illustrative."""

    __tablename__ = "expense_categories"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        CheckConstraint(values_in("per", EXPENSE_POLICY_UNITS), name="per_values"),
        CheckConstraint(
            "policy_limit_minor IS NULL OR policy_limit_minor > 0", name="policy_limit_positive"
        ),
        CheckConstraint(
            "mileage_rate_minor IS NULL OR mileage_rate_minor > 0", name="mileage_rate_positive"
        ),
        CheckConstraint(
            "(per = 'mile') = (mileage_rate_minor IS NOT NULL)", name="mileage_rate_iff_per_mile"
        ),
        Index("ix_expense_categories_company_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(100))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    policy_limit_minor: Mapped[int | None]
    per: Mapped[str] = mapped_column(String(5), default="item", server_default="item")
    mileage_rate_minor: Mapped[int | None]
    is_illustrative: Mapped[bool] = mapped_column(default=True, server_default="1")
    is_active: Mapped[bool] = mapped_column(default=True, server_default="1")


class ExpenseReport(Base):
    """An expense claim. `claimant_user_id` is the employee's linked user (NULL when the employee
    has none); the approvers must differ from it and from each other (CHECKs)."""

    __tablename__ = "expense_reports"
    __table_args__ = (
        CheckConstraint(
            "claim_number GLOB 'EXP-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'",
            name="number_format",
        ),
        CheckConstraint(values_in("status", EXPENSE_REPORT_STATUSES), name="status_values"),
        CheckConstraint(not_blank("purpose"), name="purpose_not_blank"),
        CheckConstraint("total_minor >= 0", name="total_non_negative"),
        CheckConstraint(
            "manager_approved_by_user_id <> claimant_user_id", name="manager_not_claimant"
        ),
        CheckConstraint("approved_by_user_id <> claimant_user_id", name="finance_not_claimant"),
        CheckConstraint(
            "approved_by_user_id <> manager_approved_by_user_id", name="finance_not_manager"
        ),
        CheckConstraint(
            "status NOT IN ('manager_approved', 'approved', 'paid') OR "
            "(manager_approved_by_user_id IS NOT NULL AND manager_approved_at IS NOT NULL)",
            name="manager_approved_has_approver",
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'paid') OR (approved_by_user_id IS NOT NULL "
            "AND approved_at IS NOT NULL AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'paid' OR reimbursement_batch_id IS NOT NULL", name="paid_has_batch"
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        Index("ix_expense_reports_company_id_status", "company_id", "status"),
        Index("ix_expense_reports_employee_id", "employee_id"),
        Index("ix_expense_reports_reimbursement_batch_id", "reimbursement_batch_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    claim_number: Mapped[str] = mapped_column(String(30), unique=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    claimant_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    total_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    manager_approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    manager_approved_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
    reimbursement_batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("expense_reimbursement_batches.id")
    )
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ExpenseLine(Base):
    __tablename__ = "expense_lines"
    __table_args__ = (
        UniqueConstraint("report_id", "line_number"),
        CheckConstraint("line_number > 0", name="line_number_positive"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("miles_centi IS NULL OR miles_centi > 0", name="miles_positive"),
        CheckConstraint(not_blank("description"), name="description_not_blank"),
        CheckConstraint(
            "over_policy = 0 OR (justification IS NOT NULL AND length(trim(justification)) > 0)",
            name="over_policy_has_justification",
        ),
        Index("ix_expense_lines_project_id", "project_id"),
        Index("ix_expense_lines_category_id", "category_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("expense_reports.id"))
    line_number: Mapped[int]
    expense_date: Mapped[date]
    category_id: Mapped[int] = mapped_column(ForeignKey("expense_categories.id"))
    description: Mapped[str] = mapped_column(String(200))
    amount_minor: Mapped[int]
    miles_centi: Mapped[int | None]
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    cost_centre_id: Mapped[int] = mapped_column(ForeignKey("cost_centres.id"))
    receipt_reference: Mapped[str | None] = mapped_column(String(100))
    over_policy: Mapped[bool] = mapped_column(default=False, server_default="0")
    justification: Mapped[str | None] = mapped_column(String(500))


class ExpenseApproval(Base):
    """One manager or finance decision on a claim. Insert-only."""

    __tablename__ = "expense_approvals"
    __table_args__ = (
        CheckConstraint(values_in("stage", EXPENSE_APPROVAL_STAGES), name="stage_values"),
        CheckConstraint(values_in("decision", EXPENSE_DECISIONS), name="decision_values"),
        CheckConstraint(
            "decision <> 'rejected' OR (reason IS NOT NULL AND length(trim(reason)) > 0)",
            name="rejection_has_reason",
        ),
        Index("ix_expense_approvals_report_id", "report_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("expense_reports.id"))
    stage: Mapped[str] = mapped_column(String(10))
    decision: Mapped[str] = mapped_column(String(10))
    decided_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime] = mapped_column(default=utc_now)
    reason: Mapped[str | None] = mapped_column(String(500))


class ExpenseReimbursementBatch(Base):
    """Approved, unpaid claims of a company paid from one bank account (prepare, then approve)."""

    __tablename__ = "expense_reimbursement_batches"
    __table_args__ = (
        CheckConstraint(not_blank("batch_number"), name="batch_number_not_blank"),
        CheckConstraint(values_in("status", REIMBURSEMENT_STATUSES), name="status_values"),
        CheckConstraint("total_minor > 0", name="total_positive"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL "
            "AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL "
            "AND journal_id IS NULL)",
            name="approver_only_when_approved",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        CheckConstraint(
            "status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL "
            "AND rejection_reason IS NULL)",
            name="rejector_only_when_rejected",
        ),
        Index("ix_expense_reimbursement_batches_company_id_status", "company_id", "status"),
        Index("ix_expense_reimbursement_batches_bank_account_id", "bank_account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    batch_number: Mapped[str] = mapped_column(String(30), unique=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    payment_date: Mapped[date]
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )
    total_minor: Mapped[int]
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
