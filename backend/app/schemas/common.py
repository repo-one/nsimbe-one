from pydantic import BaseModel


class CompanyRef(BaseModel):
    id: int
    code: str
    short_name: str


class DepartmentCodeRef(BaseModel):
    code: str
    name: str


class DepartmentRef(BaseModel):
    id: int
    code: str
    name: str


class Currency(BaseModel):
    code: str
    name: str
    symbol: str
    minor_units: int


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    detail: ErrorDetail
