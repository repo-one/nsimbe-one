"""Access schemas (Day 9, AC7 and AC8): the role x permission matrix, effective access per user and
company, the segregation-of-duties conflict report and the approval matrix. All read-only: access
and the matrix change by migration or seed, never in the application."""

from typing import Literal

from pydantic import BaseModel

from app.schemas.assurance_common import Actions


class RoleView(BaseModel):
    code: str
    name: str
    permissions: list[str]


class PermissionView(BaseModel):
    code: str
    module: str
    roles: list[str]


class RolePermissionMatrix(BaseModel):
    roles: list[RoleView]
    permissions: list[PermissionView]
    allowed_actions: Actions


class UserAccess(BaseModel):
    user_id: int
    username: str
    full_name: str
    company_id: int
    company_code: str
    roles: list[str]
    permissions: list[str]


class UserAccessPage(BaseModel):
    items: list[UserAccess]
    total: int


class SodConflictView(BaseModel):
    user_id: int
    username: str
    company_id: int
    company_code: str
    rule_code: str
    rule_name: str
    permission_a: str
    permission_b: str
    risk: str
    roles_a: list[str]
    roles_b: list[str]
    mitigation: str | None
    mitigated: bool
    mitigation_text: str
    status: Literal["mitigated", "unmitigated"]


class SodConflictPage(BaseModel):
    items: list[SodConflictView]
    total: int
    unmitigated_count: int


class ApprovalBand(BaseModel):
    id: int
    company_id: int
    document_type: str
    label: str
    currency_code: str
    min_amount_minor: int
    max_amount_minor: int | None
    min_amount: str
    max_amount: str | None
    approver_roles: list[str]
    note: str | None


class ApprovalMatrixPage(BaseModel):
    items: list[ApprovalBand]
    total: int
    labels: list[str]
