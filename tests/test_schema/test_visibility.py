from __future__ import annotations

import pytest

from example_project.app.models import Task
from undine import Entrypoint, Field, QueryType, RootType, create_schema
from undine.schema.visibility import apply_visibility
from undine.typing import DjangoRequestProtocol


@pytest.mark.django_db
def test_apply_visibility__no_visibility__sets_flag_false_and_returns_false(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    schema = create_schema(query=Query)
    schema.extensions.pop(undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY, None)

    assert apply_visibility(schema) is False
    assert schema.extensions[undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY] is False


@pytest.mark.django_db
def test_apply_visibility__with_visibility__sets_flag_true_and_returns_true(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    schema = create_schema(query=Query)
    schema.extensions[undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY] = False

    assert apply_visibility(schema) is True
    assert schema.extensions[undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY] is True
