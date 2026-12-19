import os
import asyncio
import uuid
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

SERVICE = os.getenv("SERVICE_NAME", "user-api")
EXPECTED = {
    "user-api": ("platform_app", "platform_app_runtime"),
    "teacher-api": ("platform_demo", "platform_demo_runtime"),
}


def validate_database_target(url: str, service: str) -> None:
    import re
    from urllib.parse import unquote, urlsplit

    if service not in EXPECTED:
        raise RuntimeError("Unknown service identity")
    parts = urlsplit(url)
    db, user = EXPECTED[service]

    isolated = os.getenv("MIGRATION_TARGET_MODE") == "isolated-test"
    if isolated:
        expected_host = "test-db"
    elif os.getenv("RENDER") == "true":
        expected_host = os.getenv("DATABASE_EXPECTED_HOST", "").strip().lower()
        hostname_label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        hostname_pattern = rf"(?=^.{{1,253}}$){hostname_label}(?:\.{hostname_label})*"
        if not expected_host or not re.fullmatch(hostname_pattern, expected_host):
            raise RuntimeError("Render database hostname is missing or invalid")
    else:
        expected_host = "db"

    if (parts.scheme != "postgresql+psycopg" or parts.hostname != expected_host
            or parts.path != f"/{db}" or unquote(parts.username or "") != user):
        raise RuntimeError(f"{service} database credentials target an unauthorized database")

    if isolated:
        from sqlalchemy import create_engine, text
        marker_engine = create_engine(url, pool_pre_ping=True)
        try:
            with marker_engine.connect() as connection:
                row = connection.execute(text(
                    "SELECT marker FROM public.isolated_test_instance_marker WHERE singleton = true"
                )).one_or_none()
                if row is None or row[0] != "printer-intelligence-isolated-test-v1":
                    raise RuntimeError("Isolated PostgreSQL instance marker is missing or invalid")
        finally:
            marker_engine.dispose()

from app.db import engine

database_url = os.getenv("DATABASE_URL", "")
validate_database_target(database_url, SERVICE)


def locale_for(request: Request) -> str:
    value = request.headers.get("accept-language", "en").lower()
    return "tr" if value.startswith("tr") else "en"


MESSAGES = {
    "en": {"live": "Service is running", "ready": "Service is ready"},
    "tr": {"live": "Servis çalışıyor", "ready": "Servis hazır"},
}


logger = logging.getLogger("platform.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    worker_task = None
    stop_event = None
    if SERVICE == "user-api" and os.getenv("TESTING") != "1":
        from app.modules.identity.email_service import outbox_worker
        from app.modules.identity.security import hmac_key, outbox_key
        hmac_key()
        outbox_key()
        stop_event = asyncio.Event()
        worker_task = asyncio.create_task(outbox_worker(stop_event), name="email-outbox-worker")
    try:
        yield
    finally:
        if worker_task and stop_event:
            stop_event.set()
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        engine.dispose()


_expose_docs = os.getenv("RENDER") != "true"
app = FastAPI(
    title="3D Printer Intelligence Platform API",
    lifespan=lifespan,
    docs_url="/docs" if _expose_docs else None,
    redoc_url="/redoc" if _expose_docs else None,
    openapi_url="/openapi.json" if _expose_docs else None,
)

if SERVICE == "user-api":
    from app.modules.identity.routes import router as identity_router
    from app.modules.knowledge.routes import router as knowledge_router
    from app.modules.diagnosis.routes import router as diagnosis_router
    app.include_router(identity_router)
    app.include_router(knowledge_router)
    app.include_router(diagnosis_router)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if os.getenv("RENDER") == "true":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    locale = locale_for(request)
    code = "validation_error"
    for error in exc.errors():
        ctx = error.get("ctx") or {}
        inner = str(ctx.get("error", ""))
        if "password_confirmation_mismatch" in inner:
            code = "password_confirmation_mismatch"
            break
    from app.modules.identity.support import error_text
    fields = [{"field": str(err.get("loc", ["request"])[-1]), "code": err.get("type", "invalid")} for err in exc.errors()]
    return JSONResponse(status_code=422, content={"error": {"code": code, "message": error_text(code, locale), "request_id": getattr(request.state, "request_id", None), "fields": fields}})


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError):
    original = getattr(exc, "orig", None)
    diagnostic = getattr(original, "diag", None)
    logger.error(
        "Database operation failed (%s, SQLSTATE=%s, table=%s, column=%s, constraint=%s, permission=%s)",
        type(original).__name__ if original is not None else type(exc).__name__,
        getattr(original, "sqlstate", None),
        getattr(diagnostic, "table_name", None),
        getattr(diagnostic, "column_name", None),
        getattr(diagnostic, "constraint_name", None),
        (str(original)[:160] if getattr(original, "sqlstate", None) == "42501" else None),
        extra={
            "request_id": getattr(request.state, "request_id", None),
            "database_error_type": type(original).__name__ if original is not None else type(exc).__name__,
            "database_sqlstate": getattr(original, "sqlstate", None),
            "database_constraint": getattr(diagnostic, "constraint_name", None),
        },
    )
    locale = locale_for(request)
    if SERVICE == "user-api":
        from app.modules.identity.support import error_text
        message = error_text("service_unavailable", locale)
    else:
        message = MESSAGES[locale]["ready"]
    return JSONResponse(status_code=503, content={"error": {"code": "service_unavailable", "message": message, "request_id": getattr(request.state, "request_id", None), "fields": []}})


@app.exception_handler(Exception)
async def safe_unexpected_error_handler(request: Request, exc: Exception):
    logger.error("Unhandled request error", extra={"request_id": getattr(request.state, "request_id", None)})
    locale = locale_for(request)
    if SERVICE == "user-api":
        from app.modules.identity.support import error_text
        message = error_text("service_unavailable", locale)
    else:
        message = MESSAGES[locale]["ready"]
    return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": message, "request_id": getattr(request.state, "request_id", None), "fields": []}})


if SERVICE == "user-api":
    from app.modules.identity.errors import APIError
    from app.modules.identity.support import error_text

    @app.exception_handler(APIError)
    async def api_error_handler(request: Request, exc: APIError):
        response = JSONResponse(status_code=exc.status_code, content={
            "error": {"code": exc.code, "message": error_text(exc.code, locale_for(request)), "request_id": getattr(request.state, "request_id", None), "fields": exc.fields}
        })
        if exc.retry_after:
            response.headers["Retry-After"] = str(exc.retry_after)
        return response


@app.get("/health/live")
def live(request: Request):
    return {"status": "ok", "service": SERVICE, "message": MESSAGES[locale_for(request)]["live"]}


@app.get("/health/ready")
def ready(request: Request):
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ready", "service": SERVICE, "message": MESSAGES[locale_for(request)]["ready"]}

