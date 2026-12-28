"""Day 6 permissions and which roles hold them (docs/architecture/day-06-plan.md, "Permissions
added on Day 6"). Days 1 to 5 access modules are unchanged; the seed calls `insert_day6_access`
after `insert_day5_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN, EMPLOYEE and the AP and AR officers hold no project-finance read (the AR officer gets
`projects.retention.prepare` and sees retention through it); AUDITOR is read-only. Existing
`projects.read`, `contracts.read` and `contracts.manage` are unchanged.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        "projects.finance.read",
        "projects",
        "View project finance: budgets, actual costs, commitments, variations, forecasts, "
        "billing and WIP, retention and the project margin.",
        ("GROUP_FD", "FD", "FC", "FM", "PROJECT_ACCOUNTANT", "PROJECT_MANAGER", "AUDITOR"),
    ),
    (
        "projects.budgets.prepare",
        "projects",
        "Prepare the original budget of a project.",
        ("FC", "PROJECT_ACCOUNTANT"),
    ),
    (
        "projects.take_on.prepare",
        "projects",
        "Prepare a project take-on (job-cost history brought forward at go-live).",
        ("FC", "PROJECT_ACCOUNTANT"),
    ),
    (
        "projects.forecasts.prepare",
        "projects",
        "Prepare a project cost-to-complete forecast.",
        ("PROJECT_ACCOUNTANT", "PROJECT_MANAGER"),
    ),
    (
        "projects.variations.prepare",
        "projects",
        "Prepare a project variation (change to contract value and budget).",
        ("PROJECT_ACCOUNTANT", "PROJECT_MANAGER"),
    ),
    (
        "projects.wip.prepare",
        "projects",
        "Prepare a work-in-progress valuation of a project at a period end.",
        ("PROJECT_ACCOUNTANT",),
    ),
    (
        "projects.retention.prepare",
        "projects",
        "Prepare a retention release on a certificate.",
        ("PROJECT_ACCOUNTANT", "AR_OFFICER"),
    ),
    (
        "projects.finance.approve",
        "projects",
        "Approve or reject a budget, take-on, variation, forecast, WIP valuation or retention "
        "release prepared by someone else.",
        ("GROUP_FD", "FD", "FC", "FM"),
    ),
)

DAY6_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY6_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY6_ROLE_PERMISSIONS[_role] = (*DAY6_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day6_access(session: Session) -> None:
    """Add the Day 6 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY6_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY6_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
