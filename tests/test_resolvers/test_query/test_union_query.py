from __future__ import annotations

from unittest.mock import patch

import pytest

from example_project.app.models import Task
from undine.relay.cursors import get_db_features
from undine.resolvers.query.union_query import create_union_queryset

pytestmark = [
    pytest.mark.django_db,
]


def test_create_union_queryset() -> None:
    qs1 = Task.objects.filter(pk=1)
    qs2 = Task.objects.filter(pk=2)
    result = create_union_queryset([qs1, qs2])
    assert result is not None


def test_create_union_queryset__no_reorder() -> None:
    get_db_features()
    features_with_support = type("F", (), {"supports_slicing_ordering_in_compound": True})()

    with patch("undine.resolvers.query.union_query.get_db_features", return_value=features_with_support):
        qs1 = Task.objects.filter(pk=1)
        qs2 = Task.objects.filter(pk=2)
        result = create_union_queryset([qs1, qs2])
        assert result is not None
