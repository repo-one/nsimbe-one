"""Day 4 permissions and which roles hold them (docs/architecture/day-04-plan.md, "Permissions
added on Day 4"). Day 1's access.py, Day 2's gl_access.py and Day 3's day3_access.py are
unchanged; the seed calls `insert_day4_access` after `insert_day3_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN and EMPLOYEE hold none of these; AUDITOR is read-only (`bank.read`).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        "bank.read",
        "banking",
        "View bank accounts, statements, reconciliation sessions, suspense items, matching rules "
        "and CSV mappings.",
        ("GROUP_FD", "FD", "FC", "FM", "TREASURY_ANALYST", "AUDITOR"),
    ),
    (
        "bank.accounts.manage",
        "banking",
        "Create and edit bank accounts and their CSV mappings.",
        ("FC", "TREASURY_ANALYST"),
    ),
    (
        "bank.statements.import",
        "banking",
        "Preview and import bank statements.",
        ("FM", "TREASURY_ANALYST"),
    ),
    (
        "bank.reconciliations.prepare",
        "banking",
        "Run matching, match and unmatch manually, decide proposals, prepare adjustments and "
        "suspense clearances, and submit a reconciliation for sign-off.",
        ("FM", "TREASURY_ANALYST"),
    ),
    (
        "bank.reconciliations.approve",
        "banking",
        "Approve or reject adjustments and suspense clearances prepared by someone else, and "
        "sign off or reject a reconciliation.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        "gl.opening_balances.prepare",
        "general_ledger",
        "Prepare and submit an opening-balance (take-on) journal.",
        ("FC",),
    ),
    (
        "gl.opening_balances.approve",
        "general_ledger",
        "Approve or reject an opening-balance journal prepared by someone else, and post it.",
        ("GROUP_FD", "FD"),
    ),
    (
        "gl.account_recs.prepare",
        "general_ledger",
        "Prepare balance sheet reconciliations.",
        ("FC", "FM", "TREASURY_ANALYST", "PROJECT_ACCOUNTANT"),
    ),
    (
        "gl.account_recs.review",
        "general_ledger",
        "Review or reject balance sheet reconciliations prepared by someone else.",
        ("GROUP_FD", "FD", "FC"),
    ),
)

DAY4_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY4_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY4_ROLE_PERMISSIONS[_role] = (*DAY4_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day4_access(session: Session) -> None:
    """Add the Day 4 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY4_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY4_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
