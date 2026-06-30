from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.approval import ApprovalRequest, IdempotencyKey


class ApprovalRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, workspace_id: str, request_id: str) -> ApprovalRequest | None:
        stmt = (
            select(ApprovalRequest)
            .options(selectinload(ApprovalRequest.reviewers))
            .where(ApprovalRequest.workspace_id == workspace_id, ApprovalRequest.id == request_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list(self, workspace_id: str) -> list[ApprovalRequest]:
        stmt = (
            select(ApprovalRequest)
            .options(selectinload(ApprovalRequest.reviewers))
            .where(ApprovalRequest.workspace_id == workspace_id)
            .order_by(ApprovalRequest.created_at.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_idempotency(self, workspace_id: str, operation: str, key: str) -> IdempotencyKey | None:
        stmt = select(IdempotencyKey).where(
            IdempotencyKey.workspace_id == workspace_id,
            IdempotencyKey.operation == operation,
            IdempotencyKey.idempotency_key == key,
        )
        return self.db.execute(stmt).scalar_one_or_none()

