"""Twilio SDK client initialization and management."""


from twilio.rest import Client

from app.core.config import settings
from app.core.logging import logger


class TwilioService:
    """Wrapper around official Twilio Python SDK client."""

    def __init__(
        self,
        account_sid: str = settings.TWILIO_ACCOUNT_SID,
        auth_token: str = settings.TWILIO_AUTH_TOKEN,
        from_number: str = settings.TWILIO_WHATSAPP_FROM,
        mock_mode: bool | None = None,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        if not self.from_number.startswith("whatsapp:"):
            self.from_number = f"whatsapp:{self.from_number}"

        self.mock_mode = (
            mock_mode
            if mock_mode is not None
            else (account_sid.startswith("mock") or account_sid.startswith("AC_mock"))
        )

        self._client: Client | None = None
        if not self.mock_mode:
            try:
                self._client = Client(account_sid, auth_token)
            except Exception as exc:
                logger.warning("Could not initialize Twilio client with credentials: %s. Falling back to mock.", exc)
                self.mock_mode = True

    @property
    def client(self) -> Client:
        if self._client is None and not self.mock_mode:
            self._client = Client(self.account_sid, self.auth_token)
        return self._client  # type: ignore
