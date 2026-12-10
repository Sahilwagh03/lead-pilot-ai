"""Per-workspace messaging configuration, lead custom fields and media assets (Phase 3 foundations)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin, utc_now

DEFAULT_OPT_OUT_KEYWORDS = ["stop", "unsubscribe", "opt out", "band karo"]
DEFAULT_OPT_IN_KEYWORDS = ["start", "subscribe"]
DEFAULT_OPT_OUT_CONFIRMATION = (
    "You've been unsubscribed from offers. Reply START to re-subscribe."
)


class MessagingSettings(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "messaging_settings"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    # Off by default: many businesses (e.g. restaurants) message customers late in the evening.
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    quiet_hours_start: Mapped[str] = mapped_column(String(5), default="23:00", nullable=False)
    quiet_hours_end: Mapped[str] = mapped_column(String(5), default="08:00", nullable=False)
    send_rate_per_second: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    daily_broadcast_cap: Mapped[int] = mapped_column(Integer, default=1000, nullable=False)
    marketing_frequency_cap_count: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    marketing_frequency_cap_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    opt_out_keywords: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: list(DEFAULT_OPT_OUT_KEYWORDS), nullable=False
    )
    opt_out_confirmation_text: Mapped[str] = mapped_column(
        Text, default=DEFAULT_OPT_OUT_CONFIRMATION, nullable=False
    )
    opt_in_keywords: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: list(DEFAULT_OPT_IN_KEYWORDS), nullable=False
    )
    test_recipients: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    default_reply_handling: Mapped[str] = mapped_column(String(16), default="AI", nullable=False)


class LeadCustomField(Base, UUIDMixin):
    __tablename__ = "lead_custom_fields"
    __table_args__ = (UniqueConstraint("organization_id", "key", name="uq_lead_custom_fields_org_key"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    field_type: Mapped[str] = mapped_column(String(16), default="TEXT", nullable=False)  # TEXT|NUMBER|DATE|BOOLEAN
    created_from_import_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MediaAsset(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "media_assets"
    __table_args__ = (UniqueConstraint("organization_id", "sha256", name="uq_media_assets_org_sha256"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # IMAGE | VIDEO | DOCUMENT
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Deferred so listing assets never loads file bytes.
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    meta_media_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    meta_media_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta_phone_number_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


def media_asset_summary(asset: "MediaAsset") -> dict[str, Any]:
    return {
        "id": str(asset.id),
        "kind": asset.kind,
        "file_name": asset.file_name,
        "mime_type": asset.mime_type,
        "size_bytes": asset.size_bytes,
        "width": asset.width,
        "height": asset.height,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
    }
