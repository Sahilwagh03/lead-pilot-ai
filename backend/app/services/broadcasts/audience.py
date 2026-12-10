"""Audience filters shared by broadcasts and automation entry filters."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import Lead, LeadStatus
from app.models.phase3 import ContactImportRow
from app.models.tag import LeadTag

# Filter shape (all optional):
# {"tag_ids_any": [...], "tag_ids_all": [...], "tag_ids_exclude": [...], "statuses": [...],
#  "temperatures": [...], "sources": [...], "import_ids": [...], "created_after": iso, "created_before": iso,
#  "last_customer_message_after": iso, "last_customer_message_before": iso, "never_messaged": bool,
#  "custom": [{"key": "city", "op": "eq|neq|contains|gt|lt|exists", "value": "Pune"}],
#  "include_converted": bool, "lead_ids": [...]}


def _uuids(values: Any) -> list[uuid.UUID]:
    return [uuid.UUID(str(v)) for v in (values or [])]


def _dt(value: Any) -> datetime | None:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None


def apply_filter(query: Select, org_id: uuid.UUID, f: dict[str, Any]) -> Select:
    f = f or {}
    conds = [Lead.organization_id == org_id, Lead.whatsapp_phone.is_not(None)]
    if f.get("lead_ids"):
        conds.append(Lead.id.in_(_uuids(f["lead_ids"])))
    if f.get("tag_ids_any"):
        conds.append(exists().where(LeadTag.lead_id == Lead.id, LeadTag.tag_id.in_(_uuids(f["tag_ids_any"]))))
    for tid in _uuids(f.get("tag_ids_all")):
        conds.append(exists().where(LeadTag.lead_id == Lead.id, LeadTag.tag_id == tid))
    if f.get("tag_ids_exclude"):
        conds.append(~exists().where(LeadTag.lead_id == Lead.id, LeadTag.tag_id.in_(_uuids(f["tag_ids_exclude"]))))
    if f.get("statuses"):
        conds.append(Lead.current_status.in_(f["statuses"]))
    elif not f.get("include_converted"):
        conds.append(Lead.current_status.not_in([LeadStatus.LOST, LeadStatus.SPAM]))
    if f.get("temperatures"):
        conds.append(Lead.temperature.in_(f["temperatures"]))
    if f.get("sources"):
        conds.append(Lead.source.in_(f["sources"]))
    if f.get("import_ids"):
        # Match every lead the import touched (created or updated), not just the
        # leads it created: Lead.import_id is only set on creation.
        ids = _uuids(f["import_ids"])
        conds.append(or_(
            Lead.import_id.in_(ids),
            exists().where(ContactImportRow.lead_id == Lead.id, ContactImportRow.import_id.in_(ids)),
        ))
    if (d := _dt(f.get("created_after"))):
        conds.append(Lead.created_at >= d)
    if (d := _dt(f.get("created_before"))):
        conds.append(Lead.created_at < d)
    if (d := _dt(f.get("last_customer_message_after"))):
        conds.append(Lead.last_customer_message_at >= d)
    if (d := _dt(f.get("last_customer_message_before"))):
        conds.append(or_(Lead.last_customer_message_at < d, Lead.last_customer_message_at.is_(None)))
    if f.get("never_messaged"):
        conds.append(Lead.last_customer_message_at.is_(None))
    for c in f.get("custom") or []:
        key, op, value = c.get("key"), c.get("op", "eq"), c.get("value")
        if not key:
            continue
        col = Lead.custom_fields[key].as_string()
        if op == "exists":
            conds.append(and_(col.is_not(None), col != ""))
        elif op == "eq":
            conds.append(func.lower(col) == str(value).lower())
        elif op == "neq":
            conds.append(or_(col.is_(None), func.lower(col) != str(value).lower()))
        elif op == "contains":
            conds.append(col.ilike(f"%{value}%"))
        elif op in ("gt", "lt"):
            num = Lead.custom_fields[key].as_float()
            try:
                conds.append(num > float(value) if op == "gt" else num < float(value))
            except (TypeError, ValueError):
                conds.append(col > str(value) if op == "gt" else col < str(value))
    return query.where(and_(*conds))


async def audience_summary(session: AsyncSession, org_id: uuid.UUID, f: dict[str, Any], sample: int = 5) -> dict[str, Any]:
    base = apply_filter(select(Lead), org_id, f)
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    opted_out = (await session.execute(
        select(func.count()).select_from(base.where(Lead.marketing_opt_out_at.is_not(None)).subquery())
    )).scalar_one()
    no_consent = (await session.execute(
        select(func.count()).select_from(
            base.where(Lead.marketing_opt_out_at.is_(None), Lead.consent_source.is_(None)).subquery()
        )
    )).scalar_one()
    rows = (await session.execute(
        base.where(Lead.marketing_opt_out_at.is_(None)).order_by(Lead.created_at.desc()).limit(sample)
    )).scalars().all()
    return {
        "matched": total,
        "opted_out": opted_out,
        "no_consent": no_consent,
        "sendable": max(total - opted_out - no_consent, 0),
        "sample": [{"id": str(l.id), "name": l.name, "phone": l.whatsapp_phone, "custom_fields": l.custom_fields} for l in rows],
    }
