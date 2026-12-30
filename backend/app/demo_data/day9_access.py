"""Day 9 permissions and which roles hold them (docs/architecture/day-09-plan.md, "Permissions
added on Day 9"). Days 1 to 8 access modules are unchanged; the seed calls `insert_day9_access`
after `insert_day8_access`.

The grants are judged per company at run time (a user's role assignment carries the company).
SYS_ADMIN holds only `access.read`, `backups.read` and `backups.manage`: it runs and verifies
backups and can read the access reports, but holds no finance, audit or control permission.
AUDITOR reads, exports, tests the access review (`controls.test`, enforced by the control) and
raises and closes findings (`findings.raise`, `findings.close`); it changes nothing else.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission
from app.permissions import codes

_AUDIT_VIEWERS = ("GROUP_FD", "FD", "FC", "AUDITOR")
_CONTROL_READERS = ("GROUP_FD", "FD", "FC", "FM", "AUDITOR")

# (code, module, description, roles holding it), in the order of the plan table.
_CATALOGUE = (
    (
        codes.AUDIT_READ,
        "audit",
        "View the audit log, filter it and open the audit trail of a record.",
        _AUDIT_VIEWERS,
    ),
    (
        codes.AUDIT_EXPORT,
        "audit",
        "Export the filtered audit log as CSV.",
        _AUDIT_VIEWERS,
    ),
    (
        codes.CONTROLS_READ,
        "controls",
        "View the control register, the live status of a control for a period, the stored "
        "results and the period close page.",
        _CONTROL_READERS,
    ),
    (
        codes.CONTROLS_TEST,
        "controls",
        "Record a manual control test (sample, steps, result), attach evidence and submit it for "
        "sign-off. The auditor may test only the access review.",
        ("FC", "FM", "AUDITOR"),
    ),
    (
        codes.CONTROLS_SIGNOFF,
        "controls",
        "Accept or return a manual control test recorded by someone else.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        codes.PERIODS_CLOSE,
        "periods",
        "Attempt to close a financial period: evaluate every close control and, if all pass, "
        "close the period.",
        ("GROUP_FD", "FD", "FC"),
    ),
    (
        codes.PERIODS_REOPEN,
        "periods",
        "Reopen the latest closed period with a reason, if you are not the person who closed it.",
        ("GROUP_FD", "FD"),
    ),
    (
        codes.FINDINGS_READ,
        "findings",
        "View audit findings, their actions and evidence.",
        _CONTROL_READERS,
    ),
    (
        codes.FINDINGS_RAISE,
        "findings",
        "Raise an audit finding, optionally linked to a control, a control test or a close "
        "attempt.",
        ("AUDITOR",),
    ),
    (
        codes.FINDINGS_CLOSE,
        "findings",
        "Verify the remediation of an audit finding and close it (not the finding's owner).",
        ("AUDITOR",),
    ),
    (
        codes.FINDINGS_RESPOND,
        "findings",
        "Respond to a finding assigned to you: add actions with owners and due dates, complete "
        "them and attach evidence.",
        ("FD", "FC", "FM"),
    ),
    (
        codes.COMPLIANCE_READ,
        "compliance",
        "View the compliance calendar: obligations, due dates and status.",
        ("GROUP_FD", "FD", "FC", "FM", "HR_PAYROLL", "AUDITOR"),
    ),
    (
        codes.COMPLIANCE_COMPLETE,
        "compliance",
        "Mark a compliance obligation complete with a reference or evidence.",
        ("FC", "FM", "HR_PAYROLL"),
    ),
    (
        codes.ACCESS_READ,
        "access",
        "View the role and permission matrix, effective access per user, the segregation-of-duties "
        "conflict report and the approval matrix.",
        ("GROUP_FD", "FD", "FC", "AUDITOR", "SYS_ADMIN"),
    ),
    (
        codes.BACKUPS_READ,
        "backups",
        "View the backup history and each backup's verification status.",
        ("GROUP_FD", "FD", "FC", "AUDITOR", "SYS_ADMIN"),
    ),
    (
        codes.BACKUPS_MANAGE,
        "backups",
        "Create a database backup and verify it by restoring it into a temporary database.",
        ("SYS_ADMIN",),
    ),
)

DAY9_PERMISSIONS = tuple(
    {"code": code, "module": module, "description": description}
    for code, module, description, _roles in _CATALOGUE
)

DAY9_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {}
for _code, _module, _description, _roles in _CATALOGUE:
    for _role in _roles:
        DAY9_ROLE_PERMISSIONS[_role] = (*DAY9_ROLE_PERMISSIONS.get(_role, ()), _code)


def insert_day9_access(session: Session) -> None:
    """Add the Day 9 permissions and grants; roles must already exist (insert_access ran)."""
    session.add_all(Permission(**row) for row in DAY9_PERMISSIONS)
    session.flush()
    role_ids = dict(session.execute(select(Role.code, Role.id)).all())
    permission_ids = dict(session.execute(select(Permission.code, Permission.id)).all())
    session.add_all(
        RolePermission(role_id=role_ids[role_code], permission_id=permission_ids[permission_code])
        for role_code, permission_codes in DAY9_ROLE_PERMISSIONS.items()
        for permission_code in permission_codes
    )
    session.flush()
