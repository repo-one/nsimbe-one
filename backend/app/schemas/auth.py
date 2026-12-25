from pydantic import BaseModel, Field

from app.schemas.common import CompanyRef, DepartmentCodeRef


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1000)


class MeUser(BaseModel):
    id: int
    username: str
    full_name: str
    email: str
    job_title: str
    home_company: CompanyRef
    department: DepartmentCodeRef


class MeRole(BaseModel):
    role_code: str
    role_name: str
    company: CompanyRef | None


class Me(BaseModel):
    user: MeUser
    roles: list[MeRole]
    permissions: list[str]
    has_group_scope: bool
    accessible_company_ids: list[int]
    permissions_by_company: dict[str, list[str]]
