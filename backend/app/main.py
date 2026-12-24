from fastapi import APIRouter, FastAPI
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import admin, auth, gl, health, organisation
from app.api.errors import http_exception


def create_app() -> FastAPI:
    application = FastAPI(title="Nsimbe One API", version="0.1.0")
    api_router = APIRouter(prefix="/api/v1")
    for module in (health, auth, organisation, admin, gl):
        api_router.include_router(module.router)
    application.include_router(api_router)
    application.add_exception_handler(StarletteHTTPException, http_exception)
    return application


app = create_app()
