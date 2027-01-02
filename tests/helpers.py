from __future__ import annotations

import asyncio
import base64
import copy
import dataclasses
import json
import os
import re
import threading
import time
from collections import UserDict
from contextlib import contextmanager
from io import BytesIO
from typing import TYPE_CHECKING, Any, NamedTuple, NotRequired, TypedDict
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.contrib.contenttypes.models import ContentType
from django.contrib.sessions.backends.base import SessionBase
from django.contrib.sessions.backends.cache import SessionStore as CacheSessionStore
from django.core.files import File
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.uploadhandler import MemoryFileUploadHandler
from django.db import connection  # noqa: ICN003
from django.http import HttpHeaders, QueryDict
from django.http.multipartparser import MultiPartParser
from django.http.request import MediaType
from django.http.response import ResponseHeaders
from django.test.client import BOUNDARY
from django.utils.datastructures import MultiValueDict
from graphql import (
    FieldNode,
    GraphQLObjectType,
    GraphQLScalarType,
    NameNode,
    OperationDefinitionNode,
    OperationType,
    SelectionSetNode,
    Undefined,
    ValidationRule,
    parse,
)
from graphql.pyutils import Path
from urllib3 import encode_multipart_formdata
from urllib3.fields import RequestField

from example_project.app.management.commands.public_api import SEVERITY_ORDER
from example_project.app.models import Comment, Project, Report, Task
from undine.dataloaders import DataLoader, dataloader_operation
from undine.exceptions import UndineError
from undine.http.params import GraphQLHttpParams
from undine.lifecycle.hooks import LifecycleHook, LifecycleHookContext
from undine.lifecycle.managers import create_lifecycle_hook_context
from undine.optimizer.optimizer import OptimizationResults, QueryOptimizer
from undine.relay.node import encode_base64
from undine.settings import example_schema, undine_settings
from undine.subscription.brokers import InMemorySubscriptionBroker
from undine.typing import GQLContext, GQLInfo

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import UploadedFile
    from django.db.models import Model
    from django.http import HttpResponse
    from django.test import Client
    from graphql import AbortSignal, DocumentNode, FragmentDefinitionNode, GraphQLOutputType, GraphQLSchema
    from pytest_django import DjangoDbBlocker

    from example_project.app.management.commands.public_api import Classification
    from undine.dataloaders import DataLoaderState
    from undine.typing import RequestMethod

__all__ = [
    "ClassKeywordsEmpty",
    "ClassKeywordsNew",
    "ClassKeywordsOld",
    "CountingValidationRule",
    "DocumentRecordingHook",
    "ExampleSubscriptionBroker",
    "MockRequest",
    "cancel_from_thread_after",
    "create_graphql_multipart_spec_request",
    "exact",
    "keyset_cursor",
    "mock_gql_info",
    "parametrize_helper",
    "saving_in_separate_thread",
    "send_query_method_request",
    "signature_changed_default",
    "signature_keyword_only",
    "signature_new_args",
    "signature_new_keyword_only_with_default",
    "signature_new_kwargs",
    "signature_new_positional_before_others",
    "signature_new_positional_with_default_at_end",
    "signature_new_required",
    "signature_no_parameters",
    "signature_one_optional_parameter",
    "signature_one_parameter",
    "signature_positional_only",
    "signature_renamed",
    "signature_renamed_positional_only",
    "signature_reordered",
    "signature_two_parameters",
    "signature_wider_return",
    "signature_wider_type",
    "walk_connection_forward_and_backward",
]


# Longer for CI due to slower test runner.
TEST_WAIT_TIME = 1 if os.getenv("CI") else 0.1


PNG = base64.b64decode(b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4AWNgYGAAAAAEAAHklIQGAAAAAElFTkSuQmCC")
"""A single blank pixel PNG image in base64 encoding."""


class DocumentRecordingHook(LifecycleHook):
    """Records the parsed document of each operation it runs for, so that reused documents can be detected."""

    documents: list[DocumentNode] = []

    def on_validation(self) -> Generator[None, None, None]:
        DocumentRecordingHook.documents.append(self.context.document)  # type: ignore[arg-type]
        yield


class ExampleSubscriptionBroker(InMemorySubscriptionBroker):
    """Broker used for checking that the `SUBSCRIPTION_BROKER_CLASS` setting selects the broker."""


class CountingValidationRule(ValidationRule):
    """Counts how many times the GraphQL validation rules have been run."""

    runs: int = 0

    def enter_document(self, *args: Any) -> None:
        CountingValidationRule.runs += 1


class ParametrizeArgs[T: NamedTuple](TypedDict):
    argnames: list[str]
    argvalues: list[T]
    ids: list[str]


def parametrize_helper[T: NamedTuple](__tests: dict[str, T], /) -> ParametrizeArgs[T]:
    """Construct parametrize input while setting test IDs."""
    assert __tests, "I need some tests, please!"
    values = list(__tests.values())
    try:
        return ParametrizeArgs(
            argnames=list(values[0].__class__.__annotations__),
            argvalues=values,
            ids=list(__tests),
        )
    except AttributeError as error:
        msg = "Improper configuration. Did you use a NamedTuple for T?"
        raise UndineError(msg) from error


@contextmanager
def cancel_from_thread_after(task: asyncio.Task, *, timeout: float) -> Generator[threading.Event, None, None]:
    """
    Cancel the task from a separate thread if the context has not exited within the timeout.

    Cancelling goes through `loop.call_soon_threadsafe`, which also wakes the event loop.
    A task that is pending only because nothing woke the loop therefore finishes as a side
    effect of the watchdog firing. The yielded event tells the caller whether that happened,
    so the delivery can be distinguished from the rescue.
    """
    loop = asyncio.get_running_loop()
    fired = threading.Event()
    finished = threading.Event()

    def watch() -> None:
        if not finished.wait(timeout=timeout):
            fired.set()
            loop.call_soon_threadsafe(task.cancel)

    thread = threading.Thread(target=watch)
    thread.start()
    try:
        yield fired
    finally:
        finished.set()
        thread.join()


@contextmanager
def saving_in_separate_thread(instance: Model, *, delay: float) -> Generator[None, None, None]:
    """
    Save the instance from a thread that is not running the event loop.

    This is the shape mutations have in production, since their ORM work runs under
    `sync_to_async`, so model signals are dispatched off the event loop's thread.

    The save waits for the delay first, so that the caller can park the event loop on an
    `await` before the signal fires. Saving while the loop is between iterations would let
    the loop pick up the result on its next pass and hide whether it was woken at all.
    """

    def save() -> None:
        try:
            time.sleep(delay)
            instance.save()
        finally:
            connection.close()
            # Django ignores 'close()' for in-memory SQLite databases, since closing the last connection
            # would destroy the database. The main thread still holds a connection, so this one can go.
            if connection.connection is not None:
                connection.connection.close()

    thread = threading.Thread(target=save)
    thread.start()
    try:
        yield
    finally:
        thread.join()


def keyset_cursor(typename: str, pk: Any = None, **other: Any) -> str:
    """
    Build a keyset cursor pointing to a row with the given ordering values, keyed by attname.

    `pk` is the sole ordering value for most cursors, so it's a dedicated, positional
    convenience argument. It's still always the final tiebreaker in the ordering though, so
    when `other` values are also given (e.g. `__typename`, or a union/interface member's own
    ordering fields), `pk` is placed after them to match the actual key order in a real cursor.
    """
    values: dict[str, str | None] = {}
    for key, value in other.items():
        values[key] = None if value is None else str(value)
    if pk is not None:
        values["pk"] = str(pk)

    payload = json.dumps(values, separators=(",", ":"))
    return encode_base64(f"connection:{typename}:{payload}")


def walk_connection_forward_and_backward(
    *,
    fetch_page: Callable[[dict[str, Any]], tuple[list[dict[str, Any]], dict[str, Any]]],
    edge_key: Callable[[dict[str, Any]], Any],
    full_edges: list[Any],
    page_size: int,
) -> None:
    """
    Page through a connection forwards with 'first'/'after' and backwards with 'last'/'before',
    asserting that both directions reproduce 'full_edges' (the unpaginated order) exactly, with
    no skipped or duplicated row, and that 'pageInfo' is fully consistent on every page.

    Each direction is bounded to 'len(full_edges) + 1' requests, so a 'hasNextPage'/
    'hasPreviousPage' that never flips to 'False' fails the walk instead of looping forever.

    'fetch_page' takes GraphQL variables and returns '(edges, page_info)' for one page, where
    each edge is a dict with a 'cursor' key. 'edge_key' extracts the value to compare from an edge.
    """
    forward: list[Any] = []
    cursor: str | None = None
    for _ in range(len(full_edges) + 1):
        variables = {"first": page_size, **({"after": cursor} if cursor else {})}
        edges, page_info = fetch_page(variables)

        assert page_info["hasPreviousPage"] is bool(forward)
        forward.extend(edge_key(edge) for edge in edges)
        assert page_info["hasNextPage"] is (len(forward) < len(full_edges))

        if edges:
            assert page_info["startCursor"] == edges[0]["cursor"]
            assert page_info["endCursor"] == edges[-1]["cursor"]
        else:
            assert page_info["startCursor"] is None
            assert page_info["endCursor"] is None

        if not page_info["hasNextPage"]:
            break
        cursor = page_info["endCursor"]

    assert forward == full_edges

    backward: list[Any] = []
    cursor = None
    for _ in range(len(full_edges) + 1):
        variables = {"last": page_size, **({"before": cursor} if cursor else {})}
        edges, page_info = fetch_page(variables)

        assert page_info["hasNextPage"] is bool(backward)
        backward = [edge_key(edge) for edge in edges] + backward
        assert page_info["hasPreviousPage"] is (len(backward) < len(full_edges))

        if edges:
            assert page_info["startCursor"] == edges[0]["cursor"]
            assert page_info["endCursor"] == edges[-1]["cursor"]
        else:
            assert page_info["startCursor"] is None
            assert page_info["endCursor"] is None

        if not page_info["hasPreviousPage"]:
            break
        cursor = page_info["startCursor"]

    assert backward == full_edges


def exact(msg: str, *, from_start: bool = False) -> str:
    """Use in `with pytest.raises(..., match=exact(msg))` to match the 'msg' string exactly."""
    if from_start:
        return f"^{re.escape(msg)}"
    return f"^{re.escape(msg)}$"


def create_graphql_multipart_spec_request(
    *,
    operations: dict[str, Any] | Any = Undefined,
    operations_map: dict[str, list[str]] | Any = Undefined,
    files: dict[str, SimpleUploadedFile] | Any = Undefined,
) -> MockRequest:
    """Get a mock HTTPRequest conforming to the GraphQL multipart spec."""
    data: dict[str, str | bytes] = {}

    if operations is Undefined:
        operations = {
            "query": "mutation($file: File!) { files(files: $file) { id } }",
            "variables": {"file": None},
        }

    if operations is not None:
        data["operations"] = json.dumps(operations)

    if operations_map is Undefined:
        operations_map = {
            "0": ["variables.file"],
        }

    if operations_map is not None:
        data["map"] = json.dumps(operations_map)

    if files is Undefined:
        files = {
            "0": SimpleUploadedFile("image.png", PNG, content_type="image/png"),
        }

    return create_multipart_form_data_request(data=data, files=files)


def create_multipart_form_data_request(
    *,
    data: dict[str, str | bytes],
    files: dict[str, SimpleUploadedFile] | None = None,
) -> MockRequest:
    """Create a MockRequest object for a multipart/form-data request."""
    fields: list[RequestField] = [
        RequestField(
            name=key,
            data=value,
            headers={"Content-Disposition": f'form-data; name="{key}"'},
        )
        for key, value in data.items()
    ]

    if files is not None:
        fields += [
            RequestField(
                name=name,
                data=file.file.read(),
                filename=file.name,
                headers={"Content-Disposition": f'form-data; name="{name}"; filename="{file.name}"'},
            )
            for name, file in files.items()
            if file.file is not None and file.name is not None
        ]

    body, content_type = encode_multipart_formdata(fields, boundary=BOUNDARY)

    encoding = "utf-8"
    headers = {"CONTENT_TYPE": content_type, "CONTENT_LENGTH": str(len(body))}

    parser = MultiPartParser(
        META=headers,
        input_data=BytesIO(body),
        upload_handlers=[MemoryFileUploadHandler()],
        encoding=encoding,
    )

    post, files = parser.parse()

    return MockRequest(
        method="POST",
        accepted_types=[MediaType("application/json")],
        content_type=content_type,
        encoding=encoding,
        body=body,
        POST=post,
        META=headers,
        FILES=files,
        headers=HttpHeaders(headers),
    )


def send_query_method_request(client: Client, body: dict[str, Any]) -> HttpResponse:
    """Send a GraphQL request over the HTTP 'QUERY' method with a JSON body."""
    return client.generic(  # type: ignore[return-value]
        "QUERY",
        f"/{undine_settings.GRAPHQL_PATH}",
        data=json.dumps(body),
        content_type="application/json",
        headers={"Accept": "application/graphql-response+json"},
    )


@dataclasses.dataclass(kw_only=True)
class MockRequest:
    GET: QueryDict = dataclasses.field(default_factory=lambda: QueryDict(mutable=True))
    POST: QueryDict = dataclasses.field(default_factory=lambda: QueryDict(mutable=True))
    COOKIES: dict[str, Any] = dataclasses.field(default_factory=dict)
    FILES: MultiValueDict[str, UploadedFile] = dataclasses.field(default_factory=MultiValueDict)
    META: dict[str, Any] = dataclasses.field(default_factory=dict)
    scheme: str = "http"
    path: str = "/"
    path_info: str = "/"
    method: RequestMethod = "GET"
    headers: HttpHeaders = dataclasses.field(default_factory=lambda: HttpHeaders({}))
    body: bytes = b""
    encoding: str | None = "utf-8"
    user: User | AnonymousUser = dataclasses.field(default_factory=AnonymousUser)
    session: SessionBase = dataclasses.field(default_factory=SessionBase)
    content_type: str | None = "application/json"
    content_params: dict[str, str] | None = dataclasses.field(default_factory=dict)
    accepted_types: list[MediaType] = dataclasses.field(default_factory=list)
    response_content_type: MediaType = dataclasses.field(default_factory=lambda: MediaType("application/json"))
    response_headers: ResponseHeaders = dataclasses.field(default_factory=lambda: ResponseHeaders({}))

    async def auser(self) -> User | AnonymousUser:
        return self.user

    def is_secure(self) -> bool: ...  # type: ignore[empty-body]

    def accepts(self, media_type: str) -> bool: ...  # type: ignore[empty-body]

    def get_host(self) -> str: ...  # type: ignore[empty-body]

    def get_port(self) -> str: ...  # type: ignore[empty-body]

    def get_full_path(self, force_append_slash: bool = False) -> str: ...  # type: ignore[empty-body]  # noqa: FBT001,FBT002

    def get_full_path_info(self, force_append_slash: bool = False) -> str: ...  # type: ignore[empty-body]  # noqa: FBT001,FBT002

    def build_absolute_uri(self, location: str | None = None) -> str: ...  # type: ignore[empty-body]


def mock_gql_info(  # noqa: PLR0913
    *,
    field_name: str | None = None,
    field_nodes: list[FieldNode] | None = None,
    return_type: GraphQLOutputType | None = None,
    parent_type: GraphQLObjectType | None = None,
    path: Path | None = None,
    schema: GraphQLSchema | None = None,
    fragments: dict[str, FragmentDefinitionNode] | None = None,
    root_value: Any | None = None,
    operation: OperationDefinitionNode | None = None,
    variable_values: dict[str, Any] | None = None,
    context: GQLContext | None = None,
    is_awaitable: Callable[[Any], bool] | None = None,
    abort_signal: AbortSignal | None = None,
) -> GQLInfo:
    """Create a GraphQL resolve info object for testing purposes."""
    _default_field_nodes = [
        FieldNode(
            loc=None,
            directives=(),
            alias=None,
            name=NameNode(value=""),
            arguments=(),
            selection_set=None,
        ),
    ]

    return GQLInfo(
        field_name="" if field_name is None else field_name,
        field_nodes=_default_field_nodes if field_nodes is None else field_nodes,
        return_type=GraphQLScalarType(name="return") if return_type is None else return_type,
        parent_type=GraphQLObjectType(name="parent", fields={}) if parent_type is None else parent_type,
        path=Path(prev=None, key="", typename="") if path is None else path,
        schema=example_schema if schema is None else schema,
        fragments={} if fragments is None else fragments,
        root_value=undine_settings.ROOT_VALUE if root_value is None else root_value,
        operation=(
            OperationDefinitionNode(operation=OperationType.QUERY, selection_set=SelectionSetNode())
            if operation is None
            else operation
        ),
        variable_values={} if variable_values is None else variable_values,
        context=GQLContext(request=MockRequest()) if context is None else context,
        is_awaitable=(lambda _: False) if is_awaitable is None else is_awaitable,
        abort_signal=abort_signal,
        async_helpers=None,
    )


@contextmanager
def dataloader_test_operation() -> Generator[GQLContext, None, None]:
    """Use DataLoaders as if in a GraphQL operation with a new context."""
    context = GQLContext(request=MockRequest())
    with dataloader_operation(context):
        yield context


def dataloader_state[TKey, TResult](loader: DataLoader[TKey, TResult]) -> DataLoaderState[TKey, TResult]:
    return loader._get_state()  # noqa: SLF001


@dataclasses.dataclass(kw_only=True)
class RowLoaders:
    """Two DataLoaders in the same lock group that load the same rows by primary key and by name."""

    pk_loader: DataLoader[int, dict[str, Any]]
    name_loader: DataLoader[str, dict[str, Any]]
    loaded: dict[str, list[list[Any]]]

    @classmethod
    def create(cls, rows: list[dict[str, Any]]) -> RowLoaders:
        loaded: dict[str, list[list[Any]]] = {"pk": [], "name": []}

        async def load_by_pk(keys: list[int]) -> list[dict[str, Any] | BaseException]:  # noqa: RUF029
            loaded["pk"].append(keys)
            rows_by_pk = {row["pk"]: row for row in rows}
            return [rows_by_pk.get(key, ValueError("Not found")) for key in keys]

        async def load_by_name(keys: list[str]) -> list[dict[str, Any] | BaseException]:  # noqa: RUF029
            loaded["name"].append(keys)
            rows_by_name = {row["name"]: row for row in rows}
            return [rows_by_name.get(key, ValueError("Not found")) for key in keys]

        lock = asyncio.Lock()
        pk_loader = DataLoader(load_fn=load_by_pk, lock=lock)
        name_loader = DataLoader(load_fn=load_by_name, lock=lock)
        return cls(pk_loader=pk_loader, name_loader=name_loader, loaded=loaded)


@contextmanager
def patch_optimizer(**kwargs: Any) -> Generator[None, None, None]:
    """Skip QueryOptimizer when this patch is active."""
    path = QueryOptimizer.__module__ + "." + QueryOptimizer.__qualname__ + "." + QueryOptimizer.compile.__name__
    with patch(path, return_value=OptimizationResults(**kwargs)):
        yield


def create_png(name: str = "image.png") -> File:
    bytes_io = BytesIO(PNG)
    bytes_io.seek(0)
    return File(bytes_io, name=name)


def cache_content_types() -> None:
    """Cache all content types for generic relations."""
    ContentType.objects.get_for_model(Comment)
    ContentType.objects.get_for_model(Task)
    ContentType.objects.get_for_model(Project)
    ContentType.objects.get_for_model(Report)


@dataclasses.dataclass(slots=True, kw_only=True)
class DBAccessLog:
    count: int = 0


@contextmanager
def count_db_accesses(blocker: DjangoDbBlocker) -> Generator[DBAccessLog, None, None]:
    """
    Count the number of database accesses made during the context.

    >>> def test_example(django_db_blocker: DjangoDbBlocker) -> None:
    >>> with count_db_accesses(django_db_blocker) as log:
    ...     ...  # Do something that accesses the database
    >>> assert log.count == 1
    """
    access_log = DBAccessLog()

    def _logging_wrapper(*args: Any, **kwargs: Any) -> Any:
        # Mirrors how the `DjangoDbBlocker.unblock() method works.
        access_log.count += 1
        return blocker._real_ensure_connection(*args, **kwargs)  # noqa: SLF001

    blocker._save_active_wrapper()  # noqa: SLF001
    blocker._dj_db_wrapper.ensure_connection = _logging_wrapper  # noqa: SLF001
    try:
        yield access_log
    finally:
        blocker.restore()


@dataclasses.dataclass(kw_only=True, slots=True, frozen=True)
class AccessLogAdd:
    key: str
    value: Any


@dataclasses.dataclass(kw_only=True, slots=True, frozen=True)
class AccessLogGet:
    key: str
    value: Any


@dataclasses.dataclass(kw_only=True, slots=True, frozen=True)
class AccessLogDelete:
    key: str


AccessLog = list[AccessLogAdd | AccessLogGet | AccessLogDelete]


class LoggingSessionCache(UserDict):
    def __init__(self, _dict: dict[Any, Any], _log: AccessLog, /, **kwargs: Any) -> None:
        self.access_log = _log
        super().__init__(_dict, **kwargs)

    def __getitem__(self, key: str) -> Any:
        value = super().__getitem__(key)
        self.access_log.append(AccessLogGet(key=key, value=copy.deepcopy(value)))
        return value

    def __setitem__(self, key: str, value: Any) -> None:
        self.access_log.append(AccessLogAdd(key=key, value=copy.deepcopy(value)))
        return super().__setitem__(key, value)

    def __delitem__(self, key: str) -> None:
        self.access_log.append(AccessLogDelete(key=key))
        return super().__delitem__(key)


# NOTE: Must be named `SessionStore` so that "tests.helpers" can be used in the SESSION_ENGINE setting.
class SessionStore(CacheSessionStore):
    """SessionStore that logs all reads and writes to the session."""

    log: AccessLog = []

    def __init__(self, session_key: str | None = None) -> None:
        super().__init__(session_key)

    def __setattr__(self, name: str, value: Any) -> None:
        if name != "_session_cache":
            return super().__setattr__(name, value)

        value = LoggingSessionCache(value, self.log)
        return super().__setattr__(name, value)


def make_hook_context(*, source: str = "query { hello }", extensions: dict | None = None) -> LifecycleHookContext:
    return LifecycleHookContext(
        source=source,
        document=parse(source),
        variables={},
        operation_name=None,
        extensions=extensions or {},
        request=MockRequest(),  # type: ignore[arg-type]
        result=None,
    )


def make_operation_context() -> LifecycleHookContext:
    params = GraphQLHttpParams(document="query { hello }", variables={}, operation_name=None, extensions={})
    return create_lifecycle_hook_context(params=params, request=MockRequest())  # type: ignore[arg-type]


def worst_result(classifications: list[Classification]) -> str:
    return max((classification.result for classification in classifications), key=SEVERITY_ORDER.__getitem__)


# Old and new versions of a callable, one pair for each row of the signature change table
# in '.agents/docs/public-api.md'.
def signature_one_parameter(a: int) -> None: ...


def signature_one_optional_parameter(a: int = 1) -> None: ...


def signature_two_parameters(a: int, b: int) -> None: ...


def signature_new_keyword_only_with_default(a: int, *, b: int = 1) -> None: ...


def signature_new_positional_with_default_at_end(a: int, b: int = 1) -> None: ...


def signature_new_positional_before_others(b: int = 1, a: int = 1) -> None: ...


def signature_new_required(a: int, b: int) -> None: ...


def signature_no_parameters() -> None: ...


def signature_renamed(b: int) -> None: ...


def signature_positional_only(a: int, /) -> None: ...


def signature_renamed_positional_only(b: int, /) -> None: ...


def signature_reordered(b: int, a: int) -> None: ...


def signature_keyword_only(*, a: int) -> None: ...


def signature_changed_default(a: int = 2) -> None: ...


def signature_new_args(a: int, *args: int) -> None: ...


def signature_new_kwargs(a: int, **kwargs: int) -> None: ...


def signature_wider_type(a: int | str) -> None: ...


def signature_wider_return(a: int) -> int | None: ...


class ClassKeywordsOld(TypedDict):
    a: NotRequired[int]


class ClassKeywordsNew(TypedDict):
    a: NotRequired[int]
    b: NotRequired[int]


class ClassKeywordsEmpty(TypedDict): ...
