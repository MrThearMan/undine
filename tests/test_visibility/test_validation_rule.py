from __future__ import annotations

import pytest
from django.db.models import Value
from graphql import (
    DirectiveLocation,
    GraphQLEnumType,
    GraphQLEnumValue,
    GraphQLInputField,
    GraphQLInputObjectType,
    GraphQLNonNull,
    GraphQLString,
)

from example_project.app.models import Comment, Person, Project, Task, TaskObjective, TaskTypeChoices
from tests.factories import TaskFactory
from undine import (
    Calculation,
    CalculationArgument,
    Directive,
    DirectiveArgument,
    Entrypoint,
    Field,
    Filter,
    FilterSet,
    Input,
    InterfaceField,
    InterfaceType,
    MutationType,
    Order,
    OrderSet,
    QueryType,
    RootType,
    UnionType,
    create_schema,
)
from undine.federation import ExternalDirective, FederationField, FederationType, KeyDirective, create_federation_schema
from undine.query.pagination import OffsetPagination
from undine.relay import Connection, Node, to_global_id
from undine.typing import DjangoExpression, DjangoRequestProtocol, GQLInfo


@pytest.mark.parametrize("is_visible", [True, False])
def test_validation_rules__visibility_rule__entrypoint(graphql, undine_settings, is_visible) -> None:

    class Query(RootType):
        @Entrypoint
        def example(self) -> str:
            return "foo"

        @example.visible
        def example_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

        @Entrypoint
        def filler(self) -> str:
            return "filler"

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            example
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'example' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'tasks' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__field(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'name' on type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__field__multiple(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()
        type = Field()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

        @type.visible  # noqa: A003
        def type_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name
                type
            }
        }
    """

    response = graphql(query)

    assert response.has_errors is True
    assert response.errors == [
        {
            "message": "Cannot query field 'name' on type 'TaskType'.",
            "extensions": {"status_code": 400},
        }
    ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__field__related(graphql, undine_settings, is_visible) -> None:

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        project = Field(ProjectType)

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                project {
                    name
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'project' on type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__field__connection(graphql, undine_settings, is_visible) -> None:

    class PersonType(QueryType[Person], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        assignees = Field(Connection(PersonType))

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                assignees {
                    edges {
                        node {
                            name
                        }
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'assignees' on type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__field__connection__union(
    graphql, undine_settings, is_visible
) -> None:

    class CommentType(QueryType[Comment], auto=False):
        contents = Field()

    class PersonType(QueryType[Person], auto=False):
        name = Field()

    class Commentable(UnionType[CommentType, PersonType]):
        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        commentable = Field(Connection(Commentable), field_name="related_tasks")

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                commentable {
                    edges {
                        node {
                            ... on CommentType {
                                contents
                            }
                        }
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'commentable' on type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__field__connection__interface(
    graphql, undine_settings, is_visible
) -> None:

    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False): ...

    class ProjectType(QueryType[Project], auto=False):
        pk = Field()
        named = Field(Connection(Named), field_name="tasks")

    class Query(RootType):
        projects = Entrypoint(ProjectType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            projects {
                named {
                    edges {
                        node {
                            name
                        }
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'named' on type 'ProjectType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__connection(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(Connection(TaskType))

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                edges {
                    node {
                        name
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'tasks' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__calculation_argument(graphql, undine_settings, is_visible) -> None:

    class Calc(Calculation[int]):
        value = CalculationArgument(int)

        def __call__(self, info: GQLInfo) -> DjangoExpression:
            return Value(self.value)

        @value.visible
        def value_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        custom = Field(Calc)

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                custom(value: 1)
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'value' on field 'TaskType.custom'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {name: "Test Task", type: STORY}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'createTask' on type 'Mutation'.",
                "extensions": {"status_code": 400},
            },
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__input(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {name: "Test Task", type: STORY}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Field 'name' is not defined by type 'TaskCreateMutation'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__input__nested(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskObjectiveInput(MutationType[TaskObjective], kind="related", auto=False):
        details = Input()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class ProjectInput(MutationType[Project], kind="related", auto=False):
        name = Input()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()
        project = Input(ProjectInput)
        objective = Input(TaskObjectiveInput)

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(
              input: {
                  name: "Test Task"
                  type: STORY
                  project: { name: "Test Project" }
                  objective: { details: "Some objective" }
              }
            ) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Field 'objective' is not defined by type 'TaskCreateMutation'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__input__as_variable(graphql, undine_settings):

    class TaskType(QueryType[Task]): ...

    class TaskCreateMutation(MutationType[Task]): ...

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        bulk_create_task = Entrypoint(TaskCreateMutation, many=True)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    data = {
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
    }
    # Unusual use of variables, but should still work.
    query = """
        mutation($input: TaskCreateMutation!) {
            bulkCreateTask(input: [$input]) {
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "bulkCreateTask": [
            {
                "name": "Test Task",
            },
        ],
    }


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__related(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class ProjectInput(MutationType[Project], kind="related", auto=False):
        name = Input()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()
        project = Input(ProjectInput)

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {name: "Test Task", type: STORY, project: {name: "Test Project"}}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Field 'project' is not defined by type 'TaskCreateMutation'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__query_type(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {name: "Test Task", type: STORY}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'createTask' on type 'Mutation'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__filterset(graphql, undine_settings, is_visible) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {name: "foo"}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'filter' on field 'Query.tasks'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__filterset__offset_pagination(graphql, undine_settings, is_visible) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(OffsetPagination(TaskType))

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {name: "foo"}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'filter' on field 'Query.tasks'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__filterset__filter(graphql, undine_settings, is_visible) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {name: "foo"}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Field 'name' is not defined by type 'TaskFilterSet'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__filterset__filter__multiple(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        done = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

        @done.visible
        def done_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {name: "foo", done: true}) {
                name
            }
        }
    """

    response = graphql(query)

    assert response.has_errors is True
    assert response.errors == [
        {
            "message": "Field 'name' is not defined by type 'TaskFilterSet'.",
            "extensions": {"status_code": 400},
        }
    ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__filterset__filter__variable(graphql, undine_settings, is_visible) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($filter: TaskFilterSet!) {
            tasks(filter: $filter) {
                name
            }
        }
    """

    response = graphql(query, variables={"filter": {"name": "foo"}})

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Field 'name' is not defined by type 'TaskFilterSet'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset(graphql, undine_settings, is_visible) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(orderBy: [nameAsc]) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'orderBy' on field 'Query.tasks'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset__offset_pagination(graphql, undine_settings, is_visible) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(OffsetPagination(TaskType))

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(orderBy: [nameAsc]) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'orderBy' on field 'Query.tasks'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset__order(graphql, undine_settings, is_visible) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        filler = Order("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(orderBy: [nameAsc]) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Value 'nameAsc' does not exist in 'TaskOrderSet' enum.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset__order__multiple(graphql, undine_settings) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        done = Order()
        filler = Order("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

        @done.visible
        def done_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(orderBy: [nameAsc, doneDesc]) {
                name
            }
        }
    """

    response = graphql(query)

    assert response.has_errors is True
    assert response.errors == [
        {
            "message": "Value 'doneDesc' does not exist in 'TaskOrderSet' enum.",
            "extensions": {"status_code": 400},
        },
        {
            "message": "Value 'nameAsc' does not exist in 'TaskOrderSet' enum.",
            "extensions": {"status_code": 400},
        },
    ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.parametrize("ordering", ["nameAsc", ["nameAsc"]], ids=["single", "list"])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset__order__variable(
    graphql, undine_settings, is_visible, ordering
) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        filler = Order("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    TaskFactory.create(name="A")
    TaskFactory.create(name="B")

    query = """
        query($orderBy: [TaskOrderSet!]) {
            tasks(orderBy: $orderBy) {
                name
            }
        }
    """

    response = graphql(query, variables={"orderBy": ordering})

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Value 'nameAsc' does not exist in 'TaskOrderSet' enum.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset__order__variable__partial(
    graphql, undine_settings, is_visible
) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        filler = Order("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    TaskFactory.create(name="A")
    TaskFactory.create(name="B")

    query = """
        query($orderBy: TaskOrderSet!) {
            tasks(orderBy: [$orderBy]) {
                name
            }
        }
    """

    response = graphql(query, variables={"orderBy": "nameAsc"})

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Value 'nameAsc' does not exist in 'TaskOrderSet' enum.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface(graphql, undine_settings, is_visible) -> None:

    class Named(InterfaceType, auto=False):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False):
        type = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Named, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            named {
                name
                ... on TaskType {
                    type
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'named' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__field(graphql, undine_settings, is_visible) -> None:

    class Named(InterfaceType, auto=False):
        pk = InterfaceField(GraphQLNonNull(GraphQLString))
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False):
        type = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Named, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            named {
                name
                ... on TaskType {
                    type
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'name' on type 'Named'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__field__shadowed_by_query_type(graphql, undine_settings) -> None:

    class Named(InterfaceType, auto=False):
        pk = InterfaceField(GraphQLNonNull(GraphQLString))
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

    @Named
    class TaskType(QueryType[Task], auto=False):
        name = Field()
        type = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Named, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    task_type_query = """
        query {
            tasks {
                name
                type
            }
        }
    """

    response = graphql(task_type_query)
    assert response.has_errors is False, response.errors

    interface_query = """
        query {
            named {
                name
            }
        }
    """

    response = graphql(interface_query)
    assert response.errors == [
        {
            "message": "Cannot query field 'name' on type 'Named'.",
            "extensions": {"status_code": 400},
        }
    ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__connection(graphql, undine_settings, is_visible) -> None:

    class Named(InterfaceType, auto=False):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False):
        type = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Connection(Named))

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            named {
                edges {
                    node {
                        name
                        ... on TaskType {
                            type
                        }
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'named' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__inline_fragment(graphql, undine_settings, is_visible) -> None:

    class Named(InterfaceType, auto=False):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False):
        type = Field()

    class Query(RootType):
        tasks = Entrypoint(Connection(Named))

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                edges {
                    node {
                        ... on Named {
                            name
                        }
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'tasks' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__fragment_definition(
    graphql, undine_settings, is_visible
) -> None:

    class Named(InterfaceType, auto=False):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False):
        type = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Named, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        fragment NamedData on Named {
            name
        }

        query {
            named {
                ...NamedData
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown type 'Named'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__implementation_hidden(
    graphql, undine_settings, is_visible
) -> None:

    class Named(InterfaceType, auto=False):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    @Named
    class TaskType(QueryType[Task], auto=False):
        type = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Named, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            named {
                ... on TaskType {
                    type
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__union(graphql, undine_settings, is_visible) -> None:

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]):
        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        commentable = Entrypoint(Commentable, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            commentable {
                __typename
                ... on TaskType {
                    name
                }
                ... on ProjectType {
                    name
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'commentable' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__union__connection(graphql, undine_settings, is_visible) -> None:

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]):
        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        commentable = Entrypoint(Connection(Commentable))

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            commentable {
                edges {
                    node {
                        __typename
                        ... on TaskType {
                            name
                        }
                        ... on ProjectType {
                            name
                        }
                    }
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'commentable' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__union__fragment_definition(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]):
        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        commentable = Entrypoint(Commentable, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        fragment CommentableData on Commentable {
            ... on TaskType {
                name
            }
        }

        query {
            commentable {
                ...CommentableData
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert {
            "message": "Unknown type 'Commentable'.",
            "extensions": {"status_code": 400},
        } in response.errors


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__union__member_hidden(graphql, undine_settings, is_visible) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]): ...

    class Query(RootType):
        commentable = Entrypoint(Commentable, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            commentable {
                ... on TaskType {
                    name
                }
                ... on ProjectType {
                    name
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__union__member_hidden__fragment_definition(
    graphql, undine_settings, is_visible
) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class ProjectType(QueryType[Project], auto=False):
        name = Field()

    class Commentable(UnionType[TaskType, ProjectType]): ...

    class Query(RootType):
        commentable = Entrypoint(Commentable, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        fragment TaskData on TaskType {
            name
        }

        query {
            commentable {
                ...TaskData
                ... on ProjectType {
                    name
                }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert {
            "message": "Unknown type 'TaskType'.",
            "extensions": {"status_code": 400},
        } in response.errors


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__directive(graphql, undine_settings, is_visible) -> None:

    class Version(Directive, locations=[DirectiveLocation.FIELD]):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name @Version(value: "1.0.0")
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown directive '@Version'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__directive__argument(graphql, undine_settings, is_visible) -> None:

    class Version(Directive, locations=[DirectiveLocation.FIELD]):
        value = DirectiveArgument(GraphQLNonNull(GraphQLString))

        @value.visible
        def value_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name @Version(value: "1.0.0")
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'value' on directive '@Version'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__directive__argument__enum(graphql, undine_settings, is_visible) -> None:
    channel_enum = GraphQLEnumType("Channel", {"STABLE": GraphQLEnumValue("stable")})

    class Release(Directive, locations=[DirectiveLocation.FIELD]):
        channel = DirectiveArgument(GraphQLNonNull(channel_enum))

        @channel.visible
        def channel_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name @Release(channel: STABLE)
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'channel' on directive '@Release'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__directive__argument__input_object(
    graphql,
    undine_settings,
    is_visible,
) -> None:
    version_input = GraphQLInputObjectType("VersionInput", {"value": GraphQLInputField(GraphQLNonNull(GraphQLString))})

    class Version(Directive, locations=[DirectiveLocation.FIELD]):
        value = DirectiveArgument(GraphQLNonNull(version_input))

        @value.visible
        def value_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name @Version(value: {value: "1.0.0"})
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'value' on directive '@Version'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_field__no_parent_type(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Inline fragment on unknown type → parent_type is None when entering 'name'
    query = """
        query {
            tasks {
                ... on NonExistentType {
                    name
                }
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_field__no_graphql_field(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Non-existent field → graphql_field is None
    query = """
        query {
            tasks {
                nonExistentField
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_argument__no_parent_type(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # @skip(if:) inside inline fragment on unknown type → parent_type is None when entering 'if' arg
    query = """
        query {
            tasks {
                ... on NonExistentType {
                    name @skip(if: true)
                }
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_argument__no_graphql_argument(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Unknown argument → graphql_argument is None
    query = """
        query {
            tasks(unknownArgument: "foo") {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_argument__variable_node__none(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Nullable variable not provided → variable_as_ast returns None
    query = """
        query($filter: TaskFilterSet) {
            tasks(filter: $filter) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__argument__hidden(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return False

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

        @create_task.visible
        def create_task_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {name: "Test", type: STORY}) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.errors == [
        {
            "message": "Cannot query field 'createTask' on type 'Mutation'.",
            "extensions": {"status_code": 400},
        }
    ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__calculation_argument__no_visible_func(graphql, undine_settings) -> None:

    class Calc(Calculation[int]):
        value = CalculationArgument(int)

        def __call__(self, info: GQLInfo) -> DjangoExpression:
            return Value(self.value)

    class TaskType(QueryType[Task], auto=False):
        custom = Field(Calc)

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # CalculationArgument without visible_func → returns None (line 137)
    query = """
        query {
            tasks {
                custom(value: 1)
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_argument__relay_arg(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(Connection(TaskType))

    undine_settings.SCHEMA = create_schema(query=Query)

    # Relay 'first' arg is a plain scalar arg → falls through to line 149
    query = """
        query {
            tasks(first: 5) {
                edges {
                    node {
                        name
                    }
                }
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_named_type__unknown_type(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Unknown type in fragment → get_type() returns None
    query = """
        fragment F on NonExistentType {
            name
        }

        query {
            tasks {
                ...F
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_directive__unknown_directive(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Unknown directive → get_directive() returns None
    query = """
        query {
            tasks {
                name @unknownDirective
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__enter_directive__builtin_directive(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                name @skip(if: false)
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_entrypoint__plain_return_type(graphql, undine_settings) -> None:

    class Query(RootType):
        @Entrypoint
        def example(self) -> str:
            return "foo"

        @example.visible
        def example_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            example
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_filters__field_node_none(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($differentName: String) {
            tasks(filter: {name: $differentName}) {
                name
            }
        }
    """
    response = graphql(query, variables={"differentName": "foo"})
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_filters__input_field_none(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {unknownField: "foo"}) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_filters__no_undine_filter(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {AND: ""}) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_orders__variable_not_enum(graphql, undine_settings) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        filler = Order("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($order: TaskOrderSet) {
            tasks(orderBy: [$order]) {
                name
            }
        }
    """
    graphql(query)


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_orders__enum_value_none(graphql, undine_settings) -> None:

    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        filler = Order("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(orderBy: [INVALID_ORDER_VALUE]) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_inputs__variable_none(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        bulk_create_task = Entrypoint(TaskCreateMutation, many=True)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation($input: TaskCreateMutation) {
            bulkCreateTask(input: [$input]) {
                name
            }
        }
    """
    graphql(query)


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_inputs__input_field_none(graphql, undine_settings) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {unknownField: "foo"}) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is True


@pytest.mark.django_db
def test_validation_rules__visibility_rule__flatten_filters__and_branch(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {AND: {name: "foo"}}) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__flatten_filters__variable_node(graphql, undine_settings) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($name: String) {
            tasks(filter: {name: $name}) {
                name
            }
        }
    """
    response = graphql(query, variables={"name": "foo"})
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__flatten_filters__variable_node__not_provided(
    graphql,
    undine_settings,
) -> None:

    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        filler = Filter("pk")

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    # Nullable variable not provided → iter_filters' inner variable_as_ast returns None,
    # exercising the "value_node is None" branch that yields nothing.
    query = """
        query($name: String) {
            tasks(filter: {name: $name}) {
                name
            }
        }
    """
    response = graphql(query)
    assert response.has_errors is False


@pytest.mark.django_db
def test_validation_rules__visibility_rule__handle_inputs__variable_node__provided(
    graphql,
    undine_settings,
) -> None:

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        bulk_create_task = Entrypoint(TaskCreateMutation, many=True)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    # `$input` provided as an ObjectValue → iter_inputs' variable resolves to an ObjectValueNode,
    # exercising the "item is ObjectValueNode" branch of the iter_inputs helper.
    query = """
        mutation($input: TaskCreateMutation!) {
            bulkCreateTask(input: [$input]) {
                name
            }
        }
    """
    response = graphql(query, variables={"input": {"name": "Foo", "type": "STORY"}})
    assert response.has_errors is False


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__federation_type(graphql, undine_settings, is_visible) -> None:

    @KeyDirective(fields="isbn")
    class BookExt(FederationType, schema_name="Book"):
        isbn = FederationField(str)

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task]):
        pk = Field()

    class Query(RootType):
        task = Entrypoint(TaskType)

    undine_settings.SCHEMA = create_federation_schema(query=Query)

    query = """
        query ($reps: [_Any!]!) {
            _entities(representations: $reps) { ... on Book { isbn } }
        }
    """
    variables = {"reps": [{"__typename": "Book", "isbn": "978"}]}

    response = graphql(query, variables=variables)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown type 'Book'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__federation_field(graphql, undine_settings, is_visible) -> None:

    @KeyDirective(fields="isbn")
    class BookExt(FederationType, schema_name="Book"):
        isbn = FederationField(str)
        title = FederationField(str) @ ExternalDirective()

        @title.visible
        def title_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskType(QueryType[Task]):
        pk = Field()

    class Query(RootType):
        task = Entrypoint(TaskType)

    undine_settings.SCHEMA = create_federation_schema(query=Query)

    query = """
        query ($reps: [_Any!]!) {
            _entities(representations: $reps) { ... on Book { title } }
        }
    """
    variables = {"reps": [{"__typename": "Book", "isbn": "978", "title": "hello"}]}

    response = graphql(query, variables=variables)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'title' on type 'Book'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__federation_field__federation_type_ref(
    graphql, undine_settings, is_visible
) -> None:

    @KeyDirective(fields="id", resolvable=False)
    class AuthorRef(FederationType, schema_name="Author"):
        id = FederationField(int)

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @KeyDirective(fields="isbn")
    class BookExt(FederationType, schema_name="Book"):
        isbn = FederationField(str)
        author = FederationField(AuthorRef)

        @author.resolve
        def resolve_author(self, info: GQLInfo) -> AuthorRef:
            return AuthorRef(id=1)

    class TaskType(QueryType[Task]):
        pk = Field()

    class Query(RootType):
        task = Entrypoint(TaskType)

    undine_settings.SCHEMA = create_federation_schema(query=Query)

    query = """
        query ($reps: [_Any!]!) {
            _entities(representations: $reps) { ... on Book { author { id } } }
        }
    """
    variables = {"reps": [{"__typename": "Book", "isbn": "978"}]}

    response = graphql(query, variables=variables)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'author' on type 'Book'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__federation_field__query_type_ref(
    graphql, undine_settings, is_visible
) -> None:

    class ProjectType(QueryType[Project]):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @KeyDirective(fields="isbn")
    class BookExt(FederationType, schema_name="Book"):
        isbn = FederationField(str)
        project = FederationField(ProjectType, many=False, nullable=True)

        @project.resolve
        def resolve_project(self, info: GQLInfo) -> Project | None:
            return None

    class TaskType(QueryType[Task]):
        pk = Field()

    class Query(RootType):
        task = Entrypoint(TaskType)

    undine_settings.SCHEMA = create_federation_schema(query=Query)

    query = """
        query ($reps: [_Any!]!) {
            _entities(representations: $reps) { ... on Book { project { pk } } }
        }
    """
    variables = {"reps": [{"__typename": "Book", "isbn": "978"}]}

    response = graphql(query, variables=variables)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'project' on type 'Book'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_type__cascade_all_fields_hidden(
    graphql, undine_settings, is_visible
) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()

        @pk.visible
        def pk_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                pk
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'tasks' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__filterset__cascade_all_filters_hidden(
    graphql, undine_settings, is_visible
) -> None:
    class TaskFilterSet(FilterSet[Task], auto=False):
        name = Filter()
        done = Filter()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

        @done.visible
        def done_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskFilterSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(filter: {name: "foo"}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'filter' on field 'Query.tasks'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__orderset__cascade_all_orders_hidden(
    graphql, undine_settings, is_visible
) -> None:
    class TaskOrderSet(OrderSet[Task], auto=False):
        name = Order()
        done = Order()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

        @done.visible
        def done_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @TaskOrderSet
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks(orderBy: [nameAsc]) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Unknown argument 'orderBy' on field 'Query.tasks'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__mutation_type__cascade_all_inputs_hidden(
    graphql, undine_settings, is_visible
) -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task], auto=False):
        name = Input()
        type = Input()

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

        @type.visible  # noqa: A003
        def type_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    query = """
        mutation {
            createTask(input: {name: "Test Task", type: STORY}) {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'createTask' on type 'Mutation'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__interface__cascade_all_fields_hidden(
    graphql, undine_settings, is_visible
) -> None:
    class Named(InterfaceType, auto=False):
        name = InterfaceField(GraphQLNonNull(GraphQLString))
        pk = InterfaceField(GraphQLNonNull(GraphQLString))

        @name.visible
        def name_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

        @pk.visible
        def pk_visible(self, request: DjangoRequestProtocol) -> bool:
            return is_visible

    @Named
    class TaskType(QueryType[Task], auto=False):
        done = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        named = Entrypoint(Named, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            named {
                name
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'named' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__union__cascade_all_members_hidden(
    graphql, undine_settings, is_visible
) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class ProjectType(QueryType[Project], auto=False):
        pk = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class TaskOrProject(UnionType[TaskType, ProjectType]): ...

    class Query(RootType):
        combined = Entrypoint(TaskOrProject, many=True)
        filler = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            combined {
                ... on TaskType { pk }
                ... on ProjectType { pk }
            }
        }
    """

    response = graphql(query)

    if is_visible:
        assert response.has_errors is False, response.errors

    else:
        assert response.errors == [
            {
                "message": "Cannot query field 'combined' on type 'Query'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__query_root__all_entrypoints_hidden(graphql, undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False):
        pk = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)
        projects = Entrypoint(TaskType, many=True)

        @tasks.visible
        def tasks_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

        @projects.visible
        def projects_visible(self, request: DjangoRequestProtocol) -> bool:
            return False

    undine_settings.SCHEMA = create_schema(query=Query)

    response = graphql("query { tasks { pk } }")
    assert response.errors == [
        {
            "message": "Cannot query field 'tasks' on type 'Query'.",
            "extensions": {"status_code": 400},
        }
    ]

    response = graphql("query { projects { pk } }")
    assert response.errors == [
        {
            "message": "Cannot query field 'projects' on type 'Query'.",
            "extensions": {"status_code": 400},
        }
    ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__node_interface__hidden_target(graphql, undine_settings, is_visible) -> None:
    @Node
    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        node = Entrypoint(Node)
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    task = TaskFactory.create()

    query = """
        query($id: ID!) {
            node(id: $id) {
                id
                ... on TaskType {
                    name
                }
            }
        }
    """
    response = graphql(query, variables={"id": to_global_id("TaskType", task.pk)})

    if is_visible:
        assert response.has_errors is False, response.errors
    else:
        assert response.errors == [
            {
                "message": "Unknown type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.parametrize("is_visible", [True, False])
@pytest.mark.django_db
def test_validation_rules__visibility_rule__federation__entities__hidden_target(
    graphql, undine_settings, is_visible
) -> None:
    @KeyDirective(fields="pk", resolvable=True)
    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return is_visible

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_federation_schema(query=Query)

    task = TaskFactory.create()

    query = """
        query ($pk: BigInt!) {
            _entities(representations: [{__typename: "TaskType", pk: $pk}]) {
                ... on TaskType {
                    name
                }
            }
        }
    """
    response = graphql(query, variables={"pk": task.pk})

    if is_visible:
        assert response.has_errors is False, response.errors
    else:
        assert response.errors == [
            {
                "message": "Unknown type 'TaskType'.",
                "extensions": {"status_code": 400},
            }
        ]


@pytest.mark.django_db
def test_validation_rules__visibility_rule__field_visible_true__hidden_target(graphql, undine_settings) -> None:
    # Even when a Field's own visible-hook says True, if the referenced type is hidden
    # the field is blocked at validation time.
    class ProjectType(QueryType[Project], auto=False):
        pk = Field()
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return False

    class TaskType(QueryType[Task], auto=False):
        pk = Field()
        project = Field(ProjectType)

        @project.visible
        def project_visible(self, request: DjangoRequestProtocol) -> bool:
            return True

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
            tasks {
                project {
                    name
                }
            }
        }
    """

    response = graphql(query)
    assert response.errors == [
        {
            "message": "Cannot query field 'project' on type 'TaskType'.",
            "extensions": {"status_code": 400},
        }
    ]
