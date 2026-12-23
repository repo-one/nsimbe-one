from dataclasses import dataclass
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

    def can_access(self, company_id: int) -> bool:
        return company_id in self.accessible_company_ids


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
    permissions = frozenset(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(UserRole, UserRole.role_id == RolePermission.role_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id == user.id, effective_assignment(), *valid_on(day))
        )
    )
    has_group_scope = any(a.company_id is None for a in assignments)
    if has_group_scope:
        accessible = frozenset(db.scalars(select(Company.id)))
    else:
        accessible = frozenset(a.company_id for a in assignments)
    return AccessContext(user, session, assignments, permissions, has_group_scope, accessible)
