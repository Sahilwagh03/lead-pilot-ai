"""Schemas for knowledge imports and AI onboarding extraction."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.models.knowledge_source import KnowledgeExtractionStatus, KnowledgeSourceType
from app.schemas.playbook import PlaybookDraftUpdate


class TextImportRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    content: str = Field(..., min_length=10)


class WebsiteImportRequest(BaseModel):
    title: str | None = None
    url: str = Field(..., min_length=8)
    max_pages: int = Field(default=10, ge=1, le=25)
    max_depth: int = Field(default=2, ge=0, le=3)
    auto_populate_playbook: bool = True


class PortfolioImportRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=1000)
    title: str | None = None
    service_name: str | None = None
    notes: str | None = None
    auto_populate_playbook: bool = True


class KnowledgeSourceResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    source_type: KnowledgeSourceType
    title: str
    source_url: str | None = None
    original_filename: str | None = None
    extraction_status: KnowledgeExtractionStatus
    extracted_content: str
    source_metadata: dict[str, Any]
    content_checksum: str | None = None
    duplicate: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PlainLanguageExtractRequest(BaseModel):
    description: str = Field(..., min_length=20, max_length=10000)


class PlainLanguageExtractResponse(BaseModel):
    raw_input: str
    suggested_draft: PlaybookDraftUpdate
    confidence: float
    notes: list[str] = Field(default_factory=list)
