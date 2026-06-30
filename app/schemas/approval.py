from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


def to_camel(value: str) -> str:
    parts = value.split("_")
    return parts[0] + "".join(part.capitalize() for part in parts[1:])


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class SourceType(str, Enum):
    publication = "publication"
    scenario = "scenario"
    edit = "edit"
    external = "external"


class ApprovalStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class CreateApprovalRequest(CamelModel):
    source_type: SourceType
    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str | None = None
    reviewer_user_ids: list[str] = Field(min_length=1)

    @field_validator("source_id", "title")
    @classmethod
    def non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped

    @field_validator("reviewer_user_ids")
    @classmethod
    def reviewers_non_blank(cls, value: list[str]) -> list[str]:
        stripped = [item.strip() for item in value]
        if any(not item for item in stripped):
            raise ValueError("reviewer ids must not be blank")
        return stripped


class ApproveRequest(CamelModel):
    comment: str | None = None


class RejectRequest(CamelModel):
    reason: str = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def reason_non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class CancelRequest(RejectRequest):
    pass


class ApprovalRequestResponse(CamelModel):
    id: str
    workspace_id: str
    source_type: SourceType
    source_id: str
    title: str
    description: str | None
    status: ApprovalStatus
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    decided_by_user_id: str | None
    decided_at: datetime | None
    decision_comment: str | None
    decision_reason: str | None
    reviewer_user_ids: list[str]
