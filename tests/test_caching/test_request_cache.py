from __future__ import annotations

import pytest
from graphql import GraphQLInterfaceType, GraphQLNonNull, GraphQLString, parse

from example_project.app.models import Project, Task
from undine import Entrypoint, Field, InterfaceField, InterfaceType, QueryType, RootType, UnionType, create_schema
from undine.caching.request_cache import CacheControlResults, RequestCacheCalculator
from undine.gql.document import get_fragment_definitions, get_operation_definition
from undine.typing import DjangoRequestProtocol


def make_calculator(source: str) -> RequestCacheCalculator:
    doc = parse(source)
    operation = get_operation_definition(doc, None)
    fragments = get_fragment_definitions(doc)
    return RequestCacheCalculator(operation, fragments)


@pytest.mark.django_db
def test_request_cache_calculator__no_cache_time(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType)

    undine_settings.SCHEMA = create_schema(query=Query)

    calc = make_calculator("query($pk: BigInt!) { task(pk: $pk) { name } }")
    result = calc.run()
    assert result.cache_time == 0


@pytest.mark.django_db
def test_request_cache_calculator__inline_fragment_no_type_condition(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { task(pk: $pk) { ... { name } } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__inline_fragment_with_type_condition(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { task(pk: $pk) { ... on TaskType { name } } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__fragment_spread(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "fragment TaskFields on TaskType { name } query($pk: BigInt!) { task(pk: $pk) { ...TaskFields } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__fragment_spread_already_visited(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)
        project = Entrypoint(ProjectType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = (
        "fragment Common on TaskType { name } "
        "query($t: Int! $p: BigInt!) { task(pk: $t) { ...Common } project(pk: $p) { ...Common } }"
    )
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__fragment_spread_undefined(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Pass empty fragments dict so "Missing" won't be found
    source = "query($pk: BigInt!) { task(pk: $pk) { ...Missing } }"
    doc = parse(source)
    operation = get_operation_definition(doc, None)
    calc = RequestCacheCalculator(operation, {})
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__object_type_with_cache_time(undine_settings) -> None:
    class ProjectType(QueryType[Project], auto=False, cache_time=5):
        name = Field()

    class TaskType(QueryType[Task], auto=False):
        project = Field()  # no cache_time on field, but ProjectType has cache_time=5

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { task(pk: $pk) { project { name } } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 5


@pytest.mark.django_db
def test_request_cache_calculator__object_type_without_cache_time(undine_settings) -> None:
    class ProjectType(QueryType[Project], auto=False):  # no cache_time
        name = Field()

    class TaskType(QueryType[Task], auto=False):
        project = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { task(pk: $pk) { project { name } } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__interface_field_with_cache_time(undine_settings) -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), cache_time=5)

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    class Query(RootType):
        named = Entrypoint(Named, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { named(pk: $pk) { name } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 5


@pytest.mark.django_db
def test_request_cache_calculator__interface_field_without_cache_time(undine_settings) -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    class Query(RootType):
        named = Entrypoint(Named, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { named(pk: $pk) { name } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__typename(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { task(pk: $pk) { __typename } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 10


@pytest.mark.django_db
def test_request_cache_calculator__field_visibility_marks_cache_per_user(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field(cache_time=5)

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { task(pk: $pk) { name } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 5
    assert result.cache_per_user is True


@pytest.mark.django_db
def test_request_cache_calculator__interface_field_visibility_marks_cache_per_user(undine_settings) -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), cache_time=5)

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    class Query(RootType):
        named = Entrypoint(Named, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query($pk: BigInt!) { named(pk: $pk) { name } }"
    calc = make_calculator(source)
    result = calc.run()
    assert result.cache_time == 5
    assert result.cache_per_user is True


@pytest.mark.django_db
def test_request_cache_calculator__interface_type_without_undine_registration(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query { task(pk: 1) { name } }"
    calc = make_calculator(source)
    calc.cache_time = 10

    plain_interface = GraphQLInterfaceType(name="Plain", fields={})
    calc.parse_cache_time_from_type(plain_interface)

    assert calc.cache_time == 10
    assert calc.cache_per_user is False


@pytest.mark.django_db
def test_request_cache_calculator__interface_type_with_cache_time_from_field(undine_settings) -> None:
    class Named(InterfaceType, cache_time=5):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query { task(pk: 1) { name } }"
    calc = make_calculator(source)
    calc.cache_time = 10

    named_type = undine_settings.SCHEMA.get_type("Named")
    calc.parse_cache_time_from_type(named_type)

    assert calc.cache_time == 5


@pytest.mark.django_db
def test_request_cache_calculator__interface_type_with_visibility_marks_cache_per_user(undine_settings) -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    class Query(RootType):
        task = Entrypoint(TaskType, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query { task(pk: 1) { name } }"
    calc = make_calculator(source)
    calc.cache_time = 10

    named_type = undine_settings.SCHEMA.get_type("Named")
    calc.parse_cache_time_from_type(named_type)

    assert calc.cache_per_user is True


@pytest.mark.django_db
def test_request_cache_calculator__union_type_with_cache_time_from_field(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType], cache_time=5): ...

    class Query(RootType):
        thing = Entrypoint(Commentable, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query { task(pk: 1) { name } }"
    calc = make_calculator(source)
    calc.cache_time = 10

    union_type = undine_settings.SCHEMA.get_type("Commentable")
    calc.parse_cache_time_from_type(union_type)

    assert calc.cache_time == 5


@pytest.mark.django_db
def test_request_cache_calculator__union_type_with_visibility_marks_cache_per_user(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]):
        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        thing = Entrypoint(Commentable, cache_time=10)

    undine_settings.SCHEMA = create_schema(query=Query)

    source = "query { task(pk: 1) { name } }"
    calc = make_calculator(source)
    calc.cache_time = 10

    union_type = undine_settings.SCHEMA.get_type("Commentable")
    calc.parse_cache_time_from_type(union_type)

    assert calc.cache_per_user is True


def test_cache_control_results__with_time_and_private() -> None:
    result = CacheControlResults(cache_time=60, cache_per_user=True)
    assert result.to_cache_control_header() == "max-age=60, private"


def test_cache_control_results__time_only() -> None:
    result = CacheControlResults(cache_time=120, cache_per_user=False)
    assert result.to_cache_control_header() == "max-age=120"


def test_cache_control_results__empty() -> None:
    result = CacheControlResults(cache_time=0, cache_per_user=False)
    assert result.to_cache_control_header() == ""
