"""Case management, access control, evidence association, and append-only custody service."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import ConflictError, NotFoundError, ValidationError
from backend.app.core.security import Role
from backend.app.modules.audit.models import AuditEvent
from backend.app.modules.audit.service import record_audit_event
from backend.app.modules.cases.models import (
    Case,
    CaseEvidence,
    CaseEvidenceStatus,
    CaseInvestigator,
    CaseStatus,
    CustodyEvent,
    can_transition_status,
)
from backend.app.modules.cases.schemas import (
    CaseCreateRequest,
    CaseUpdateRequest,
)
from backend.app.modules.evidence.models import EvidenceItem
from backend.app.modules.iam.models import User


async def record_custody_event(
    session: AsyncSession,
    *,
    evidence_id: UUID | None,
    case_id: UUID | None,
    event_type: str,
    actor: User,
    reason: str | None = None,
    request_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> CustodyEvent:
    """Append an immutable chain-of-custody event inside the caller's transaction."""
    ev = CustodyEvent(
        evidence_id=evidence_id,
        case_id=case_id,
        event_type=event_type,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        reason=reason,
        request_id=request_id,
        metadata_json=metadata or {},
    )
    session.add(ev)
    await session.flush()
    return ev


async def _is_user_assigned(
    session: AsyncSession, case_id: UUID, user_id: UUID
) -> bool:
    stmt = select(CaseInvestigator.id).where(
        CaseInvestigator.case_id == case_id,
        CaseInvestigator.user_id == user_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def get_authorised_case(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
) -> Case:
    """Return case if actor is authorised; otherwise raise NotFoundError (non-disclosure)."""
    case = (
        await session.execute(select(Case).where(Case.id == case_id))
    ).scalar_one_or_none()
    if case is None:
        raise NotFoundError("Case not found.")

    # Admin and Auditor roles have oversight read visibility; others must be creator or assigned.
    if actor.role in (Role.ADMIN.value, Role.AUDITOR.value):
        return case
    if case.created_by_user_id == actor.id:
        return case
    if await _is_user_assigned(session, case_id, actor.id):
        return case

    raise NotFoundError("Case not found.")


async def list_authorised_cases(
    session: AsyncSession,
    *,
    actor: User,
    limit: int = 50,
    offset: int = 0,
    status_filter: CaseStatus | None = None,
) -> tuple[list[Case], int]:
    """List only cases the actor is authorised to see."""
    base_stmt = select(Case)
    count_stmt = select(func.count()).select_from(Case)

    if actor.role not in (Role.ADMIN.value, Role.AUDITOR.value):
        assigned_ids = select(CaseInvestigator.case_id).where(
            CaseInvestigator.user_id == actor.id
        )
        access_filter = (Case.created_by_user_id == actor.id) | (
            Case.id.in_(assigned_ids)
        )
        base_stmt = base_stmt.where(access_filter)
        count_stmt = count_stmt.where(access_filter)

    if status_filter is not None:
        base_stmt = base_stmt.where(Case.status == status_filter.value)
        count_stmt = count_stmt.where(Case.status == status_filter.value)

    total = int((await session.execute(count_stmt)).scalar_one())
    items = list(
        (
            await session.execute(
                base_stmt.order_by(Case.created_at.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return items, total


async def create_case(
    session: AsyncSession,
    *,
    payload: CaseCreateRequest,
    actor: User,
    request_id: str | None = None,
) -> Case:
    case = Case(
        case_reference=payload.case_reference.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        category=payload.category.value,
        status=CaseStatus.OPEN.value,
        created_by_user_id=actor.id,
    )
    session.add(case)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("A case with that case_reference already exists.") from exc

    # Automatically assign creator as an investigator on their case
    session.add(
        CaseInvestigator(
            case_id=case.id,
            user_id=actor.id,
            assigned_by_user_id=actor.id,
        )
    )
    await session.flush()

    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.created",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={"case_reference": case.case_reference, "category": case.category},
    )
    await record_custody_event(
        session,
        evidence_id=None,
        case_id=case.id,
        event_type="CASE_CREATED",
        actor=actor,
        reason="Initial case creation",
        request_id=request_id,
        metadata={"case_reference": case.case_reference, "status": case.status},
    )
    await session.commit()
    return case


async def update_case(
    session: AsyncSession,
    *,
    case_id: UUID,
    payload: CaseUpdateRequest,
    actor: User,
    request_id: str | None = None,
) -> Case:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    if case.status == CaseStatus.CLOSED.value:
        raise ConflictError("Closed cases cannot be modified.")

    changed: dict[str, Any] = {}
    if payload.title is not None:
        case.title = payload.title.strip()
        changed["title"] = case.title
    if payload.description is not None:
        case.description = payload.description.strip()
        changed["description_updated"] = True
    if payload.category is not None:
        case.category = payload.category.value
        changed["category"] = case.category
    if not changed:
        raise ValidationError("No updatable fields provided.")

    case.updated_at = datetime.now(UTC)
    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.updated",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={"case_reference": case.case_reference, "changes": changed},
    )
    await session.commit()
    return case


async def transition_case_status(
    session: AsyncSession,
    *,
    case_id: UUID,
    new_status: CaseStatus,
    reason: str,
    actor: User,
    request_id: str | None = None,
) -> Case:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    old_status = case.status
    if not can_transition_status(old_status, new_status):
        raise ConflictError(
            f"Invalid case status transition: {old_status} -> {new_status.value}."
        )

    now = datetime.now(UTC)
    case.status = new_status.value
    case.updated_at = now
    if new_status == CaseStatus.CLOSED:
        case.closed_at = now

    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.status_changed",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={
            "case_reference": case.case_reference,
            "from_status": old_status,
            "to_status": new_status.value,
            "reason": reason,
        },
    )
    await record_custody_event(
        session,
        evidence_id=None,
        case_id=case.id,
        event_type="CASE_STATUS_CHANGED",
        actor=actor,
        reason=reason,
        request_id=request_id,
        metadata={"from_status": old_status, "to_status": new_status.value},
    )
    await session.commit()
    return case


async def assign_investigator(
    session: AsyncSession,
    *,
    case_id: UUID,
    target_user_id: UUID,
    reason: str,
    actor: User,
    request_id: str | None = None,
) -> tuple[CaseInvestigator, User]:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    target = (
        await session.execute(
            select(User).where(User.id == target_user_id, User.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundError("Target user not found or inactive.")

    assignment = CaseInvestigator(
        case_id=case.id,
        user_id=target.id,
        assigned_by_user_id=actor.id,
    )
    session.add(assignment)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("User is already assigned to this case.") from exc

    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.investigator_assigned",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={
            "case_reference": case.case_reference,
            "assigned_user_id": str(target.id),
            "assigned_username": target.username,
            "reason": reason,
        },
    )
    await record_custody_event(
        session,
        evidence_id=None,
        case_id=case.id,
        event_type="INVESTIGATOR_ASSIGNED",
        actor=actor,
        reason=reason,
        request_id=request_id,
        metadata={
            "assigned_user_id": str(target.id),
            "assigned_username": target.username,
        },
    )
    await session.commit()
    return assignment, target


async def remove_investigator(
    session: AsyncSession,
    *,
    case_id: UUID,
    target_user_id: UUID,
    actor: User,
    request_id: str | None = None,
) -> None:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    assignment = (
        await session.execute(
            select(CaseInvestigator).where(
                CaseInvestigator.case_id == case.id,
                CaseInvestigator.user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if assignment is None:
        raise NotFoundError("Investigator assignment not found.")

    await session.delete(assignment)
    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.investigator_removed",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={
            "case_reference": case.case_reference,
            "removed_user_id": str(target_user_id),
        },
    )
    await record_custody_event(
        session,
        evidence_id=None,
        case_id=case.id,
        event_type="INVESTIGATOR_REMOVED",
        actor=actor,
        reason="Investigator removed from case",
        request_id=request_id,
        metadata={"removed_user_id": str(target_user_id)},
    )
    await session.commit()


async def list_investigators(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
) -> list[tuple[CaseInvestigator, User]]:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    stmt = (
        select(CaseInvestigator, User)
        .join(User, User.id == CaseInvestigator.user_id)
        .where(CaseInvestigator.case_id == case.id)
        .order_by(CaseInvestigator.assigned_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [(r[0], r[1]) for r in rows]


async def associate_evidence(
    session: AsyncSession,
    *,
    case_id: UUID,
    evidence_id: UUID,
    reason: str,
    actor: User,
    request_id: str | None = None,
) -> tuple[CaseEvidence, EvidenceItem]:
    """Associate existing independent evidence with a case without duplicating S3 objects."""
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    if case.status == CaseStatus.CLOSED.value:
        raise ConflictError("Cannot associate evidence with a closed case.")

    evidence = (
        await session.execute(
            select(EvidenceItem).where(EvidenceItem.id == evidence_id)
        )
    ).scalar_one_or_none()
    if evidence is None:
        raise NotFoundError("Evidence item not found.")

    link = CaseEvidence(
        case_id=case.id,
        evidence_id=evidence.id,
        associated_by_user_id=actor.id,
        reason=reason.strip(),
        status=CaseEvidenceStatus.ACTIVE.value,
    )
    session.add(link)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            "Evidence is already actively associated with this case."
        ) from exc

    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.evidence_associated",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={
            "case_reference": case.case_reference,
            "evidence_id": str(evidence.id),
            "object_version_id": evidence.object_version_id,
            "reason": link.reason,
        },
    )
    await record_custody_event(
        session,
        evidence_id=evidence.id,
        case_id=case.id,
        event_type="EVIDENCE_ASSOCIATED",
        actor=actor,
        reason=link.reason,
        request_id=request_id,
        metadata={
            "case_reference": case.case_reference,
            "sha256_hex": evidence.sha256_hex,
            "blake3_hex": evidence.blake3_hex,
            "object_version_id": evidence.object_version_id,
        },
    )
    await session.commit()
    return link, evidence


async def detach_evidence(
    session: AsyncSession,
    *,
    case_id: UUID,
    evidence_id: UUID,
    reason: str,
    actor: User,
    request_id: str | None = None,
) -> CaseEvidence:
    """Detach evidence from a case — NEVER deletes the original evidence object or metadata."""
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    link = (
        await session.execute(
            select(CaseEvidence).where(
                CaseEvidence.case_id == case.id,
                CaseEvidence.evidence_id == evidence_id,
                CaseEvidence.status == CaseEvidenceStatus.ACTIVE.value,
            )
        )
    ).scalar_one_or_none()
    if link is None:
        raise NotFoundError("Active evidence association not found in this case.")

    link.status = CaseEvidenceStatus.DETACHED.value
    link.detached_at = datetime.now(UTC)
    link.detached_by_user_id = actor.id
    link.detach_reason = reason.strip()

    await record_audit_event(
        session,
        actor_user_id=actor.id,
        actor_username=actor.username,
        actor_role=actor.role,
        action="case.evidence_detached",
        resource_type="case",
        resource_id=str(case.id),
        request_id=request_id,
        result="success",
        metadata={
            "case_reference": case.case_reference,
            "evidence_id": str(evidence_id),
            "reason": link.detach_reason,
        },
    )
    await record_custody_event(
        session,
        evidence_id=evidence_id,
        case_id=case.id,
        event_type="EVIDENCE_DETACHED",
        actor=actor,
        reason=link.detach_reason,
        request_id=request_id,
        metadata={"case_reference": case.case_reference},
    )
    await session.commit()
    return link


async def list_case_evidence(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
    include_detached: bool = False,
) -> list[tuple[CaseEvidence, EvidenceItem]]:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    stmt = (
        select(CaseEvidence, EvidenceItem)
        .join(EvidenceItem, EvidenceItem.id == CaseEvidence.evidence_id)
        .where(CaseEvidence.case_id == case.id)
    )
    if not include_detached:
        stmt = stmt.where(CaseEvidence.status == CaseEvidenceStatus.ACTIVE.value)
    stmt = stmt.order_by(CaseEvidence.associated_at.desc())
    rows = (await session.execute(stmt)).all()
    return [(r[0], r[1]) for r in rows]


async def list_case_activity(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    """Query append-only `audit.audit_events` scoped to a specific authorised case."""
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    cid = str(case.id)
    total = int(
        (
            await session.execute(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.resource_type == "case", AuditEvent.resource_id == cid
                )
            )
        ).scalar_one()
    )
    items = list(
        (
            await session.execute(
                select(AuditEvent)
                .where(
                    AuditEvent.resource_type == "case", AuditEvent.resource_id == cid
                )
                .order_by(AuditEvent.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return items, total


async def list_case_custody(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
    evidence_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[CustodyEvent], int]:
    case = await get_authorised_case(session, case_id=case_id, actor=actor)
    filters = [CustodyEvent.case_id == case.id]
    if evidence_id is not None:
        filters.append(CustodyEvent.evidence_id == evidence_id)

    total = int(
        (
            await session.execute(
                select(func.count()).select_from(CustodyEvent).where(*filters)
            )
        ).scalar_one()
    )
    items = list(
        (
            await session.execute(
                select(CustodyEvent)
                .where(*filters)
                .order_by(CustodyEvent.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return items, total
