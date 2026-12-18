"""Application configuration and environment settings."""


from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "WhatsApp AI Lead CRM"
    APP_ENV: str = "development"
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "0.0.0.0"

    # Database
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/leadpilot_db"
    )
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_POOL_TIMEOUT: int = 30

    # Security & JWT
    JWT_SECRET_KEY: str = Field(
        default="leadpilot-super-secure-dev-secret-key-at-least-32-chars-long"
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    SECRETS_ENCRYPTION_KEY: str = ""  # Optional 32-byte URL-safe base64 Fernet key; derives from JWT_SECRET_KEY if empty

    # Messaging Provider Selection ("meta" or "mock")
    MESSAGING_PROVIDER: str = "meta"

    # Meta WhatsApp Cloud API (Alternative Provider)
    WHATSAPP_ACCESS_TOKEN: str = "mock_whatsapp_access_token"
    WHATSAPP_PHONE_NUMBER_ID: str = "mock_phone_number_id"
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = "mock_waba_id"
    WHATSAPP_VERIFY_TOKEN: str = "leadpilot_verify_token_secure"
    META_APP_ID: str = ""
    META_APP_SECRET: str = "mock_meta_app_secret"
    META_REDIRECT_URI: str = "http://localhost:8000/api/v1/integrations/meta/callback"
    META_GRAPH_API_VERSION: str = "v21.0"

    # Google Gemini AI
    GEMINI_API_KEY: str = "mock_gemini_api_key"
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    # Tried when GEMINI_MODEL is overloaded (503/429), retired (404) or times out.
    # Use a different model from GEMINI_MODEL so both are unlikely to fail together.
    GEMINI_FALLBACK_MODEL: str = "gemini-3.1-flash-lite"
    AI_ENABLED: bool = True
    AI_CONTEXT_ENGINE: str = "v1"  # "v1" (legacy DB rows) or "v2" (versioned business playbook)
    AI_MAX_HISTORY_MESSAGES: int = 20
    AI_MAX_OUTPUT_TOKENS: int = 500
    AI_TEMPERATURE: float = 0.2
    GEMINI_MAX_CONCURRENT_CALLS: int = 10
    GEMINI_REQUEST_TIMEOUT_SECONDS: float = 20.0
    AI_DAILY_ORG_REPLY_CAP: int = 0  # 0 = unlimited; applies to orgs using platform key

    # AI Copilot
    COPILOT_ENABLED: bool = True
    COPILOT_MODEL: str | None = None  # defaults to GEMINI_MODEL if None
    COPILOT_PREVIEW_RATE_LIMIT: int = 20  # previews per hour per org

    # Phase 3: campaigns, follow-ups, lead import (feature flags + limits)
    BROADCASTS_ENABLED: bool = False
    AUTOMATIONS_ENABLED: bool = False
    LEAD_IMPORT_ENABLED: bool = False
    SCHEDULER_TICK_SECONDS: int = 30
    BROADCAST_BATCH_SIZE: int = 25
    BROADCAST_MAX_RATE_PER_SECOND: int = 40
    AUTOMATION_MAX_STEPS: int = 5
    CAMPAIGN_REPLY_ATTRIBUTION_HOURS: int = 72
    LEAD_IMPORT_MAX_FILE_MB: int = 10
    LEAD_IMPORT_ROW_RETENTION_DAYS: int = 30
    MEDIA_MAX_IMAGE_MB: int = 5
    MEDIA_MAX_VIDEO_MB: int = 16
    MEDIA_MAX_DOCUMENT_MB: int = 10
    MEDIA_MAX_TOTAL_MB_PER_ORG: int = 500
    MEDIA_META_ID_MAX_AGE_DAYS: int = 25  # Meta keeps uploaded media ~30 days

    # Google Calendar & Meet OAuth Integration
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/integrations/google/callback"
    FRONTEND_URL: str = "http://localhost:3000"

    # Separate Instagram Unified Login OAuth & Messaging
    INSTAGRAM_LOGIN_CONFIG_ID: str = ""
    INSTAGRAM_REDIRECT_URI: str = "http://localhost:8000/api/v1/integrations/instagram/callback"
    INSTAGRAM_VERIFY_TOKEN: str = "leadflow_ig_verify_2026"
    INSTAGRAM_GRAPH_API_VERSION: str = "v25.0"

    # Business Defaults & Messaging Policies
    DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    DEFAULT_LANGUAGE: str = "en"
    CUSTOMER_SERVICE_WINDOW_HOURS: int = 24
    CTWA_SERVICE_WINDOW_HOURS: int = 72

    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    LOG_LEVEL: str = "INFO"

    # Background Worker
    WORKER_POLL_INTERVAL_SECONDS: float = 0.25
    WORKER_MAX_CONCURRENT_JOBS: int = 5
    WORKER_JOB_LOCK_TIMEOUT_SECONDS: int = 120
    WORKER_MAX_RETRIES: int = 5

    # Notifications & Web Push (VAPID)
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_SUBJECT: str = "mailto:support@leadpilot.com"
    NOTIFICATION_RETENTION_DAYS: int = 90
    SSE_STREAM_TICKET_TTL_SECONDS: int = 60

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production"

    @property
    def meta_base_url(self) -> str:
        return f"https://graph.facebook.com/{self.META_GRAPH_API_VERSION}"

    @property
    def instagram_graph_base_url(self) -> str:
        return f"https://graph.instagram.com/{self.INSTAGRAM_GRAPH_API_VERSION}"


settings = Settings()
