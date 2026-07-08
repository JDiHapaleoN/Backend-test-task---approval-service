import uuid
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Header, Path, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.auth import UserContext, require_permission
from app.database import get_db
from app.idempotency import find_idempotent_response, register_idempotency_record
from app.models import ApprovalRequest, AuditLog, OutboxEvent
from app.schemas import (
    ApprovalRequestCreate,
    ApprovalRequestResponse,
    ApprovalStatus,
    ApproveDecision,
    CancelDecision,
    HealthResponse,
    ReadyResponse,
    RejectDecision,
    SourceType,
)
from app.utils import scrub_secrets

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Monitoring"],
    summary="Liveness check",
)
async def health():
    return HealthResponse()


@router.get(
    "/ready",
    response_model=ReadyResponse,
    tags=["Monitoring"],
    summary="Readiness check",
)
async def ready(db: AsyncSession = Depends(get_db)):
    try:
        from sqlalchemy import text
        # Verify db is responsive
        await db.execute(text("SELECT 1"))
        return ReadyResponse()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database connection failed: {str(e)}",
        )


@router.post(
    "/workspaces/{workspace_id}/approval-requests",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Approval Requests"],
    summary="Create a new approval request",
)
async def create_approval_request(
    workspace_id: str,
    payload: ApprovalRequestCreate,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    context: UserContext = Depends(require_permission("approval:create")),
):
    # Check idempotency
    cached_resp = await find_idempotent_response(db, x_idempotency_key, workspace_id)
    if cached_resp:
        return cached_resp

    # Process and sanitize payload for logs & audit trail
    payload_dict = payload.model_dump()
    scrubbed_payload = scrub_secrets(payload_dict)

    request_id = uuid.uuid4()
    
    # Store request
    new_request = ApprovalRequest(
        id=request_id,
        workspace_id=workspace_id,
        source_type=payload.source_type.value,
        source_id=payload.source_id,
        title=payload.title,
        description=payload.description,
        reviewer_user_ids=payload.reviewer_user_ids,
        status="pending",
    )
    db.add(new_request)

    # Store Audit Log
    audit = AuditLog(
        workspace_id=workspace_id,
        request_id=request_id,
        user_id=context.user_id,
        action="create",
        payload=scrubbed_payload,
    )
    db.add(audit)

    # Store Outbox Event
    event = OutboxEvent(
        workspace_id=workspace_id,
        event_type="approval_request.created",
        payload={
            "id": str(request_id),
            "workspace_id": workspace_id,
            "source_type": payload.source_type.value,
            "source_id": payload.source_id,
            "title": payload.title,
            "status": "pending",
            "reviewer_user_ids": payload.reviewer_user_ids,
            "created_by": context.user_id,
        },
    )
    db.add(event)

    # Prepare return schema to cache in idempotency table
    await db.flush()
    await db.refresh(new_request)
    response_data = ApprovalRequestResponse.model_validate(new_request)

    if x_idempotency_key:
        register_idempotency_record(
            db=db,
            key=x_idempotency_key,
            workspace_id=workspace_id,
            status_code=status.HTTP_201_CREATED,
            response_data=response_data,
        )

    await db.commit()
    return new_request


@router.get(
    "/workspaces/{workspace_id}/approval-requests",
    response_model=List[ApprovalRequestResponse],
    tags=["Approval Requests"],
    summary="Get list of approval requests in a workspace",
)
async def list_approval_requests(
    workspace_id: str,
    source_type: Optional[SourceType] = None,
    status_filter: Optional[ApprovalStatus] = None,
    db: AsyncSession = Depends(get_db),
    context: UserContext = Depends(require_permission("approval:read")),
):
    query = select(ApprovalRequest).filter(ApprovalRequest.workspace_id == workspace_id)
    
    if source_type:
        query = query.filter(ApprovalRequest.source_type == source_type.value)
    if status_filter:
        query = query.filter(ApprovalRequest.status == status_filter.value)
        
    query = query.order_by(ApprovalRequest.created_at.desc())
    result = await db.execute(query)
    requests = result.scalars().all()
    return requests


@router.get(
    "/workspaces/{workspace_id}/approval-requests/{request_id}",
    response_model=ApprovalRequestResponse,
    tags=["Approval Requests"],
    summary="Get a single approval request",
)
async def get_approval_request(
    workspace_id: str,
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    context: UserContext = Depends(require_permission("approval:read")),
):
    result = await db.execute(
        select(ApprovalRequest).filter(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id
        )
    )
    request = result.scalars().first()
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found.",
        )
    return request


@router.post(
    "/workspaces/{workspace_id}/approval-requests/{request_id}/approve",
    response_model=ApprovalRequestResponse,
    tags=["Approval Actions"],
    summary="Approve an approval request",
)
async def approve_request(
    workspace_id: str,
    request_id: uuid.UUID,
    payload: ApproveDecision,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    context: UserContext = Depends(require_permission("approval:decide")),
):
    # Check idempotency
    cached_resp = await find_idempotent_response(db, x_idempotency_key, workspace_id)
    if cached_resp:
        return cached_resp

    # Find request
    result = await db.execute(
        select(ApprovalRequest).filter(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id
        )
    )
    request = result.scalars().first()
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found.",
        )

    # Check state transitions: final states cannot change
    if request.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve request. It is already in a final state: '{request.status}'.",
        )

    # Validate if current user is an authorized reviewer
    if request.reviewer_user_ids and context.user_id not in request.reviewer_user_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied: You are not on the reviewer list for this request.",
        )

    # Perform transition
    decided_at = datetime.now(timezone.utc)
    request.status = "approved"
    request.comment = payload.comment
    request.decided_by = context.user_id
    request.decided_at = decided_at

    # Audit trail
    scrubbed_payload = scrub_secrets(payload.model_dump())
    audit = AuditLog(
        workspace_id=workspace_id,
        request_id=request_id,
        user_id=context.user_id,
        action="approve",
        payload=scrubbed_payload,
    )
    db.add(audit)

    # Outbox event
    event = OutboxEvent(
        workspace_id=workspace_id,
        event_type="approval_request.approved",
        payload={
            "id": str(request_id),
            "workspace_id": workspace_id,
            "status": "approved",
            "comment": payload.comment,
            "decided_by": context.user_id,
            "decided_at": decided_at.isoformat(),
        },
    )
    db.add(event)

    await db.flush()
    await db.refresh(request)
    response_data = ApprovalRequestResponse.model_validate(request)

    if x_idempotency_key:
        register_idempotency_record(
            db=db,
            key=x_idempotency_key,
            workspace_id=workspace_id,
            status_code=status.HTTP_200_OK,
            response_data=response_data,
        )

    await db.commit()
    return request


@router.post(
    "/workspaces/{workspace_id}/approval-requests/{request_id}/reject",
    response_model=ApprovalRequestResponse,
    tags=["Approval Actions"],
    summary="Reject an approval request",
)
async def reject_request(
    workspace_id: str,
    request_id: uuid.UUID,
    payload: RejectDecision,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    context: UserContext = Depends(require_permission("approval:decide")),
):
    # Check idempotency
    cached_resp = await find_idempotent_response(db, x_idempotency_key, workspace_id)
    if cached_resp:
        return cached_resp

    # Find request
    result = await db.execute(
        select(ApprovalRequest).filter(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id
        )
    )
    request = result.scalars().first()
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found.",
        )

    # Check state transitions: final states cannot change
    if request.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reject request. It is already in a final state: '{request.status}'.",
        )

    # Validate if current user is an authorized reviewer
    if request.reviewer_user_ids and context.user_id not in request.reviewer_user_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied: You are not on the reviewer list for this request.",
        )

    # Perform transition
    decided_at = datetime.now(timezone.utc)
    request.status = "rejected"
    request.reason = payload.reason
    request.decided_by = context.user_id
    request.decided_at = decided_at

    # Audit trail
    scrubbed_payload = scrub_secrets(payload.model_dump())
    audit = AuditLog(
        workspace_id=workspace_id,
        request_id=request_id,
        user_id=context.user_id,
        action="reject",
        payload=scrubbed_payload,
    )
    db.add(audit)

    # Outbox event
    event = OutboxEvent(
        workspace_id=workspace_id,
        event_type="approval_request.rejected",
        payload={
            "id": str(request_id),
            "workspace_id": workspace_id,
            "status": "rejected",
            "reason": payload.reason,
            "decided_by": context.user_id,
            "decided_at": decided_at.isoformat(),
        },
    )
    db.add(event)

    await db.flush()
    await db.refresh(request)
    response_data = ApprovalRequestResponse.model_validate(request)

    if x_idempotency_key:
        register_idempotency_record(
            db=db,
            key=x_idempotency_key,
            workspace_id=workspace_id,
            status_code=status.HTTP_200_OK,
            response_data=response_data,
        )

    await db.commit()
    return request


@router.post(
    "/workspaces/{workspace_id}/approval-requests/{request_id}/cancel",
    response_model=ApprovalRequestResponse,
    tags=["Approval Actions"],
    summary="Cancel an approval request",
)
async def cancel_request(
    workspace_id: str,
    request_id: uuid.UUID,
    payload: CancelDecision,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    context: UserContext = Depends(require_permission("approval:cancel")),
):
    # Check idempotency
    cached_resp = await find_idempotent_response(db, x_idempotency_key, workspace_id)
    if cached_resp:
        return cached_resp

    # Find request
    result = await db.execute(
        select(ApprovalRequest).filter(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id
        )
    )
    request = result.scalars().first()
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found.",
        )

    # Check state transitions: final states cannot change
    if request.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel request. It is already in a final state: '{request.status}'.",
        )

    # Perform transition (Note: Anyone in workspace with approval:cancel can cancel)
    decided_at = datetime.now(timezone.utc)
    request.status = "cancelled"
    request.reason = payload.reason
    request.decided_by = context.user_id
    request.decided_at = decided_at

    # Audit trail
    scrubbed_payload = scrub_secrets(payload.model_dump())
    audit = AuditLog(
        workspace_id=workspace_id,
        request_id=request_id,
        user_id=context.user_id,
        action="cancel",
        payload=scrubbed_payload,
    )
    db.add(audit)

    # Outbox event
    event = OutboxEvent(
        workspace_id=workspace_id,
        event_type="approval_request.cancelled",
        payload={
            "id": str(request_id),
            "workspace_id": workspace_id,
            "status": "cancelled",
            "reason": payload.reason,
            "decided_by": context.user_id,
            "decided_at": decided_at.isoformat(),
        },
    )
    db.add(event)

    await db.flush()
    await db.refresh(request)
    response_data = ApprovalRequestResponse.model_validate(request)

    if x_idempotency_key:
        register_idempotency_record(
            db=db,
            key=x_idempotency_key,
            workspace_id=workspace_id,
            status_code=status.HTTP_200_OK,
            response_data=response_data,
        )

    await db.commit()
    return request
