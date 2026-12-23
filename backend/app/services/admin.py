from collections import defaultdict

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Company,
    Department,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.permissions.access import AccessContext, effective_assignment, today, valid_on
from app.schemas.admin import Role as RoleSchema
from app.schemas.admin import UserRoleSummary, UserSummary
from app.schemas.common import CompanyRef, DepartmentCodeRef
from app.services.organisation import require_company_access


def _visible_users_condition(access: AccessContext, company_id: int | None):
    """SQL condition for the users a caller may see.

    A user is in scope when their home company is a scoped company, or they hold a currently
    valid role assignment in one. Group-scope callers have every company in scope, so they see
    every user; an unfiltered entity caller never sees users of other entities.
    """
    company_ids = [company_id] if company_id is not None else sorted(access.accessible_company_ids)
    holders = (
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.company_id.in_(company_ids), effective_assignment(), *valid_on(today()))
    )
    return or_(User.home_company_id.in_(company_ids), User.id.in_(holders))


def list_users(db: Session, access: AccessContext, company_id: int | None) -> list[UserSummary]:
    if company_id is not None:
        require_company_access(access, company_id)
    rows = db.execute(
        select(User, Company, Department)
        .join(Company, Company.id == User.home_company_id)
        .join(Department, Department.id == User.department_id)
        .where(_visible_users_condition(access, company_id))
        .order_by(User.username)
    ).all()
    user_ids = [user.id for user, _, _ in rows]
    roles_by_user: dict[int, list[UserRoleSummary]] = defaultdict(list)
    role_rows = db.execute(
        select(UserRole.user_id, Role.code, Role.name, UserRole.company_id, Company.code)
        .join(Role, Role.id == UserRole.role_id)
        .outerjoin(Company, Company.id == UserRole.company_id)
        .where(UserRole.user_id.in_(user_ids), effective_assignment(), *valid_on(today()))
        .order_by(Role.code, Company.code)
    ).all()
    for user_id, role_code, role_name, role_company_id, company_code in role_rows:
        # Roles held in companies the caller cannot see are not disclosed.
        if role_company_id is None or access.can_access(role_company_id):
            roles_by_user[user_id].append(
                UserRoleSummary(role_code=role_code, role_name=role_name, company_code=company_code)
            )
    return [
        UserSummary(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            email=user.email,
            job_title=user.job_title,
            home_company=CompanyRef(id=home.id, code=home.code, short_name=home.short_name),
            department=DepartmentCodeRef(code=dept.code, name=dept.name),
            roles=roles_by_user[user.id],
            is_active=user.is_active,
            last_login_at=user.last_login_at,
        )
        for user, home, dept in rows
    ]


def list_roles(db: Session, access: AccessContext) -> list[RoleSchema]:
    permissions_by_role: dict[int, list[str]] = defaultdict(list)
    for role_id, code in db.execute(
        select(RolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .order_by(Permission.code)
    ):
        permissions_by_role[role_id].append(code)
    # Count exactly the holders the caller sees in GET /users, through the roles shown there.
    scope = or_(
        UserRole.company_id.is_(None), UserRole.company_id.in_(access.accessible_company_ids)
    )
    counts = dict(
        db.execute(
            select(UserRole.role_id, func.count(func.distinct(UserRole.user_id)))
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id.in_(select(User.id).where(_visible_users_condition(access, None))),
                scope,
                effective_assignment(),
                *valid_on(today()),
            )
            .group_by(UserRole.role_id)
        ).all()
    )
    return [
        RoleSchema(
            code=role.code,
            name=role.name,
            description=role.description,
            allows_group_scope=role.allows_group_scope,
            permissions=permissions_by_role[role.id],
            user_count=counts.get(role.id, 0),
        )
        for role in db.scalars(select(Role).order_by(Role.code))
    ]
