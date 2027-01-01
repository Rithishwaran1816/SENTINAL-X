"""Unit tests for case lifecycle transitions, validation, and RBAC permissions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError as PydanticValidationError

from backend.app.core.security import Role, has_permission
from backend.app.modules.cases.models import (
    CaseCategory,
    CaseStatus,
    can_transition_status,
)
from backend.app.modules.cases.schemas import (
    CaseCreateRequest,
    CaseEvidenceAssociateRequest,
    CaseStatusUpdateRequest,
)


def test_case_lifecycle_allowed_transitions() -> None:
    assert can_transition_status(CaseStatus.OPEN, CaseStatus.IN_PROGRESS) is True
    assert can_transition_status(CaseStatus.OPEN, CaseStatus.CLOSED) is True
    assert (
        can_transition_status(CaseStatus.IN_PROGRESS, CaseStatus.UNDER_REVIEW) is True
    )
    assert (
        can_transition_status(CaseStatus.UNDER_REVIEW, CaseStatus.IN_PROGRESS) is True
    )
    assert can_transition_status(CaseStatus.UNDER_REVIEW, CaseStatus.CLOSED) is True


def test_case_lifecycle_invalid_transitions_rejected() -> None:
    assert can_transition_status(CaseStatus.OPEN, CaseStatus.UNDER_REVIEW) is False
    assert can_transition_status(CaseStatus.CLOSED, CaseStatus.OPEN) is False
    assert can_transition_status(CaseStatus.CLOSED, CaseStatus.IN_PROGRESS) is False
    assert can_transition_status(CaseStatus.CLOSED, CaseStatus.UNDER_REVIEW) is False
    assert can_transition_status("INVALID", CaseStatus.OPEN) is False


def test_case_create_validation() -> None:
    valid = CaseCreateRequest(
        case_reference="CASE-2027-001",
        title="Suspicious lateral movement",
        category=CaseCategory.INTRUSION,
    )
    assert valid.case_reference == "CASE-2027-001"

    with pytest.raises(PydanticValidationError):
        CaseCreateRequest(case_reference="../bad/ref", title="Bad reference")

    with pytest.raises(PydanticValidationError):
        CaseCreateRequest(case_reference="CASE-2027-002", title="x")


def test_case_evidence_and_status_schemas_require_reason() -> None:
    with pytest.raises(PydanticValidationError):
        CaseStatusUpdateRequest(status=CaseStatus.IN_PROGRESS, reason="no")

    with pytest.raises(PydanticValidationError):
        CaseEvidenceAssociateRequest(
            evidence_id="00000000-0000-0000-0000-000000000001",  # type: ignore[arg-type]
            reason="x",
        )


def test_case_rbac_least_privilege() -> None:
    # Analyst can only read assigned cases, not create/update/assign/associate
    assert has_permission(Role.ANALYST, "case:read") is True
    assert has_permission(Role.ANALYST, "case:create") is False
    assert has_permission(Role.ANALYST, "case:update") is False
    assert has_permission(Role.ANALYST, "case:assign") is False
    assert has_permission(Role.ANALYST, "case:associate_evidence") is False
    assert has_permission(Role.ANALYST, "custody:read") is False

    # Investigator can manage cases & custody
    assert has_permission(Role.INVESTIGATOR, "case:create") is True
    assert has_permission(Role.INVESTIGATOR, "case:assign") is True
    assert has_permission(Role.INVESTIGATOR, "case:associate_evidence") is True
    assert has_permission(Role.INVESTIGATOR, "custody:read") is True

    # Auditor has read-only oversight
    assert has_permission(Role.AUDITOR, "case:read") is True
    assert has_permission(Role.AUDITOR, "custody:read") is True
    assert has_permission(Role.AUDITOR, "case:create") is False
    assert has_permission(Role.AUDITOR, "case:associate_evidence") is False
