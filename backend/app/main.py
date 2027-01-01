"""FastAPI application factory and lifespan management for SENTINEL X."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import Response

from backend.app.api.health import router as health_router
from backend.app.api.v1.router import api_v1_router
from backend.app.core.config import Settings, get_settings
from backend.app.core.database import create_db_engine, create_session_factory
from backend.app.core.errors import register_exception_handlers
from backend.app.core.logging import configure_logging, get_logger
from backend.app.core.rate_limit import RateLimiter
from backend.app.core.redis import create_redis_client
from backend.app.modules.evidence.storage import SeaweedFSStorageAdapter
from backend.app.modules.retention.service import IsolatedRetentionService

logger = get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = cfg
        app.state.db_engine = create_db_engine(cfg)
        app.state.session_factory = create_session_factory(app.state.db_engine)
        app.state.redis_client = create_redis_client(cfg)
        app.state.rate_limiter = RateLimiter(app.state.redis_client)
        app.state.storage = SeaweedFSStorageAdapter(cfg)
        app.state.retention_service = IsolatedRetentionService(cfg)
        logger.info(
            "sentinel_x_startup",
            app_env=cfg.app_env,
            lock_enabled=cfg.object_storage_lock_enabled,
        )
        try:
            yield
        finally:
            await app.state.redis_client.aclose()
            await app.state.db_engine.dispose()
            logger.info("sentinel_x_shutdown")

    app = FastAPI(
        title="SENTINEL X API",
        version="0.8.0",
        docs_url="/docs" if not cfg.is_production else None,
        redoc_url="/redoc" if not cfg.is_production else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def add_request_id_and_headers(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_v1_router)
    return app


app = create_app()
