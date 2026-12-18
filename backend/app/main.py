"""FastAPI application entrypoint for WhatsApp AI Lead Management CRM."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.agent_setup import router as agent_setup_router
from app.api.v1.agents import router as agents_router
from app.api.v1.api_keys import router as api_keys_router
from app.api.v1.auth import router as auth_router
from app.api.v1.campaigns import router as campaigns_router
from app.api.v1.messaging import router as messaging_router
from app.api.v1.lead_imports import router as lead_imports_router
from app.api.v1.broadcasts import router as broadcasts_router
from app.api.v1.automations import router as automations_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.knowledge_import import router as knowledge_import_router
from app.api.v1.instagram_integrations import instagram_integrations_router
from app.api.v1.leads import router as leads_router
from app.api.v1.meetings import integrations_router as google_integrations_router
from app.api.v1.meetings import meetings_router
from app.api.v1.meta_integrations import meta_integrations_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.playbook import router as playbook_router
from app.api.v1.copilot import router as copilot_router
from app.api.v1.rbac import router as rbac_router
from app.api.v1.settings import router as settings_router
from app.api.v1.tags import router as tags_router
from app.api.webhooks.instagram import router as instagram_webhook_router
from app.api.webhooks.whatsapp import router as whatsapp_webhook_router
from app.core.config import settings
from app.core.database import engine
from app.core.exceptions import register_exception_handlers
from app.core.logging import logger, setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    from app.services.notifications import sse_manager

    setup_logging(settings.LOG_LEVEL)
    logger.info("Starting up %s in %s mode...", settings.APP_NAME, settings.APP_ENV)
    await sse_manager.start()

    yield

    logger.info("Shutting down %s...", settings.APP_NAME)
    await sse_manager.stop()
    await engine.dispose()


app = FastAPI(
    title=settings.APP_NAME,
    description="Production-Ready WhatsApp AI Lead Management and CRM System Backend",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Exception handlers
register_exception_handlers(app)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=(
        None
        if settings.is_production
        else r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$"
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Health endpoint
@app.get("/health", tags=["Health"], status_code=status.HTTP_200_OK)
async def health_check():
    """Health check endpoint to verify backend service availability."""
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "timestamp": datetime.now(UTC).isoformat(),
        "ai_enabled": settings.AI_ENABLED,
    }


@app.get("/health/queue", tags=["Health"], status_code=status.HTTP_200_OK)
async def queue_health_check():
    """Report background job queue depth and oldest pending job age for alerting."""
    from sqlalchemy import func, select

    from app.core.database import async_session_factory
    from app.models.background_job import BackgroundJob, JobStatus

    async with async_session_factory() as session:
        counts_rows = (
            await session.execute(
                select(BackgroundJob.status, func.count(BackgroundJob.id)).group_by(BackgroundJob.status)
            )
        ).all()
        counts = {str(st.value if hasattr(st, "value") else st): int(cnt) for st, cnt in counts_rows}

        oldest_pending = (
            await session.execute(
                select(func.min(BackgroundJob.next_run_time)).where(
                    BackgroundJob.status == JobStatus.PENDING
                )
            )
        ).scalar_one_or_none()

    oldest_age_seconds = 0.0
    if oldest_pending is not None:
        ref = oldest_pending if oldest_pending.tzinfo else oldest_pending.replace(tzinfo=UTC)
        oldest_age_seconds = max(0.0, round((datetime.now(UTC) - ref).total_seconds(), 2))

    return {
        "pending_jobs": counts.get(JobStatus.PENDING.value, 0),
        "running_jobs": counts.get(JobStatus.RUNNING.value, 0),
        "dead_letter_jobs": counts.get(JobStatus.DEAD_LETTER.value, 0),
        "oldest_pending_age_seconds": oldest_age_seconds,
    }


# Include Routers
app.include_router(auth_router, prefix="/api/v1")
app.include_router(organizations_router, prefix="/api/v1")
app.include_router(rbac_router, prefix="/api/v1")
app.include_router(playbook_router, prefix="/api/v1")
app.include_router(copilot_router, prefix="/api/v1")
app.include_router(knowledge_import_router, prefix="/api/v1")
app.include_router(agent_setup_router, prefix="/api/v1")
app.include_router(lead_imports_router, prefix="/api/v1")  # before /leads/{id}
app.include_router(leads_router, prefix="/api/v1")
app.include_router(meetings_router, prefix="/api/v1")
app.include_router(google_integrations_router, prefix="/api/v1")
app.include_router(meta_integrations_router, prefix="/api/v1")
app.include_router(instagram_integrations_router, prefix="/api/v1")
app.include_router(conversations_router, prefix="/api/v1")
app.include_router(tags_router, prefix="/api/v1")
app.include_router(knowledge_router, prefix="/api/v1")
app.include_router(agents_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(api_keys_router, prefix="/api/v1")
app.include_router(campaigns_router, prefix="/api/v1")
app.include_router(messaging_router, prefix="/api/v1")
app.include_router(broadcasts_router, prefix="/api/v1")
app.include_router(automations_router, prefix="/api/v1")
app.include_router(whatsapp_webhook_router)
app.include_router(instagram_webhook_router)
