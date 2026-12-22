from __future__ import annotations

import contextlib
import hashlib
from typing import Any

import pytest
from graphql import ExecutionResult

from tests.helpers import make_hook_context
from undine.persisted_documents.hooks import AutomaticPersistedQueriesHook
from undine.persisted_documents.models import PersistedDocument, to_document_id


@pytest.mark.django_db
def test_apq_hook__non_query_operation(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    source = "mutation { dummy }"
    sha_hash = hashlib.sha256(source.encode()).hexdigest()
    extensions = {"persistedQuery": {"version": 1, "sha256Hash": sha_hash}}

    context = make_hook_context(source=source, extensions=extensions)
    hook = AutomaticPersistedQueriesHook(context=context)

    gen = hook.on_execution()
    next(gen)  # should hit: operation != QUERY → yield; return

    with contextlib.suppress(StopIteration):
        next(gen)


@pytest.mark.django_db(transaction=True)
async def test_apq_hook__async_no_persisted_query(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    context = make_hook_context(source="query { field }")  # no persistedQuery in extensions
    hook = AutomaticPersistedQueriesHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # no persistedQuery → yield; return immediately

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_apq_hook__async_non_query_operation(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    source = "mutation { dummy }"
    sha_hash = hashlib.sha256(source.encode()).hexdigest()
    extensions = {"persistedQuery": {"version": 1, "sha256Hash": sha_hash}}

    context = make_hook_context(source=source, extensions=extensions)
    hook = AutomaticPersistedQueriesHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # non-query → yield; return

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)


@pytest.mark.django_db(transaction=True)
async def test_apq_hook__async_saves_document(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    source = "query { field }"
    sha_hash = hashlib.sha256(source.encode()).hexdigest()
    extensions = {"persistedQuery": {"version": 1, "sha256Hash": sha_hash}}

    context = make_hook_context(source=source, extensions=extensions)
    hook = AutomaticPersistedQueriesHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # saves PersistedDocument, then yields

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)

    document_id = to_document_id(source)
    assert await PersistedDocument.objects.filter(document_id=document_id).aexists()


@pytest.mark.django_db(transaction=True)
async def test_apq_hook__async_hash_mismatch(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    source = "query { field }"
    extensions = {"persistedQuery": {"version": 1, "sha256Hash": "wrong_hash"}}

    context = make_hook_context(source=source, extensions=extensions)
    hook = AutomaticPersistedQueriesHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # hash mismatch → sets context.result, yields

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)

    assert isinstance(context.result, ExecutionResult)
    assert context.result.errors


@pytest.mark.django_db(transaction=True)
async def test_apq_hook__async_invalid_persisted_query_format(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    source = "query { field }"
    # Missing "version" key → GraphQLAPQVersionMissingError (a GraphQLError subclass)
    extensions: dict[str, Any] = {"persistedQuery": {}}

    context = make_hook_context(source=source, extensions=extensions)
    hook = AutomaticPersistedQueriesHook(context=context)

    gen = hook.on_execution_async()
    await anext(gen)  # APQ version missing → except GraphQLError → set result, yield

    with contextlib.suppress(StopAsyncIteration):
        await anext(gen)

    assert isinstance(context.result, ExecutionResult)
    assert context.result.errors
