from fastapi import Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.common import ErrorResponse
from app.services.errors import not_found

UNAUTHENTICATED = {401: {"model": ErrorResponse, "description": "No valid session."}}
FORBIDDEN = {403: {"model": ErrorResponse, "description": "Missing permission."}}
NOT_FOUND = {404: {"model": ErrorResponse, "description": "Not found or not accessible."}}
CONFLICT = {
    409: {"model": ErrorResponse, "description": "Wrong status, closed period or duplicate."}
}
PROTECTED = {**UNAUTHENTICATED, **FORBIDDEN, **NOT_FOUND}
WRITE = {**PROTECTED, **CONFLICT}


async def http_exception(request: Request, exc: StarletteHTTPException):
    """Give unmatched /api/v1 paths the contract's 404 body; everything else is unchanged."""
    if (
        exc.status_code == 404
        and exc.detail == "Not Found"
        and request.url.path.startswith("/api/v1")
    ):
        return JSONResponse(status_code=404, content={"detail": not_found().detail})
    return await http_exception_handler(request, exc)
