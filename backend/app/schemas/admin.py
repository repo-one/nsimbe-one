from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import CompanyRef, DepartmentCodeRef


class UserRoleSummary(BaseModel):
    role_code: str
    role_name: str
    company_code: str | None


class UserSummary(BaseModel):
    id: int
    username: str
    full_name: str
    email: str
    job_title: str
    home_company: CompanyRef
    department: DepartmentCodeRef
    roles: list[UserRoleSummary]
    is_active: bool
    last_login_at: datetime | None


class Role(BaseModel):
    code: str
    name: str
    description: str
    allows_group_scope: bool
    permissions: list[str]
    user_count: int
