"""Access views (Day 9): role x permission matrix, effective access, SoD, approval matrix."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED
from app.api.params import CompanyId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import access as schemas
from app.services import access as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
ReadOnly = " Read-only: access and the matrix change by migration or seed, not in the application."


@router.get(
    "/access/role-permissions",
    response_model=schemas.RolePermissionMatrix,
    tags=["access"],
    summary="The role x permission matrix",
    description="Needs `access.read` in at least one company. Every role with the permissions it "
    "holds and every permission with the roles that hold it, read live from the grants." + ReadOnly,
    responses=PROTECTED,
)
def role_permissions(db: Session = Db, access: AccessContext = Access):
    return service.role_permissions(db, access)


@router.get(
    "/access/users",
    response_model=schemas.UserAccessPage,
    tags=["access"],
    summary="Effective access per user in a company",
    description="Needs `access.read` in the company. For each active user with a role in force "
    "there today: the roles and every permission they give in that company (group-scope roles "
    "count in every company)." + ReadOnly,
    responses=PROTECTED,
)
def access_users(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.users(db, access, company_id)


@router.get(
    "/access/sod-conflicts",
    response_model=schemas.SodConflictPage,
    tags=["access"],
    summary="Segregation-of-duties conflicts in a company",
    description="Needs `access.read` in the company. Each user who effectively holds both "
    "permissions of a rule, with its risk and whether a per-document check mitigates it "
    "(`mitigated` or `unmitigated`). Computed live; nothing is stored." + ReadOnly,
    responses=PROTECTED,
)
def sod_conflicts(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.sod_conflicts(db, access, company_id)


@router.get(
    "/approval-matrix",
    response_model=schemas.ApprovalMatrixPage,
    tags=["access"],
    summary="The approval matrix of a company",
    description="Needs `access.read` in the company. For each document type the amount bands "
    "(functional currency, inclusive) and the roles that may approve in each. Enforced by the "
    "approve action of every hooked document type (403 `approval_limit_exceeded`). The "
    "thresholds are synthetic demonstration values." + ReadOnly,
    responses=PROTECTED,
)
def approval_matrix(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.approval_matrix(db, access, company_id)
