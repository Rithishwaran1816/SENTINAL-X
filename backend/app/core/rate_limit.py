"""Lightweight Redis-backed fixed-window rate limiter with in-memory fallback for tests."""

from __future__ import annotations

import time
from collections import defaultdict

from redis.asyncio import Redis
from redis.exceptions import RedisError

from backend.app.core.errors import RateLimitError
from backend.app.core.logging import get_logger

logger = get_logger(__name__)


class RateLimiter:
    """Simple fixed-window rate limiter keyed by scope + client identifier."""

    def __init__(self, redis_client: Redis | None = None) -> None:
        self._redis = redis_client
        self._memory: dict[str, tuple[int, float]] = defaultdict(lambda: (0, 0.0))

    async def check(self, key: str, *, limit: int, window_seconds: int = 60) -> None:
        if self._redis is not None:
            redis_key = f"sentinel:rl:{key}:{int(time.time() // window_seconds)}"
            try:
                count = await self._redis.incr(redis_key)
                if count == 1:
                    await self._redis.expire(redis_key, window_seconds + 1)
                if count > limit:
                    raise RateLimitError()
                return
            except RateLimitError:
                raise
            except RedisError as exc:
                logger.warning("rate_limit_redis_fallback", error=str(exc))

        now = time.monotonic()
        count, reset_at = self._memory[key]
        if now >= reset_at:
            count = 0
            reset_at = now + window_seconds
        count += 1
        self._memory[key] = (count, reset_at)
        if count > limit:
            raise RateLimitError()
