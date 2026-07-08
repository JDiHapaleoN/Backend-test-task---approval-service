import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class SourceType(str, Enum):
    PUBLICATION = "publication"
    SCENARIO = "scenario"
    EDIT = "edit"
    EXTERNAL = "external"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


# Base Pydantic model configuration to handle camelCase automatically
class BaseSchema(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class ApprovalRequestCreate(BaseSchema):
    source_type: SourceType
    source_id: str = Field(..., max_length=255)
    title: str = Field(..., max_length=500)
    description: Optional[str] = Field(None, max_length=2000)
    reviewer_user_ids: List[str] = Field(default_factory=list)


class ApprovalRequestResponse(BaseSchema):
    id: uuid.UUID
    workspace_id: str
    source_type: SourceType
    source_id: str
    title: str
    description: Optional[str] = None
    status: ApprovalStatus
    reviewer_user_ids: List[str]
    comment: Optional[str] = None
    reason: Optional[str] = None
    decided_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class ApproveDecision(BaseSchema):
    comment: Optional[str] = Field(None, max_length=2000)


class RejectDecision(BaseSchema):
    reason: str = Field(..., max_length=2000)


class CancelDecision(BaseSchema):
    reason: str = Field(..., max_length=2000)


class HealthResponse(BaseModel):
    status: str = "ok"


class ReadyResponse(BaseModel):
    status: str = "ok"
    database: str = "connected"
