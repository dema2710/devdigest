"""DevDigest FastAPI application entrypoint."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router as api_router
from app.core.config import Settings, get_settings
from app.runtime import AppRuntime, close_runtime, create_runtime

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("devdigest")


def create_app(runtime: AppRuntime | None = None, settings: Settings | None = None) -> FastAPI:
    """Application factory. Tests inject a pre-built runtime with mocked dependencies."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned = False
        rt = runtime or getattr(app.state, "runtime", None)
        if rt is None:
            resolved = settings or get_settings()
            rt = await create_runtime(resolved)
            owned = True
        app.state.runtime = rt
        logger.info(
            "DevDigest backend ready | model=%s | tracing=%s | llm_configured=%s",
            rt.settings.llm_model,
            rt.settings.langsmith_mode,
            rt.settings.llm_configured,
        )
        try:
            yield
        finally:
            if owned:
                await close_runtime(rt)

    app = FastAPI(
        title="DevDigest API",
        version="1.0.0",
        description=(
            "Multi-agent AI technology research and analysis platform. "
            "Research → Critical Analysis → Outline → Write → Fact-check ⇄ Revise → Edit → SEO → Human approval."
        ),
        lifespan=lifespan,
    )
    if runtime is not None:
        app.state.runtime = runtime

    resolved_settings = runtime.settings if runtime is not None else (settings or get_settings())
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Existing-Run-Id"],
    )

    @app.middleware("http")
    async def add_timing_header(request: Request, call_next):  # type: ignore[no-untyped-def]
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time-Ms"] = str(int((time.perf_counter() - started) * 1000))
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred. Check the backend logs for details."},
        )

    app.include_router(api_router)
    return app


app = create_app()
