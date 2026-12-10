"""Optional quiet hours (off by default). Returns when a send is allowed."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.models.messaging import MessagingSettings


def _parse(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m))


def local_now(cfg: MessagingSettings, now: datetime) -> datetime:
    return now.astimezone(ZoneInfo(cfg.timezone or "Asia/Kolkata"))


def next_allowed_time(cfg: MessagingSettings, now: datetime, ignore: bool = False) -> datetime | None:
    """None if sending is allowed now; otherwise the UTC-aware time quiet hours end."""
    if ignore or not cfg.quiet_hours_enabled:
        return None
    start, end = _parse(cfg.quiet_hours_start), _parse(cfg.quiet_hours_end)
    if start == end:
        return None
    local = local_now(cfg, now)
    t = local.time()
    inside = (start <= t < end) if start < end else (t >= start or t < end)
    if not inside:
        return None
    end_dt = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if end_dt <= local:
        end_dt += timedelta(days=1)
    return end_dt.astimezone(now.tzinfo)


def local_day_start(cfg: MessagingSettings, now: datetime) -> datetime:
    local = local_now(cfg, now)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(now.tzinfo)
