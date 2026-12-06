"""Pydantic schemas for multi-tenant organizations and channels."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_strength
from app.models.organization import ChannelProvider, OrganizationRole, OrganizationStatus


class OrganizationBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    slug: str = Field(..., min_length=2, max_length=100)
    industry: str | None = None
    description: str | None = None
    website: str | None = None
    timezone: str = "Asia/Kolkata"
    default_language: str = "en"


class OrganizationCreate(OrganizationBase):
    owner_name: str | None = Field(None, min_length=2, max_length=255)
    owner_email: EmailStr | None = None
    owner_password: str | None = None

    @field_validator("owner_password")
    @classmethod
    def check_owner_password_strength(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        return validate_password_strength(v)


class OrganizationUpdate(BaseModel):
    name: str | None = None
    industry: str | None = None
    description: str | None = None
    website: str | None = None
    timezone: str | None = None
    default_language: str | None = None
    status: OrganizationStatus | None = None


class OrganizationResponse(OrganizationBase):
    id: uuid.UUID
    status: OrganizationStatus
    owner_temporary_password: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationUserResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    role: OrganizationRole
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WhatsAppChannelCreate(BaseModel):
    phone_number_id: str = Field(..., min_length=5, max_length=64)
    waba_id: str | None = None
    display_phone_number: str | None = None
    provider: ChannelProvider = ChannelProvider.META_CLOUD


class WhatsAppChannelResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    provider: ChannelProvider
    phone_number_id: str
    waba_id: str | None = None
    display_phone_number: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationMemberCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    password: str | None = None
    role: OrganizationRole = OrganizationRole.AGENT
    custom_role_id: uuid.UUID | None = None

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        return validate_password_strength(v)


class OrganizationMemberUpdate(BaseModel):
    role: OrganizationRole | None = None
    custom_role_id: uuid.UUID | None = None
    is_active: bool | None = None


class OrganizationMemberResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    name: str
    email: str
    role: OrganizationRole
    custom_role_id: uuid.UUID | None = None
    custom_role_name: str | None = None
    is_active: bool
    must_change_password: bool = False
    temporary_password: str | None = None
    created_at: datetime
