import json
import logging
import time
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from app.body_limit import BodyLimitMiddleware
from app.boq.parser import MAX_BYTES, BoqError, make_preview, parse_mapping, read_table
from app.boq.revisions import router as revisions
from app.boq.schemas import Inspection, Preview
from app.config import get_settings
from app.projects import router
from app.references import library, match_rates, rates

logger = logging.getLogger("constructiq")
logging.basicConfig(level=logging.INFO, format="%(message)s")
# HTTPX request logs include signed Storage query strings.
logging.getLogger("httpx").setLevel(logging.WARNING)
settings = get_settings()
app = FastAPI(title="ConstructIQ local workbench", version="0.1.0")
app.include_router(router)
app.include_router(revisions)
app.add_middleware(BodyLimitMiddleware, max_bytes=MAX_BYTES + 65536)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "api", "testserver"]
)


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": getattr(request.state, "request_id", ""),
            }
        },
    )


@app.middleware("http")
async def request_metadata(request: Request, call_next):
    request.state.request_id = str(uuid4())
    started = time.monotonic()
    # Disallow cross-origin browser requests to the unauthenticated loopback utility.
    origin = request.headers.get("origin")
    if origin and origin not in settings.cors_origins:
        return error_response(request, 403, "ORIGIN_DENIED", "This origin is not allowed.")
    try:
        length = int(request.headers.get("content-length", "0"))
    except ValueError:
        return error_response(request, 400, "BAD_LENGTH", "Invalid content length.")
    if length > MAX_BYTES + 65536:
        return error_response(request, 413, "FILE_TOO_LARGE", "Choose a file no larger than 2 MiB.")
    try:
        response: Response = await call_next(request)
    except Exception:
        logger.error(
            json.dumps({"event": "request_failed", "request_id": request.state.request_id})
        )
        response = error_response(
            request, 500, "INTERNAL_ERROR", "The request failed unexpectedly."
        )
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    logger.info(
        json.dumps(
            {
                "event": "request",
                "request_id": request.state.request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.monotonic() - started) * 1000),
            }
        )
    )
    return response


@app.exception_handler(BoqError)
async def boq_error(request: Request, exc: BoqError):
    return error_response(request, 422, "BOQ_VALIDATION_FAILED", str(exc))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.endswith("/matches"):
        return error_response(
            request, 422, "INVALID_REQUEST", "Check the source, description, unit and rate type."
        )
    if not request.url.path.startswith("/api/v1/local/") and "/boq-uploads" not in request.url.path:
        return error_response(
            request, 422, "INVALID_REQUEST", "Check the ID and name (1–120 characters)."
        )
    return error_response(request, 422, "INVALID_REQUEST", "Check the file, sheet and header row.")


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return error_response(request, exc.status_code, "REQUEST_REJECTED", str(exc.detail))


def local_only():
    if settings.app_env not in {"local", "test"} or not settings.local_workbench_enabled:
        raise HTTPException(404, "Local workbench is disabled.")


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    local_only()
    return {"status": "ok", "mode": "stateless_local_workbench", "persistence": False}


@app.get("/api/v1/local/status", dependencies=[Depends(local_only)])
def status():
    return {
        "mode": "local",
        "persistence": False,
        "features": ["boq_inspection", "column_mapping", "decimal_calculation", "json_export"],
        "limits": {"max_bytes": MAX_BYTES, "max_rows": 500},
    }


app.get("/api/v1/local/references", dependencies=[Depends(local_only)])(library)
app.get("/api/v1/local/references/{run_id}", dependencies=[Depends(local_only)])(rates)
app.post("/api/v1/local/references/{run_id}/matches", dependencies=[Depends(local_only)])(
    match_rates
)


async def file_data(file: UploadFile) -> bytes:
    try:
        data = await file.read(MAX_BYTES + 1)
    finally:
        await file.close()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Choose a file no larger than 2 MiB.")
    return data


@app.post(
    "/api/v1/local/boq/inspect", response_model=Inspection, dependencies=[Depends(local_only)]
)
async def inspect_boq(
    file: Annotated[UploadFile, File()],
    sheet: Annotated[str | None, Form()] = None,
    header_row: Annotated[int, Form(ge=1, le=20)] = 1,
):
    data = await file_data(file)
    table = await run_in_threadpool(read_table, data, file.filename or "upload", sheet, header_row)
    return table.inspection


@app.post("/api/v1/local/boq/preview", response_model=Preview, dependencies=[Depends(local_only)])
async def preview_boq(
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()],
    sheet: Annotated[str | None, Form()] = None,
    header_row: Annotated[int, Form(ge=1, le=20)] = 1,
):
    columns = parse_mapping(mapping)
    data = await file_data(file)
    table = await run_in_threadpool(read_table, data, file.filename or "upload", sheet, header_row)
    return await run_in_threadpool(make_preview, table, columns)
