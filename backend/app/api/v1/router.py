"""Aggregate API v1 routers."""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.modules.audit.router import router as audit_router
from backend.app.modules.cases.router import router as cases_router
from backend.app.modules.evidence.router import router as evidence_router
from backend.app.modules.iam.router import router as auth_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth_router)
api_v1_router.include_router(evidence_router)
api_v1_router.include_router(cases_router)
api_v1_router.include_router(audit_router)
