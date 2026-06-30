from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.db.session import get_db
from app.schemas.approval import (
    ApprovalRequestResponse,
    ApproveRequest,
    CancelRequest,
    CreateApprovalRequest,
    RejectRequest,
)
from app.services.approval_service import ApprovalService

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


def authorize(user: CurrentUser, workspace_id: str, action: str) -> None:
    user.require_workspace(workspace_id)
    user.require_action(action)


def get_approval_service(db: Session = Depends(get_db)) -> ApprovalService:
    return ApprovalService(db)


@router.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests",
    status_code=status.HTTP_201_CREATED,
    response_model=ApprovalRequestResponse,
)
def create_approval_request(
    workspace_id: str,
    body: CreateApprovalRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    service: ApprovalService = Depends(get_approval_service),
):
    authorize(user, workspace_id, "approval:create")
    if not idempotency_key:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Idempotency-Key is required")
    return service.create_request(workspace_id, body, user, idempotency_key)


@router.get("/api/v1/workspaces/{workspace_id}/approval-requests", response_model=list[ApprovalRequestResponse])
def list_approval_requests(
    workspace_id: str,
    user: CurrentUser = Depends(get_current_user),
    service: ApprovalService = Depends(get_approval_service),
):
    authorize(user, workspace_id, "approval:read")
    return service.list_requests(workspace_id)


@router.get(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}",
    response_model=ApprovalRequestResponse,
)
def get_approval_request(
    workspace_id: str,
    request_id: str,
    user: CurrentUser = Depends(get_current_user),
    service: ApprovalService = Depends(get_approval_service),
):
    authorize(user, workspace_id, "approval:read")
    return service.get_request(workspace_id, request_id)


@router.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/approve",
    response_model=ApprovalRequestResponse,
)
def approve_request(
    workspace_id: str,
    request_id: str,
    body: ApproveRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    service: ApprovalService = Depends(get_approval_service),
):
    authorize(user, workspace_id, "approval:decide")
    return service.approve(workspace_id, request_id, body, user, idempotency_key)


@router.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/reject",
    response_model=ApprovalRequestResponse,
)
def reject_request(
    workspace_id: str,
    request_id: str,
    body: RejectRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    service: ApprovalService = Depends(get_approval_service),
):
    authorize(user, workspace_id, "approval:decide")
    return service.reject(workspace_id, request_id, body, user, idempotency_key)


@router.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/cancel",
    response_model=ApprovalRequestResponse,
)
def cancel_request(
    workspace_id: str,
    request_id: str,
    body: CancelRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    service: ApprovalService = Depends(get_approval_service),
):
    authorize(user, workspace_id, "approval:cancel")
    return service.cancel(workspace_id, request_id, body, user, idempotency_key)
