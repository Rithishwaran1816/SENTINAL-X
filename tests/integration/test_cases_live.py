"""Live integration & security tests for Milestone 0.9.0 case management and custody."""

from __future__ import annotations

import os
import secrets
import uuid

import httpx
import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from backend.app.core.config import DEFAULT_ENV_FILE, get_settings
from backend.app.core.security import hash_password
from backend.app.main import create_app

load_dotenv(DEFAULT_ENV_FILE, override=False)


def _migrator_engine():
    return create_engine(os.environ["MIGRATION_DATABASE_URL"], future=True)


def _app_engine():
    return create_engine(os.environ["DATABASE_URL"], future=True)


def test_custody_events_append_only_privileges_and_triggers() -> None:
    app_eng = _app_engine()
    cid = uuid.uuid4()
    with app_eng.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO audit.custody_events
                (id, event_type, actor_username, actor_role, reason, metadata_json)
                VALUES (:id, 'TEST_CUSTODY', 'it_user', 'investigator', 'Append-only check', '{}'::jsonb)
                """
            ),
            {"id": cid},
        )
        assert (
            conn.execute(
                text("SELECT id FROM audit.custody_events WHERE id = :id"), {"id": cid}
            ).scalar_one()
            == cid
        )

    for sql in [
        "UPDATE audit.custody_events SET reason = 'tampered' WHERE id = :id",
        "DELETE FROM audit.custody_events WHERE id = :id",
    ]:
        with (
            pytest.raises(Exception, match="permission denied"),
            app_eng.begin() as conn,
        ):
            conn.execute(text(sql), {"id": cid})

    with pytest.raises(Exception, match="permission denied"), app_eng.begin() as conn:
        conn.execute(text("TRUNCATE TABLE audit.custody_events"))

    mig_eng = _migrator_engine()
    for sql in [
        "UPDATE audit.custody_events SET reason = 'tampered' WHERE id = :id",
        "DELETE FROM audit.custody_events WHERE id = :id",
    ]:
        with pytest.raises(Exception, match="append-only"), mig_eng.begin() as conn:
            conn.execute(text(sql), {"id": cid})

    with pytest.raises(Exception, match="append-only"), mig_eng.begin() as conn:
        conn.execute(text("TRUNCATE TABLE audit.custody_events"))

    app_eng.dispose()
    mig_eng.dispose()


@pytest.mark.asyncio
async def test_case_lifecycle_association_idor_and_custody_live() -> None:
    get_settings.cache_clear()
    settings = get_settings()

    inv1_id, inv2_id, eng_id, aud_id, ana_id = (uuid.uuid4() for _ in range(5))
    users = [
        (
            inv1_id,
            f"it_c_inv1_{inv1_id.hex[:6]}",
            secrets.token_urlsafe(16),
            "investigator",
        ),
        (
            inv2_id,
            f"it_c_inv2_{inv2_id.hex[:6]}",
            secrets.token_urlsafe(16),
            "investigator",
        ),
        (
            eng_id,
            f"it_c_eng_{eng_id.hex[:6]}",
            secrets.token_urlsafe(16),
            "forensics_engineer",
        ),
        (aud_id, f"it_c_aud_{aud_id.hex[:6]}", secrets.token_urlsafe(16), "auditor"),
        (ana_id, f"it_c_ana_{ana_id.hex[:6]}", secrets.token_urlsafe(16), "analyst"),
    ]

    mig_eng = _migrator_engine()
    with mig_eng.begin() as conn:
        for uid, uname, pw, role in users:
            conn.execute(
                text(
                    "INSERT INTO public.users (id, username, password_hash, role, is_active) "
                    "VALUES (:id, :u, :p, :r, true)"
                ),
                {"id": uid, "u": uname, "p": hash_password(pw), "r": role},
            )

    case1_id: str | None = None
    case2_id: str | None = None
    ev_id: str | None = None
    app = create_app(settings)

    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):

            async def login(uname: str, pw: str) -> dict[str, str]:
                r = await client.post(
                    "/api/v1/auth/login", json={"username": uname, "password": pw}
                )
                assert r.status_code == 200
                return {"Authorization": f"Bearer {r.json()['access_token']}"}

            inv1_hdr = await login(users[0][1], users[0][2])
            inv2_hdr = await login(users[1][1], users[1][2])
            eng_hdr = await login(users[2][1], users[2][2])
            aud_hdr = await login(users[3][1], users[3][2])
            ana_hdr = await login(users[4][1], users[4][2])

            # 1. Create two cases as inv1 (unauthorised analyst denied)
            assert (
                await client.post(
                    "/api/v1/cases",
                    headers=ana_hdr,
                    json={
                        "case_reference": f"REF-DENY-{inv1_id.hex[:6]}",
                        "title": "Denied",
                    },
                )
            ).status_code == 403

            c1 = await client.post(
                "/api/v1/cases",
                headers=inv1_hdr,
                json={
                    "case_reference": f"CASE-090-A-{inv1_id.hex[:6]}",
                    "title": "Primary Forensic Case",
                    "description": "Milestone 0.9.0 live test",
                    "category": "intrusion",
                },
            )
            assert c1.status_code == 201, c1.text
            case1_id = c1.json()["id"]
            assert c1.json()["status"] == "OPEN"

            c2 = await client.post(
                "/api/v1/cases",
                headers=inv1_hdr,
                json={
                    "case_reference": f"CASE-090-B-{inv1_id.hex[:6]}",
                    "title": "Secondary Correlated Case",
                    "category": "incident",
                },
            )
            assert c2.status_code == 201, c2.text
            case2_id = c2.json()["id"]

            # 2. IDOR check: unassigned investigator receives 404 (non-disclosure)
            assert (
                await client.get(f"/api/v1/cases/{case1_id}", headers=inv2_hdr)
            ).status_code == 404
            assert (
                await client.get(f"/api/v1/cases/{case1_id}/evidence", headers=inv2_hdr)
            ).status_code == 404

            # Auditor has oversight read access
            assert (
                await client.get(f"/api/v1/cases/{case1_id}", headers=aud_hdr)
            ).status_code == 200

            # 3. Invalid lifecycle transition rejected (OPEN -> UNDER_REVIEW)
            bad_tr = await client.post(
                f"/api/v1/cases/{case1_id}/status",
                headers=inv1_hdr,
                json={
                    "status": "UNDER_REVIEW",
                    "reason": "Skipping IN_PROGRESS illegally",
                },
            )
            assert bad_tr.status_code == 409

            # Valid lifecycle transition (OPEN -> IN_PROGRESS)
            ok_tr = await client.post(
                f"/api/v1/cases/{case1_id}/status",
                headers=inv1_hdr,
                json={
                    "status": "IN_PROGRESS",
                    "reason": "Starting active forensic analysis",
                },
            )
            assert ok_tr.status_code == 200 and ok_tr.json()["status"] == "IN_PROGRESS"

            # Update case metadata
            upd = await client.patch(
                f"/api/v1/cases/{case1_id}",
                headers=inv1_hdr,
                json={"title": "Primary Forensic Case (Updated)"},
            )
            assert upd.status_code == 200 and "(Updated)" in upd.json()["title"]

            # 4. Assign forensics engineer to case1 -> gains access
            asg = await client.post(
                f"/api/v1/cases/{case1_id}/investigators",
                headers=inv1_hdr,
                json={
                    "user_id": str(eng_id),
                    "reason": "Assigned for integrity verification",
                },
            )
            assert asg.status_code == 201
            assert (
                await client.get(f"/api/v1/cases/{case1_id}", headers=eng_hdr)
            ).status_code == 200

            # Duplicate assignment rejected (409)
            assert (
                await client.post(
                    f"/api/v1/cases/{case1_id}/investigators",
                    headers=inv1_hdr,
                    json={"user_id": str(eng_id), "reason": "Duplicate assignment"},
                )
            ).status_code == 409

            # 5. Ingest ONE tiny evidence item (COMPLIANCE 365d applied by bucket default)
            ev_res = await client.post(
                "/api/v1/evidence",
                headers=inv1_hdr,
                files={
                    "file": (
                        "m090-case-evidence.txt",
                        b"m090-case-link-test",
                        "text/plain",
                    )
                },
            )
            assert ev_res.status_code == 201, ev_res.text
            ev_id = ev_res.json()["id"]

            # 6. Associate SAME evidence item with BOTH case1 and case2 (no S3 duplication)
            a1 = await client.post(
                f"/api/v1/cases/{case1_id}/evidence",
                headers=inv1_hdr,
                json={
                    "evidence_id": ev_id,
                    "reason": "Primary artifact under examination",
                },
            )
            assert a1.status_code == 201
            a2 = await client.post(
                f"/api/v1/cases/{case2_id}/evidence",
                headers=inv1_hdr,
                json={
                    "evidence_id": ev_id,
                    "reason": "Cross-case correlation artifact",
                },
            )
            assert a2.status_code == 201

            # Duplicate active association rejected (409)
            dup = await client.post(
                f"/api/v1/cases/{case1_id}/evidence",
                headers=inv1_hdr,
                json={"evidence_id": ev_id, "reason": "Duplicate link attempt"},
            )
            assert dup.status_code == 409

            # 7. Case-context integrity verification by assigned forensics engineer
            integ = await client.get(
                f"/api/v1/cases/{case1_id}/evidence/{ev_id}/integrity",
                headers=eng_hdr,
            )
            assert integ.status_code == 200
            assert integ.json()["storage_verified"] is True
            assert integ.json()["retention_mode"] == "COMPLIANCE"

            # 8. Detach evidence from case1 — original evidence & case2 link remain intact!
            det = await client.post(
                f"/api/v1/cases/{case1_id}/evidence/{ev_id}/detach",
                headers=inv1_hdr,
                json={"reason": "Moved out of primary scope after triage"},
            )
            assert (
                det.status_code == 200
                and det.json()["association_status"] == "DETACHED"
            )
            # Still exists in evidence registry & case2!
            assert (
                await client.get(f"/api/v1/evidence/{ev_id}", headers=inv1_hdr)
            ).status_code == 200
            c2_ev = await client.get(
                f"/api/v1/cases/{case2_id}/evidence", headers=inv1_hdr
            )
            assert c2_ev.status_code == 200 and c2_ev.json()["total"] == 1

            # 9. Verify activity (audit.audit_events) and custody (audit.custody_events)
            act = await client.get(
                f"/api/v1/cases/{case1_id}/activity", headers=inv1_hdr
            )
            assert act.status_code == 200 and act.json()["total"] >= 5

            cust = await client.get(
                f"/api/v1/cases/{case1_id}/custody", headers=aud_hdr
            )
            assert cust.status_code == 200
            event_types = {e["event_type"] for e in cust.json()["items"]}
            assert {
                "CASE_CREATED",
                "CASE_STATUS_CHANGED",
                "INVESTIGATOR_ASSIGNED",
                "EVIDENCE_ASSOCIATED",
                "INTEGRITY_VERIFIED",
                "EVIDENCE_DETACHED",
            }.issubset(event_types)

            # 10. Remove investigator assignment -> access revoked immediately
            rem = await client.delete(
                f"/api/v1/cases/{case1_id}/investigators/{eng_id}", headers=inv1_hdr
            )
            assert rem.status_code == 204
            assert (
                await client.get(f"/api/v1/cases/{case1_id}", headers=eng_hdr)
            ).status_code == 404
    finally:
        # Clean up ephemeral test DB rows only (S3 object is COMPLIANCE-locked and NOT deleted;
        # append-only audit/custody rows remain immutable by design).
        with mig_eng.begin() as conn:
            if case1_id:
                conn.execute(
                    text("DELETE FROM public.cases WHERE id = :id"),
                    {"id": uuid.UUID(case1_id)},
                )
            if case2_id:
                conn.execute(
                    text("DELETE FROM public.cases WHERE id = :id"),
                    {"id": uuid.UUID(case2_id)},
                )
            if ev_id:
                conn.execute(
                    text("DELETE FROM public.evidence_items WHERE id = :id"),
                    {"id": uuid.UUID(ev_id)},
                )
            conn.execute(
                text("DELETE FROM public.users WHERE id IN (:a, :b, :c, :d, :e)"),
                {"a": inv1_id, "b": inv2_id, "c": eng_id, "d": aud_id, "e": ana_id},
            )
        mig_eng.dispose()
