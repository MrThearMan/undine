from __future__ import annotations

import pytest
from asgiref.sync import sync_to_async

from example_project.app.models import Project
from tests.factories import ProjectFactory
from undine.db.instances import (
    get_instance_by_field_or_raise,
    get_instance_by_field_or_raise_async,
    get_instance_or_raise,
    get_instance_or_raise_async,
    get_instances_or_raise,
    get_pks_from_list_of_dicts,
)
from undine.exceptions import (
    GraphQLDuplicatePrimaryKeysError,
    GraphQLModelFieldNotFoundError,
    GraphQLModelNotFoundError,
    GraphQLModelsNotFoundError,
    GraphQLMultipleModelsFoundError,
    GraphQLPrimaryKeysMissingError,
)

pytestmark = [
    pytest.mark.django_db,
]


@pytest.mark.django_db
def test_get_instance_or_raise() -> None:
    project = ProjectFactory.create()

    instance = get_instance_or_raise(model=Project, pk=project.pk)
    assert instance == project


@pytest.mark.django_db
def test_get_instance_or_raise__missing() -> None:
    with pytest.raises(GraphQLModelNotFoundError):
        get_instance_or_raise(model=Project, pk=1)


@pytest.mark.django_db
def test_get_instances_or_raise() -> None:
    project = ProjectFactory.create()

    instances = get_instances_or_raise(model=Project, pks=[project.pk])
    assert instances == [project]


@pytest.mark.django_db
def test_get_instances_or_raise__missing() -> None:
    with pytest.raises(GraphQLModelNotFoundError):
        get_instances_or_raise(model=Project, pks=[1])


def test_get_instances_or_raise__multiple_missing() -> None:
    with pytest.raises(GraphQLModelsNotFoundError):
        get_instances_or_raise(model=Project, pks=[1, 2])


def test_get_pks_from_list_of_dicts() -> None:
    result = get_pks_from_list_of_dicts([{"pk": 1}, {"pk": 2}])
    assert result == [1, 2]


def test_get_pks_from_list_of_dicts__missing_pk() -> None:
    with pytest.raises(GraphQLPrimaryKeysMissingError):
        get_pks_from_list_of_dicts([{"pk": 1}, {"name": "no pk"}])


def test_get_pks_from_list_of_dicts__duplicate_pks() -> None:
    with pytest.raises(GraphQLDuplicatePrimaryKeysError):
        get_pks_from_list_of_dicts([{"pk": 1}, {"pk": 1}])


@pytest.mark.django_db(transaction=True)
async def test_get_instance_or_raise_async() -> None:
    project = await sync_to_async(ProjectFactory.create)()

    instance = await get_instance_or_raise_async(model=Project, pk=project.pk)
    assert instance.pk == project.pk


@pytest.mark.django_db(transaction=True)
async def test_get_instance_or_raise_async__missing() -> None:
    with pytest.raises(GraphQLModelNotFoundError):
        await get_instance_or_raise_async(model=Project, pk=1)


def test_get_instance_by_field_or_raise() -> None:
    project = ProjectFactory.create(name="unique-project")

    instance = get_instance_by_field_or_raise(queryset=Project.objects.all(), field_name="name", value="unique-project")
    assert instance.pk == project.pk


def test_get_instance_by_field_or_raise__missing() -> None:
    with pytest.raises(GraphQLModelFieldNotFoundError):
        get_instance_by_field_or_raise(queryset=Project.objects.all(), field_name="name", value="does-not-exist")


def test_get_instance_by_field_or_raise__multiple() -> None:
    ProjectFactory.create(name="duplicate")
    ProjectFactory.create(name="duplicate")

    with pytest.raises(GraphQLMultipleModelsFoundError):
        get_instance_by_field_or_raise(queryset=Project.objects.all(), field_name="name", value="duplicate")


@pytest.mark.django_db(transaction=True)
async def test_get_instance_by_field_or_raise_async() -> None:
    project = await sync_to_async(ProjectFactory.create)(name="async-unique-project")

    instance = await get_instance_by_field_or_raise_async(
        queryset=Project.objects.all(), field_name="name", value="async-unique-project"
    )
    assert instance.pk == project.pk


@pytest.mark.django_db(transaction=True)
async def test_get_instance_by_field_or_raise_async__missing() -> None:
    with pytest.raises(GraphQLModelFieldNotFoundError):
        await get_instance_by_field_or_raise_async(
            queryset=Project.objects.all(), field_name="name", value="does-not-exist"
        )


@pytest.mark.django_db(transaction=True)
async def test_get_instance_by_field_or_raise_async__multiple() -> None:
    await sync_to_async(ProjectFactory.create)(name="async-duplicate")
    await sync_to_async(ProjectFactory.create)(name="async-duplicate")

    with pytest.raises(GraphQLMultipleModelsFoundError):
        await get_instance_by_field_or_raise_async(
            queryset=Project.objects.all(), field_name="name", value="async-duplicate"
        )
