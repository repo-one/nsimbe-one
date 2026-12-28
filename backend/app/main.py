from fastapi import APIRouter, FastAPI
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import (
    admin,
    approvals,
    auth,
    bank,
    expenses,
    fx,
    gl,
    health,
    organisation,
    parties,
    payables,
    payroll,
    procurement,
    projects,
    receivables,
    reconciliations,
    requisitions,
    suspense,
    timesheets,
    treasury,
    workforce,
)
from app.api.errors import http_exception


def create_app() -> FastAPI:
    application = FastAPI(title="Nsimbe One API", version="0.1.0")
    api_router = APIRouter(prefix="/api/v1")
    for module in (
        health,
        auth,
        organisation,
        admin,
        gl,
        parties,
        timesheets,
        procurement,
        payables,
        receivables,
        bank,
        reconciliations,
        suspense,
        fx,
        treasury,
        projects,
        payroll,
        expenses,
        requisitions,
        workforce,
        approvals,
    ):
        api_router.include_router(module.router)
    application.include_router(api_router)
    application.add_exception_handler(StarletteHTTPException, http_exception)
    return application


app = create_app()
