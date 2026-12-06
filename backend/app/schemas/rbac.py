"""Pydantic schemas for dynamic RBAC permissions and organization roles."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PermissionCreate(BaseModel):
    code: str = Field(..., min_length=3, max_length=100, pattern=r"^[a-z0-9_]+:[a-z0-9_]+$")
    name: str = Field(..., min_length=2, max_length=150)
    description: str | None = None
    category: str = Field(default="GENERAL", min_length=2, max_length=50)


class PermissionResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None = None
    code: str
    name: str
    description: str | None = None
    category: str

    model_config = ConfigDict(from_attributes=True)


class RoleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = None
    permission_ids: list[uuid.UUID] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = None
    permission_ids: list[uuid.UUID] | None = None


class RoleResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    is_system: bool
    permissions: list[PermissionResponse] = Field(default_factory=list)
    created_at: datetime
