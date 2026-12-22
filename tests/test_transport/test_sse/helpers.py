from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

from django.contrib.auth.models import AnonymousUser

from undine.transport.sse.single_connection import GraphQLOverSSESCHandler, SSEClaimStore, SSESessionStore


async def collect(gen: AsyncIterator) -> list:
    return [item async for item in gen]


def make_session_store() -> SSESessionStore:
    session = MagicMock()
    session._session_cache = {}
    session.get = lambda key, default=None: session._session_cache.get(key, default)
    session.__contains__ = lambda self, key: key in self._session_cache
    session.keys = session._session_cache.keys
    session.__setitem__ = lambda _self, key, value: session._session_cache.__setitem__(key, value)
    session.pop = lambda key, default=None: session._session_cache.pop(key, default)
    return SSESessionStore(session=session)


def make_scope() -> dict:

    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
        ],
        "path": "/graphql/",
        "raw_path": b"/graphql/",
        "query_string": b"",
        "root_path": "",
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 0),
        "state": {},
        "extensions": {},
        "user": AnonymousUser(),
        "session": None,
    }


def make_handler() -> tuple[GraphQLOverSSESCHandler, MagicMock, SSESessionStore]:
    signaler = MagicMock()
    signaler.signal_stream_close = AsyncMock()
    signaler.register_stream = AsyncMock()
    signaler.signal_stream_open = AsyncMock()
    signaler.register_stream_open = AsyncMock()
    signaler.signal_operation_event = AsyncMock()
    signaler.signal_operation_cancel = AsyncMock()
    signaler.signal_operation_cancel_all = AsyncMock()
    signaler.unregister_stream = AsyncMock()
    signaler.unregister_stream_open = AsyncMock()
    signaler.register_operation = AsyncMock()
    signaler.unregister_operation = AsyncMock()
    signaler.release_stream_claim = AsyncMock()

    session_mock = MagicMock()
    cache: dict = {}
    session_mock._session_cache = cache
    session_mock.get = lambda key, default=None: cache.get(key, default)
    session_mock.__contains__ = lambda _self, key: key in cache
    session_mock.keys = cache.keys
    session_mock.__setitem__ = lambda _self, key, value: cache.__setitem__(key, value)
    session_mock.pop = lambda key, default=None: cache.pop(key, default)
    session_mock.asave = AsyncMock()
    session_mock.aload = AsyncMock(return_value=cache)

    claims = MagicMock(spec=SSEClaimStore)
    claims.claim_stream = AsyncMock(return_value=True)
    claims.release_stream_claim = AsyncMock()
    claims.claim_operation = AsyncMock(return_value=True)
    claims.release_operation_claim = AsyncMock()

    session_store = SSESessionStore(session=session_mock)
    handler = GraphQLOverSSESCHandler(signaler=signaler, session=session_store, claims=claims)
    return handler, signaler, session_store
