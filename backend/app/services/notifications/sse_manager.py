"""PostgreSQL LISTEN/NOTIFY backed SSE pub/sub manager for real-time notifications."""

import asyncio
import json
import uuid
from collections import defaultdict
from typing import Any

import asyncpg

from app.core.config import settings
from app.core.logging import logger


def _asyncpg_dsn(database_url: str) -> str | None:
    """Convert SQLAlchemy asyncpg URL to raw asyncpg DSN, or return None if not PostgreSQL."""
    if database_url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + database_url[len("postgresql+asyncpg://") :]
    if database_url.startswith("postgresql://"):
        return database_url
    return None


class SSEManager:
    """Manages per-(org, user) SSE subscriber queues and PostgreSQL LISTEN loop."""

    CHANNEL = "notification_events"

    def __init__(self) -> None:
        self._subscribers: dict[tuple[str, str], set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._listener_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def subscribe(self, organization_id: uuid.UUID, user_id: uuid.UUID) -> asyncio.Queue[dict[str, Any]]:
        key = (str(organization_id), str(user_id))
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers[key].add(queue)
        return queue

    def unsubscribe(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        queue: asyncio.Queue[dict[str, Any]],
    ) -> None:
        key = (str(organization_id), str(user_id))
        queues = self._subscribers.get(key)
        if not queues:
            return
        queues.discard(queue)
        if not queues:
            self._subscribers.pop(key, None)

    def publish_local(self, payload: dict[str, Any]) -> None:
        """Fan out a notification payload to matching in-process SSE queues."""
        org_id = str(payload.get("organization_id", ""))
        user_id = str(payload.get("user_id", ""))
        queues = self._subscribers.get((org_id, user_id))
        if not queues:
            return
        for queue in list(queues):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def _on_pg_notify(
        self,
        _conn: asyncpg.Connection,
        _pid: int,
        _channel: str,
        raw_payload: str,
    ) -> None:
        try:
            payload = json.loads(raw_payload)
            if isinstance(payload, dict):
                self.publish_local(payload)
        except Exception as exc:
            logger.warning("Invalid notification_events payload: %s", exc)

    async def _listen_loop(self, dsn: str) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            conn: asyncpg.Connection | None = None
            try:
                conn = await asyncpg.connect(dsn)
                await conn.add_listener(self.CHANNEL, self._on_pg_notify)
                logger.info("SSEManager listening on PostgreSQL channel '%s'", self.CHANNEL)
                backoff = 1.0
                while not self._stop_event.is_set():
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=20.0)
                    except TimeoutError:
                        # Periodic lightweight ping to detect dropped connections
                        await conn.execute("SELECT 1")
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("SSEManager LISTEN connection error: %s (retrying in %.1fs)", exc, backoff)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                except TimeoutError:
                    pass
                backoff = min(backoff * 2, 30.0)
            finally:
                if conn is not None:
                    try:
                        await conn.remove_listener(self.CHANNEL, self._on_pg_notify)
                    except Exception:
                        pass
                    try:
                        await conn.close()
                    except Exception:
                        pass

    async def start(self) -> None:
        """Start the PostgreSQL LISTEN background task if using PostgreSQL."""
        dsn = _asyncpg_dsn(settings.DATABASE_URL)
        if not dsn:
            logger.info("SSEManager running in local-only mode (non-PostgreSQL DATABASE_URL)")
            return
        if self._listener_task is not None and not self._listener_task.done():
            return
        self._stop_event.clear()
        self._listener_task = asyncio.create_task(self._listen_loop(dsn))

    async def stop(self) -> None:
        """Stop the PostgreSQL LISTEN background task cleanly."""
        self._stop_event.set()
        if self._listener_task is not None:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
            self._listener_task = None


sse_manager = SSEManager()
