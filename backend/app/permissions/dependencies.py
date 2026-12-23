from collections.abc import Callable

from fastapi import Cookie, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.permissions.access import AccessContext, load_access
from app.services.auth import SESSION_COOKIE, resolve_session
from app.services.errors import forbidden, not_authenticated


def current_access(
    db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> AccessContext:
    """Resolve the session cookie to an access context, or raise 401 not_authenticated."""
    if not token:
        raise not_authenticated()
    resolved = resolve_session(db, token)
    if resolved is None:
        raise not_authenticated()
    session, user = resolved
    return load_access(db, session, user)


def require_permission(code: str) -> Callable[[AccessContext], AccessContext]:
    """Dependency factory: 401 without a session, 403 forbidden without the permission."""

    def dependency(access: AccessContext = Depends(current_access)) -> AccessContext:
        if code not in access.permissions:
            raise forbidden()
        return access

    return dependency


COMPANIES_READ = Depends(require_permission("companies.read"))
ORG_READ = Depends(require_permission("org.read"))
PERIODS_READ = Depends(require_permission("periods.read"))
CURRENCIES_READ = Depends(require_permission("currencies.read"))
USERS_READ = Depends(require_permission("users.read"))
ROLES_READ = Depends(require_permission("roles.read"))
