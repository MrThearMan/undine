from __future__ import annotations

from graphql import GraphQLNonNull, GraphQLString

from example_project.app.models import Project, Task
from undine import Field, InterfaceField, InterfaceType, QueryType, UnionType
from undine.converters import convert_to_field_complexity
from undine.db.meta import get_model_field
from undine.federation import FederationField, FederationType, KeyDirective
from undine.scalars import GraphQLBigInt


def test_convert_to_field_complexity__field() -> None:
    field = get_model_field(model=Task, lookup="name")

    class TaskType(QueryType[Task]):
        name = Field(field)

    result = convert_to_field_complexity(field, caller=TaskType.name)
    assert result == 0


def test_convert_to_field_complexity__field__relation() -> None:
    field = get_model_field(model=Task, lookup="request")

    class TaskType(QueryType[Task]):
        request = Field(field)

    result = convert_to_field_complexity(field, caller=TaskType.request)
    assert result == 1


def test_convert_to_field_complexity__query_type() -> None:
    class ProjectType(QueryType[Project]): ...

    class TaskType(QueryType[Task]):
        project = Field(ProjectType)

    result = convert_to_field_complexity(ProjectType, caller=TaskType.project)
    assert result == 1


def test_convert_to_field_complexity__federation_type() -> None:
    @KeyDirective(fields="id", resolvable=False)
    class UserStub(FederationType, schema_name="User"):
        id = FederationField(int)

    class TaskType(QueryType[Task]):
        assigned_to = Field(UserStub)

        @assigned_to.resolve
        def resolve_assigned_to(root, info):
            return {"id": 1}

    result = convert_to_field_complexity(UserStub, caller=TaskType.assigned_to)
    assert result == 0


def test_convert_to_field_complexity__interface_field() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class TaskType(QueryType[Task]):
        name = Field()

    result = convert_to_field_complexity(Named.name, caller=TaskType.name)
    assert result == 0


def test_convert_to_field_complexity__interface_field__related() -> None:
    class InProject(InterfaceType):
        project = InterfaceField(GraphQLBigInt)

    @InProject
    class TaskType(QueryType[Task]):
        project = Field()

    result = convert_to_field_complexity(InProject.project, caller=TaskType.project)
    assert result == 1


def test_convert_to_field_complexity__union_type() -> None:
    class TaskType(QueryType[Task]):
        project = Field()

    class ProjectType(QueryType[Project]):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]): ...

    field = Field(Commentable)

    result = convert_to_field_complexity(field.ref, caller=field)

    assert result == 1


def test_convert_to_field_complexity__interface_type() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class TaskType(QueryType[Task]):
        project = Field()

    @Named
    class ProjectType(QueryType[Project]):
        name = Field()

    field = Field(Named)

    result = convert_to_field_complexity(field.ref, caller=field)

    assert result == 1
