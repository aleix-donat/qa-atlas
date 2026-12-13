from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import configure_logging, correlation_id, new_correlation_id
from app.db import Base, get_engine, session_scope
from app.execution.orchestrator import get_manager, recover_interrupted
from app.routers import admin, analysis, core, demo, execution, generation, quality
from app.routers.admin import purge_expired
from app.security.targets import TargetNotAllowed
from app.services.targets import bootstrap_allowlist

log = logging.getLogger("qa_atlas")
API = "/api/v1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg = get_settings()
    configure_logging(cfg.log_level)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.artifacts_dir.mkdir(parents=True, exist_ok=True)
    if cfg.auto_create_schema:
        Base.metadata.create_all(get_engine())
    with session_scope() as db:
        bootstrap_allowlist(db)
        n = recover_interrupted(db)
        removed = purge_expired(db)
    log.info(
        "startup complete", extra={"ctx": {"recovered_executions": n, "purged": removed, "tokens_configured": bool(cfg.tokens)}}
    )
    if not cfg.tokens:
        log.warning("QA_ATLAS_TOKENS is empty: every authenticated endpoint will reject requests")
    yield
    get_manager().shutdown()


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "correlation_id": correlation_id.get(), "details": details}}


class RateLimiter:
    """Small in-memory sliding window for mutating requests (DoS mitigation, not a WAF)."""

    def __init__(self, limit: int = 120, window: float = 60.0) -> None:
        self.limit, self.window = limit, window
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title="QA Atlas API",
        version="1.0.0",
        lifespan=lifespan,
        description="Quality engineering platform: change impact, execution, evidence, investigation.",
    )
    limiter = RateLimiter()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o for o in cfg.cors_origins.split(",") if o],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["authorization", "content-type", "x-correlation-id"],
        expose_headers=["x-correlation-id"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        cid = request.headers.get("x-correlation-id", "")[:32] or new_correlation_id()
        token = correlation_id.set(cid)
        t0 = time.monotonic()
        try:
            if request.method in ("POST", "PATCH") and not limiter.allow(request.headers.get("authorization", "anon")[-24:]):
                resp = JSONResponse(error_body("rate_limited", "too many requests"), status_code=429)
            else:
                resp = await call_next(request)
        finally:
            ms = int((time.monotonic() - t0) * 1000)
            log.info("request", extra={"ctx": {"method": request.method, "path": request.url.path, "ms": ms}})
            correlation_id.reset(token)
        resp.headers["x-correlation-id"] = cid
        resp.headers["x-content-type-options"] = "nosniff"
        resp.headers["cache-control"] = "no-store"
        resp.headers["referrer-policy"] = "no-referrer"
        return resp

    @app.exception_handler(HTTPException)
    async def http_exc(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(error_body(f"http_{exc.status_code}", str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_exc(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"field": ".".join(map(str, e["loc"][1:])), "message": e["msg"]} for e in exc.errors()][:10]
        return JSONResponse(error_body("validation_error", "request validation failed", details), status_code=422)

    @app.exception_handler(TargetNotAllowed)
    async def target_exc(_: Request, exc: TargetNotAllowed) -> JSONResponse:
        return JSONResponse(error_body("target_not_allowed", exc.reason), status_code=400)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return JSONResponse(error_body("internal_error", "internal server error"), status_code=500)

    for r in (core.router, analysis.router, execution.router, quality.router, generation.router, admin.router, demo.router):
        app.include_router(r, prefix=API)

    @app.get("/health")
    @app.get(f"{API}/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(f"{API}/ready")
    def ready() -> JSONResponse:
        checks: dict[str, Any] = {}
        try:
            with session_scope() as db:
                db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {type(exc).__name__}"
        m = get_manager()
        checks["execution_pool"] = {"active_browser_processes": m.active_children()}
        ok = checks["database"] == "ok"
        return JSONResponse({"status": "ready" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)

    static = Path(cfg.static_dir) if cfg.static_dir else None
    if static and (static / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(404, "not found")
            candidate = (static / full_path).resolve()
            if full_path and static.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static / "index.html")

    return app


app = create_app()
