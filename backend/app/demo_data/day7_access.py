"""Day 7 permissions and which roles hold them (docs/architecture/day-07-plan.md, "Permissions added
on Day 7"). Days 1 to 6 access modules are unchanged; the seed calls `insert_day7_access` after
`insert_day6_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN holds none of them; AUDITOR is read-only (read permissions only). `expenses.claim` and
`procurement.requisitions.create` go to every role that can have a linked employee (every role
except AUDITOR and SYS_ADMIN, EMPLOYEE included). `expenses.manager.approve` is also judged by the
line-manager link at run time (the engine), so the role grant covers only PROJECT_MANAGER and FM.
The pay fields of an employee need `payroll.read`: PROJECT_MANAGER and PROJECT_ACCOUNTANT hold
`workforce.employees.read` for name, role and cost centre only.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission

# Every role except the two that can have no linked employee and no claim or requisition.
_CLAIMANT_ROLES = (
    "GROUP_FD",
    "FD",
    "FC",
    "FM",
    "AP_OFFICER",
    "AR_OFFICER",
    "TREASURY_ANALYST",
    "PROJECT_ACCOUNTANT",
    "PROJECT_MANAGER",
    "HR_PAYROLL",
    "EMPLOYEE",
)

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        "workforce.employees.read",
        "workforce",
        "View employees: name, job title, department, cost centre and line manager (pay fields "
        "need payroll.read).",
        (
            "GROUP_FD",
            "FD",
            "FC",
            "FM",
            "HR_PAYROLL",
            "AUDITOR",
            "PROJECT_MANAGER",
            "PROJECT_ACCOUNTANT",
        ),
    ),
    (
        "workforce.employees.manage",
        "workforce",
        "Create and edit employees, salary history, standard pay elements and allocation shares.",
        ("HR_PAYROLL",),
    ),
    (
        "payroll.read",
        "payroll",
        "View payroll runs, payslips, employee pay, liabilities, loans and the cost allocation.",
        ("GROUP_FD", "FD", "FC", "HR_PAYROLL", "AUDITOR"),
    ),
    (
        "payroll.prepare",
        "payroll",
        "Create, calculate and submit a payroll run.",
        ("HR_PAYROLL",),
    ),
    (
        "payroll.approve",
        "payroll",
        "Approve or reject a payroll run prepared by someone else, which posts it, and adopt the "
        "net pay journal.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        "expenses.claim",
        "expenses",
        "Create and submit expense claims for yourself (a linked employee is needed).",
        _CLAIMANT_ROLES,
    ),
    (
        "expenses.read",
        "expenses",
        "View all expense claims and reimbursement batches of the company.",
        ("GROUP_FD", "FD", "FC", "FM", "AP_OFFICER", "HR_PAYROLL", "AUDITOR"),
    ),
    (
        "expenses.manager.approve",
        "expenses",
        "Approve or reject an expense claim as the line manager (also judged by the line-manager "
        "link), never your own claim.",
        ("PROJECT_MANAGER", "FM"),
    ),
    (
        "expenses.finance.approve",
        "expenses",
        "Give the finance approval of an expense claim, which posts it; not your own claim and "
        "not as the manager approver of the same claim.",
        ("FC", "FM"),
    ),
    (
        "expenses.reimburse.prepare",
        "expenses",
        "Prepare an expense reimbursement batch from approved, unpaid claims.",
        ("AP_OFFICER",),
    ),
    (
        "expenses.reimburse.approve",
        "expenses",
        "Approve or reject an expense reimbursement batch prepared by someone else, which posts "
        "the payment.",
        ("FC", "FM"),
    ),
    (
        "procurement.requisitions.create",
        "procurement",
        "Raise and submit a purchase requisition.",
        _CLAIMANT_ROLES,
    ),
    (
        "procurement.requisitions.approve",
        "procurement",
        "Approve or reject a purchase requisition raised by someone else (budget holder).",
        ("FM", "FC", "PROJECT_MANAGER"),
    ),
)

DAY7_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY7_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY7_ROLE_PERMISSIONS[_role] = (*DAY7_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day7_access(session: Session) -> None:
    """Add the Day 7 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY7_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY7_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
