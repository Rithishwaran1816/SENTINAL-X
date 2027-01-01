"""Worker handler stubs for integrity verification and metadata reconciliation."""

from __future__ import annotations

from uuid import UUID

from redis.exceptions import RedisError

from backend.app.core.errors import StorageError
from backend.app.core.logging import get_logger
from backend.app.modules.evidence.storage import SeaweedFSStorageAdapter
from backend.workers.jobs import JobEnvelope, JobState, JobType, RedisJobQueue

logger = get_logger(__name__)


async def process_job(
    queue: RedisJobQueue,
    job: JobEnvelope,
    *,
    storage: SeaweedFSStorageAdapter,
) -> JobState:
    """Execute one job with explicit state transitions and retry handling."""
    job.state = JobState.RUNNING
    await queue.save_state(job)

    try:
        if job.job_type == JobType.RECONCILE_METADATA:
            key = str(job.payload["storage_key"])
            version_id = job.payload.get("object_version_id")
            meta = storage.head_object_lock(key=key, version_id=version_id)
            logger.info(
                "worker_reconcile_metadata_ok",
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                storage_key=key,
                version_id=meta.version_id,
                retention_mode=meta.retention_mode,
            )
        elif job.job_type == JobType.VERIFY_INTEGRITY:
            # Validates evidence UUID shape; streaming re-hash scheduled in follow-up milestone
            UUID(str(job.payload["evidence_id"]))
            logger.info(
                "worker_verify_integrity_checked",
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                evidence_id=str(job.payload["evidence_id"]),
            )
        elif job.job_type == JobType.SECURITY_ANALYSIS:
            logger.info(
                "worker_security_analysis_queued",
                job_id=job.job_id,
                correlation_id=job.correlation_id,
            )
        else:
            raise ValueError(f"Unsupported job type: {job.job_type}")

        job.state = JobState.SUCCEEDED
        job.last_error = None
        await queue.save_state(job)
        return job.state
    except (StorageError, RedisError, ValueError, KeyError, OSError) as exc:
        logger.warning(
            "worker_job_error",
            job_id=job.job_id,
            correlation_id=job.correlation_id,
            error=str(exc),
        )
        return await queue.mark_failed_or_retry(job, str(exc))
