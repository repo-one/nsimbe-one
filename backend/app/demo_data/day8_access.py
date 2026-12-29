"""Day 8 permissions and which roles hold them (docs/architecture/day-08-plan.md, "Permissions
added on Day 8"). Days 1 to 7 access modules are unchanged; the seed calls `insert_day8_access`
after `insert_day7_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN holds none of them; AUDITOR reads and exports only (no prepare, issue, manage or
approve). `reports.projects.read` is also held by PROJECT_MANAGER, who therefore sees project
profitability but not the statements (`reports.read`).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission
from app.permissions import codes

_READERS = ("GROUP_FD", "FD", "FC", "FM", "PROJECT_ACCOUNTANT", "AUDITOR")

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        codes.REPORTS_READ,
        "reports",
        "View the financial statements (trial balance, profit and loss, balance sheet, cash "
        "flow), drill-down, KPIs and management accounts packs.",
        _READERS,
    ),
    (
        codes.REPORTS_PROJECTS_READ,
        "reports",
        "View the project profitability report for the projects of the company.",
        (*_READERS, "PROJECT_MANAGER"),
    ),
    (
        codes.REPORTS_EXPORT,
        "reports",
        "Export statements, budget versus actual, project profitability and forecasts as CSV, "
        "and a pack as a ZIP.",
        ("GROUP_FD", "FD", "FC", "FM", "AUDITOR"),
    ),
    (
        codes.MANAGEMENT_ACCOUNTS_PREPARE,
        "management_accounts",
        "Create, comment on and submit a management accounts pack for review.",
        ("FM", "FC"),
    ),
    (
        codes.MANAGEMENT_ACCOUNTS_ISSUE,
        "management_accounts",
        "Issue or return a management accounts pack prepared by someone else.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        codes.BUDGETS_READ,
        "budgets",
        "View budgets and the budget versus actual report.",
        _READERS,
    ),
    (
        codes.BUDGETS_MANAGE,
        "budgets",
        "Create, import, edit and submit a budget.",
        ("FM", "FC"),
    ),
    (
        codes.BUDGETS_APPROVE,
        "budgets",
        "Approve or reject a budget prepared by someone else.",
        ("GROUP_FD", "FD"),
    ),
    (
        codes.FORECASTS_READ,
        "forecasts",
        "View forecast versions, outturn and scenarios.",
        _READERS,
    ),
    (
        codes.FORECASTS_MANAGE,
        "forecasts",
        "Create, copy, edit and submit forecast versions; create and edit what-if scenarios.",
        ("FM", "FC"),
    ),
    (
        codes.FORECASTS_APPROVE,
        "forecasts",
        "Approve or reject a forecast version prepared by someone else.",
        ("GROUP_FD", "FD"),
    ),
)

DAY8_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY8_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY8_ROLE_PERMISSIONS[_role] = (*DAY8_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day8_access(session: Session) -> None:
    """Add the Day 8 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY8_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY8_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
