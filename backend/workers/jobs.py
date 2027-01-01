"""Redis-coordinated background job envelope and queue (no raw evidence in Redis)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from redis.asyncio import Redis

JOB_QUEUE_KEY = "sentinel:jobs:queue"
JOB_STATE_PREFIX = "sentinel:jobs:state:"
JOB_IDEMPOTENCY_PREFIX = "sentinel:jobs:idemp:"
JOB_DEAD_LETTER_KEY = "sentinel:jobs:dlq"


class JobState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    RETRYING = "retrying"
    FAILED = "failed"


class JobType(StrEnum):
    VERIFY_INTEGRITY = "verify_integrity"
    RECONCILE_METADATA = "reconcile_metadata"
    SECURITY_ANALYSIS = "security_analysis"


@dataclass
class JobEnvelope:
    job_type: JobType
    payload: dict[str, Any]
    correlation_id: str
    idempotency_key: str
    job_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    state: JobState = JobState.PENDING
    attempts: int = 0
    max_retries: int = 3
    last_error: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_json(self) -> str:
        data = asdict(self)
        data["job_type"] = self.job_type.value
        data["state"] = self.state.value
        return json.dumps(data)

    @classmethod
    def from_json(cls, raw: str) -> JobEnvelope:
        d = json.loads(raw)
        d["job_type"] = JobType(d["job_type"])
        d["state"] = JobState(d["state"])
        return cls(**d)


class RedisJobQueue:
    """Idempotent async Redis job queue storing lightweight metadata only."""

    def __init__(self, redis_client: Redis) -> None:
        self._redis = redis_client

    async def enqueue(
        self, job: JobEnvelope, *, idempotency_ttl_seconds: int = 86400
    ) -> tuple[str, bool]:
        """Enqueue a job once per `idempotency_key`. Returns `(job_id, created)`."""
        idemp_key = f"{JOB_IDEMPOTENCY_PREFIX}{job.idempotency_key}"
        acquired = await self._redis.set(
            idemp_key, job.job_id, nx=True, ex=idempotency_ttl_seconds
        )
        if not acquired:
            existing_id = await self._redis.get(idemp_key)
            return str(existing_id or job.job_id), False

        await self._redis.set(
            f"{JOB_STATE_PREFIX}{job.job_id}", job.to_json(), ex=idempotency_ttl_seconds
        )
        await self._redis.rpush(JOB_QUEUE_KEY, job.job_id)
        return job.job_id, True

    async def get_state(self, job_id: str) -> JobEnvelope | None:
        raw = await self._redis.get(f"{JOB_STATE_PREFIX}{job_id}")
        if raw is None:
            return None
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        return JobEnvelope.from_json(text)

    async def save_state(self, job: JobEnvelope, *, ttl_seconds: int = 86400) -> None:
        job.updated_at = datetime.now(UTC).isoformat()
        await self._redis.set(
            f"{JOB_STATE_PREFIX}{job.job_id}", job.to_json(), ex=ttl_seconds
        )

    async def pop_next(self) -> JobEnvelope | None:
        job_id = await self._redis.lpop(JOB_QUEUE_KEY)
        if not job_id:
            return None
        if isinstance(job_id, list):
            job_id = job_id[0]
        decoded_id = job_id.decode("utf-8") if isinstance(job_id, bytes) else job_id
        return await self.get_state(decoded_id)

    async def mark_failed_or_retry(
        self, job: JobEnvelope, error_message: str
    ) -> JobState:
        job.attempts += 1
        job.last_error = error_message[:500]
        if job.attempts <= job.max_retries:
            job.state = JobState.RETRYING
            await self.save_state(job)
            await self._redis.rpush(JOB_QUEUE_KEY, job.job_id)
        else:
            job.state = JobState.FAILED
            await self.save_state(job)
            await self._redis.rpush(JOB_DEAD_LETTER_KEY, job.job_id)
        return job.state
