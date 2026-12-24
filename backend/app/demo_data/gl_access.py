"""Day 2 permissions and which roles hold them, added on top of the Day 1 catalogue.

Day 1's access.py is unchanged; the Day 2 seed calls `insert_gl_access` after `insert_access`.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission

_READERS_ACCOUNTS = (
    "GROUP_FD",
    "FD",
    "FC",
    "FM",
    "AP_OFFICER",
    "AR_OFFICER",
    "TREASURY_ANALYST",
    "PROJECT_ACCOUNTANT",
    "HR_PAYROLL",
    "AUDITOR",
)
_LEDGER_READERS = (
    "GROUP_FD",
    "FD",
    "FC",
    "FM",
    "TREASURY_ANALYST",
    "PROJECT_ACCOUNTANT",
    "AUDITOR",
)

# (code, module, description, roles holding it). SYS_ADMIN and EMPLOYEE hold none; AUDITOR is
# read-only.
_CATALOGUE = (
    (
        "gl.accounts.read",
        "general_ledger",
        "View the chart of accounts.",
        _READERS_ACCOUNTS,
    ),
    (
        "projects.read",
        "projects",
        "View projects.",
        (*_READERS_ACCOUNTS, "PROJECT_MANAGER"),
    ),
    (
        "gl.journals.read",
        "general_ledger",
        "View journals and their status.",
        _LEDGER_READERS,
    ),
    (
        "gl.journals.prepare",
        "general_ledger",
        "Create, edit and submit manual journals and request reversals.",
        ("FC", "FM", "PROJECT_ACCOUNTANT"),
    ),
    (
        "gl.journals.approve",
        "general_ledger",
        "Approve or reject journals prepared by someone else.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        "gl.journals.post",
        "general_ledger",
        "Post approved journals to the ledger.",
        ("GROUP_FD", "FD", "FC", "FM"),
    ),
    (
        "gl.ledger.read",
        "general_ledger",
        "View the account ledger and the trial balance.",
        _LEDGER_READERS,
    ),
)

GL_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

GL_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        GL_ROLE_PERMISSIONS[_role] = (*GL_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_gl_access(session: Session) -> None:
    """Add the Day 2 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in GL_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in GL_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
