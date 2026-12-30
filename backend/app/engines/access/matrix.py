"""The role x permission matrix and effective access per user and company (Day 9, AC8).

Both views are read from the live tables. Effective access reuses `load_access` (the code the API
uses for every request): role assignments valid today, group-scope assignments only for roles that
allow them, group-scope grants applying in every company. This module adds only the question
"which of the user's roles gives each permission in this company".
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models import Company, Permission, Role, RolePermission, User, UserSession
from app.permissions.access import AccessContext, load_access


@dataclass(frozen=True)
class RolePermissionMatrix:
    """`grants[role_code]` is the set of permission codes the role holds."""

    roles: tuple[tuple[str, str], ...]  # (code, name), in code order
    permissions: tuple[tuple[str, str], ...]  # (code, module), in code order
    grants: dict[str, frozenset[str]]

    def holds(self, role_code: str, permission_code: str) -> bool:
        return permission_code in self.grants.get(role_code, frozenset())

    def roles_with(self, permission_code: str) -> list[str]:
        return [code for code, _name in self.roles if self.holds(code, permission_code)]


@dataclass(frozen=True)
class UserCompanyAccess:
    """What one user can do in one company: the roles in force there and, for each permission,
    which of those roles gives it."""

    user_id: int
    username: str
    full_name: str
    company_id: int
    company_code: str
    roles: tuple[str, ...]
    permission_roles: dict[str, tuple[str, ...]]

    @property
    def permissions(self) -> frozenset[str]:
        return frozenset(self.permission_roles)


def role_permission_matrix(session: Session) -> RolePermissionMatrix:
    roles = tuple(session.execute(select(Role.code, Role.name).order_by(Role.code)).all())
    permissions = tuple(
        session.execute(select(Permission.code, Permission.module).order_by(Permission.code)).all()
    )
    grants: dict[str, set[str]] = {code: set() for code, _name in roles}
    for role_code, permission_code in session.execute(
        select(Role.code, Permission.code)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    ):
        grants[role_code].add(permission_code)
    return RolePermissionMatrix(
        roles, permissions, {code: frozenset(codes) for code, codes in grants.items()}
    )


def access_context(session: Session, user: User) -> AccessContext:
    """The user's access resolved exactly as the API resolves it for a request. The session row
    is a transient object (never added to the database); only `load_access` reads the user."""
    transient = UserSession(user_id=user.id, token_hash="", expires_at=utc_now())
    return load_access(session, transient, user)


def user_company_access(
    session: Session,
    user: User,
    grants: dict[str, frozenset[str]],
    companies: dict[int, str],
    company_id: int | None = None,
) -> list[UserCompanyAccess]:
    ctx = access_context(session, user)
    rows = []
    for cid in sorted(ctx.accessible_company_ids):
        if company_id is not None and cid != company_id:
            continue
        in_force = [a for a in ctx.assignments if a.company_id is None or a.company_id == cid]
        permission_roles: dict[str, set[str]] = {}
        for assignment in in_force:
            for code in grants.get(assignment.role_code, frozenset()):
                permission_roles.setdefault(code, set()).add(assignment.role_code)
        rows.append(
            UserCompanyAccess(
                user_id=user.id,
                username=user.username,
                full_name=user.full_name,
                company_id=cid,
                company_code=companies[cid],
                roles=tuple(sorted({a.role_code for a in in_force})),
                permission_roles={
                    code: tuple(sorted(roles)) for code, roles in sorted(permission_roles.items())
                },
            )
        )
    return rows


def effective_access(
    session: Session, company_id: int | None = None, *, active_only: bool = True
) -> list[UserCompanyAccess]:
    """Effective permissions per user per company (users with no role in force are omitted),
    ordered by username then company code."""
    grants = role_permission_matrix(session).grants
    companies = dict(session.execute(select(Company.id, Company.code)).all())
    query = select(User).order_by(User.username)
    if active_only:
        query = query.where(User.is_active.is_(True))
    rows: list[UserCompanyAccess] = []
    for user in session.scalars(query):
        rows.extend(user_company_access(session, user, grants, companies, company_id))
    return sorted(rows, key=lambda r: (r.username, r.company_code))
