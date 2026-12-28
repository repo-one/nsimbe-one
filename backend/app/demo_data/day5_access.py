"""Day 5 permissions and which roles hold them (docs/architecture/day-05-plan.md, "Permissions
added on Day 5"). Day 1's access.py, Day 2's gl_access.py, Day 3's day3_access.py and Day 4's
day4_access.py are unchanged; the seed calls `insert_day5_access` after `insert_day4_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN and EMPLOYEE hold none of these; AUDITOR is read-only (`fx.read`, `contracts.read`).
`fx.rates.read` (Day 3) keeps reading rates.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        "fx.read",
        "fx",
        "View FX positions and exposure, revaluations, the realised FX register, FX transactions, "
        "intercompany records, the cash position and the liquidity forecast.",
        ("GROUP_FD", "FD", "FC", "FM", "TREASURY_ANALYST", "AUDITOR"),
    ),
    (
        "fx.rates.manage",
        "fx",
        "Add exchange rates (insert-only: a rate is never edited or deleted).",
        ("FC", "TREASURY_ANALYST"),
    ),
    (
        "fx.revaluations.prepare",
        "fx",
        "Preview and prepare a period-end FX revaluation.",
        ("FC", "FM", "TREASURY_ANALYST"),
    ),
    (
        "fx.revaluations.approve",
        "fx",
        "Approve (and so post) or reject an FX revaluation prepared by someone else.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        "treasury.transactions.prepare",
        "treasury",
        "Prepare FX transactions (currency conversions and bank transfers).",
        ("FM", "TREASURY_ANALYST"),
    ),
    (
        "treasury.transactions.approve",
        "treasury",
        "Approve (and so post) or reject an FX transaction prepared by someone else.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        "treasury.intercompany.prepare",
        "treasury",
        "Prepare intercompany funding transfers.",
        ("FC", "TREASURY_ANALYST"),
    ),
    (
        "treasury.intercompany.approve",
        "treasury",
        "Approve (and so post) or reject an intercompany transfer prepared by someone else; "
        "needed in both companies.",
        ("GROUP_FD", "FD"),
    ),
    (
        "contracts.read",
        "contracts",
        "View customer contracts, milestones and the contract FX summary.",
        (
            "GROUP_FD",
            "FD",
            "FC",
            "FM",
            "TREASURY_ANALYST",
            "AUDITOR",
            "PROJECT_ACCOUNTANT",
            "PROJECT_MANAGER",
            "AR_OFFICER",
        ),
    ),
    (
        "contracts.manage",
        "contracts",
        "Register customer contracts and link milestones to invoices.",
        ("FC", "FM", "PROJECT_ACCOUNTANT"),
    ),
)

DAY5_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY5_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY5_ROLE_PERMISSIONS[_role] = (*DAY5_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day5_access(session: Session) -> None:
    """Add the Day 5 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY5_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY5_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
