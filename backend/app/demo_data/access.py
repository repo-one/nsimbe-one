"""Roles, the Day 1 permission catalogue and which role holds which permission."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission

ROLES = (
    {
        "code": "GROUP_FD",
        "name": "Group Finance Director",
        "description": "Leads finance across the whole group and sees all three entities.",
        "allows_group_scope": True,
    },
    {
        "code": "FD",
        "name": "Finance Director",
        "description": "Leads finance for one legal entity and approves at entity level.",
        "allows_group_scope": False,
    },
    {
        "code": "FC",
        "name": "Financial Controller",
        "description": "Owns the ledger, month-end close and financial controls of one entity.",
        "allows_group_scope": False,
    },
    {
        "code": "FM",
        "name": "Finance Manager",
        "description": "Manages day-to-day finance operations and reporting for one entity.",
        "allows_group_scope": False,
    },
    {
        "code": "AP_OFFICER",
        "name": "Accounts Payable Officer",
        "description": "Processes supplier invoices and prepares payments for one entity.",
        "allows_group_scope": False,
    },
    {
        "code": "AR_OFFICER",
        "name": "Accounts Receivable Officer",
        "description": "Issues customer invoices and records receipts for one entity.",
        "allows_group_scope": False,
    },
    {
        "code": "TREASURY_ANALYST",
        "name": "Treasury Analyst",
        "description": "Monitors cash, bank balances and currency exposure; may work group-wide.",
        "allows_group_scope": True,
    },
    {
        "code": "PROJECT_ACCOUNTANT",
        "name": "Project Accountant",
        "description": "Tracks project costs, budgets and margins for one entity.",
        "allows_group_scope": False,
    },
    {
        "code": "HR_PAYROLL",
        "name": "HR/Payroll Officer",
        "description": "Maintains employee records and prepares payroll for one entity.",
        "allows_group_scope": False,
    },
    {
        "code": "AUDITOR",
        "name": "Auditor",
        "description": (
            "Independent read-only reviewer of records and controls; may work group-wide."
        ),
        "allows_group_scope": True,
    },
    {
        "code": "PROJECT_MANAGER",
        "name": "Project Manager",
        "description": "Runs construction projects and approves project spend and hours.",
        "allows_group_scope": False,
    },
    {
        "code": "EMPLOYEE",
        "name": "Employee",
        "description": "Ordinary staff member with basic read access to reference data.",
        "allows_group_scope": False,
    },
    {
        "code": "SYS_ADMIN",
        "name": "System Administrator",
        "description": "Administers users and roles; holds no finance approval permissions.",
        "allows_group_scope": True,
    },
)

PERMISSIONS = (
    {
        "code": "companies.read",
        "module": "organisation",
        "description": "View legal entities the user can access.",
    },
    {
        "code": "org.read",
        "module": "organisation",
        "description": "View departments and cost centres.",
    },
    {
        "code": "periods.read",
        "module": "calendar",
        "description": "View financial periods and their status.",
    },
    {
        "code": "currencies.read",
        "module": "reference",
        "description": "View the currency list.",
    },
    {
        "code": "users.read",
        "module": "administration",
        "description": "View users and their role assignments.",
    },
    {
        "code": "roles.read",
        "module": "administration",
        "description": "View roles and the permissions they hold.",
    },
)

_ALL_ROLE_PERMISSIONS = ("companies.read", "org.read", "periods.read", "currencies.read")
_ADMIN_PERMISSIONS = ("users.read", "roles.read")
_ADMIN_VISIBLE_ROLES = ("SYS_ADMIN", "GROUP_FD", "FD", "FC", "AUDITOR")

ROLE_PERMISSIONS = {
    role["code"]: _ALL_ROLE_PERMISSIONS
    + (_ADMIN_PERMISSIONS if role["code"] in _ADMIN_VISIBLE_ROLES else ())
    for role in ROLES
}


def insert_access(session: Session) -> None:
    session.add_all(Role(**row) for row in ROLES)
    session.add_all(Permission(**row) for row in PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
