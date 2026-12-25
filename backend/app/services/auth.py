import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, hash_token, new_session_token, verify_password
from app.database.base import utc_now
from app.models import AuditLog, Company, Department, User, UserSession
from app.permissions.access import AccessContext
from app.schemas.auth import Me, MeRole, MeUser
from app.schemas.common import CompanyRef, DepartmentCodeRef

SESSION_COOKIE = "nsimbe_session"

# Verified against when the username is unknown, so timing does not reveal which users exist.
_DUMMY_HASH = hash_password("nsimbe-dummy-password")


def cookie_secure() -> bool:
    """Secure flag for the session cookie. Local http dev leaves NSIMBE_COOKIE_SECURE unset."""
    return os.environ.get("NSIMBE_COOKIE_SECURE", "").strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class LoginResult:
    token: str
    expires_at: datetime
    user: User


def _audit(db: Session, action: str, actor: User | None, detail: dict[str, object]) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            company_id=actor.home_company_id if actor else None,
            action=action,
            entity_type="user",
            entity_id=str(actor.id) if actor else None,
            detail_json=json.dumps(detail, sort_keys=True),
        )
    )


def _failure_reason(user: User | None, password_ok: bool) -> str:
    if user is None:
        return "unknown_user"
    return "bad_password" if not password_ok else "inactive_user"


def login(db: Session, username: str, password: str) -> LoginResult | None:
    """Verify credentials. Success creates a session row (token hash only); failure gives None."""
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    password_ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok or not user.is_active:
        # Raw text is logged only for a real username: a password typed into the username
        # field must never reach the audit log.
        who: dict[str, object] = (
            {"username": user.username}
            if user
            else {"username_known": False, "attempted_length": len(username)}
        )
        detail = {**who, "reason": _failure_reason(user, password_ok)}
        _audit(db, "auth.login.failed", user, detail)
        db.commit()
        return None
    now = utc_now()
    token = new_session_token()
    expires_at = now + timedelta(hours=get_settings().session_ttl_hours)
    db.add(
        UserSession(
            token_hash=hash_token(token), user_id=user.id, created_at=now, expires_at=expires_at
        )
    )
    user.last_login_at = now
    _audit(db, "auth.login.succeeded", user, {"username": user.username})
    db.commit()
    return LoginResult(token=token, expires_at=expires_at, user=user)


def resolve_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    """The live session and its active user for a cookie token, else None."""
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utc_now(),
            User.is_active.is_(True),
        )
    ).first()
    return (row[0], row[1]) if row else None


def logout(db: Session, access: AccessContext) -> None:
    access.session.revoked_at = utc_now()
    db.add(access.session)
    _audit(db, "auth.logout", access.user, {"username": access.user.username})
    db.commit()


def build_me(db: Session, access: AccessContext) -> Me:
    user = access.user
    home = db.get(Company, user.home_company_id)
    department = db.get(Department, user.department_id)
    return Me(
        user=MeUser(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            email=user.email,
            job_title=user.job_title,
            home_company=CompanyRef(id=home.id, code=home.code, short_name=home.short_name),
            department=DepartmentCodeRef(code=department.code, name=department.name),
        ),
        roles=[
            MeRole(
                role_code=a.role_code,
                role_name=a.role_name,
                company=None
                if a.company_id is None
                else CompanyRef(
                    id=a.company_id, code=a.company_code, short_name=a.company_short_name
                ),
            )
            for a in access.assignments
        ],
        permissions=sorted(access.permissions),
        has_group_scope=access.has_group_scope,
        accessible_company_ids=sorted(access.accessible_company_ids),
        permissions_by_company={
            str(company_id): sorted(access.permissions_for(company_id))
            for company_id in sorted(access.accessible_company_ids)
        },
    )
