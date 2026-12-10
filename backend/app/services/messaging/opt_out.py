"""Marketing opt-out / opt-in handling.

Opt-out only blocks marketing (campaigns, marketing follow-ups). Normal conversation continues.
"""

import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.models.base import utc_now
from app.models.lead import Lead
from app.services.messaging.settings_service import get_messaging_settings

OPT_IN_CONFIRMATION = "You're subscribed again. We'll keep you posted on offers. 👍"

# Meta error: the user stopped marketing messages from this business (confirm against Meta's error list).
META_ERROR_USER_STOPPED_MARKETING = "131050"


class OptOutSource:
    KEYWORD = "KEYWORD"
    META_BLOCKED = "META_BLOCKED"
    AGENT = "AGENT"
    IMPORT = "IMPORT"


def normalize_keyword_text(text: str | None) -> str:
    """Lowercase, trim punctuation/emoji at the ends and collapse whitespace."""
    if not text:
        return ""
    cleaned = re.sub(r"^[\W_]+|[\W_]+$", "", text.strip().lower())
    return re.sub(r"\s+", " ", cleaned)


def matches_keyword(text: str | None, keywords: list[str]) -> bool:
    """The whole message must be the keyword ("STOP", "stop!", " Band   karo "), not merely contain it."""
    normalized = normalize_keyword_text(text)
    if not normalized:
        return False
    return any(normalized == normalize_keyword_text(k) for k in keywords if k)


def mark_opted_out(lead: Lead, source: str) -> bool:
    """Returns True when the lead was not opted out before."""
    if lead.marketing_opt_out_at is not None:
        return False
    lead.marketing_opt_out_at = utc_now()
    lead.marketing_opt_out_source = source
    logger.info("Lead %s opted out of marketing (%s)", lead.id, source)
    return True


def clear_opt_out(lead: Lead) -> None:
    lead.marketing_opt_out_at = None
    lead.marketing_opt_out_source = None


async def handle_inbound_keyword(
    session: AsyncSession,
    lead: Lead,
    text: str | None,
    organization_id: uuid.UUID,
) -> str | None:
    """Apply STOP/START keywords. Returns the confirmation to send (and skip the AI), or None."""
    if not text or len(text) > 40:  # keywords are short; skip the settings lookup for normal messages
        return None
    cfg = await get_messaging_settings(session, organization_id)
    if matches_keyword(text, cfg.opt_out_keywords or []):
        mark_opted_out(lead, OptOutSource.KEYWORD)
        return cfg.opt_out_confirmation_text
    if matches_keyword(text, cfg.opt_in_keywords or []):
        # Only a keyword opt-out can be undone by keyword; Meta blocks and agent opt-outs stay.
        if lead.marketing_opt_out_source == OptOutSource.KEYWORD:
            clear_opt_out(lead)
            return OPT_IN_CONFIRMATION
    return None
