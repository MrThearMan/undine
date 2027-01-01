from __future__ import annotations

import contextlib
from typing import Any
from unittest.mock import patch

import pytest
from asgiref.sync import sync_to_async
from django.core.cache import caches
from graphql import ExecutionResult, GraphQLError, get_introspection_query, parse

from example_project.app.models import Project, Task
from tests.conftest import skip_if_async
from tests.factories import TaskFactory, UserFactory
from tests.helpers import CountingValidationRule, DocumentRecordingHook, make_hook_context
from undine import Entrypoint, Field, Filter, FilterSet, QueryType, RootType, create_schema
from undine.caching.hooks import ParseCacheHook, RequestCacheHook, ValidationCacheHook, VisibilityCacheHook
from undine.caching.request_cache import RequestCacheCalculator
from undine.gql.document import get_fragment_definitions, get_operation_definition
from undine.schema.visibility import apply_visibility
from undine.typing import DjangoRequestProtocol


@pytest.fixture(autouse=True)
def _clear_visibility_cache(undine_settings):
    """Handle clearing the cache between runs so that cache data is not shared between tests."""
    cache = caches[undine_settings.VISIBILITY_CACHE_ALIAS]
    cache.clear()
    try:
        yield
    finally:
        cache.clear()


@pytest.mark.django_db
def test_request_cache_hook__result_not_execution_result(undine_settings) -> None:

    context = make_hook_context(source="query { field }")
    hook = RequestCacheHook(context=context)
    gen = hook.on_execution()

    # Patch RequestCacheCalculator.run so we get cache_time > 0
    mock_results = type("R", (), {"cache_time": 10, "cache_per_user": False})()
    with patch.object(RequestCacheCalculator, "run", return_value=mock_results):
        next(gen)  # enters, gets past cache_time > 0 check, cache miss, reaches main yield

    context.result = "not_an_execution_result"  # will hit the `not isinstance` branch

    with contextlib.suppress(StopIteration):
        next(gen)  # runs: if not isinstance → return


@pytest.mark.django_db(transaction=True)
async def test_request_cache_hook__async_non_query(undine_settings) -> None:

    context = make_hook_context(source="mutation { dummy }")
    hook = RequestCacheHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # yields at non-query early return

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_request_cache_hook__async_write_and_read_from_cache(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    task = await sync_to_async(TaskFactory.create)(name="Cached Task")

    query = "query($pk: BigInt!) { task(pk: $pk) { name } }"
    variables = {"pk": task.pk}

    # First request: cache miss → writes to cache
    result1 = await graphql_async(query, variables=variables)
    assert result1.has_errors is False
    assert result1.response.headers.get("Cache-Control") is not None
    assert result1.response.headers["Age"] == "0"

    # Second request: cache hit → reads from cache, Age > 0 (or 0 if frozen time)
    result2 = await graphql_async(query, variables=variables)
    assert result2.has_errors is False
    assert result2.data == {"task": {"name": "Cached Task"}}


@pytest.mark.django_db(transaction=True)
async def test_request_cache_hook__async_read_predicate_false(undine_settings) -> None:
    undine_settings.REQUEST_CACHE_READ_PREDICATE = lambda _: False
    undine_settings.REQUEST_CACHE_WRITE_PREDICATE = lambda _: False

    context = make_hook_context(source="query { field }")
    hook = RequestCacheHook(context=context)

    mock_results = type("R", (), {"cache_time": 10, "cache_per_user": False})()
    with patch.object(RequestCacheCalculator, "run", return_value=mock_results):
        gen = hook.on_execution_async()
        await anext(gen)  # predicate=False → skips cache read → yields at 302

        context.result = ExecutionResult(data={"field": "value"})

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_request_cache_hook__async_result_not_execution_result(undine_settings) -> None:
    undine_settings.REQUEST_CACHE_READ_PREDICATE = lambda _: False

    context = make_hook_context(source="query { field }")
    hook = RequestCacheHook(context=context)

    mock_results = type("R", (), {"cache_time": 10, "cache_per_user": False})()
    with patch.object(RequestCacheCalculator, "run", return_value=mock_results):
        gen = hook.on_execution_async()
        await anext(gen)  # yields at 302

        context.result = "not_an_execution_result"

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_request_cache_hook__async_result_has_errors(undine_settings) -> None:
    undine_settings.REQUEST_CACHE_READ_PREDICATE = lambda _: False

    context = make_hook_context(source="query { field }")
    hook = RequestCacheHook(context=context)

    mock_results = type("R", (), {"cache_time": 10, "cache_per_user": False})()
    with patch.object(RequestCacheCalculator, "run", return_value=mock_results):
        gen = hook.on_execution_async()
        await anext(gen)  # yields at 302

        context.result = ExecutionResult(data=None, errors=[GraphQLError("error")])

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_request_cache_hook__async_write_predicate_false(undine_settings) -> None:
    undine_settings.REQUEST_CACHE_READ_PREDICATE = lambda _: False
    undine_settings.REQUEST_CACHE_WRITE_PREDICATE = lambda _: False

    context = make_hook_context(source="query { field }")
    hook = RequestCacheHook(context=context)

    mock_results = type("R", (), {"cache_time": 10, "cache_per_user": False})()
    with patch.object(RequestCacheCalculator, "run", return_value=mock_results):
        gen = hook.on_execution_async()
        await anext(gen)  # yields at 302

        context.result = ExecutionResult(data={"field": "value"}, errors=None)

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db
def test_request_cache_hook__auto_per_user_on_entrypoint_visibility(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True, cache_time=60, cache_per_user=False)

        @tasks.visible
        def tasks_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "{ tasks { pk } }"

    doc = parse(query)
    operation = get_operation_definition(doc, None)
    fragments = get_fragment_definitions(doc)
    calculator = RequestCacheCalculator(operation, fragments)

    results = calculator.run()

    assert results.cache_time == 60
    assert results.cache_per_user is True


@pytest.mark.django_db
def test_request_cache_hook__auto_per_user_on_visibility_hook(graphql, undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True, cache_time=60, cache_per_user=False)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "{ tasks { pk } }"

    doc = parse(query)
    operation = get_operation_definition(doc, None)
    fragments = get_fragment_definitions(doc)
    calculator = RequestCacheCalculator(operation, fragments)

    results = calculator.run()

    assert results.cache_time == 60
    assert results.cache_per_user is True


@pytest.mark.django_db
def test_visibility_cache_hook__is_enabled__disabled_by_timeout(undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 0

    assert VisibilityCacheHook.is_enabled() is False


@pytest.mark.django_db
def test_visibility_cache_hook__is_enabled__disabled_when_schema_visibility_inactive(undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    assert VisibilityCacheHook.is_enabled() is False


@pytest.mark.django_db
def test_visibility_cache_hook__is_enabled__schema_uses_visibility(undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    assert VisibilityCacheHook.is_enabled() is True


@pytest.mark.django_db
def test_visibility_cache_hook__should_cache__disabled_for_non_query_operation(undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)
    apply_visibility(undine_settings.SCHEMA)

    context = make_hook_context(source="mutation IntrospectionQuery { dummy }")
    context.operation_name = "IntrospectionQuery"
    hook = VisibilityCacheHook(context=context)

    assert hook.should_cache() is False


@pytest.mark.django_db
def test_visibility_cache_hook__sync_no_cache__early_yield(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)
    gen = hook.on_execution()

    next(gen)  # should_cache=False → yield and return

    with contextlib.suppress(StopIteration):
        next(gen)


@pytest.mark.django_db
def test_visibility_cache_hook__sync_result_not_execution_result(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    with patch.object(VisibilityCacheHook, "should_cache", return_value=True):
        gen = hook.on_execution()
        next(gen)  # cache miss → yields at line 365

        context.result = "not_an_execution_result"  # will hit `not isinstance` branch (line 368-369)

        with contextlib.suppress(StopIteration):
            next(gen)


@pytest.mark.django_db
def test_visibility_cache_hook__sync_result_has_errors(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    with patch.object(VisibilityCacheHook, "should_cache", return_value=True):
        gen = hook.on_execution()
        next(gen)  # cache miss → yields

        context.result = ExecutionResult(data=None, errors=[GraphQLError("boom")])

        with contextlib.suppress(StopIteration):
            next(gen)


@pytest.mark.django_db(transaction=True)
async def test_visibility_cache_hook__async_no_cache__early_yield(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # should_cache=False → yields and returns

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_visibility_cache_hook__async_cache_miss_writes_result(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    with patch.object(VisibilityCacheHook, "should_cache", return_value=True):
        # Ensure cache is empty
        hook.cache.clear()

        gen = hook.on_execution_async()
        await anext(gen)  # cache miss → yields

        context.result = ExecutionResult(data={"field": "value"}, errors=None)

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_visibility_cache_hook__async_cache_hit_returns_cached(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    cached = ExecutionResult(data={"field": "cached_value"}, errors=None)

    with (
        patch.object(VisibilityCacheHook, "should_cache", return_value=True),
        patch("django.core.cache.backends.locmem.LocMemCache.aget", return_value=cached),
    ):
        gen = hook.on_execution_async()
        await anext(gen)  # cache hit → sets context.result and yields

        assert context.result is cached

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_visibility_cache_hook__async_result_not_execution_result(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    with patch.object(VisibilityCacheHook, "should_cache", return_value=True):
        hook.cache.clear()

        gen = hook.on_execution_async()
        await anext(gen)  # cache miss → yields

        context.result = "not_an_execution_result"

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_visibility_cache_hook__async_result_has_errors(undine_settings) -> None:
    context = make_hook_context(source="query { field }")
    hook = VisibilityCacheHook(context=context)

    with patch.object(VisibilityCacheHook, "should_cache", return_value=True):
        hook.cache.clear()

        gen = hook.on_execution_async()
        await anext(gen)  # cache miss → yields

        context.result = ExecutionResult(data=None, errors=[GraphQLError("boom")])

        with contextlib.suppress(StopAsyncIteration):
            await anext(gen)


@pytest.mark.django_db
def test_visibility_cache_hook__enabled__caches_introspection(graphql, undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60

    calls: list[int] = []

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            calls.append(1)
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    intro = get_introspection_query(descriptions=False)

    response_1 = graphql(intro, operation_name="IntrospectionQuery")
    assert response_1.has_errors is False, response_1.errors

    first_call_count = len(calls)
    assert first_call_count == 1

    response_2 = graphql(intro, operation_name="IntrospectionQuery")
    assert response_2.has_errors is False, response_2.errors

    second_call_count = len(calls)
    assert second_call_count == 1


@pytest.mark.django_db
def test_visibility_cache_hook__disabled__no_caching(graphql, undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 0

    calls: list[int] = []

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            calls.append(1)
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    intro = get_introspection_query(descriptions=False)

    response_1 = graphql(intro, operation_name="IntrospectionQuery")
    assert response_1.has_errors is False, response_1.errors

    first_call_count = len(calls)
    assert first_call_count == 1

    response_2 = graphql(intro, operation_name="IntrospectionQuery")
    assert response_2.has_errors is False, response_2.errors

    second_call_count = len(calls)
    assert second_call_count == 2


@pytest.mark.django_db
def test_visibility_cache_hook__ignores_non_introspection_queries(graphql, undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60

    calls: list[int] = []

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            calls.append(1)
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "{ tasks { pk } }"

    response_ = graphql(query)
    assert response_.has_errors is False, response_.errors

    assert len(calls) == 1

    response_2 = graphql(query)
    assert response_2.has_errors is False, response_2.errors

    assert len(calls) == 2


@pytest.mark.django_db
def test_visibility_cache_hook__distinguishes_users(graphql, undine_settings) -> None:
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60

    calls: list[int] = []

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            calls.append(1)
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    user_1 = UserFactory.create()
    user_2 = UserFactory.create()

    query = get_introspection_query(descriptions=False)

    # Anonymous user
    response_1 = graphql(query, operation_name="IntrospectionQuery")
    assert response_1.has_errors is False, response_1.errors

    assert len(calls) == 1

    # Authenticated user 1
    graphql.force_login(user=user_1)
    response_2 = graphql(query, operation_name="IntrospectionQuery")
    assert response_2.has_errors is False, response_2.errors

    assert len(calls) == 2

    # Authenticated user 1 again
    response_3 = graphql(query, operation_name="IntrospectionQuery")
    assert response_3.has_errors is False, response_3.errors

    assert len(calls) == 2

    # Authenticated user 2
    graphql.force_login(user=user_2)

    response_4 = graphql(query, operation_name="IntrospectionQuery")
    assert response_4.has_errors is False, response_4.errors

    assert len(calls) == 3


@pytest.mark.django_db
def test_visibility_cache_hook__extra_context_influences_key(graphql, undine_settings) -> None:
    def extra(request: DjangoRequestProtocol) -> Any:
        return request.headers.get("Accept-Language")

    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60
    undine_settings.VISIBILITY_CACHE_EXTRA_CONTEXT = extra

    calls: list[int] = []

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            calls.append(1)
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = get_introspection_query(descriptions=False)

    response_1 = graphql(query, operation_name="IntrospectionQuery", headers={"Accept-Language": "en"})
    assert response_1.has_errors is False, response_1.errors

    assert len(calls) == 1

    response_2 = graphql(query, operation_name="IntrospectionQuery", headers={"Accept-Language": "en"})
    assert response_2.has_errors is False, response_2.errors

    assert len(calls) == 1

    # Different language
    response_3 = graphql(query, operation_name="IntrospectionQuery", headers={"Accept-Language": "fi"})
    assert response_3.has_errors is False, response_3.errors

    assert len(calls) == 2


@pytest.mark.django_db
def test_parse_cache_hook__same_document_is_parsed_once(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [DocumentRecordingHook]
    undine_settings.PARSE_CACHE_MAX_SIZE = 10

    DocumentRecordingHook.documents.clear()

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { name } }"

    assert graphql(query).has_errors is False
    assert graphql(query).has_errors is False

    assert len(DocumentRecordingHook.documents) == 2
    assert DocumentRecordingHook.documents[0] is DocumentRecordingHook.documents[1]


@pytest.mark.django_db
def test_parse_cache_hook__disabled_by_max_size(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [DocumentRecordingHook]
    undine_settings.PARSE_CACHE_MAX_SIZE = 0

    DocumentRecordingHook.documents.clear()

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { name } }"

    assert graphql(query).has_errors is False
    assert graphql(query).has_errors is False

    assert len(DocumentRecordingHook.documents) == 2
    assert DocumentRecordingHook.documents[0] is not DocumentRecordingHook.documents[1]


@pytest.mark.django_db
def test_parse_cache_hook__least_recently_used_document_is_discarded(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [DocumentRecordingHook]
    undine_settings.PARSE_CACHE_MAX_SIZE = 1

    DocumentRecordingHook.documents.clear()

    class TaskType(QueryType[Task], auto=False):
        name = Field()
        done = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    assert graphql("query { tasks { name } }").has_errors is False
    assert graphql("query { tasks { done } }").has_errors is False
    assert graphql("query { tasks { name } }").has_errors is False

    assert len(DocumentRecordingHook.documents) == 3
    assert DocumentRecordingHook.documents[0] is not DocumentRecordingHook.documents[2]


@pytest.mark.django_db
def test_parse_cache_hook__max_tokens_is_part_of_the_cache_key(graphql, undine_settings) -> None:
    undine_settings.PARSE_CACHE_MAX_SIZE = 10

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { name } }"

    assert graphql(query).has_errors is False

    undine_settings.MAX_TOKENS = 2

    assert graphql(query).errors == [
        {
            "message": "Syntax Error: Document contains more than 2 tokens. Parsing aborted.",
            "locations": [{"line": 1, "column": 9}],
            "extensions": {"status_code": 400},
        }
    ]


@pytest.mark.django_db
def test_parse_cache_hook__document_that_cannot_be_parsed_is_not_cached(graphql, undine_settings) -> None:
    undine_settings.PARSE_CACHE_MAX_SIZE = 10

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query { tasks {"

    assert graphql(source).has_errors is True

    context = make_hook_context(source="query { hello }")
    context.source = source
    hook = ParseCacheHook(context=context)

    assert ParseCacheHook.cache.get(hook.get_cache_key()) is None


def test_parse_cache_hook__document_from_another_hook_is_kept(undine_settings) -> None:
    undine_settings.PARSE_CACHE_MAX_SIZE = 10

    context = make_hook_context()
    document = context.document
    hook = ParseCacheHook(context=context)

    gen = hook.on_parse()
    next(gen)

    assert context.document is document

    with contextlib.suppress(StopIteration):
        next(gen)

    assert ParseCacheHook.cache.get(hook.get_cache_key()) is None


@pytest.mark.django_db
def test_validation_cache_hook__same_document_is_validated_once(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_VALIDATION_RULES = [CountingValidationRule]
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10
    CountingValidationRule.runs = 0

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { name } }"

    assert graphql(query).has_errors is False
    assert graphql(query).has_errors is False

    assert CountingValidationRule.runs == 1


@pytest.mark.django_db(transaction=True)
async def test_validation_cache_hook__async_same_document_is_validated_once(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"
    undine_settings.ADDITIONAL_VALIDATION_RULES = [CountingValidationRule]
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10

    CountingValidationRule.runs = 0

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { name } }"

    result = await graphql_async(query)
    assert result.has_errors is False

    result = await graphql_async(query)
    assert result.has_errors is False

    assert CountingValidationRule.runs == 1


@pytest.mark.django_db
def test_validation_cache_hook__disabled_by_max_size(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_VALIDATION_RULES = [CountingValidationRule]
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 0

    CountingValidationRule.runs = 0

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { name } }"

    assert graphql(query).has_errors is False
    assert graphql(query).has_errors is False

    assert CountingValidationRule.runs == 2


@pytest.mark.django_db
def test_validation_cache_hook__document_with_errors_is_not_cached(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_VALIDATION_RULES = [CountingValidationRule]
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10

    CountingValidationRule.runs = 0

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { missing } }"

    errors = [
        {
            "message": "Cannot query field 'missing' on type 'TaskType'.",
            "extensions": {"status_code": 422},
        }
    ]

    assert graphql(query).errors == errors
    assert graphql(query).errors == errors

    assert CountingValidationRule.runs == 2


@pytest.mark.django_db
def test_validation_cache_hook__least_recently_used_document_is_discarded(graphql, undine_settings) -> None:
    undine_settings.ADDITIONAL_VALIDATION_RULES = [CountingValidationRule]
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 1

    CountingValidationRule.runs = 0

    class TaskType(QueryType[Task], auto=False):
        name = Field()
        done = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    assert graphql("query { tasks { name } }").has_errors is False
    assert graphql("query { tasks { done } }").has_errors is False
    assert graphql("query { tasks { name } }").has_errors is False

    assert CountingValidationRule.runs == 3


@pytest.mark.django_db
def test_validation_cache_hook__result_for_another_schema_is_not_used(graphql, undine_settings) -> None:
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class QueryWithTasks(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class QueryWithProjects(RootType):
        projects = Entrypoint(ProjectType, many=True)

    query = "query { tasks { name } }"

    undine_settings.SCHEMA = create_schema(query=QueryWithTasks)

    assert graphql(query).has_errors is False

    undine_settings.SCHEMA = create_schema(query=QueryWithProjects)

    assert graphql(query).errors == [
        {
            "message": "Cannot query field 'tasks' on type 'QueryWithProjects'.",
            "extensions": {"status_code": 422},
        }
    ]


@pytest.mark.django_db
@skip_if_async
def test_validation_cache_hook__visibility__result_is_not_shared_between_users(graphql, undine_settings) -> None:
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        secret = Field("name")

        @secret.visible
        def secret_visible(self, request: DjangoRequestProtocol) -> bool:
            return request.user.is_superuser

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query { tasks { secret } }"

    graphql.login_with_superuser()

    assert graphql(query).has_errors is False

    graphql.logout()

    assert graphql(query).errors == [
        {
            "message": "Cannot query field 'secret' on type 'TaskType'.",
            "extensions": {"status_code": 422},
        }
    ]


@pytest.mark.django_db
def test_validation_cache_hook__visibility__result_is_not_shared_between_variables(graphql, undine_settings) -> None:
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = "query($filter: TaskFilterSet!) { tasks(filter: $filter) { name } }"

    assert graphql(query, variables={"filter": {"filler": 1}}).has_errors is False

    assert graphql(query, variables={"filter": {"name": "foo"}}).errors == [
        {
            "message": "Field 'name' is not defined by type 'TaskFilterSet'.",
            "extensions": {"status_code": 422},
        }
    ]


def test_validation_cache_hook__errors_from_another_hook_are_kept(undine_settings) -> None:
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10

    error = GraphQLError("Cannot query field 'hello' on type 'Query'.")

    context = make_hook_context()
    context.validation_errors = [error]
    hook = ValidationCacheHook(context=context)

    gen = hook.on_validation()
    next(gen)

    assert context.validation_errors == [error]

    with contextlib.suppress(StopIteration):
        next(gen)
