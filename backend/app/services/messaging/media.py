"""Media assets for template headers: validation, storage (Postgres) and the Meta media-id cache."""

import hashlib
import struct
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestException
from app.models.base import utc_now
from app.models.messaging import MediaAsset
from app.services.whatsapp.client import WhatsAppClient

# Formats Meta accepts for template headers (confirm against Meta's current media docs).
ALLOWED_MIME = {
    "image/jpeg": "IMAGE",
    "image/png": "IMAGE",
    "video/mp4": "VIDEO",
    "application/pdf": "DOCUMENT",
}


def _max_bytes(kind: str) -> int:
    mb = {
        "IMAGE": settings.MEDIA_MAX_IMAGE_MB,
        "VIDEO": settings.MEDIA_MAX_VIDEO_MB,
        "DOCUMENT": settings.MEDIA_MAX_DOCUMENT_MB,
    }[kind]
    return mb * 1024 * 1024


def _sniff_mime(data: bytes) -> str | None:
    """Trust the bytes, not the browser's Content-Type."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if len(data) > 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    return None


def image_size(data: bytes, mime: str) -> tuple[int | None, int | None]:
    try:
        if mime == "image/png" and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
        if mime == "image/jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return int(w), int(h)
                i += 2 + seg_len
    except struct.error:
        pass
    return None, None


async def create_media_asset(
    session: AsyncSession,
    organization_id: uuid.UUID,
    data: bytes,
    file_name: str,
    created_by: uuid.UUID | None,
) -> MediaAsset:
    mime = _sniff_mime(data)
    if mime not in ALLOWED_MIME:
        raise BadRequestException("Unsupported file. Use a JPEG/PNG image, an MP4 video or a PDF.")
    kind = ALLOWED_MIME[mime]
    if len(data) > _max_bytes(kind):
        raise BadRequestException(f"{kind.title()} is too large (max {_max_bytes(kind) // (1024 * 1024)} MB).")

    digest = hashlib.sha256(data).hexdigest()
    existing = (await session.execute(
        select(MediaAsset).where(MediaAsset.organization_id == organization_id, MediaAsset.sha256 == digest)
    )).scalars().first()
    if existing:
        return existing

    used = (await session.execute(
        select(func.coalesce(func.sum(MediaAsset.size_bytes), 0)).where(MediaAsset.organization_id == organization_id)
    )).scalar_one()
    if used + len(data) > settings.MEDIA_MAX_TOTAL_MB_PER_ORG * 1024 * 1024:
        raise BadRequestException("Media storage limit reached. Delete unused files from the media library.")

    width, height = image_size(data, mime) if kind == "IMAGE" else (None, None)
    asset = MediaAsset(
        organization_id=organization_id,
        kind=kind,
        file_name=(file_name or f"{kind.lower()}")[:255],
        mime_type=mime,
        size_bytes=len(data),
        sha256=digest,
        width=width,
        height=height,
        data=data,
        created_by=created_by,
    )
    session.add(asset)
    await session.flush()
    return asset


async def ensure_meta_media_id(session: AsyncSession, asset: MediaAsset, client: WhatsAppClient) -> str:
    """Return a usable Meta media id for this phone number, uploading (once) when missing or stale."""
    fresh_until = utc_now() - timedelta(days=settings.MEDIA_META_ID_MAX_AGE_DAYS)
    if (
        asset.meta_media_id
        and asset.meta_phone_number_id == client.phone_number_id
        and asset.meta_media_uploaded_at
        and asset.meta_media_uploaded_at > fresh_until
    ):
        return asset.meta_media_id
    asset.meta_media_id = await client.upload_media(asset.data, asset.mime_type, asset.file_name)
    asset.meta_media_uploaded_at = utc_now()
    asset.meta_phone_number_id = client.phone_number_id
    await session.flush()
    return asset.meta_media_id


def invalidate_meta_media_id(asset: MediaAsset) -> None:
    """Call when Meta rejects the cached id; the next send re-uploads."""
    asset.meta_media_id = None
    asset.meta_media_uploaded_at = None
