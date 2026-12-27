from __future__ import annotations

from inspect import cleandoc

import pytest
from graphql import DirectiveLocation, GraphQLField, GraphQLNonNull, GraphQLString, Undefined

from example_project.app.models import Project, Task
from undine import (
    Directive,
    DirectiveArgument,
    Entrypoint,
    Field,
    Filter,
    FilterSet,
    InterfaceType,
    Order,
    OrderSet,
    QueryType,
    RootType,
)
from undine.directives import ComplexityDirective
from undine.exceptions import DirectiveLocationError
from undine.query.interface_type import InterfaceField, get_with_inherited_interfaces


def test_interface_type__definition(undine_settings) -> None:
    undine_settings.ENABLE_CLASS_ATTRIBUTE_DOCSTRINGS = True

    class Named(InterfaceType):
        """Description."""

        name = InterfaceField(GraphQLNonNull(GraphQLString))
        """Field description."""

    assert Named.__field_map__ == {"name": Named.name}
    assert Named.__schema_name__ == "Named"
    assert Named.__interfaces__ == []
    assert Named.__directives__ == []
    assert Named.__extensions__ == {"undine_interface": Named}
    assert Named.__attribute_docstrings__ == {"name": "Field description."}


def test_interface_type__str() -> None:
    class Named(InterfaceType):
        """Interface description."""

        name = InterfaceField(GraphQLNonNull(GraphQLString), description="Field description.")

    assert str(Named) == cleandoc(
        '''
        """Interface description."""
        interface Named {
          """Field description."""
          name: String!
        }
        '''
    )


def test_interface_type__definition__schema_name() -> None:
    class Named(InterfaceType, schema_name="NamedType"):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__schema_name__ == "NamedType"

    assert str(Named) == cleandoc(
        """
        interface NamedType {
          name: String!
        }
        """
    )


def test_interface_type__definition__interfaces() -> None:
    class Described(InterfaceType):
        description = InterfaceField(GraphQLNonNull(GraphQLString))

    class Named(InterfaceType, interfaces=[Described]):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__interfaces__ == [Described]
    assert Described.__implementations__ == [Named]

    assert Named.__concrete_implementations__() == []
    assert Described.__concrete_implementations__() == []

    assert str(Named) == cleandoc(
        """
        interface Named implements Described {
          description: String!
          name: String!
        }
        """
    )


def test_interface_type__definition__directives() -> None:
    class ValueDirective(Directive, locations=[DirectiveLocation.INTERFACE], schema_name="value"):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

    directives: list[Directive] = [ValueDirective(value="foo")]

    class Named(InterfaceType, directives=directives):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__directives__ == directives

    assert str(Named) == cleandoc(
        """
        interface Named @value(value: "foo") {
          name: String!
        }
        """
    )


def test_interface_type__definition__directives__not_applicable() -> None:
    class ValueDirective(Directive, locations=[DirectiveLocation.ENUM], schema_name="value"):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

    directives: list[Directive] = [ValueDirective(value="foo")]

    with pytest.raises(DirectiveLocationError):

        class Named(InterfaceType, directives=directives):
            name = InterfaceField(GraphQLNonNull(GraphQLString))


def test_interface_type__definition__directives__decorator() -> None:
    class ValueDirective(Directive, locations=[DirectiveLocation.INTERFACE], schema_name="value"):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

    @ValueDirective(value="foo")
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__directives__ == [ValueDirective(value="foo")]

    assert str(Named) == cleandoc(
        """
        interface Named @value(value: "foo") {
          name: String!
        }
        """
    )


def test_interface_type__definition__extensions() -> None:
    class Named(InterfaceType, extensions={"foo": "bar"}):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__extensions__ == {"undine_interface": Named, "foo": "bar"}


def test_interface_type__interface_field() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.name.ref == GraphQLNonNull(GraphQLString)
    assert Named.name.description is None
    assert Named.name.deprecation_reason is None
    assert Named.name.schema_name == "name"
    assert Named.name.directives == []
    assert Named.name.extensions == {"undine_interface_field": Named.name}


def test_interface_type__interface_field__str() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert str(Named.name) == "name: String!"


def test_interface_type__interface_field__repr() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert (
        repr(Named.name)
        == "<undine.query.interface_type.InterfaceField(ref=<GraphQLNonNull <GraphQLScalarType 'String'>>)>"
    )


def test_interface_type__interface_field__description() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), description="Description.")

    assert Named.name.description == "Description."


def test_interface_type__interface_field__description__attribute(undine_settings) -> None:
    undine_settings.ENABLE_CLASS_ATTRIBUTE_DOCSTRINGS = True

    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))
        """Description."""

    assert Named.name.description == "Description."


def test_interface_type__interface_field__deprecation_reason() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), deprecation_reason="Deprecated field.")

    assert Named.name.deprecation_reason == "Deprecated field."


def test_interface_type__interface_field__schema_name() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), schema_name="val")

    assert Named.name.schema_name == "val"

    assert str(Named.name) == "val: String!"


def test_interface_type__interface_field__directives() -> None:
    class ValueDirective(Directive, locations=[DirectiveLocation.FIELD_DEFINITION], schema_name="value"):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), directives=[ValueDirective(value="foo")])

    assert Named.name.directives == [ValueDirective(value="foo")]

    assert str(Named.name) == 'name: String! @value(value: "foo")'


def test_interface_type__interface_field__directives__not_applicable() -> None:
    class ValueDirective(Directive, locations=[DirectiveLocation.ENUM], schema_name="value"):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

    directives: list[Directive] = [ValueDirective(value="foo")]

    with pytest.raises(DirectiveLocationError):

        class Named(InterfaceType):
            name = InterfaceField(GraphQLNonNull(GraphQLString), directives=directives)


def test_interface_type__interface_field__directives__matmul() -> None:
    class ValueDirective(Directive, locations=[DirectiveLocation.FIELD_DEFINITION], schema_name="value"):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString)) @ ValueDirective(value="foo")

    assert Named.name.directives == [ValueDirective(value="foo")]

    assert str(Named.name) == 'name: String! @value(value: "foo")'


def test_interface_type__interface_field__extensions() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), extensions={"foo": "bar"})

    assert Named.name.extensions == {"foo": "bar", "undine_interface_field": Named.name}

    graphql_field = Named.name.as_graphql_field()
    assert graphql_field.extensions == {"foo": "bar", "undine_interface_field": Named.name}


def test_interface_type__interface_field__as_graphql_field() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    field = Named.name.as_graphql_field()

    assert isinstance(field, GraphQLField)
    assert field.type == GraphQLNonNull(GraphQLString)
    assert field.args == {}
    assert field.resolve is None
    assert field.description is None
    assert field.deprecation_reason is None
    assert field.extensions == {"undine_interface_field": Named.name}


def test_interface_type__interface_field__as_undine_field() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    field = Named.name.as_undine_field()

    assert isinstance(field, Field)
    assert field.ref == Named.name
    assert field.description is Undefined
    assert field.deprecation_reason is None
    assert field.field_name == "name"
    assert field.schema_name == "name"
    assert field.directives == []
    assert field.extensions == {"undine_field": field, "undine_interface_field": Named.name}


def test_interface_type__add_to_query_type() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    class TaskType(QueryType[Task], auto=False, interfaces=[Named]): ...

    assert TaskType.__interfaces__ == [Named]
    assert list(TaskType.__field_map__) == ["name"]


def test_interface_type__add_to_query_type__decorator() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    assert TaskType.__interfaces__ == [Named]
    assert list(TaskType.__field_map__) == ["name"]


def test_interface_type__contains() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert "name" in Named
    assert "nonexistent" not in Named


def test_interface_type__interface_inherits_interface() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class ExtendedNamed(InterfaceType): ...

    assert ExtendedNamed.__interfaces__ == [Named]
    assert "name" in ExtendedNamed.__field_map__


def test_interface_type__interface_inherits_interface__existing_field() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    class ExtendedNamed(InterfaceType, interfaces=[Named]):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert "name" in ExtendedNamed.__field_map__


def test_interface_field__complexity() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString), complexity=5)

    assert any(isinstance(d, ComplexityDirective) for d in Named.name.directives)


def test_interface_field__visible__no_args() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @name.visible()
        def name_visible(self, request) -> bool:
            return False

    assert Named.name.visible_func is not None


def test_interface_type__get_with_inherited_interfaces__already_added() -> None:
    class A(InterfaceType): ...

    class B(InterfaceType, interfaces=[A]): ...

    result = get_with_inherited_interfaces([A, B])
    assert A in result
    assert B in result


def test_interface_type__get_with_inherited_interfaces__duplicate_in_list() -> None:
    class A(InterfaceType): ...

    result = get_with_inherited_interfaces([A, A])
    assert result.count(A) == 1


def test_interface__filterset() -> None:
    class NamedFilterSet(FilterSet[Task, Project], auto=False):
        name = Filter("name")

    class Named(InterfaceType, filterset=NamedFilterSet):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__filterset__ == NamedFilterSet

    class TaskType(QueryType[Task], auto=False, interfaces=[Named]):
        name = Field()

    class ProjectType(QueryType[Project], auto=False, interfaces=[Named]):
        name = Field()

    class Query(RootType):
        named = Entrypoint(Named, many=True)

    args = Query.named.get_field_arguments()
    assert list(args) == ["filter"]


def test_interface__filterset__decorator() -> None:
    class NamedFilterSet(FilterSet[Task, Project], auto=False):
        name = Filter("name")

    @NamedFilterSet
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__filterset__ == NamedFilterSet


def test_interface__orderset() -> None:
    class NamedOrderSet(OrderSet[Task, Project], auto=False):
        name = Order("name")

    class Named(InterfaceType, orderset=NamedOrderSet):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__orderset__ == NamedOrderSet

    class TaskType(QueryType[Task], auto=False, interfaces=[Named]):
        name = Field()

    class ProjectType(QueryType[Project], auto=False, interfaces=[Named]):
        name = Field()

    class Query(RootType):
        named = Entrypoint(Named, many=True)

    args = Query.named.get_field_arguments()
    assert list(args) == ["orderBy"]


def test_interface__orderset__decorator() -> None:
    class NamedOrderSet(OrderSet[Task, Project], auto=False):
        name = Order("name")

    @NamedOrderSet
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    assert Named.__orderset__ == NamedOrderSet
