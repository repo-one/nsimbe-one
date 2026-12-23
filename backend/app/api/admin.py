from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import FORBIDDEN, NOT_FOUND, UNAUTHENTICATED
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import ROLES_READ, USERS_READ
from app.schemas.admin import Role, UserSummary
from app.services import admin as service

router = APIRouter(tags=["administration"])


@router.get(
    "/users",
    response_model=list[UserSummary],
    summary="List users",
    description=(
        "Users whose home company or role assignment is in a company the caller can access. "
        "`company_id` narrows further (404 if inaccessible)."
    ),
    responses={**UNAUTHENTICATED, **FORBIDDEN, **NOT_FOUND},
)
def list_users(
    company_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    access: AccessContext = USERS_READ,
) -> list[UserSummary]:
    return service.list_users(db, access, company_id)


@router.get(
    "/roles",
    response_model=list[Role],
    summary="List roles",
    description=(
        "Roles with their permission codes and the number of users the caller can see "
        "who currently hold each role."
    ),
    responses={**UNAUTHENTICATED, **FORBIDDEN},
)
def list_roles(
    db: Session = Depends(get_db),
    access: AccessContext = ROLES_READ,
) -> list[Role]:
    return service.list_roles(db, access)
