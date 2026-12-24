from fastapi import HTTPException


class ApiError(HTTPException):
    """HTTP error rendered as {"detail": {"code": ..., "message": ..., **extra}}."""

    def __init__(
        self, status_code: int, code: str, message: str, extra: dict | None = None
    ) -> None:
        super().__init__(
            status_code=status_code, detail={"code": code, "message": message, **(extra or {})}
        )


def not_authenticated() -> ApiError:
    return ApiError(401, "not_authenticated", "Authentication is required.")


def invalid_credentials() -> ApiError:
    return ApiError(401, "invalid_credentials", "Invalid username or password.")


def forbidden() -> ApiError:
    return ApiError(403, "forbidden", "You do not have permission to perform this action.")


def not_found() -> ApiError:
    return ApiError(404, "not_found", "The requested resource was not found.")
