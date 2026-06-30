from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.db.session import get_db
from app.schemas.approval import ApproveRequest, CancelRequest, CreateApprovalRequest, RejectRequest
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


@router.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests",
    status_code=status.HTTP_201_CREATED,
)
def create_approval_request(
    workspace_id: str,
    body: CreateApprovalRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize(user, workspace_id, "approval:create")
    if not idempotency_key:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Idempotency-Key is required")
    service = ApprovalService(db)
    result = service.create_request(workspace_id, body, user, idempotency_key)
    response.status_code = status.HTTP_201_CREATED
    return result


@router.get("/api/v1/workspaces/{workspace_id}/approval-requests")
def list_approval_requests(
    workspace_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize(user, workspace_id, "approval:read")
    return ApprovalService(db).list_requests(workspace_id)


@router.get("/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}")
def get_approval_request(
    workspace_id: str,
    request_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize(user, workspace_id, "approval:read")
    return ApprovalService(db).get_request(workspace_id, request_id)


@router.post("/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/approve")
def approve_request(
    workspace_id: str,
    request_id: str,
    body: ApproveRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize(user, workspace_id, "approval:decide")
    return ApprovalService(db).approve(workspace_id, request_id, body, user, idempotency_key)


@router.post("/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/reject")
def reject_request(
    workspace_id: str,
    request_id: str,
    body: RejectRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize(user, workspace_id, "approval:decide")
    return ApprovalService(db).reject(workspace_id, request_id, body, user, idempotency_key)


@router.post("/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/cancel")
def cancel_request(
    workspace_id: str,
    request_id: str,
    body: CancelRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize(user, workspace_id, "approval:cancel")
    return ApprovalService(db).cancel(workspace_id, request_id, body, user, idempotency_key)

