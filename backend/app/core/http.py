"""Shared async HTTP client pool keyed by event loop for outbound API calls."""

import asyncio
import weakref

import httpx

_loop_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
    weakref.WeakKeyDictionary()
)


def get_http_client() -> httpx.AsyncClient:
    """Return a shared httpx.AsyncClient for the current event loop with connection pooling."""
    loop = asyncio.get_running_loop()
    client = _loop_clients.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=30),
        )
        _loop_clients[loop] = client
    return client
