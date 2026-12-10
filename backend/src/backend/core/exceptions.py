# (AppError and subclasses)
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


# The app error base class
class AppError(Exception):
    """Base class for all Domain error"""
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_error (Savage did it haha :))"

    def __init__(self, message: str, *, code: str | None = None):
        self.message = message
        if code:
            self.code = code
        super().__init__(message)


# Auth error
class AuthError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"


# forbidden error
class ForbiddenError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"


# not found Error
class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


# conflict error
class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


# validation error
class ValidationError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "validation_error"


# ratelimit error
class RateLimitError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"


# centralized error handler
def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code = exc.status_code,
            constent = {
                "error":{
                    "code" : exc.code, 
                    "message" : exc.message
                    }
                },
        )