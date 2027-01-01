"""Async Redis client factory and readiness probe."""

from __future__ import annotations

from redis.asyncio import Redis

from backend.app.core.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        decode_responses=True,
        socket_connect_timeout=3.0,
        socket_timeout=3.0,
    )


async def check_redis_ready(redis_client: Redis) -> bool:
    return bool(await redis_client.ping())
