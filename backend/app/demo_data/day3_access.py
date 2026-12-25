"""Day 3 permissions and which roles hold them (docs/architecture/day-03-plan.md, "Permissions
added on Day 3"). Day 1's access.py and Day 2's gl_access.py are unchanged; the seed calls
`insert_day3_access` after `insert_gl_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN and EMPLOYEE hold none of these; AUDITOR is read-only.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data.access import ROLES
from app.models import Permission, Role, RolePermission

_FX_READERS = tuple(role["code"] for role in ROLES if role["code"] not in ("EMPLOYEE", "SYS_ADMIN"))
_FINANCE_APPROVERS = ("GROUP_FD", "FD", "FC", "FM")

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        "ap.read",
        "accounts_payable",
        "View suppliers, purchase orders, goods receipts, supplier invoices, credit notes and "
        "payment batches.",
        (
            "GROUP_FD",
            "FD",
            "FC",
            "FM",
            "AP_OFFICER",
            "TREASURY_ANALYST",
            "PROJECT_ACCOUNTANT",
            "AUDITOR",
        ),
    ),
    ("ap.suppliers.manage", "accounts_payable", "Create and edit suppliers.", ("FM", "AP_OFFICER")),
    (
        "procurement.po.prepare",
        "procurement",
        "Create, edit and submit purchase orders.",
        ("FM", "PROJECT_ACCOUNTANT", "AP_OFFICER"),
    ),
    (
        "procurement.po.approve",
        "procurement",
        "Approve or reject purchase orders prepared by someone else.",
        _FINANCE_APPROVERS,
    ),
    (
        "procurement.grn.record",
        "procurement",
        "Record goods receipts against approved purchase orders.",
        ("AP_OFFICER", "PROJECT_ACCOUNTANT", "PROJECT_MANAGER"),
    ),
    (
        "ap.invoices.prepare",
        "accounts_payable",
        "Create, edit and submit supplier invoices, credit notes and self-billed invoices.",
        ("AP_OFFICER",),
    ),
    (
        "ap.invoices.approve",
        "accounts_payable",
        "Approve or reject supplier invoices, credit notes and self-bills prepared by someone "
        "else.",
        _FINANCE_APPROVERS,
    ),
    (
        "ap.payments.prepare",
        "accounts_payable",
        "Propose and create payment batches.",
        ("AP_OFFICER",),
    ),
    (
        "ap.payments.approve",
        "accounts_payable",
        "Approve payment batches created by someone else.",
        ("FD", "FC", "FM"),
    ),
    (
        "ap.payments.release",
        "accounts_payable",
        "Release approved payment batches.",
        ("GROUP_FD", "FD", "TREASURY_ANALYST"),
    ),
    (
        "ar.read",
        "accounts_receivable",
        "View customers, customer invoices, receipts, debtor ageing and statements.",
        (
            "GROUP_FD",
            "FD",
            "FC",
            "FM",
            "AR_OFFICER",
            "TREASURY_ANALYST",
            "PROJECT_ACCOUNTANT",
            "AUDITOR",
        ),
    ),
    (
        "ar.customers.manage",
        "accounts_receivable",
        "Create and edit customers.",
        ("FM", "AR_OFFICER"),
    ),
    (
        "ar.invoices.prepare",
        "accounts_receivable",
        "Create, edit and submit customer invoices.",
        ("AR_OFFICER", "PROJECT_ACCOUNTANT"),
    ),
    (
        "ar.invoices.approve",
        "accounts_receivable",
        "Approve or reject customer invoices prepared by someone else.",
        _FINANCE_APPROVERS,
    ),
    (
        "ar.receipts.record",
        "accounts_receivable",
        "Record and submit customer receipts with their allocations.",
        ("AR_OFFICER", "TREASURY_ANALYST"),
    ),
    (
        "ar.receipts.approve",
        "accounts_receivable",
        "Approve or reject customer receipts recorded by someone else.",
        ("FD", "FC", "FM"),
    ),
    (
        "contractors.read",
        "contractors",
        "View contractors, assignments and timesheets.",
        (
            "GROUP_FD",
            "FD",
            "FC",
            "FM",
            "AP_OFFICER",
            "PROJECT_ACCOUNTANT",
            "PROJECT_MANAGER",
            "HR_PAYROLL",
            "AUDITOR",
        ),
    ),
    (
        "contractors.manage",
        "contractors",
        "Create and edit contractors and their assignments.",
        ("FM", "PROJECT_ACCOUNTANT", "HR_PAYROLL"),
    ),
    (
        "timesheets.record",
        "contractors",
        "Record contractor timesheets as submitted.",
        ("PROJECT_ACCOUNTANT", "AP_OFFICER"),
    ),
    (
        "timesheets.approve",
        "contractors",
        "Approve or dispute hours on timesheets of assignments the user is named approver of.",
        ("PROJECT_MANAGER", "FM"),
    ),
    ("fx.rates.read", "fx", "View exchange rates.", _FX_READERS),
)

DAY3_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY3_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY3_ROLE_PERMISSIONS[_role] = (*DAY3_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day3_access(session: Session) -> None:
    """Add the Day 3 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY3_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY3_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
