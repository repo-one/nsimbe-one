"""Day 9 approval matrix bands and segregation-of-duties rules (plan D9 and D10), with idempotent
`seed_approval_matrix(session)` and `seed_sod_rules(session)`.

Approval matrix. For every company and document type the lower band (0 up to the company's
threshold, inclusive) names EXACTLY the roles that hold the document's approve permission today,
read from the role grants of the earlier access modules (so introducing the matrix changes nobody's
authority). The upper band (above the threshold, open-ended) names FD and GROUP_FD only, limited to
those two that hold the approve permission today: where neither holds it (expense claims at the
finance stage: FC and FM only) no upper band is seeded and an amount above the threshold fails
closed (`approval_matrix_missing`) rather than granting a permission. Period close and reopen carry
no money, so each has one open-ended band. The thresholds are synthetic demonstration values, not
a real delegation of authority, and the matrix is read-only in the application (it changes by seed
or migration).

Amounts are FUNCTIONAL minor units: journal total debit, invoice functional total, payment batch
functional total, revaluation journal total debit, payroll journal total debit, claim total,
adjustment or clearance functional total debit, receipt functional amount; close and reopen 0.

Document types used by the hooks (exact codes): `manual_journal` (Day 2 journals with source
`manual` only: the opening-balance journal keeps its own permission), `ap_invoice`,
`ap_payment_approve`, `ap_payment_release`, `ar_invoice`, `ar_receipt`, `bank_adjustment`,
`suspense_clearance`, `fx_revaluation`, `payroll_run`, `expense_claim_finance`, `period_close`,
`period_reopen`.
"""

import json
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import (
    SEED_TIMESTAMP,
    access,
    day3_access,
    day4_access,
    day5_access,
    day6_access,
    day7_access,
    day8_access,
    gl_access,
)
from app.models import ApprovalMatrix, Company, SodRule

SYNTHETIC = "Synthetic demonstration value, not a real delegation of authority."

# Threshold per company, in the company's functional currency minor units (inclusive upper end of
# the lower band): GBP 1,000,000; EUR 1,150,000; AED 4,600,000 (about the same amount).
THRESHOLDS_MINOR = {"MCUK": 100_000_000, "MIEG": 115_000_000, "MPME": 460_000_000}
THRESHOLD_TEXT = {"MCUK": "GBP 1,000,000", "MIEG": "EUR 1,150,000", "MPME": "AED 4,600,000"}

UPPER_ROLES = ("GROUP_FD", "FD")  # in this order

# Day 9 grants (plan "Permissions added on Day 9"); the permission module itself belongs to the
# seed piece, so the two close permissions are stated here for the matrix.
PERIODS_CLOSE_ROLES = ("GROUP_FD", "FD", "FC")
PERIODS_REOPEN_ROLES = ("GROUP_FD", "FD")


@dataclass(frozen=True)
class DocumentType:
    code: str
    label: str
    permission: str  # the permission whose holders are today's approvers
    money: bool = True  # False: the amount is always 0 and the type has one open band


DOCUMENT_TYPES = (
    DocumentType("manual_journal", "Manual journal approval", "gl.journals.approve"),
    DocumentType("ap_invoice", "Supplier invoice approval", "ap.invoices.approve"),
    DocumentType("ap_payment_approve", "Payment batch approval", "ap.payments.approve"),
    DocumentType("ap_payment_release", "Payment batch release", "ap.payments.release"),
    DocumentType("ar_invoice", "Customer invoice approval", "ar.invoices.approve"),
    DocumentType("ar_receipt", "Customer receipt approval", "ar.receipts.approve"),
    DocumentType(
        "bank_adjustment", "Bank reconciliation adjustment", "bank.reconciliations.approve"
    ),
    DocumentType("suspense_clearance", "Suspense clearance", "bank.reconciliations.approve"),
    DocumentType("fx_revaluation", "FX revaluation", "fx.revaluations.approve"),
    DocumentType("payroll_run", "Payroll run approval", "payroll.approve"),
    DocumentType(
        "expense_claim_finance", "Expense claim, finance approval", "expenses.finance.approve"
    ),
    DocumentType("period_close", "Period close", "periods.close", money=False),
    DocumentType("period_reopen", "Period reopening", "periods.reopen", money=False),
)
DOCUMENT_TYPE_CODES = tuple(d.code for d in DOCUMENT_TYPES)

_GRANT_TABLES = (
    access.ROLE_PERMISSIONS,
    gl_access.GL_ROLE_PERMISSIONS,
    day3_access.DAY3_ROLE_PERMISSIONS,
    day4_access.DAY4_ROLE_PERMISSIONS,
    day5_access.DAY5_ROLE_PERMISSIONS,
    day6_access.DAY6_ROLE_PERMISSIONS,
    day7_access.DAY7_ROLE_PERMISSIONS,
    day8_access.DAY8_ROLE_PERMISSIONS,
)
_DAY9_GRANTS = {"periods.close": PERIODS_CLOSE_ROLES, "periods.reopen": PERIODS_REOPEN_ROLES}


def roles_holding(permission: str) -> tuple[str, ...]:
    """Role codes granted `permission` by the access modules (role order of the Day 1 list)."""
    if permission in _DAY9_GRANTS:
        return _DAY9_GRANTS[permission]
    holders = {
        role for table in _GRANT_TABLES for role, codes in table.items() if permission in codes
    }
    return tuple(role["code"] for role in access.ROLES if role["code"] in holders)


def lower_roles(document_type: DocumentType) -> tuple[str, ...]:
    return roles_holding(document_type.permission)


def upper_roles(document_type: DocumentType) -> tuple[str, ...]:
    """FD and GROUP_FD, limited to those that hold the approve permission today (may be empty)."""
    today = set(lower_roles(document_type))
    return tuple(role for role in UPPER_ROLES if role in today)


def band_rows(company: Company) -> list[dict]:
    """The desired bands of one company, as `approval_matrix` column values."""
    threshold = THRESHOLDS_MINOR[company.code]
    text = THRESHOLD_TEXT[company.code]
    rows = []
    for doc in DOCUMENT_TYPES:
        lower = lower_roles(doc)
        base = {"company_id": company.id, "document_type": doc.code, "created_at": SEED_TIMESTAMP}
        if not doc.money:
            rows.append(
                {
                    **base,
                    "min_amount_minor": 0,
                    "max_amount_minor": None,
                    "approver_roles": json.dumps(list(lower)),
                    "note": f"{doc.label}: the roles that hold {doc.permission}. Carries no "
                    f"amount, so one open band. {SYNTHETIC}",
                }
            )
            continue
        rows.append(
            {
                **base,
                "min_amount_minor": 0,
                "max_amount_minor": threshold,
                "approver_roles": json.dumps(list(lower)),
                "note": f"{doc.label}, up to {text} (functional currency): the roles that hold "
                f"{doc.permission} today. {SYNTHETIC}",
            }
        )
        upper = upper_roles(doc)
        if upper:
            rows.append(
                {
                    **base,
                    "min_amount_minor": threshold + 1,
                    "max_amount_minor": None,
                    "approver_roles": json.dumps(list(upper)),
                    "note": f"{doc.label}, above {text} (functional currency): FD or GROUP_FD "
                    f"only. {SYNTHETIC}",
                }
            )
    return rows


def seed_approval_matrix(session: Session) -> int:
    """Insert (or bring up to date) the bands of every company. Idempotent: a second call changes
    nothing. Companies must already exist. Returns the number of rows inserted or changed."""
    changed = 0
    for company in session.scalars(select(Company).order_by(Company.id)):
        if company.code not in THRESHOLDS_MINOR:
            continue
        for values in band_rows(company):
            existing = session.scalars(
                select(ApprovalMatrix).where(
                    ApprovalMatrix.company_id == company.id,
                    ApprovalMatrix.document_type == values["document_type"],
                    ApprovalMatrix.min_amount_minor == values["min_amount_minor"],
                )
            ).first()
            if existing is None:
                session.add(ApprovalMatrix(**values))
                changed += 1
                continue
            differing = {k: v for k, v in values.items() if getattr(existing, k) != v}
            if differing:
                for key, value in differing.items():
                    setattr(existing, key, value)
                changed += 1
    session.flush()
    return changed


# ---- segregation-of-duties rules (plan D10) -------------------------------------------------

ADMIN_PERMISSION = "backups.manage"
_ADMIN_NOTE = (
    "No permission to edit users or roles exists (role editing is not built, plan Q7), so "
    "system administration (`backups.manage`, the System Administrator's only change permission) "
    "stands in for user and role administration. "
)
# One administration rule per finance approval permission (the same permission appears once).
_ADMIN_APPROVALS = tuple(
    dict.fromkeys(doc.permission for doc in DOCUMENT_TYPES if doc.code != "period_reopen")
)


@dataclass(frozen=True)
class SodRuleSpec:
    code: str
    name: str
    permission_a: str
    permission_b: str
    risk: str
    mitigation: str | None  # key in engines.access.sod.DOCUMENT_CHECKS


def _admin_rules() -> list[SodRuleSpec]:
    rules = []
    for permission in _ADMIN_APPROVALS:
        rules.append(
            SodRuleSpec(
                "SOD-ADMIN-" + permission.upper().replace(".", "-").replace("_", "-"),
                f"System administration with {permission}",
                ADMIN_PERMISSION,
                permission,
                _ADMIN_NOTE + "A person who can change access could give themselves, or use, "
                "a finance approval.",
                None,
            )
        )
    return rules


SOD_RULES: tuple[SodRuleSpec, ...] = (
    *_admin_rules(),
    SodRuleSpec(
        "SOD-SUPPLIER-PAYMENT-RELEASE",
        "Supplier master maintenance with payment release",
        "ap.suppliers.manage",
        "ap.payments.release",
        "Someone who can create or change a supplier could pay a fictitious supplier.",
        None,
    ),
    SodRuleSpec(
        "SOD-PAYMENT-PREPARE-RELEASE",
        "Payment preparation with payment release",
        "ap.payments.prepare",
        "ap.payments.release",
        "The person who prepares a payment batch could also release it.",
        "ap_payment_release_distinct_users",
    ),
    SodRuleSpec(
        "SOD-PAYMENT-APPROVE-RELEASE",
        "Payment approval with payment release",
        "ap.payments.approve",
        "ap.payments.release",
        "The person who approves a payment batch could also release it. Mitigated: a batch is "
        "released by a user who is neither its creator nor its approver.",
        "ap_payment_release_distinct_users",
    ),
    SodRuleSpec(
        "SOD-EMPLOYEE-PAYROLL-APPROVE",
        "Employee master maintenance with payroll approval",
        "workforce.employees.manage",
        "payroll.approve",
        "Someone who can add or change an employee could approve a payroll that pays them.",
        None,
    ),
    SodRuleSpec(
        "SOD-BANK-IMPORT-RECONCILE",
        "Bank statement import with reconciliation sign-off",
        "bank.statements.import",
        "bank.reconciliations.approve",
        "Someone who loads the bank statement could also sign off the reconciliation to it.",
        None,
    ),
    SodRuleSpec(
        "SOD-JOURNAL-PREPARE-PERIOD-CLOSE",
        "Journal preparation with period close",
        "gl.journals.prepare",
        "periods.close",
        "The person who prepares journals could also close the period they sit in. Mitigated "
        "for the journal itself: it cannot be approved by its preparer, so nothing reaches the "
        "ledger without a second person.",
        "journal_approver_not_preparer",
    ),
)


def seed_sod_rules(session: Session) -> int:
    """Insert (or bring up to date) the SoD rules. Idempotent. Returns rows inserted or changed."""
    changed = 0
    for spec in SOD_RULES:
        values = {
            "code": spec.code,
            "name": spec.name,
            "permission_a": spec.permission_a,
            "permission_b": spec.permission_b,
            "risk": spec.risk,
            "mitigation_document_check": spec.mitigation,
            "created_at": SEED_TIMESTAMP,
        }
        existing = session.scalars(select(SodRule).where(SodRule.code == spec.code)).first()
        if existing is None:
            session.add(SodRule(**values))
            changed += 1
            continue
        differing = {k: v for k, v in values.items() if getattr(existing, k) != v}
        if differing:
            for key, value in differing.items():
                setattr(existing, key, value)
            changed += 1
    session.flush()
    return changed


def seed_access_controls(session: Session) -> int:
    """Both seeds in one call (the seed registers this)."""
    return seed_approval_matrix(session) + seed_sod_rules(session)
