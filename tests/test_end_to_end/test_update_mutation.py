from __future__ import annotations

from copy import deepcopy
from itertools import count
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from django.db.models import QuerySet
from graphql import GraphQLField, GraphQLInt, GraphQLNonNull, GraphQLObjectType

from example_project.app.models import AcceptanceCriteria, Person, Project, Task, TaskStep, TaskTypeChoices
from tests.factories import AcceptanceCriteriaFactory, PersonFactory, ProjectFactory, TaskFactory, TaskStepFactory
from undine import Entrypoint, GQLInfo, Input, MutationType, QueryType, RootType, create_schema
from undine.gql.type_registry import get_or_create_graphql_object_type
from undine.typing import RelatedAction


@pytest.mark.django_db
def test_update_mutation(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]): ...

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
        },
    }

    task.refresh_from_db()
    assert task.name == "Test Task"
    assert task.type == TaskTypeChoices.TASK


@pytest.mark.django_db
def test_update_mutation__64_bit_pks(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class ProjectType(QueryType[Project]): ...

    class PersonType(QueryType[Person]): ...

    class TaskUpdateMutation(MutationType[Task]): ...

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create(pk=2**53 + 1)
    project = ProjectFactory.create(pk=2**53 + 3)
    person = PersonFactory.create(pk=2**53 + 5)

    data = {
        "pk": str(task.pk),
        "project": project.pk,
        "assignees": [str(person.pk)],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                project { pk }
                assignees { pk }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": "9007199254740993",
            "project": {"pk": "9007199254740995"},
            "assignees": [{"pk": "9007199254740997"}],
        },
    }

    task.refresh_from_db()
    assert task.project == project
    assert list(task.assignees.all()) == [person]


@pytest.mark.django_db
def test_update_mutation__partial(graphql, undine_settings):
    """Fields and relations that are not part of the input data are left untouched."""

    class TaskType(QueryType[Task]): ...

    class ProjectType(QueryType[Project]): ...

    class PersonType(QueryType[Person]): ...

    class TaskUpdateMutation(MutationType[Task]): ...

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    project = ProjectFactory.create(name="Original Project")
    person = PersonFactory.create(name="Original Person")
    task = TaskFactory.create(name="Original Task", type=TaskTypeChoices.STORY, project=project)
    task.assignees.add(person)

    data = {
        "pk": task.pk,
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
        },
    }

    task.refresh_from_db()
    assert task.name == "Test Task"
    assert task.type == TaskTypeChoices.STORY
    assert task.project == project
    assert list(task.assignees.all()) == [person]

    project.refresh_from_db()
    assert project.name == "Original Project"

    person.refresh_from_db()
    assert person.name == "Original Person"


@pytest.mark.django_db
def test_update_mutation__relations__many_to_one(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class ProjectType(QueryType[Project]): ...

    class RelatedProject(MutationType[Project], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        project = Input(RelatedProject)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "project": {
            "name": "Test Project",
        },
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
                project {
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
            "project": {
                "name": "Test Project",
            },
        },
    }

    task.refresh_from_db()
    assert task.project is not None
    assert task.project.name == "Test Project"


@pytest.mark.django_db
def test_update_mutation__relations__many_to_one__existing(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class ProjectType(QueryType[Project]): ...

    class RelatedProject(MutationType[Project], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        project = Input(RelatedProject)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    project = ProjectFactory.create(name="Test Project")
    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "project": {
            "pk": project.pk,
        },
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
                project {
                    pk
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
            "project": {
                "pk": str(project.pk),
                "name": "Test Project",
            },
        },
    }


@pytest.mark.django_db
def test_update_mutation__relations__one_to_many__nullable(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class AcceptanceCriteriaType(QueryType[AcceptanceCriteria]): ...

    class RelatedAcceptanceCriteria(MutationType[AcceptanceCriteria], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        acceptancecriteria_set = Input(RelatedAcceptanceCriteria)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    AcceptanceCriteriaFactory.create(task=task)

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "acceptancecriteriaSet": [
            {
                "details": "Test Criteria",
            },
        ],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                name
                acceptancecriteriaSet {
                    details
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "name": "Test Task",
            "acceptancecriteriaSet": [
                {
                    "details": "Test Criteria",
                },
            ],
        },
    }


@pytest.mark.django_db
def test_update_mutation__relations__one_to_many__not_nullable(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskStepType(QueryType[TaskStep]): ...

    class RelatedTaskStep(MutationType[TaskStep], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        steps = Input(RelatedTaskStep)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    TaskStepFactory.create(task=task)

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "steps": [
            {
                "name": "Test Step",
            },
        ],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                name
                steps {
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.errors == [
        {
            "message": (
                "Field 'example_project.app.models.TaskStep.task' is not nullable. "
                "Existing relation cannot be set to null."
            ),
            "path": ["updateTask"],
            "extensions": {
                "status_code": 400,
                "error_code": "RELATION_NOT_NULLABLE",
            },
        }
    ]


@pytest.mark.django_db
def test_update_mutation__relations__one_to_many__not_nullable__remove_related(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskStepType(QueryType[TaskStep]): ...

    class RelatedTaskStep(MutationType[TaskStep], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task], related_action=RelatedAction.delete):
        steps = Input(RelatedTaskStep)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    TaskStepFactory.create(task=task)

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "steps": [
            {
                "name": "Test Step",
            },
        ],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                name
                steps {
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False

    assert response.results == {
        "name": "Test Task",
        "steps": [
            {
                "name": "Test Step",
            },
        ],
    }

    assert task.steps.count() == 1


@pytest.mark.django_db
def test_update_mutation__relations__one_to_many__not_nullable__ignore(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskStepType(QueryType[TaskStep]): ...

    class RelatedTaskStep(MutationType[TaskStep], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task], related_action=RelatedAction.ignore):
        steps = Input(RelatedTaskStep)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    TaskStepFactory.create(task=task, name="Real Step")

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "steps": [
            {
                "name": "Test Step",
            },
        ],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                name
                steps {
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False

    assert response.results == {
        "name": "Test Task",
        "steps": [
            {
                "name": "Real Step",
            },
            {
                "name": "Test Step",
            },
        ],
    }

    assert task.steps.count() == 2


@pytest.mark.django_db
def test_update_mutation__relations__many_to_many(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class PersonType(QueryType[Person]): ...

    class RelatedAssignee(MutationType[Person], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        assignees = Input(RelatedAssignee)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "assignees": [
            {
                "name": "Test Person",
                "email": "test@example.com",
            },
        ],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
                assignees {
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
            "assignees": [
                {
                    "name": "Test Person",
                },
            ],
        },
    }


@pytest.mark.django_db
def test_update_mutation__relations__many_to_many__existing(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class PersonType(QueryType[Person]): ...

    class RelatedAssignee(MutationType[Person], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        assignees = Input(RelatedAssignee)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    person = PersonFactory.create(name="Test Person")
    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "assignees": [
            {
                "pk": person.pk,
            },
        ],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
                assignees {
                    pk
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
            "assignees": [
                {
                    "pk": str(person.pk),
                    "name": "Test Person",
                },
            ],
        },
    }

    task.refresh_from_db()
    assert list(task.assignees.all()) == [person]


@pytest.mark.django_db
def test_update_mutation__after(graphql, undine_settings):
    after_data: dict[str, Any] = {}

    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        @classmethod
        def __after__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal after_data
            after_data = input_data

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create(name="Original Task", type=TaskTypeChoices.TASK)

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert after_data == {"pk": task.pk, "name": "Test Task", "type": "TASK"}


@pytest.mark.django_db
def test_update_mutation__after__relations(graphql, undine_settings):
    after_data = {}

    class TaskType(QueryType[Task]): ...

    class ProjectType(QueryType[Project]): ...

    class RelatedProject(MutationType[Project], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task]):
        project = Input(RelatedProject)

        @classmethod
        def __after__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal after_data
            after_data = deepcopy(input_data)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    project = ProjectFactory.create(name="Original Project")
    task = TaskFactory.create(name="Original Task", type=TaskTypeChoices.STORY, project=project)

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "project": {
            "pk": project.pk,
            "name": "Test Project",
        },
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
                project {
                    name
                }
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert after_data == {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "project": {
            "pk": project.pk,
            "name": "Test Project",
        },
    }


@pytest.mark.django_db
def test_update_mutation__input_only(graphql, undine_settings):
    original_input_data: dict[str, Any] = {}

    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        foo = Input(str, input_only=True)

        @classmethod
        def __validate__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal original_input_data
            original_input_data = deepcopy(input_data)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "Test Task",
        "type": TaskTypeChoices.TASK,
        "foo": "bar",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert original_input_data == {
        "pk": task.pk,
        "foo": "bar",
        "name": "Test Task",
        "type": "TASK",
    }


@pytest.mark.django_db
def test_update_mutation__related_int(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        project = Input(int, required=True)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    project = ProjectFactory.create()

    data = {
        "pk": task.pk,
        "project": project.pk,
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    task.refresh_from_db()
    assert task.project == project

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
        },
    }


@pytest.mark.django_db
def test_update_mutation__related_model(graphql, undine_settings):
    related_input = None

    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        project = Input(Project, required=True)

        @classmethod
        def __permissions__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal related_input
            related_input = input_data["project"]

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    project = ProjectFactory.create()

    data = {
        "pk": task.pk,
        "project": project.pk,
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    task.refresh_from_db()
    assert task.project == project

    assert related_input == project

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
        },
    }


@pytest.mark.django_db
def test_update_mutation__related_empty_list__not_nullable(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class RelatedStep(MutationType[TaskStep], kind="related"): ...

    class TaskUpdateMutation(MutationType[Task], related_action=RelatedAction.delete):
        steps = Input(RelatedStep, many=True)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()
    TaskStepFactory.create(task=task)

    data = {
        "pk": task.pk,
        "steps": [],
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    task = Task.objects.get(pk=response.results["pk"])
    assert task.steps.count() == 0

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
        },
    }


@pytest.mark.django_db
def test_update_mutation__hidden_input(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        @Input(hidden=True)
        def type(self, info: GQLInfo) -> TaskTypeChoices:
            return TaskTypeChoices.BUG_FIX

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                type
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "type": "BUG_FIX",
        },
    }


@pytest.mark.django_db
def test_update_mutation__input_only_input(graphql, undine_settings):
    input_only_data = None

    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        foo = Input(str, input_only=True)

        @classmethod
        def __validate__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal input_only_data
            input_only_data = input_data["foo"]

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "foo": "bar",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
        },
    }

    assert input_only_data == "bar"


@pytest.mark.django_db
def test_update_mutation__update_causes_query_type_to_not_return_instance(graphql, undine_settings):
    not_run = True

    class TaskType(QueryType[Task]):
        @classmethod
        def __filter_queryset__(cls, queryset: QuerySet[Task], info: GQLInfo) -> QuerySet[Task]:
            # Not run on 'TaskUpdateMutation' since it defines its own '__filter_queryset__'
            nonlocal not_run
            not_run = False
            return queryset.exclude(name="temp")

    class TaskUpdateMutation(MutationType[Task]):
        @classmethod
        def __filter_queryset__(cls, queryset: QuerySet[Task], info: GQLInfo) -> QuerySet[Task]:
            return queryset

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create()

    data = {
        "pk": task.pk,
        "name": "temp",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "temp",
        },
    }

    task.refresh_from_db()
    assert task.name == "temp"

    assert not_run is True


@pytest.mark.django_db
def test_update_mutation__instance_not_found(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]): ...

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    data = {
        "pk": 1,
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.errors == [
        {
            "message": "Primary key 1 on model 'example_project.app.models.Task' did not match any row.",
            "path": ["updateTask"],
            "extensions": {
                "status_code": 404,
                "error_code": "MODEL_INSTANCE_NOT_FOUND",
            },
        }
    ]

    assert Task.objects.count() == 0


@pytest.mark.django_db
def test_update_mutation__missing_lookup_field(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        pk = Input(required=False)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create(name="Original Task")

    data = {
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.errors == [
        {
            "message": (
                "Input data is missing value for the mutation lookup field 'pk'. "
                "Cannot fetch 'example_project.app.models.Task' object for mutation."
            ),
            "path": ["updateTask"],
            "extensions": {
                "status_code": 400,
                "error_code": "LOOKUP_VALUE_MISSING",
            },
        }
    ]

    task.refresh_from_db()
    assert task.name == "Original Task"


@pytest.mark.django_db(transaction=True)
async def test_update_mutation__missing_lookup_field__async(graphql_async, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        pk = Input(required=False)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"
    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = await sync_to_async(TaskFactory.create)(name="Original Task")

    data = {
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = await graphql_async(query, variables={"input": data})

    assert response.errors == [
        {
            "message": (
                "Input data is missing value for the mutation lookup field 'pk'. "
                "Cannot fetch 'example_project.app.models.Task' object for mutation."
            ),
            "path": ["updateTask"],
            "extensions": {
                "status_code": 400,
                "error_code": "LOOKUP_VALUE_MISSING",
            },
        }
    ]

    await sync_to_async(task.refresh_from_db)()
    assert task.name == "Original Task"


@pytest.mark.django_db
def test_update_mutation__hooks__call_order(graphql, undine_settings):
    counter = count()

    input_validate_called: int = -1
    input_permission_called: int = -1
    validate_called: int = -1
    permission_called: int = -1
    after_called: int = -1

    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        name = Input()

        @name.validate
        def _(self: Task, info: GQLInfo, value: str) -> None:
            nonlocal input_validate_called
            input_validate_called = next(counter)

        @name.permissions
        def _(self: Task, info: GQLInfo, value: str) -> None:
            nonlocal input_permission_called
            input_permission_called = next(counter)

        @classmethod
        def __validate__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal validate_called
            validate_called = next(counter)

        @classmethod
        def __permissions__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal permission_called
            permission_called = next(counter)

        @classmethod
        def __after__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> None:
            nonlocal after_called
            after_called = next(counter)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create(name="Original Task")

    data = {
        "pk": task.pk,
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                pk
                name
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {
        "updateTask": {
            "pk": str(task.pk),
            "name": "Test Task",
        },
    }

    task.refresh_from_db()
    assert task.name == "Test Task"

    assert permission_called == 0
    assert input_permission_called == 1
    assert input_validate_called == 2
    assert validate_called == 3
    assert after_called == 4


@pytest.mark.django_db
def test_update_mutation__non_model_return(graphql, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        @classmethod
        def __mutate__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> dict[str, Any]:
            return {"foo": 1}

        @classmethod
        def __output_type__(cls) -> GraphQLObjectType:
            fields = {"foo": GraphQLField(GraphQLNonNull(GraphQLInt))}
            return get_or_create_graphql_object_type(name="TaskUpdateMutationOutput", fields=fields)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = TaskFactory.create(name="Original Task")

    data = {
        "pk": task.pk,
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                foo
            }
        }
    """

    response = graphql(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {"updateTask": {"foo": 1}}

    task.refresh_from_db()
    assert task.name == "Original Task"


@pytest.mark.django_db(transaction=True)
async def test_update_mutation__non_model_return__async(graphql_async, undine_settings):
    class TaskType(QueryType[Task]): ...

    class TaskUpdateMutation(MutationType[Task]):
        @classmethod
        def __mutate__(cls, instance: Task, info: GQLInfo, input_data: dict[str, Any]) -> dict[str, Any]:
            return {"foo": 1}

        @classmethod
        def __output_type__(cls) -> GraphQLObjectType:
            fields = {"foo": GraphQLField(GraphQLNonNull(GraphQLInt))}
            return get_or_create_graphql_object_type(name="TaskUpdateMutationOutput", fields=fields)

    class Query(RootType):
        tasks = Entrypoint(TaskType)

    class Mutation(RootType):
        update_task = Entrypoint(TaskUpdateMutation)

    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"
    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    task = await sync_to_async(TaskFactory.create)(name="Original Task")

    data = {
        "pk": task.pk,
        "name": "Test Task",
    }
    query = """
        mutation($input: TaskUpdateMutation!) {
            updateTask(input: $input) {
                foo
            }
        }
    """

    response = await graphql_async(query, variables={"input": data})

    assert response.has_errors is False, response.errors

    assert response.data == {"updateTask": {"foo": 1}}

    await sync_to_async(task.refresh_from_db)()
    assert task.name == "Original Task"
