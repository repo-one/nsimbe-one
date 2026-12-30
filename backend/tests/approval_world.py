"""Day 9 (P4) helper for the engine-level test worlds (no tests in this module).

The approval-matrix hooks fail closed: an approval needs a band for the company and document type
AND an approver who holds one of the band's roles in that company. The engine worlds (built on
`gl_world`) have users but neither roles nor bands, so their template builders call
`install_approval_controls`, which seeds the real bands (`seed_approval_matrix`) and gives the
named users (default: every user) the roles FD and FC in every company. Together FD and FC are
today's approvers of every hooked document type (FC alone for the finance stage of an expense
claim); only FD sits in the upper band, so an amount above a company's threshold still needs FD.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import access
from app.demo_data.access_controls import seed_approval_matrix
from app.models import Company, Role, User, UserRole

WORLD_ROLES = ("FD", "FC")
VALID_FROM = date(2025, 1, 1)


def ensure_roles(session: Session) -> dict[str, int]:
    """The Day 1 role rows (inserted when missing); role code -> id."""
    have = dict(session.execute(select(Role.code, Role.id)).all())
    for row in access.ROLES:
        if row["code"] not in have:
            role = Role(**row)
            session.add(role)
            session.flush()
            have[row["code"]] = role.id
    return have


def grant_roles(
    session: Session,
    usernames: tuple[str, ...] | None = None,
    roles: tuple[str, ...] = WORLD_ROLES,
    companies: tuple[str, ...] | None = None,
) -> None:
    """Company-scoped assignments of `roles` to the users in every (or the named) company, skipping
    the ones that already exist."""
    role_ids = ensure_roles(session)
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    query = select(User)
    if usernames is not None:
        query = query.where(User.username.in_(usernames))
    for user in session.scalars(query).all():
        for role in roles:
            for code, company_id in company_ids.items():
                if companies is not None and code not in companies:
                    continue
                exists = session.scalars(
                    select(UserRole.id).where(
                        UserRole.user_id == user.id,
                        UserRole.role_id == role_ids[role],
                        UserRole.company_id == company_id,
                    )
                ).first()
                if exists is None:
                    session.add(
                        UserRole(
                            user_id=user.id,
                            role_id=role_ids[role],
                            company_id=company_id,
                            valid_from=VALID_FROM,
                        )
                    )
    session.flush()


def install_approval_controls(
    session: Session,
    usernames: tuple[str, ...] | None = None,
    roles: tuple[str, ...] = WORLD_ROLES,
) -> None:
    """Seed the approval matrix and give the users approver roles (see the module docstring)."""
    seed_approval_matrix(session)
    grant_roles(session, usernames, roles)
