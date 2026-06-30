import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser
from app.core.sanitization import sanitize_value
from app.models.approval import (
    ApprovalRequest,
    ApprovalReviewer,
    AuditLog,
    IdempotencyKey,
    OutboxEvent,
)
from app.repositories.approval_repository import ApprovalRepository
from app.schemas.approval import (
    ApprovalRequestResponse,
    ApproveRequest,
    CancelRequest,
    CreateApprovalRequest,
    RejectRequest,
)

FINAL_STATUSES = {"approved", "rejected", "cancelled"}
CREATE_OPERATION = "POST /api/v1/workspaces/{workspace_id}/approval-requests"


@dataclass(frozen=True)
class DecisionSpec:
    route_action: str
    target_status: str
    event_type: str
    audit_action: str


APPROVE_DECISION = DecisionSpec(
    route_action="approve",
    target_status="approved",
    event_type="ApprovalRequestApproved",
    audit_action="approval_request.approved",
)
REJECT_DECISION = DecisionSpec(
    route_action="reject",
    target_status="rejected",
    event_type="ApprovalRequestRejected",
    audit_action="approval_request.rejected",
)
CANCEL_DECISION = DecisionSpec(
    route_action="cancel",
    target_status="cancelled",
    event_type="ApprovalRequestCancelled",
    audit_action="approval_request.cancelled",
)


def decision_operation(request_id: str, route_action: str) -> str:
    return f"POST /api/v1/workspaces/{{workspace_id}}/approval-requests/{request_id}/{route_action}"


def request_hash(payload: dict) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def response_for(request: ApprovalRequest) -> dict:
    response = ApprovalRequestResponse(
        id=request.id,
        workspace_id=request.workspace_id,
        source_type=request.source_type,
        source_id=request.source_id,
        title=request.title,
        description=request.description,
        status=request.status,
        created_by_user_id=request.created_by_user_id,
        created_at=request.created_at,
        updated_at=request.updated_at,
        decided_by_user_id=request.decided_by_user_id,
        decided_at=request.decided_at,
        decision_comment=request.decision_comment,
        decision_reason=request.decision_reason,
        reviewer_user_ids=[reviewer.reviewer_user_id for reviewer in request.reviewers],
    )
    return response.model_dump(mode="json", by_alias=True)


def event_payload(request: ApprovalRequest) -> dict:
    return sanitize_value(
        {
            "id": request.id,
            "workspaceId": request.workspace_id,
            "sourceType": request.source_type,
            "sourceId": request.source_id,
            "title": request.title,
            "description": request.description,
            "status": request.status,
            "createdByUserId": request.created_by_user_id,
            "decidedByUserId": request.decided_by_user_id,
            "decisionComment": request.decision_comment,
            "decisionReason": request.decision_reason,
            "reviewerUserIds": [reviewer.reviewer_user_id for reviewer in request.reviewers],
        }
    )


class ApprovalService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ApprovalRepository(db)

    def list_requests(self, workspace_id: str) -> list[dict]:
        return [response_for(item) for item in self.repo.list(workspace_id)]

    def get_request(self, workspace_id: str, request_id: str) -> dict:
        request = self.repo.get(workspace_id, request_id)
        if request is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
        return response_for(request)

    def create_request(
        self,
        workspace_id: str,
        body: CreateApprovalRequest,
        actor: CurrentUser,
        idempotency_key: str,
    ) -> dict:
        payload = body.model_dump(mode="json", by_alias=True)
        payload_hash = request_hash(payload)

        with self.db.begin():
            existing = self.repo.get_idempotency(workspace_id, CREATE_OPERATION, idempotency_key)
            if existing:
                self._ensure_same_payload(existing, payload_hash)
                return existing.response_json

            request = ApprovalRequest(
                workspace_id=workspace_id,
                source_type=body.source_type.value,
                source_id=sanitize_value(body.source_id),
                title=sanitize_value(body.title),
                description=sanitize_value(body.description),
                status="pending",
                created_by_user_id=actor.user_id,
            )
            request.reviewers = [
                ApprovalReviewer(reviewer_user_id=sanitize_value(reviewer_id))
                for reviewer_id in body.reviewer_user_ids
            ]
            self.db.add(request)
            self.db.flush()

            self._add_audit(
                workspace_id=workspace_id,
                request_id=request.id,
                actor_user_id=actor.user_id,
                action="approval_request.created",
                before_status=None,
                after_status="pending",
                metadata={"sourceType": request.source_type, "reviewerCount": len(request.reviewers)},
            )
            self._add_event(request, "ApprovalRequestCreated")
            response = response_for(request)
            self.db.add(
                IdempotencyKey(
                    workspace_id=workspace_id,
                    operation=CREATE_OPERATION,
                    idempotency_key=idempotency_key,
                    request_hash=payload_hash,
                    approval_request_id=request.id,
                    response_json=response,
                )
            )
            return response

    def approve(
        self,
        workspace_id: str,
        request_id: str,
        body: ApproveRequest,
        actor: CurrentUser,
        idempotency_key: str | None,
    ) -> dict:
        return self._decide(
            workspace_id=workspace_id,
            request_id=request_id,
            body=body,
            actor=actor,
            idempotency_key=idempotency_key,
            decision=APPROVE_DECISION,
            comment=sanitize_value(body.comment),
            reason=None,
        )

    def reject(
        self,
        workspace_id: str,
        request_id: str,
        body: RejectRequest,
        actor: CurrentUser,
        idempotency_key: str | None,
    ) -> dict:
        return self._decide(
            workspace_id=workspace_id,
            request_id=request_id,
            body=body,
            actor=actor,
            idempotency_key=idempotency_key,
            decision=REJECT_DECISION,
            comment=None,
            reason=sanitize_value(body.reason),
        )

    def cancel(
        self,
        workspace_id: str,
        request_id: str,
        body: CancelRequest,
        actor: CurrentUser,
        idempotency_key: str | None,
    ) -> dict:
        return self._decide(
            workspace_id=workspace_id,
            request_id=request_id,
            body=body,
            actor=actor,
            idempotency_key=idempotency_key,
            decision=CANCEL_DECISION,
            comment=None,
            reason=sanitize_value(body.reason),
        )

    def _decide(
        self,
        workspace_id: str,
        request_id: str,
        body: ApproveRequest | RejectRequest | CancelRequest,
        actor: CurrentUser,
        idempotency_key: str | None,
        decision: DecisionSpec,
        comment: str | None,
        reason: str | None,
    ) -> dict:
        operation = decision_operation(request_id, decision.route_action)
        payload = body.model_dump(mode="json", by_alias=True)
        payload_hash = request_hash(payload)

        with self.db.begin():
            if idempotency_key:
                existing = self.repo.get_idempotency(workspace_id, operation, idempotency_key)
                if existing:
                    self._ensure_same_payload(existing, payload_hash)
                    return existing.response_json

            request = self.repo.get(workspace_id, request_id)
            if request is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
            if request.status in FINAL_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Approval request already has a final status",
                )

            before_status = request.status
            decided_at = datetime.now(timezone.utc)
            request.status = decision.target_status
            request.decided_by_user_id = actor.user_id
            request.decided_at = decided_at
            request.decision_comment = comment
            request.decision_reason = reason
            request.updated_at = decided_at
            self.db.flush()

            self._add_audit(
                workspace_id=workspace_id,
                request_id=request.id,
                actor_user_id=actor.user_id,
                action=decision.audit_action,
                before_status=before_status,
                after_status=decision.target_status,
                metadata={"decision": decision.target_status},
            )
            self._add_event(request, decision.event_type)
            response = response_for(request)

            if idempotency_key:
                self.db.add(
                    IdempotencyKey(
                        workspace_id=workspace_id,
                        operation=operation,
                        idempotency_key=idempotency_key,
                        request_hash=payload_hash,
                        approval_request_id=request.id,
                        response_json=response,
                    )
                )
            return response

    def _add_audit(
        self,
        workspace_id: str,
        request_id: str,
        actor_user_id: str,
        action: str,
        before_status: str | None,
        after_status: str | None,
        metadata: dict,
    ) -> None:
        self.db.add(
            AuditLog(
                workspace_id=workspace_id,
                request_id=request_id,
                actor_user_id=actor_user_id,
                action=action,
                before_status=before_status,
                after_status=after_status,
                metadata_json=sanitize_value(metadata),
            )
        )

    def _add_event(self, request: ApprovalRequest, event_type: str) -> None:
        self.db.add(
            OutboxEvent(
                workspace_id=request.workspace_id,
                aggregate_type="approval_request",
                aggregate_id=request.id,
                event_type=event_type,
                payload_json=event_payload(request),
            )
        )

    def _ensure_same_payload(self, existing: IdempotencyKey, payload_hash: str) -> None:
        if existing.request_hash != payload_hash:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency payload mismatch")
