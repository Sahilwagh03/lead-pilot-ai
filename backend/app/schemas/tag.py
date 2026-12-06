"""Pydantic schemas for tags and lead tag assignments."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.tag import TagAssignmentSource, TagCategory


class TagBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    category: TagCategory = TagCategory.CUSTOM
    description: str | None = None
    color: str = Field(default="#3B82F6", max_length=16)
    is_active: bool = True


class TagCreate(TagBase):
    pass


class TagUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    category: TagCategory | None = None
    description: str | None = None
    color: str | None = None
    is_active: bool | None = None


class TagResponse(TagBase):
    id: uuid.UUID
    created_at: datetime

    model_config = {"from_attributes": True}


class LeadTagAssignRequest(BaseModel):
    tag_id: uuid.UUID


class LeadTagResponse(BaseModel):
    lead_id: uuid.UUID
    tag_id: uuid.UUID
    tag: TagResponse
    assignment_source: TagAssignmentSource
    assigned_by: uuid.UUID | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
