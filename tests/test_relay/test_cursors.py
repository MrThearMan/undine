from __future__ import annotations

import pytest

from undine.relay.cursors import get_db_features

pytestmark = [
    pytest.mark.django_db,
]


def test_get_db_features() -> None:
    features = get_db_features()
    assert features is not None
