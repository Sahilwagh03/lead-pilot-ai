"""Google Calendar & Google Meet OAuth + Scheduling Service."""

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestException
from app.core.logging import logger
from app.models.lead import Lead
from app.models.meeting import GoogleCalendarConnection, LeadMeeting, MeetingStatus
from app.models.qualification import LeadQualification


class CalendarAuthExpiredError(BadRequestException):
    """Raised when Google Calendar OAuth token refresh fails and requires user reconnect."""


class SlotConflictError(BadRequestException):
    """Raised when a requested meeting slot overlaps an existing booking."""

    def __init__(self, message: str, suggested_slots: list[datetime] | None = None) -> None:
        super().__init__(message)
        self.suggested_slots = suggested_slots or []

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_CALENDAR_API = "https://www.googleapis.com/calendar/v3"

SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/userinfo.email",
]


class GoogleMeetService:
    """Handles per-organization Google OAuth2, token refresh, and Google Meet event creation."""

    @classmethod
    def is_oauth_configured(cls) -> bool:
        return bool(settings.GOOGLE_CLIENT_ID.strip() and settings.GOOGLE_CLIENT_SECRET.strip())

    @classmethod
    def build_auth_url(cls, organization_id: uuid.UUID, user_id: uuid.UUID) -> str:
        if not cls.is_oauth_configured():
            raise BadRequestException(
                "Google OAuth is not configured on the server. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env."
            )

        state_token = jwt.encode(
            {
                "org_id": str(organization_id),
                "user_id": str(user_id),
                "exp": datetime.now(UTC) + timedelta(minutes=15),
            },
            settings.JWT_SECRET_KEY,
            algorithm="HS256",
        )
        params = {
            "client_id": settings.GOOGLE_CLIENT_ID.strip(),
            "redirect_uri": settings.GOOGLE_REDIRECT_URI.strip(),
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "state": state_token,
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    @classmethod
    async def handle_oauth_callback(
        cls,
        code: str,
        state: str,
        session: AsyncSession,
    ) -> uuid.UUID:
        if not cls.is_oauth_configured():
            raise BadRequestException("Google OAuth is not configured.")

        try:
            payload = jwt.decode(state, settings.JWT_SECRET_KEY, algorithms=["HS256"])
            org_id = uuid.UUID(payload["org_id"])
            user_id = uuid.UUID(payload["user_id"])
        except Exception as exc:
            raise BadRequestException(f"Invalid or expired Google OAuth state: {exc}")

        async with httpx.AsyncClient(timeout=15.0) as client:
            token_res = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID.strip(),
                    "client_secret": settings.GOOGLE_CLIENT_SECRET.strip(),
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI.strip(),
                    "grant_type": "authorization_code",
                },
            )
            if token_res.status_code != 200:
                logger.error("Google token exchange failed: %s", token_res.text)
                raise BadRequestException("Failed to exchange Google authorization code.")

            token_data = token_res.json()
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")
            expires_in = int(token_data.get("expires_in", 3600))
            if not access_token:
                raise BadRequestException("Google did not return an access token.")

            user_res = await client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            google_email = "connected@google.com"
            if user_res.status_code == 200:
                google_email = user_res.json().get("email") or google_email

        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)

        existing = (
            await session.execute(
                select(GoogleCalendarConnection).where(
                    GoogleCalendarConnection.organization_id == org_id
                )
            )
        ).scalar_one_or_none()

        if existing:
            existing.google_email = google_email
            existing.access_token = access_token
            if refresh_token:
                existing.refresh_token = refresh_token
            existing.token_expires_at = expires_at
            existing.is_active = True
            existing.needs_reconnect = False
            existing.last_error = None
            existing.connected_by = user_id
        else:
            session.add(
                GoogleCalendarConnection(
                    organization_id=org_id,
                    google_email=google_email,
                    calendar_id="primary",
                    access_token=access_token,
                    refresh_token=refresh_token,
                    token_expires_at=expires_at,
                    is_active=True,
                    needs_reconnect=False,
                    last_error=None,
                    connected_by=user_id,
                )
            )

        await session.commit()
        return org_id

    @classmethod
    async def get_connection(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> GoogleCalendarConnection | None:
        return (
            await session.execute(
                select(GoogleCalendarConnection).where(
                    GoogleCalendarConnection.organization_id == organization_id,
                    GoogleCalendarConnection.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()

    @classmethod
    async def _get_valid_access_token(
        cls,
        conn: GoogleCalendarConnection,
        session: AsyncSession,
    ) -> str:
        if conn.needs_reconnect:
            raise CalendarAuthExpiredError(
                conn.last_error or "Google Calendar authorization expired. Please reconnect in Settings."
            )

        now = datetime.now(UTC)
        if conn.token_expires_at:
            expires_at = (
                conn.token_expires_at.replace(tzinfo=UTC)
                if conn.token_expires_at.tzinfo is None
                else conn.token_expires_at
            )
            if expires_at > now + timedelta(seconds=60):
                return conn.access_token

        if not conn.refresh_token or not cls.is_oauth_configured():
            return conn.access_token

        async with httpx.AsyncClient(timeout=12.0) as client:
            res = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": settings.GOOGLE_CLIENT_ID.strip(),
                    "client_secret": settings.GOOGLE_CLIENT_SECRET.strip(),
                    "refresh_token": conn.refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            if res.status_code != 200:
                logger.error("Google token refresh failed for org %s: %s", conn.organization_id, res.text)
                err_msg = "Google Calendar authorization expired. Please reconnect in Settings."
                conn.needs_reconnect = True
                conn.last_error = err_msg
                await session.flush()
                raise CalendarAuthExpiredError(err_msg)

            data = res.json()
            conn.access_token = data["access_token"]
            conn.token_expires_at = now + timedelta(seconds=int(data.get("expires_in", 3600)))
            await session.flush()
            return conn.access_token

    @classmethod
    async def _get_busy_intervals(
        cls,
        organization_id: uuid.UUID,
        conn: GoogleCalendarConnection,
        access_token: str,
        window_start: datetime,
        window_end: datetime,
        session: AsyncSession,
        exclude_lead_id: uuid.UUID | None = None,
    ) -> list[tuple[datetime, datetime]]:
        """Collect all busy intervals from local lead_meetings and Google Calendar FreeBusy API."""
        stmt = select(LeadMeeting).where(
            LeadMeeting.organization_id == organization_id,
            LeadMeeting.status == MeetingStatus.SCHEDULED,
            LeadMeeting.start_time < window_end,
            LeadMeeting.end_time > window_start,
        )
        if exclude_lead_id:
            stmt = stmt.where(LeadMeeting.lead_id != exclude_lead_id)

        local_rows = (await session.execute(stmt)).scalars().all()
        busy: list[tuple[datetime, datetime]] = []
        for m in local_rows:
            st = m.start_time if m.start_time.tzinfo else m.start_time.replace(tzinfo=UTC)
            et = m.end_time if m.end_time.tzinfo else m.end_time.replace(tzinfo=UTC)
            busy.append((st, et))

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                ev_res = await client.get(
                    f"{GOOGLE_CALENDAR_API}/calendars/{conn.calendar_id}/events",
                    headers={"Authorization": f"Bearer {access_token}"},
                    params={
                        "timeMin": window_start.isoformat(),
                        "timeMax": window_end.isoformat(),
                        "singleEvents": "true",
                        "orderBy": "startTime",
                    },
                )
                if ev_res.status_code == 200:
                    for ev in ev_res.json().get("items", []):
                        if ev.get("status") == "cancelled" or ev.get("transparency") == "transparent":
                            continue
                        start_dt = (ev.get("start") or {}).get("dateTime")
                        end_dt = (ev.get("end") or {}).get("dateTime")
                        if not start_dt or not end_dt:
                            continue
                        b_start = datetime.fromisoformat(start_dt.replace("Z", "+00:00"))
                        b_end = datetime.fromisoformat(end_dt.replace("Z", "+00:00"))
                        busy.append((b_start, b_end))
                else:
                    logger.warning(
                        "Google Calendar events list returned %s: %s",
                        ev_res.status_code,
                        ev_res.text[:200],
                    )
        except Exception as exc:
            logger.warning("Google Calendar conflict check skipped: %s", exc)

        return busy

    @classmethod
    def _suggest_next_slots(
        cls,
        requested_start: datetime,
        duration_minutes: int,
        timezone: str,
        busy_intervals: list[tuple[datetime, datetime]],
        count: int = 2,
    ) -> list[datetime]:
        """Find the next available non-overlapping slots within business hours (10:00-19:00)."""
        tz = ZoneInfo(timezone)
        suggestions: list[datetime] = []
        candidate = requested_start + timedelta(minutes=30)
        horizon = requested_start + timedelta(days=3)

        while candidate < horizon and len(suggestions) < count:
            local_cand = candidate.astimezone(tz)
            cand_end = candidate + timedelta(minutes=duration_minutes)
            local_end = cand_end.astimezone(tz)

            # Keep suggestions within 10:00 AM - 7:00 PM local time
            if 10 <= local_cand.hour and (local_end.hour < 19 or (local_end.hour == 19 and local_end.minute == 0)):
                overlaps = any(candidate < b_end and cand_end > b_start for b_start, b_end in busy_intervals)
                if not overlaps:
                    suggestions.append(candidate)

            candidate += timedelta(minutes=30)

        return suggestions

    @classmethod
    async def _build_event_details(
        cls,
        title: str,
        description: str | None,
        lead_id: uuid.UUID,
        session: AsyncSession,
    ) -> tuple[str, str]:
        """Enrich meeting title and description with client name, contact info, and qualification details."""
        lead = (
            await session.execute(select(Lead).where(Lead.id == lead_id))
        ).scalar_one_or_none()
        qual = (
            await session.execute(select(LeadQualification).where(LeadQualification.lead_id == lead_id))
        ).scalar_one_or_none()

        clean_title = (title or "Discovery Call").strip()
        if not lead:
            return clean_title, (description or "Scheduled via LeadFlow AI").strip()

        client_name = (lead.name or "").strip()
        client_label = client_name or lead.whatsapp_phone
        if client_label and client_label.lower() not in clean_title.lower():
            clean_title = f"{clean_title} - {client_label}"

        lines: list[str] = [
            f"Client: {client_name or 'Unknown'} ({lead.whatsapp_phone})",
        ]
        if lead.email:
            lines.append(f"Email: {lead.email}")
        status_val = getattr(lead.current_status, "value", str(lead.current_status))
        temp_val = getattr(lead.temperature, "value", str(lead.temperature))
        lines.append(f"Lead Status: {status_val} | Temperature: {temp_val} | Score: {lead.lead_score}")

        if qual:
            if qual.interested_service:
                lines.append(f"Service: {qual.interested_service}")
            if qual.budget_min is not None or qual.budget_max is not None:
                cur = qual.currency or "INR"
                if qual.budget_min is not None and qual.budget_max is not None:
                    b_str = f"{cur} {qual.budget_min:,.0f} - {qual.budget_max:,.0f}"
                elif qual.budget_min is not None:
                    b_str = f"{cur} {qual.budget_min:,.0f}+"
                else:
                    b_str = f"Up to {cur} {qual.budget_max:,.0f}"
                lines.append(f"Budget: {b_str}")
            if qual.expected_timeline:
                lines.append(f"Timeline: {qual.expected_timeline}")
            if qual.location:
                lines.append(f"Location: {qual.location}")
            if qual.requirements:
                lines.append(f"Requirements: {qual.requirements}")

        if description and description.strip():
            lines.append("")
            lines.append(f"Notes: {description.strip()}")

        return clean_title, "\n".join(lines)

    @classmethod
    async def schedule_meet_for_lead(
        cls,
        organization_id: uuid.UUID,
        lead_id: uuid.UUID,
        title: str,
        start_time: datetime,
        duration_minutes: int,
        timezone: str,
        session: AsyncSession,
        description: str | None = None,
        attendee_email: str | None = None,
        booked_by: str = "HUMAN",
    ) -> LeadMeeting:
        conn = await cls.get_connection(organization_id, session)
        if not conn:
            raise BadRequestException("Google Meet / Calendar is not connected. Connect it in Settings -> Integrations.")

        if start_time.tzinfo is None:
            start_time = start_time.replace(tzinfo=UTC)

        # Prevent AI from creating duplicate meetings for the same lead at the same slot (±15 min)
        if booked_by == "AI":
            existing_dup = (
                await session.execute(
                    select(LeadMeeting).where(
                        LeadMeeting.organization_id == organization_id,
                        LeadMeeting.lead_id == lead_id,
                        LeadMeeting.status == MeetingStatus.SCHEDULED,
                        LeadMeeting.start_time >= start_time - timedelta(minutes=15),
                        LeadMeeting.start_time <= start_time + timedelta(minutes=15),
                    )
                )
            ).scalar_one_or_none()
            if existing_dup:
                return existing_dup

        access_token = await cls._get_valid_access_token(conn, session)
        end_time = start_time + timedelta(minutes=duration_minutes)

        # Check for slot conflicts across ALL leads & live Google Calendar FreeBusy
        busy_intervals = await cls._get_busy_intervals(
            organization_id=organization_id,
            conn=conn,
            access_token=access_token,
            window_start=start_time,
            window_end=start_time + timedelta(days=3),
            session=session,
            exclude_lead_id=lead_id if booked_by == "AI" else None,
        )
        has_conflict = any(start_time < b_end and end_time > b_start for b_start, b_end in busy_intervals)
        if has_conflict:
            suggestions = cls._suggest_next_slots(
                requested_start=start_time,
                duration_minutes=duration_minutes,
                timezone=timezone,
                busy_intervals=busy_intervals,
                count=2,
            )
            tz = ZoneInfo(timezone)
            req_str = start_time.astimezone(tz).strftime("%d %b at %I:%M %p")
            if suggestions:
                sug_str = " or ".join(s.astimezone(tz).strftime("%d %b at %I:%M %p") for s in suggestions)
                msg = f"The {req_str} slot is already booked. Next available slots: {sug_str}."
            else:
                msg = f"The {req_str} slot is already booked. Please choose another time."
            raise SlotConflictError(msg, suggested_slots=suggestions)

        final_title, final_description = await cls._build_event_details(
            title=title,
            description=description,
            lead_id=lead_id,
            session=session,
        )

        event_body: dict = {
            "summary": final_title,
            "description": final_description,
            "start": {
                "dateTime": start_time.isoformat(),
                "timeZone": timezone,
            },
            "end": {
                "dateTime": end_time.isoformat(),
                "timeZone": timezone,
            },
            "conferenceData": {
                "createRequest": {
                    "requestId": str(uuid.uuid4()),
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                }
            },
        }
        if attendee_email:
            event_body["attendees"] = [{"email": str(attendee_email)}]

        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                f"{GOOGLE_CALENDAR_API}/calendars/{conn.calendar_id}/events",
                params={"conferenceDataVersion": "1", "sendUpdates": "all" if attendee_email else "none"},
                headers={"Authorization": f"Bearer {access_token}"},
                json=event_body,
            )
            if res.status_code not in (200, 201):
                logger.error("Google Calendar event creation failed: %s", res.text)
                raise BadRequestException(f"Google Calendar API error: {res.text[:250]}")

            event_data = res.json()

        meet_link = event_data.get("hangoutLink")
        if not meet_link:
            for ep in event_data.get("conferenceData", {}).get("entryPoints", []):
                if ep.get("entryPointType") == "video" and ep.get("uri"):
                    meet_link = ep["uri"]
                    break

        meeting = LeadMeeting(
            organization_id=organization_id,
            lead_id=lead_id,
            title=final_title,
            description=final_description,
            start_time=start_time,
            end_time=end_time,
            timezone=timezone,
            attendee_email=str(attendee_email) if attendee_email else None,
            google_event_id=event_data.get("id"),
            meet_link=meet_link,
            status=MeetingStatus.SCHEDULED,
            booked_by=booked_by,
        )
        session.add(meeting)
        await session.flush()
        try:
            from app.services.automations.engine import on_meeting_booked

            async with session.begin_nested():
                await on_meeting_booked(session, meeting)
        except Exception as exc:
            logger.warning("Automation meeting hook failed for %s: %s", meeting.id, exc)
        return meeting

    @classmethod
    async def cancel_meeting(
        cls,
        meeting: LeadMeeting,
        session: AsyncSession,
    ) -> LeadMeeting:
        if meeting.google_event_id:
            conn = await cls.get_connection(meeting.organization_id, session)
            if conn:
                try:
                    access_token = await cls._get_valid_access_token(conn, session)
                    async with httpx.AsyncClient(timeout=10.0) as client:
                        await client.delete(
                            f"{GOOGLE_CALENDAR_API}/calendars/{conn.calendar_id}/events/{meeting.google_event_id}",
                            headers={"Authorization": f"Bearer {access_token}"},
                        )
                except Exception as exc:
                    logger.warning("Failed to delete Google Calendar event %s: %s", meeting.google_event_id, exc)

        meeting.status = MeetingStatus.CANCELLED
        await session.flush()
        from app.services.automations.engine import on_meeting_cancelled

        await on_meeting_cancelled(session, meeting.id)
        return meeting
