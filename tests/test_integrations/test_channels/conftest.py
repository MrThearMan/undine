from __future__ import annotations

import pytest
from django.conf import settings as django_settings
from django.core.cache import caches

from tests.test_integrations.test_channels.helpers import stop_started_communicators


@pytest.fixture(autouse=True)
def _clear_sse_cache():
    """Handle clearing the session cache between runs so that cache data is not shared between tests."""
    cache = caches[django_settings.SESSION_CACHE_ALIAS]
    cache.clear()
    try:
        yield
    finally:
        cache.clear()


@pytest.fixture(autouse=True)
async def _stop_started_communicators():
    """Stop the consumers a test left running before the test database is flushed."""
    yield
    await stop_started_communicators()
