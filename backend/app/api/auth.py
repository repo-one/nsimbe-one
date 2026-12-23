from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.errors import UNAUTHENTICATED
from app.database.base import utc_now
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas.auth import LoginRequest, Me
from app.schemas.common import ErrorResponse
from app.services import auth as auth_service
from app.services.errors import invalid_credentials

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=Me,
    summary="Log in",
    description=(
        "Verifies the credentials and sets the HttpOnly `nsimbe_session` cookie. "
        "Unknown user, wrong password and inactive user all return the same 401."
    ),
    responses={401: {"model": ErrorResponse, "description": "Invalid credentials."}},
)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)) -> Me:
    result = auth_service.login(db, body.username, body.password)
    if result is None:
        raise invalid_credentials()
    response.set_cookie(
        auth_service.SESSION_COOKIE,
        result.token,
        max_age=int((result.expires_at - utc_now()).total_seconds()),
        path="/",
        httponly=True,
        samesite="lax",
        secure=auth_service.cookie_secure(),
    )
    return auth_service.build_me(db, current_access(db, result.token))


@router.post(
    "/logout",
    status_code=204,
    summary="Log out",
    description="Revokes the current session and clears the session cookie.",
    responses=UNAUTHENTICATED,
)
def logout(
    db: Session = Depends(get_db),
    access: AccessContext = Depends(current_access),
) -> Response:
    auth_service.logout(db, access)
    response = Response(status_code=204)
    response.delete_cookie(auth_service.SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response


@router.get(
    "/me",
    response_model=Me,
    summary="Current user",
    description="The signed-in user with roles, permissions and accessible company ids.",
    responses=UNAUTHENTICATED,
)
def me(db: Session = Depends(get_db), access: AccessContext = Depends(current_access)) -> Me:
    return auth_service.build_me(db, access)
