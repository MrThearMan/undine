from __future__ import annotations

import pytest
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete, pre_save

from example_project.app.models import Comment, Project, Task
from tests.factories import TaskFactory
from undine.mutation.save import (
    BulkCreateKwargs,
    get_bulk_create_kwargs,
    get_bulk_create_update_fields,
    get_save_update_fields,
    set_forward_ids,
    use_delete_signals,
    use_m2m_add_signals,
    use_m2m_remove_signals,
    use_save_signals,
)

pytestmark = [
    pytest.mark.django_db,
]


@pytest.mark.django_db
def test_get_save_update_fields() -> None:
    task = TaskFactory.create()

    assert get_save_update_fields(task, "name") == {"name"}


@pytest.mark.django_db
def test_get_save_update_fields__pk() -> None:
    task = TaskFactory.create()

    assert get_save_update_fields(task, "pk") is None


@pytest.mark.django_db
def test_get_save_update_fields__non_concrete_field() -> None:
    task = TaskFactory.create()

    assert get_save_update_fields(task, "assignees") is None


def test_get_save_update_fields__new_instance() -> None:
    assert get_save_update_fields(Task()) is None


def test_get_bulk_create_update_fields() -> None:
    assert get_bulk_create_update_fields(Task, "name") == {"name"}


def test_get_bulk_create_update_fields__pk() -> None:
    assert get_bulk_create_update_fields(Task, "pk") is None


def test_get_bulk_create_update_fields__non_concrete_field() -> None:
    assert get_bulk_create_update_fields(Task, "assignees") is None


def test_get_bulk_create_kwargs() -> None:
    assert get_bulk_create_kwargs(Task, "name") == BulkCreateKwargs(update_fields={"name"})


def test_get_bulk_create_kwargs__non_concrete_field() -> None:
    assert get_bulk_create_kwargs(Task, "assignees") == BulkCreateKwargs()


def test_use_save_signals__no_listeners() -> None:
    project = Project(name="Test")
    with use_save_signals(Project, [project], update_fields=None):
        pass  # just verify no error


def test_use_delete_signals__no_listeners() -> None:
    project = Project(name="Test")
    with use_delete_signals(Project, [project]):
        pass  # just verify no error


def test_use_m2m_signals__no_listeners() -> None:
    task = TaskFactory.build()
    task.pk = 998
    with use_m2m_remove_signals(Task, {task: {1}}, target_name="assignees", reverse=False):
        pass

    with use_m2m_add_signals(Task, {task: {1}}, target_name="assignees", reverse=False):
        pass


def test_use_save_signals() -> None:
    received = []

    def handler(sender, instance, **kwargs):
        received.append((sender, instance))

    pre_save.connect(handler, sender=Project)
    post_save.connect(handler, sender=Project)

    project = Project(name="Test")
    try:
        with use_save_signals(Project, [project], update_fields=None):
            pass
    finally:
        pre_save.disconnect(handler, sender=Project)
        post_save.disconnect(handler, sender=Project)

    assert len(received) == 2


def test_use_delete_signals() -> None:
    received = []

    def handler(sender, instance, **kwargs):
        received.append((sender, instance))

    pre_delete.connect(handler, sender=Project)
    post_delete.connect(handler, sender=Project)

    project = Project(name="Test")
    try:
        with use_delete_signals(Project, [project]):
            pass
    finally:
        pre_delete.disconnect(handler, sender=Project)
        post_delete.disconnect(handler, sender=Project)

    assert len(received) == 2


def test_use_m2m_remove_signals() -> None:
    received = []

    def handler(sender, action, **kwargs):
        received.append(action)

    m2m_changed.connect(handler, sender=Task)

    task = TaskFactory.build()
    task.pk = 999
    try:
        with use_m2m_remove_signals(Task, {task: {1}}, target_name="assignees", reverse=False):
            pass
    finally:
        m2m_changed.disconnect(handler, sender=Task)

    assert "pre_remove" in received
    assert "post_remove" in received


def test_use_m2m_add_signals() -> None:
    received = []

    def handler(sender, action, **kwargs):
        received.append(action)

    m2m_changed.connect(handler, sender=Task)

    task = TaskFactory.build()
    task.pk = 999
    try:
        with use_m2m_add_signals(Task, {task: {1}}, target_name="assignees", reverse=False):
            pass
    finally:
        m2m_changed.disconnect(handler, sender=Task)

    assert "pre_add" in received
    assert "post_add" in received


def test_set_forward_ids__with_generic_fk() -> None:
    comment = Comment(object_id="1")
    set_forward_ids(comment)  # should not error


def test_set_forward_ids() -> None:
    task = Task(name="Test")
    set_forward_ids(task)  # just verify no error


def test_bulk_create_kwargs__default() -> None:
    kwargs = BulkCreateKwargs()
    assert kwargs.update_fields is None
    assert kwargs.update_conflicts is False
    assert kwargs.unique_fields is None
    assert bool(kwargs) is False


def test_bulk_create_kwargs__with_update_fields() -> None:
    kwargs = BulkCreateKwargs(update_fields={"name"})
    assert kwargs.update_conflicts is True
    assert kwargs.unique_fields == {"pk"}
    assert bool(kwargs) is True


def test_bulk_create_kwargs__iter() -> None:
    kwargs = BulkCreateKwargs(update_fields={"name"})
    assert set(kwargs) == {"update_fields", "update_conflicts", "unique_fields"}


def test_bulk_create_kwargs__len() -> None:
    kwargs = BulkCreateKwargs()
    assert len(kwargs) == 3


def test_bulk_create_kwargs__getitem() -> None:
    kwargs = BulkCreateKwargs(update_fields={"name"})
    assert kwargs["update_conflicts"] is True
