from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Company, Permission, Role, RolePermission, User, UserRole, UserSession


def today() -> date:
    """Current UTC calendar date; role assignments are judged against it."""
    return datetime.now(UTC).date()


@dataclass(frozen=True)
class RoleAssignment:
    role_code: str
    role_name: str
    company_id: int | None
    company_code: str | None
    company_short_name: str | None


@dataclass(frozen=True)
class AccessContext:
    """Who the caller is and what they may see, resolved from the database per request."""

    user: User
    session: UserSession
    assignments: tuple[RoleAssignment, ...]
    permissions: frozenset[str]
    has_group_scope: bool
    accessible_company_ids: frozenset[int]
    # Permissions granted by group-scope assignments (they apply in every company) and by
    # company-scoped assignments, per company. `permissions` is the union of both.
    group_permissions: frozenset[str] = frozenset()
    company_permissions: dict[int, frozenset[str]] = field(default_factory=dict)

    def can_access(self, company_id: int) -> bool:
        return company_id in self.accessible_company_ids

    def permissions_for(self, company_id: int) -> frozenset[str]:
        """Permissions the caller holds in one company (group-scope grants count everywhere)."""
        if not self.can_access(company_id):
            return frozenset()
        return self.group_permissions | self.company_permissions.get(company_id, frozenset())

    def has_permission(self, company_id: int, code: str) -> bool:
        return code in self.permissions_for(company_id)


def valid_on(day: date):
    """SQL conditions selecting user_roles rows that are valid on `day`."""
    return (
        UserRole.valid_from <= day,
        or_(UserRole.valid_to.is_(None), UserRole.valid_to >= day),
    )


def effective_assignment():
    """SQL condition: a NULL-company (group-scope) assignment counts only if the role allows it."""
    return or_(UserRole.company_id.is_not(None), Role.allows_group_scope.is_(True))


def load_access(db: Session, session: UserSession, user: User) -> AccessContext:
    day = today()
    rows = db.execute(
        select(Role.code, Role.name, UserRole.company_id, Company.code, Company.short_name)
        .join(UserRole, UserRole.role_id == Role.id)
        .outerjoin(Company, Company.id == UserRole.company_id)
        .where(UserRole.user_id == user.id, effective_assignment(), *valid_on(day))
        .order_by(Role.code, Company.code)
    ).all()
    assignments = tuple(RoleAssignment(*row) for row in rows)
    grants = db.execute(
        select(UserRole.company_id, Permission.code)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user.id, effective_assignment(), *valid_on(day))
    ).all()
    group_permissions = frozenset(code for company_id, code in grants if company_id is None)
    by_company: dict[int, set[str]] = {}
    for company_id, code in grants:
        if company_id is not None:
            by_company.setdefault(company_id, set()).add(code)
    permissions = frozenset(code for _company_id, code in grants)
    has_group_scope = any(a.company_id is None for a in assignments)
    if has_group_scope:
        accessible = frozenset(db.scalars(select(Company.id)))
    else:
        accessible = frozenset(a.company_id for a in assignments)
    return AccessContext(
        user,
        session,
        assignments,
        permissions,
        has_group_scope,
        accessible,
        group_permissions,
        {company_id: frozenset(codes) for company_id, codes in by_company.items()},
    )
