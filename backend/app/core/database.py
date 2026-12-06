"""Database configuration and session management for SQLAlchemy 2.0 async ORM."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """Declarative base class for all SQLAlchemy models."""


def get_async_database_url(url: str) -> str:
    """Normalize database connection URL to async driver."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://") and not ("+asyncpg" in url or "+psycopg" in url):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def create_engine_instance(db_url: str = settings.DATABASE_URL) -> AsyncEngine:
    """Create async SQLAlchemy engine with proper connection pooling."""
    normalized_url = get_async_database_url(db_url)
    is_sqlite = "sqlite" in normalized_url

    engine_kwargs = {
        "echo": False,
        "future": True,
    }

    if not is_sqlite:
        engine_kwargs.update({
            "pool_size": settings.DATABASE_POOL_SIZE,
            "max_overflow": settings.DATABASE_MAX_OVERFLOW,
            "pool_timeout": settings.DATABASE_POOL_TIMEOUT,
            "pool_pre_ping": True,
        })

    return create_async_engine(normalized_url, **engine_kwargs)


engine: AsyncEngine = create_engine_instance()
async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for obtaining an asynchronous database session."""
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
