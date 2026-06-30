import asyncio
import sys

# Windows + Python < 3.14: psycopg async requires SelectorEventLoop
if sys.platform == "win32" and sys.version_info < (3, 14):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.logging.middleware import RequestLoggingMiddleware
from app.shared.schemas import ApiErrorResponse, ErrorDetail

from fastapi import Depends

from app.auth.dependencies import require_account_manager
from app.auth.router import router as auth_router
from app.master.accounts.router import router as accounts_router
from app.master.employees.router import router as employees_router
from app.master.ledger.router import router as ledger_router

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/account-master/docs",
    redoc_url="/account-master/redoc",
    openapi_url="/account-master/openapi.json",
)

app.add_middleware(RequestLoggingMiddleware)

_STATUS_TO_ERROR_TYPE = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_SERVER_ERROR",
}


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    error_type = _STATUS_TO_ERROR_TYPE.get(exc.status_code, "INTERNAL_SERVER_ERROR")
    if isinstance(exc.detail, dict):
        extra = {k: v for k, v in exc.detail.items() if k not in ("message", "errors")}
        errors = [
            ErrorDetail(
                errorType=error_type,
                errorMessage=exc.detail.get("message", str(exc.detail)),
                location="",
                **extra,
            )
        ]
        for inner_err in exc.detail.get("errors", []):
            if isinstance(inner_err, dict):
                msg = inner_err.pop("error", str(inner_err))
                errors.append(ErrorDetail(errorType="VALIDATION_ERROR", errorMessage=msg, location="", **inner_err))
            else:
                errors.append(ErrorDetail(errorType="VALIDATION_ERROR", errorMessage=str(inner_err), location=""))
    else:
        errors = [ErrorDetail(errorType=error_type, errorMessage=str(exc.detail), location="")]
    return JSONResponse(
        status_code=exc.status_code,
        content=ApiErrorResponse(errors=errors).model_dump(),
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    orig = str(exc.orig) if exc.orig else str(exc)
    errors = [ErrorDetail(errorType="INTEGRITY_ERROR", errorMessage=orig, location="")]
    return JSONResponse(status_code=409, content=ApiErrorResponse(errors=errors).model_dump())


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = [
        ErrorDetail(
            errorType="VALIDATION_ERROR",
            errorMessage=err["msg"],
            location=".".join(str(loc) for loc in err["loc"]),
        )
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=ApiErrorResponse(errors=errors).model_dump(),
    )


# Auth
app.include_router(auth_router, prefix="/api/v1/account-master/auth", tags=["Auth"])

_auth_dep = [Depends(require_account_manager)]

# Chart of Accounts
app.include_router(accounts_router, prefix="/api/v1/account-master/accounts", tags=["Chart of Accounts"], dependencies=_auth_dep)

# Employees
app.include_router(employees_router, prefix="/api/v1/account-master/employees", tags=["Employees"], dependencies=_auth_dep)

# Fixed Asset Ledger
app.include_router(ledger_router, prefix="/api/v1/account-master/ledger", tags=["Fixed Asset Ledger"], dependencies=_auth_dep)

# Future routers (Phase 2+):
# app.include_router(banks_router,    prefix="/api/account-master/banks",    tags=["Banks"])
# app.include_router(vouchers_router, prefix="/api/account-master/vouchers", tags=["Vouchers"])


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    app.openapi_schema = get_openapi(
        title=settings.app_name,
        version="0.1.0",
        openapi_version="3.0.3",
        routes=app.routes,
    )
    return app.openapi_schema

app.openapi = custom_openapi


@app.get("/account-master/health")
async def health_check():
    return {"status": "healthy", "service": settings.app_name}
