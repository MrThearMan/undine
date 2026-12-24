from __future__ import annotations

from unittest.mock import patch

import pytest
from graphql import GraphQLEnumType, GraphQLEnumValue, GraphQLString, TypeInfo, parse
from graphql.type.definition import GraphQLList

from example_project.app.models import Task
from undine import Entrypoint, Field, QueryType, RootType, create_schema
from undine.settings import example_schema
from undine.typing import DjangoRequestProtocol
from undine.validation.document import UndineValidationContext


@pytest.mark.django_db
def test_did_you_mean__auto_disabled_when_schema_uses_visibility(graphql, undine_settings) -> None:
    undine_settings.ALLOW_DID_YOU_MEAN_SUGGESTIONS = True

    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    response = graphql("query { taks { pk } }")

    assert response.errors == [
        {
            "message": "Cannot query field 'taks' on type 'Query'.",
            "extensions": {"status_code": 400},
        },
    ]


def test_undine_validation_context__variable_as_ast__none_value(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    document = parse("query { testing }")
    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables={"myVar": None},
        request=None,
        type_info=type_info,
        on_error=lambda _: None,
    )

    result = context.variable_as_ast("myVar", GraphQLString)
    assert result is None


def test_undine_validation_context__variable_as_ast__orderset_enum_string(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    document = parse("query { testing }")
    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    # Create a GraphQLEnumType that looks like an OrderSet (has the extensions key)
    fake_orderset_class = type("FakeOrderSet", (), {})
    enum_type = GraphQLEnumType(
        name="FakeOrder",
        values={
            "NAME_ASC": GraphQLEnumValue(value="name_asc"),
            "NAME_DESC": GraphQLEnumValue(value="name_desc"),
        },
        extensions={undine_settings.ORDERSET_EXTENSIONS_KEY: fake_orderset_class},
    )

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables={"order": "NAME_ASC"},
        request=None,
        type_info=type_info,
        on_error=lambda _: None,
    )

    result = context.variable_as_ast("order", enum_type)
    # Should convert "NAME_ASC" -> "name_asc" and return ast node
    assert result is not None


def test_undine_validation_context__variable_as_ast__orderset_enum_list(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    document = parse("query { testing }")
    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    fake_orderset_class = type("FakeOrderSet", (), {})
    enum_type = GraphQLEnumType(
        name="FakeOrder",
        values={
            "NAME_ASC": GraphQLEnumValue(value="name_asc"),
            "NAME_DESC": GraphQLEnumValue(value="name_desc"),
        },
        extensions={undine_settings.ORDERSET_EXTENSIONS_KEY: fake_orderset_class},
    )

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables={"order": ["NAME_ASC", "NAME_DESC"]},
        request=None,
        type_info=type_info,
        on_error=lambda _: None,
    )

    result = context.variable_as_ast("order", GraphQLList(enum_type))
    # Should return some ast node for the list
    assert result is not None


def test_undine_validation_context__variable_as_ast__orderset_enum_non_string_value(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    document = parse("query { testing }")
    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    fake_orderset_class = type("FakeOrderSet", (), {})
    enum_type = GraphQLEnumType(
        name="FakeOrder",
        values={
            "NAME_ASC": GraphQLEnumValue(value="name_asc"),
        },
        extensions={undine_settings.ORDERSET_EXTENSIONS_KEY: fake_orderset_class},
    )

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables={"order": 123},  # Not a string or list of strings
        request=None,
        type_info=type_info,
        on_error=lambda _: None,
    )

    result = context.variable_as_ast("order", enum_type)
    assert result is None


def test_undine_validation_context__variable_as_ast__orderset_enum_key_not_found(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    document = parse("query { testing }")
    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    fake_orderset_class = type("FakeOrderSet", (), {})
    enum_type = GraphQLEnumType(
        name="FakeOrder",
        values={
            "NAME_ASC": GraphQLEnumValue(value="name_asc"),
        },
        extensions={undine_settings.ORDERSET_EXTENSIONS_KEY: fake_orderset_class},
    )

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables={"order": "INVALID_KEY"},
        request=None,
        type_info=type_info,
        on_error=lambda _: None,
    )

    result = context.variable_as_ast("order", enum_type)
    assert result is None


def test_undine_validation_context__variable_as_ast__ast_from_value_exception(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    document = parse("query { testing }")
    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables={"myVar": "some_value"},
        request=None,
        type_info=type_info,
        on_error=lambda _: None,
    )

    with patch("undine.validation.document.ast_from_value", side_effect=ValueError("ast error")):
        result = context.variable_as_ast("myVar", GraphQLString)

    assert result is None
