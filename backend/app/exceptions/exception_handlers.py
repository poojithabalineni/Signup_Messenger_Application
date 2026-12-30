import logging
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import (
    DataError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    ProgrammingError,
    SQLAlchemyError,
    TimeoutError as SQLAlchemyTimeoutError,
)

from app.exceptions.custom_exceptions import AppBaseException

logger = logging.getLogger(__name__)


def _error_payload(code: str, message: str, extra: dict | None = None) -> dict:
    detail: dict = {"code": code, "message": message}
    if extra:
        detail.update(extra)
    return {"detail": detail}


async def app_exception_handler(request: Request, exc: AppBaseException) -> JSONResponse:
    log_fn = logger.error if exc.status_code >= 500 else logger.warning
    log_fn("%s %s -> %s (%s): %s", request.method, request.url.path, exc.status_code, exc.code, exc.message)
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(exc.code, exc.message),
        headers=exc.headers,
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
        content = {"detail": exc.detail}
    elif isinstance(exc.detail, dict):
        content = _error_payload(str(exc.detail.get("code", "HTTP_ERROR")), str(exc.detail.get("message", "Request failed")))
    else:
        content = _error_payload("HTTP_ERROR", str(exc.detail or "Request failed"))

    if exc.status_code >= 500:
        logger.error("%s %s -> %s: %s", request.method, request.url.path, exc.status_code, content["detail"]["code"])
    else:
        logger.info("%s %s -> %s: %s", request.method, request.url.path, exc.status_code, content["detail"]["code"])
    return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", []) if part != "body")
        msg = str(err.get("msg", "Invalid value")).replace("Value error, ", "")
        errors.append({"field": loc or "body", "message": msg})
    first_msg = errors[0]["message"] if errors else "Request validation failed"
    logger.warning("%s %s -> 422 VALIDATION_ERROR: %s", request.method, request.url.path, first_msg)
    return JSONResponse(
        status_code=422,
        content=_error_payload("VALIDATION_ERROR", first_msg, {"errors": errors}),
    )


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    pgcode = getattr(exc.orig, "pgcode", None) or getattr(exc.orig, "sqlstate", None)
    if pgcode == "23505":
        status_code, code, message = 409, "DUPLICATE_RECORD", "A conflicting record already exists."
    elif pgcode == "23503":
        status_code, code, message = 400, "REFERENCE_NOT_FOUND", "Referenced record does not exist."
    elif pgcode == "23502":
        status_code, code, message = 400, "MISSING_REQUIRED_FIELD", "A required database field was missing."
    else:
        status_code, code, message = 400, "DATABASE_INTEGRITY_ERROR", "The operation violates a data integrity constraint."

    logger.warning("%s %s -> %s %s (pgcode=%s)", request.method, request.url.path, status_code, code, pgcode)
    return JSONResponse(status_code=status_code, content=_error_payload(code, message))


async def database_unavailable_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("%s %s -> 503 DATABASE_UNAVAILABLE (%s)", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(
        status_code=503,
        content=_error_payload("DATABASE_UNAVAILABLE", "Database service is temporarily unavailable. Please try again shortly."),
    )


async def database_data_error_handler(request: Request, exc: DataError) -> JSONResponse:
    logger.warning("%s %s -> 400 INVALID_DATA (%s)", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(
        status_code=400,
        content=_error_payload("INVALID_DATA", "One or more fields contain invalid data for storage."),
    )


async def sqlalchemy_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("%s %s -> 500 DATABASE_ERROR", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content=_error_payload("DATABASE_ERROR", "A database error occurred while processing your request."),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("%s %s -> 500 UNHANDLED_EXCEPTION", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content=_error_payload("INTERNAL_SERVER_ERROR", "An unexpected internal server error occurred."),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all global FastAPI exception handlers."""
    app.add_exception_handler(AppBaseException, app_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)
    app.add_exception_handler(OperationalError, database_unavailable_handler)
    app.add_exception_handler(InterfaceError, database_unavailable_handler)
    app.add_exception_handler(SQLAlchemyTimeoutError, database_unavailable_handler)
    app.add_exception_handler(DataError, database_data_error_handler)
    app.add_exception_handler(ProgrammingError, sqlalchemy_error_handler)
    app.add_exception_handler(SQLAlchemyError, sqlalchemy_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
