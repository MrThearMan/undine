from __future__ import annotations

from unittest.mock import patch

import pytest
from django.contrib.contenttypes.fields import GenericRelation
from django.db.models.fields.related import ManyToManyRel

from example_project.app.models import AcceptanceCriteria, Comment, Project, Report, Task, Team
from undine.db.meta import (
    generic_foreign_key_for_generic_relation,
    generic_relations_for_generic_foreign_key,
    get_field_name,
    get_many_to_many_through_field,
    get_model,
    get_model_field,
    get_model_fields_for_graphql,
    get_related_query_name,
    has_default,
    is_generic_foreign_key,
    is_generic_foreign_key_nullable,
    is_to_many,
    is_to_one,
)
from undine.exceptions import ModelFieldDoesNotExistError, ModelFieldNotARelationError

pytestmark = [
    pytest.mark.django_db,
]


def test_get_model_field__same_model() -> None:
    field = get_model_field(model=Project, lookup="name")
    assert field == Project._meta.get_field("name")


def test_get_model_field__related_model() -> None:
    field = get_model_field(model=Project, lookup="team__name")
    assert field == Team._meta.get_field("name")


def test_get_model_field__deep_related_model() -> None:
    field = get_model_field(model=Task, lookup="project__team__name")
    assert field == Team._meta.get_field("name")


def test_get_model_field__pk() -> None:
    field = get_model_field(model=Project, lookup="pk")
    assert field == Project._meta.get_field("id")


def test_get_model_field__related_model_pk() -> None:
    field = get_model_field(model=Project, lookup="team__pk")
    assert field == Team._meta.get_field("id")


def test_get_model_field__field_doesnt_exist() -> None:
    with pytest.raises(ModelFieldDoesNotExistError):
        get_model_field(model=Project, lookup="foo")


def test_get_model_field__no_lookup() -> None:
    with pytest.raises(ModelFieldDoesNotExistError):
        get_model_field(model=Project, lookup="")


def test_get_model_field__not_a_relation() -> None:
    with pytest.raises(ModelFieldNotARelationError):
        get_model_field(model=Project, lookup="id__name")


def test_get_model_field__default_related_name() -> None:
    # Default related name for reverse foreign key and many-to-many relations contains "_set" suffix,
    # but not when asked from model meta fields.
    field = get_model_field(model=Task, lookup="acceptancecriteria_set__details")
    assert field == AcceptanceCriteria._meta.get_field("details")


def test_get_model_field__not_default_related_name() -> None:
    # If related name is overriden, then removing the "_set" suffix doesn't work.
    with pytest.raises(ModelFieldDoesNotExistError):
        get_model_field(model=Task, lookup="taskstep_set__name")


def test_generic_relations_for_generic_foreign_key() -> None:
    field = Comment._meta.get_field("target")
    relations = list(generic_relations_for_generic_foreign_key(field))

    assert relations == [
        Project._meta.get_field("comments"),
        Task._meta.get_field("comments"),
        Report._meta.get_field("comments"),
    ]


def test_generic_foreign_key_for_generic_relation() -> None:
    field: GenericRelation = Project._meta.get_field("comments")
    generic = generic_foreign_key_for_generic_relation(field)

    assert generic == Comment._meta.get_field("target")


def test_is_generic_foreign_key_nullable() -> None:
    # `Comment.content_type` and `Comment.object_id` are both nullable.
    field = Comment._meta.get_field("target")
    assert is_generic_foreign_key_nullable(field) is True


def test_is_generic_foreign_key_nullable__neither_nullable() -> None:
    field = Comment._meta.get_field("target")
    ct_field = Comment._meta.get_field("content_type")
    fk_field = Comment._meta.get_field("object_id")

    with patch.object(ct_field, "null", new=False), patch.object(fk_field, "null", new=False):
        assert is_generic_foreign_key_nullable(field) is False


def test_is_generic_foreign_key_nullable__only_content_type_nullable() -> None:
    field = Comment._meta.get_field("target")
    fk_field = Comment._meta.get_field("object_id")

    with patch.object(fk_field, "null", new=False):
        assert is_generic_foreign_key_nullable(field) is True


def test_is_generic_foreign_key_nullable__only_object_id_nullable() -> None:
    field = Comment._meta.get_field("target")
    ct_field = Comment._meta.get_field("content_type")

    with patch.object(ct_field, "null", new=False):
        assert is_generic_foreign_key_nullable(field) is True


def test_get_model() -> None:
    assert get_model(name="Task") == Task


def test_get_model__with_app_label() -> None:
    assert get_model(name="Task", app_label="app") == Task


def test_get_model__not_found() -> None:
    assert get_model(name="Task", app_label="foo") is None


def test_get_model_fields_for_graphql() -> None:
    fields = sorted(get_model_fields_for_graphql(Task), key=lambda f: f.name)

    assert fields == [
        Task._meta.get_field("acceptancecriteria"),
        Task._meta.get_field("assignees"),
        Task._meta.get_field("attachment"),
        Task._meta.get_field("check_time"),
        Task._meta.get_field("comments"),
        Task._meta.get_field("contact_email"),
        Task._meta.get_field("created_at"),
        Task._meta.get_field("demo_url"),
        Task._meta.get_field("done"),
        Task._meta.get_field("due_by"),
        Task._meta.get_field("external_uuid"),
        Task._meta.get_field("extra_data"),
        Task._meta.get_field("id"),
        Task._meta.get_field("image"),
        Task._meta.get_field("name"),
        Task._meta.get_field("objective"),
        Task._meta.get_field("points"),
        Task._meta.get_field("progress"),
        Task._meta.get_field("project"),
        Task._meta.get_field("related_tasks"),
        Task._meta.get_field("reports"),
        Task._meta.get_field("request"),
        Task._meta.get_field("result"),
        Task._meta.get_field("steps"),
        Task._meta.get_field("type"),
        Task._meta.get_field("worked_hours"),
    ]


def test_get_model_fields_for_graphql__exclude_nonsaveable() -> None:
    fields = sorted(get_model_fields_for_graphql(Task, exclude_nonsaveable=True), key=lambda f: f.name)

    assert fields == [
        Task._meta.get_field("acceptancecriteria"),
        Task._meta.get_field("assignees"),
        Task._meta.get_field("attachment"),
        Task._meta.get_field("check_time"),
        Task._meta.get_field("comments"),
        Task._meta.get_field("contact_email"),
        Task._meta.get_field("demo_url"),
        Task._meta.get_field("done"),
        Task._meta.get_field("due_by"),
        Task._meta.get_field("external_uuid"),
        Task._meta.get_field("extra_data"),
        Task._meta.get_field("id"),
        Task._meta.get_field("image"),
        Task._meta.get_field("name"),
        Task._meta.get_field("objective"),
        Task._meta.get_field("points"),
        Task._meta.get_field("progress"),
        Task._meta.get_field("project"),
        Task._meta.get_field("related_tasks"),
        Task._meta.get_field("reports"),
        Task._meta.get_field("request"),
        Task._meta.get_field("result"),
        Task._meta.get_field("steps"),
        Task._meta.get_field("type"),
        Task._meta.get_field("worked_hours"),
    ]


def test_is_to_one() -> None:
    assert is_to_one(Task._meta.get_field("name")) is False
    assert is_to_one(Task._meta.get_field("request")) is True
    assert is_to_one(Task._meta.get_field("project")) is True
    assert is_to_one(Task._meta.get_field("assignees")) is False
    assert is_to_one(Task._meta.get_field("comments")) is False
    assert is_to_one(Task._meta.get_field("result")) is True
    assert is_to_one(Task._meta.get_field("steps")) is False
    assert is_to_one(Task._meta.get_field("reports")) is False


def test_is_to_many() -> None:
    assert is_to_many(Task._meta.get_field("name")) is False
    assert is_to_many(Task._meta.get_field("request")) is False
    assert is_to_many(Task._meta.get_field("project")) is False
    assert is_to_many(Task._meta.get_field("assignees")) is True
    assert is_to_many(Task._meta.get_field("comments")) is True
    assert is_to_many(Task._meta.get_field("result")) is False
    assert is_to_many(Task._meta.get_field("steps")) is True
    assert is_to_many(Task._meta.get_field("reports")) is True


def test_get_model__not_found_no_app_label() -> None:
    result = get_model(name="NonExistentModel999")
    assert result is None


def test_get_many_to_many_through_field__forward() -> None:
    field = Task._meta.get_field("assignees")
    result = get_many_to_many_through_field(field)
    assert result is not None


def test_get_many_to_many_through_field__reverse() -> None:
    field = Task._meta.get_field("assignees")
    rel: ManyToManyRel = field.remote_field
    result = get_many_to_many_through_field(rel)
    assert result is not None


def test_get_related_query_name__callable() -> None:
    field = Task._meta.get_field("acceptancecriteria")
    # Test that we get a string result regardless of whether it's callable or not
    result = get_related_query_name(field)
    assert isinstance(result, str)


def test_get_related_query_name__callable_method() -> None:
    class MockFieldWithCallable:
        name = "field"

        @property
        def related_query_name(self):
            return lambda: "query_name"

    result = get_related_query_name(MockFieldWithCallable())
    assert result == "query_name"


def test_get_field_name() -> None:
    field = Task._meta.get_field("project")
    assert get_field_name(field) == "project"


def test_get_related_query_name__non_callable() -> None:
    class MockField:
        related_query_name = "query_name"
        name = "field"

    result = get_related_query_name(MockField())
    assert result == "query_name"


def test_get_related_query_name__no_attr() -> None:
    class MockField:
        name = "field"

    result = get_related_query_name(MockField())
    assert result == "field"


def test_is_generic_foreign_key__true() -> None:
    field = Comment._meta.get_field("target")
    assert is_generic_foreign_key(field) is True


def test_is_generic_foreign_key__false() -> None:
    field = Task._meta.get_field("project")
    assert is_generic_foreign_key(field) is False


def test_has_default__auto_now() -> None:
    field = Task._meta.get_field("created_at")
    assert has_default(field) is True


def test_has_default__no_default() -> None:
    field = Task._meta.get_field("name")
    assert has_default(field) is False
