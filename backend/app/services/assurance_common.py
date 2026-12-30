"""Helpers shared by the Day 9 services (close, controls, audit, findings, compliance, access,
backups, attachments): role lookups, who may see which audit rows, and JSON helpers.

Permissions stay per company (`AccessContext.permissions_for`); the few permission-independent
questions (which ROLES a caller holds, for the auditor-only access review and for audit rows
that belong to no company) are answered here from the caller's resolved role assignments.
"""

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, Role, RolePermission, User
from app.permissions.access import AccessContext
from app.services.documents import Users

AUDITOR = "AUDITOR"
SYS_ADMIN = "SYS_ADMIN"
UNSCOPED_AUDIT_ROLES = (AUDITOR, SYS_ADMIN)


def held(access: AccessContext, company_id: int) -> frozenset[str]:
    return access.permissions_for(company_id)


def roles_in_force(access: AccessContext, company_id: int) -> set[str]:
    """Role codes the caller holds in the company today (group-scope roles count everywhere)."""
    return {
        a.role_code
        for a in access.assignments
        if a.company_id is None or a.company_id == company_id
    }


def roles_granting(db: Session, role_codes: set[str], permission: str) -> set[str]:
    """Those of `role_codes` whose role holds `permission`."""
    if not role_codes:
        return set()
    return set(
        db.scalars(
            select(Role.code)
            .join(RolePermission, RolePermission.role_id == Role.id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(Role.code.in_(sorted(role_codes)), Permission.code == permission)
        )
    )


def companies_with(access: AccessContext, permission: str) -> list[int]:
    """Companies in which the caller holds `permission`, in id order."""
    return sorted(c for c in access.accessible_company_ids if permission in held(access, c))


def sees_unscoped_audit_rows(access: AccessContext) -> bool:
    """Audit rows that belong to no company (logins, backups) are for the auditor and the
    system administrator only."""
    return any(a.role_code in UNSCOPED_AUDIT_ROLES for a in access.assignments)


def parse_json(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def parse_object(text: str | None) -> dict:
    value = parse_json(text)
    return value if isinstance(value, dict) else {}


def user_ref(users: Users, user_id: int | None):
    return users.ref(user_id)


def active_user(db: Session, user_id: int) -> User | None:
    user = db.get(User, user_id)
    return user if user is not None and user.is_active else None
