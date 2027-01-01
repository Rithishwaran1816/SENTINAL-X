"""Live integration tests against running PostgreSQL 18.7, Redis 8.12.2, and SeaweedFS 4.59."""

from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import timedelta

import httpx
import pytest
from blake3 import blake3
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from backend.app.core.config import DEFAULT_ENV_FILE, get_settings
from backend.app.core.security import Role, create_access_token, hash_password
from backend.app.main import create_app
from backend.app.modules.evidence.storage import SeaweedFSStorageAdapter
from backend.workers.handlers import process_job
from backend.workers.jobs import JobEnvelope, JobState, JobType, RedisJobQueue

load_dotenv(DEFAULT_ENV_FILE, override=False)


def _migrator_sync_engine():
    url = os.environ["MIGRATION_DATABASE_URL"]
    return create_engine(url, future=True)


def _app_sync_engine():
    url = os.environ["DATABASE_URL"]
    return create_engine(url, future=True)


@pytest.mark.asyncio
async def test_health_and_readiness_live() -> None:
    get_settings.cache_clear()
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_ready = await client.get("/ready")
        assert r_ready.status_code == 200
        assert r_ready.json()["checks"] == {
            "postgres": "ok",
            "redis": "ok",
            "seaweedfs": "ok",
        }


def test_audit_table_append_only_privileges_and_triggers() -> None:
    # 1. Runtime role (`sentinel_x_app`) can INSERT and SELECT, never UPDATE/DELETE/TRUNCATE
    app_engine = _app_sync_engine()
    audit_id = uuid.uuid4()
    with app_engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO audit.audit_events
                (id, actor_username, actor_role, action, resource_type, result, metadata_json)
                VALUES (:id, 'int_test', 'system', 'test.audit_check', 'test', 'success', '{}'::jsonb)
                """
            ),
            {"id": audit_id},
        )
        row = conn.execute(
            text("SELECT id FROM audit.audit_events WHERE id = :id"), {"id": audit_id}
        ).scalar_one()
        assert row == audit_id

    for stmt_sql in [
        "UPDATE audit.audit_events SET result = 'tampered' WHERE id = :id",
        "DELETE FROM audit.audit_events WHERE id = :id",
    ]:
        with pytest.raises(Exception, match="permission denied"):
            with app_engine.begin() as conn:
                conn.execute(text(stmt_sql), {"id": audit_id})

    with pytest.raises(Exception, match="permission denied"):
        with app_engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE audit.audit_events"))

    # 2. Even table owner (`sentinel_x_migrator`) is blocked by append-only triggers
    mig_engine = _migrator_sync_engine()
    for stmt_sql in [
        "UPDATE audit.audit_events SET result = 'tampered' WHERE id = :id",
        "DELETE FROM audit.audit_events WHERE id = :id",
    ]:
        with pytest.raises(Exception, match="append-only"):
            with mig_engine.begin() as conn:
                conn.execute(text(stmt_sql), {"id": audit_id})

    with pytest.raises(Exception, match="append-only"), mig_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE audit.audit_events"))

    app_engine.dispose()
    mig_engine.dispose()


@pytest.mark.asyncio
async def test_auth_rbac_evidence_ingestion_and_redis_worker_live() -> None:
    get_settings.cache_clear()
    settings = get_settings()

    # Seed ephemeral test users with random passwords (never hardcoded defaults!)
    inv_id, ana_id, aud_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    inv_user = f"it_inv_{inv_id.hex[:8]}"
    ana_user = f"it_ana_{ana_id.hex[:8]}"
    aud_user = f"it_aud_{aud_id.hex[:8]}"
    inv_pw = secrets.token_urlsafe(18)
    ana_pw = secrets.token_urlsafe(18)
    aud_pw = secrets.token_urlsafe(18)

    mig_engine = _migrator_sync_engine()
    with mig_engine.begin() as conn:
        for uid, uname, pw, role in [
            (inv_id, inv_user, inv_pw, "investigator"),
            (ana_id, ana_user, ana_pw, "analyst"),
            (aud_id, aud_user, aud_pw, "auditor"),
        ]:
            conn.execute(
                text(
                    """
                    INSERT INTO public.users (id, username, password_hash, role, is_active)
                    VALUES (:id, :u, :p, :r, true)
                    """
                ),
                {"id": uid, "u": uname, "p": hash_password(pw), "r": role},
            )

    app = create_app(settings)
    uploaded_evidence_id: str | None = None
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                # Unauthenticated rejected
                assert (await client.get("/api/v1/evidence")).status_code == 401
                assert (await client.get("/api/v1/auth/me")).status_code == 401

                # Invalid credentials rejected
                bad_login = await client.post(
                    "/api/v1/auth/login",
                    json={"username": inv_user, "password": "wrong-password"},
                )
                assert bad_login.status_code == 401

                # Expired token rejected
                exp_tok, _ = create_access_token(
                    user_id=inv_id,
                    username=inv_user,
                    role=Role.INVESTIGATOR,
                    settings=settings,
                    expires_delta=timedelta(seconds=-5),
                )
                assert (
                    await client.get(
                        "/api/v1/auth/me",
                        headers={"Authorization": f"Bearer {exp_tok}"},
                    )
                ).status_code == 401

                # Valid logins
                inv_tok = (
                    await client.post(
                        "/api/v1/auth/login",
                        json={"username": inv_user, "password": inv_pw},
                    )
                ).json()["access_token"]
                ana_tok = (
                    await client.post(
                        "/api/v1/auth/login",
                        json={"username": ana_user, "password": ana_pw},
                    )
                ).json()["access_token"]
                aud_tok = (
                    await client.post(
                        "/api/v1/auth/login",
                        json={"username": aud_user, "password": aud_pw},
                    )
                ).json()["access_token"]

                inv_hdr = {"Authorization": f"Bearer {inv_tok}"}
                ana_hdr = {"Authorization": f"Bearer {ana_tok}"}
                aud_hdr = {"Authorization": f"Bearer {aud_tok}"}

                # /me
                me = await client.get("/api/v1/auth/me", headers=inv_hdr)
                assert me.status_code == 200 and me.json()["username"] == inv_user

                # RBAC denials
                assert (
                    await client.get("/api/v1/audit", headers=ana_hdr)
                ).status_code == 403
                assert (
                    await client.post(
                        "/api/v1/evidence",
                        headers=ana_hdr,
                        files={"file": ("blocked.txt", b"no", "text/plain")},
                    )
                ).status_code == 403
                assert (
                    await client.post(
                        "/api/v1/evidence",
                        headers=inv_hdr,
                        files={"file": ("../../etc/passwd", b"no", "text/plain")},
                    )
                ).status_code == 400

                # Real streaming evidence ingestion (COMPLIANCE 365d applied by bucket default)
                payload = b"sentinel-x milestone 0.8.0 integration evidence payload"
                exp_sha256 = hashlib.sha256(payload).hexdigest()
                exp_blake3 = blake3(payload).hexdigest()

                up = await client.post(
                    "/api/v1/evidence",
                    headers=inv_hdr,
                    files={"file": ("m080-sample.txt", payload, "text/plain")},
                )
                assert up.status_code == 201, up.text
                ev = up.json()
                uploaded_evidence_id = ev["id"]
                assert ev["sha256_hex"] == exp_sha256
                assert ev["blake3_hex"] == exp_blake3
                assert ev["file_size_bytes"] == len(payload)
                assert ev["object_version_id"] is not None
                assert ev["retention_mode"] == "COMPLIANCE"
                assert ev["ingestion_status"] == "verified"
                assert ev["integrity_status"] == "verified"

                # Evidence retrieval + integrity + retention inspection
                assert (
                    await client.get(
                        f"/api/v1/evidence/{uploaded_evidence_id}", headers=ana_hdr
                    )
                ).status_code == 200
                integ = await client.get(
                    f"/api/v1/evidence/{uploaded_evidence_id}/integrity",
                    headers=aud_hdr,
                )
                assert integ.status_code == 200
                assert integ.json()["storage_verified"] is True

                ret = await client.get(
                    f"/api/v1/evidence/{uploaded_evidence_id}/retention",
                    headers=inv_hdr,
                )
                assert ret.status_code == 200
                assert ret.json()["retention_mode"] == "COMPLIANCE"
                assert ret.json()["source"] == "seaweedfs_retention_service"

                # Audit query by auditor shows ingestion event
                aud = await client.get(
                    "/api/v1/audit",
                    headers=aud_hdr,
                    params={
                        "action": "evidence.ingested",
                        "resource_id": uploaded_evidence_id,
                    },
                )
                assert aud.status_code == 200 and aud.json()["total"] == 1

                # Redis worker queue + idempotency + live SeaweedFS reconciliation
                queue = RedisJobQueue(app.state.redis_client)
                job = JobEnvelope(
                    job_type=JobType.RECONCILE_METADATA,
                    payload={
                        "storage_key": ev["storage_key"],
                        "object_version_id": ev["object_version_id"],
                    },
                    correlation_id=f"m080-{uploaded_evidence_id}",
                    idempotency_key=f"m080-reconcile-{uploaded_evidence_id}",
                )
                jid1, created1 = await queue.enqueue(job)
                jid2, created2 = await queue.enqueue(job)
                assert created1 is True and created2 is False and jid1 == jid2

                popped = await queue.pop_next()
                assert popped is not None and popped.job_id == jid1
                final_state = await process_job(
                    queue, popped, storage=SeaweedFSStorageAdapter(settings)
                )
                assert final_state == JobState.SUCCEEDED
    finally:
        # Clean up test evidence DB rows (note: S3 object is COMPLIANCE-locked for 365d and is NOT deleted)
        # Clean up test users AFTER removing FK references on test evidence_items
        with mig_engine.begin() as conn:
            if uploaded_evidence_id:
                conn.execute(
                    text("DELETE FROM public.evidence_items WHERE id = :id"),
                    {"id": uuid.UUID(uploaded_evidence_id)},
                )
            conn.execute(
                text("DELETE FROM public.users WHERE id IN (:a, :b, :c)"),
                {"a": inv_id, "b": ana_id, "c": aud_id},
            )
        mig_engine.dispose()
