"""FastAPI application entry point.

    uvicorn app.api.main:app --app-dir backend --port 8000
OpenAPI docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config import ROOT
from . import routes_bank, routes_dashboard, routes_score
from .state import get_state

log = logging.getLogger("aegis")
MAX_BODY_BYTES = 2 * 1024 * 1024

app = FastAPI(
    title="AEGIS-KYA - Know Your Agent",
    version="1.0.0",
    description="Agent identity, intent verification and transaction security firewall. Scores one session's event log: "
                "actor class (human / scripted bot / LLM agent), Agent Trust Score, action and ranked reason codes. "
                "All data is synthetic; the mock bank moves no real money.",
)
origins = [o for o in os.environ.get("AEGIS_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False, allow_methods=["GET", "POST"],
                   allow_headers=["Authorization", "Content-Type", "X-Admin-Token", "X-Client-Channel", "X-Agent-Id"])


@app.middleware("http")
async def guard(request: Request, call_next):
    rid = uuid.uuid4().hex[:12]
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_BODY_BYTES:
        return JSONResponse({"error": "payload_too_large", "request_id": rid}, status_code=413)
    try:
        resp = await call_next(request)
    except Exception:  # never leak internals
        log.exception("unhandled error rid=%s", rid)
        return JSONResponse({"error": "internal_error", "request_id": rid}, status_code=500)
    resp.headers["X-Request-Id"] = rid
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # report location + message only; never echo the submitted values back
    errs = [{"loc": [str(x) for x in e.get("loc", [])][:6], "msg": e.get("msg", "invalid")} for e in exc.errors()[:20]]
    return JSONResponse({"error": "validation_error", "details": errs}, status_code=422)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    return JSONResponse({"error": "http_error", "detail": exc.detail}, status_code=exc.status_code)


app.include_router(routes_score.router)
app.include_router(routes_bank.router)
app.include_router(routes_dashboard.router)
app.include_router(routes_dashboard.admin)
app.include_router(routes_dashboard.merchant_site)


@app.on_event("startup")
def _warm() -> None:
    get_state()  # load models, registry, bank once at startup


DIST = Path(os.environ.get("AEGIS_FRONTEND_DIST", ROOT / "frontend" / "dist"))
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"error": "not_found"}, status_code=404)
        f = DIST / path
        if path and f.is_file() and DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
