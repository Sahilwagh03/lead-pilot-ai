"""Template variables, Meta `components` payloads and preview text (shared by campaigns and follow-ups)."""

import re
from dataclasses import dataclass, field
from typing import Any

from app.models.lead import Lead

_VAR_RE = re.compile(r"\{\{(\d+)\}\}")


class VariableSource:
    STATIC = "STATIC"
    LEAD_NAME = "LEAD_NAME"
    LEAD_FIRST_NAME = "LEAD_FIRST_NAME"
    INTERESTED_SERVICE = "INTERESTED_SERVICE"
    BUSINESS_NAME = "BUSINESS_NAME"
    MEETING_TIME = "MEETING_TIME"
    MEETING_LINK = "MEETING_LINK"
    CUSTOM_FIELD = "CUSTOM_FIELD"  # mapping item carries "key"


@dataclass
class RenderContext:
    business_name: str | None = None
    meeting_time: str | None = None
    meeting_link: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _clean(value: Any) -> str:
    # Meta rejects parameters with newlines/tabs or 4+ consecutive spaces.
    text = re.sub(r"[\r\n\t]+", " ", str(value)).strip()
    return re.sub(r" {4,}", "   ", text)


def resolve_value(item: dict[str, Any], lead: Lead, ctx: RenderContext) -> str:
    source = item.get("source", VariableSource.STATIC)
    fallback = item.get("fallback") or ""
    value: Any = None
    if source == VariableSource.STATIC:
        value = item.get("value")
    elif source == VariableSource.LEAD_NAME:
        value = lead.name
    elif source == VariableSource.LEAD_FIRST_NAME:
        value = (lead.name or "").strip().split(" ")[0] if lead.name else None
    elif source == VariableSource.INTERESTED_SERVICE:
        qual = getattr(lead, "qualification", None)
        value = getattr(qual, "interested_service", None) if qual is not None else None
    elif source == VariableSource.BUSINESS_NAME:
        value = ctx.business_name
    elif source == VariableSource.MEETING_TIME:
        value = ctx.meeting_time
    elif source == VariableSource.MEETING_LINK:
        value = ctx.meeting_link
    elif source == VariableSource.CUSTOM_FIELD:
        value = (lead.custom_fields or {}).get(item.get("key", ""))
    text = _clean(value) if value not in (None, "") else ""
    return text or _clean(fallback)


def resolve_variables(mapping: dict[str, dict[str, Any]], lead: Lead, ctx: RenderContext) -> dict[str, str]:
    """`mapping` is keyed by "header.1" / "body.1", "body.2" ... Returns the same keys with values."""
    return {key: resolve_value(item, lead, ctx) for key, item in (mapping or {}).items()}


def _indices(text: str | None) -> list[int]:
    return sorted({int(m) for m in _VAR_RE.findall(text or "")})


def missing_variables(snapshot: dict[str, Any], values: dict[str, str]) -> list[str]:
    """Keys the template needs but that resolved to empty (Meta rejects empty parameters)."""
    needed = [f"body.{i}" for i in _indices(snapshot.get("body_text"))]
    if snapshot.get("header_format", "TEXT") == "TEXT":
        needed += [f"header.{i}" for i in _indices(snapshot.get("header_text"))]
    return [k for k in needed if not values.get(k)]


def build_components(
    snapshot: dict[str, Any],
    values: dict[str, str],
    header_media: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Meta `template.components` for a send.

    header_media: {"kind": "IMAGE|VIDEO|DOCUMENT", "id": "<meta media id>"} or {..., "link": "https://..."},
    plus optional "filename" for documents.
    """
    components: list[dict[str, Any]] = []
    header_format = (snapshot.get("header_format") or "TEXT").upper()

    if header_format in ("IMAGE", "VIDEO", "DOCUMENT"):
        if not header_media:
            raise ValueError("This template needs header media (image, video or document).")
        media_type = header_format.lower()
        media_obj: dict[str, Any] = (
            {"id": header_media["id"]} if header_media.get("id") else {"link": header_media["link"]}
        )
        if media_type == "document" and header_media.get("filename"):
            media_obj["filename"] = header_media["filename"]
        components.append({"type": "header", "parameters": [{"type": media_type, media_type: media_obj}]})
    else:
        header_idx = _indices(snapshot.get("header_text"))
        if header_idx:
            components.append({
                "type": "header",
                "parameters": [{"type": "text", "text": values.get(f"header.{i}", "")} for i in header_idx],
            })

    body_idx = _indices(snapshot.get("body_text"))
    if body_idx:
        components.append({
            "type": "body",
            "parameters": [{"type": "text", "text": values.get(f"body.{i}", "")} for i in body_idx],
        })
    return components


def render_preview(snapshot: dict[str, Any], values: dict[str, str]) -> str:
    """Plain text stored in messages.content and shown in the inbox."""

    def fill(text: str | None, part: str) -> str:
        return _VAR_RE.sub(lambda m: values.get(f"{part}.{m.group(1)}", m.group(0)), text or "")

    parts: list[str] = []
    header_format = (snapshot.get("header_format") or "TEXT").upper()
    if header_format == "TEXT" and snapshot.get("header_text"):
        parts.append(f"*{fill(snapshot['header_text'], 'header')}*")
    elif header_format in ("IMAGE", "VIDEO", "DOCUMENT"):
        parts.append(f"[{header_format.title()}]")
    parts.append(fill(snapshot.get("body_text"), "body"))
    if snapshot.get("footer_text"):
        parts.append(snapshot["footer_text"])
    return "\n\n".join(p for p in parts if p)
