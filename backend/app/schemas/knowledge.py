"""Pydantic schemas for Knowledge Base entries."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.knowledge import KnowledgeCategory


class KnowledgeBase(BaseModel):
    category: KnowledgeCategory = KnowledgeCategory.BUSINESS_INFO
    title: str = Field(..., min_length=1, max_length=255)
    question: str | None = None
    answer: str | None = None
    content: str = Field(..., min_length=1)
    language: str = Field(default="en", max_length=8)
    is_active: bool = True


class KnowledgeCreate(KnowledgeBase):
    pass


class KnowledgeUpdate(BaseModel):
    category: KnowledgeCategory | None = None
    title: str | None = Field(None, min_length=1, max_length=255)
    question: str | None = None
    answer: str | None = None
    content: str | None = None
    language: str | None = None
    is_active: bool | None = None


class KnowledgeResponse(KnowledgeBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
