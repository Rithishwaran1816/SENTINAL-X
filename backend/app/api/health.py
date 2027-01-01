"""Health and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core.database import check_db_ready
from backend.app.core.errors import StorageError
from backend.app.core.redis import check_redis_ready

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe (no sensitive internals)."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness probe verifying PostgreSQL, Redis, and SeaweedFS reachability."""
    checks: dict[str, str] = {}

    try:
        db_ok = await check_db_ready(request.app.state.db_engine)
        checks["postgres"] = "ok" if db_ok else "unavailable"
    except SQLAlchemyError, OSError:
        checks["postgres"] = "unavailable"

    try:
        redis_ok = await check_redis_ready(request.app.state.redis_client)
        checks["redis"] = "ok" if redis_ok else "unavailable"
    except RedisError, OSError:
        checks["redis"] = "unavailable"

    try:
        s3_ok = request.app.state.storage.check_ready()
        checks["seaweedfs"] = "ok" if s3_ok else "unavailable"
    except StorageError, OSError:
        checks["seaweedfs"] = "unavailable"

    all_ready = all(v == "ok" for v in checks.values())
    code = status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=code,
        content={"status": "ready" if all_ready else "degraded", "checks": checks},
    )
