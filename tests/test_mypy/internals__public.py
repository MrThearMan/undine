"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

[mypy.plugins.mypy_undine]
check_internals = true
"""

from typing import assert_type

from example_project.app.models import Task
from undine import DataLoader, Field, GQLInfo, QueryType, RootType
from undine.lifecycle.hooks import LifecycleHook
from undine.persisted_documents.models import PersistedDocument
from undine.query.query_type import QueryType as DefiningModuleQueryType
from undine.scalars import GraphQLBigInt
from undine.scalars.big_int import GraphQLBigInt as DefiningModuleGraphQLBigInt
from undine.scalars.big_int import big_int_scalar


async def load(keys: list[int]) -> list[str]:  # noqa: RUF029
    return [str(key) for key in keys]


loader = DataLoader(load_fn=load)
loader.load(1)
loader.clear(1)
other_loader = DataLoader(load_fn=load)
assert_type(loader.primes(other_loader, key_fn=int), DataLoader[int, str])


class TaskType(QueryType[Task]):
    name = Field()

    @name.permissions
    def name_permissions(self, info: GQLInfo, value: str) -> None:
        pass


class OtherTaskType(DefiningModuleQueryType[Task]): ...


class Query(RootType): ...


class MyHook(LifecycleHook):
    def run(self) -> None:
        pass


# Members that Django adds to the model are not Undine API.
documents = PersistedDocument.objects.all()
document_meta = PersistedDocument._meta
does_not_exist = PersistedDocument.DoesNotExist


big_int_type = GraphQLBigInt
defining_module_big_int_type = DefiningModuleGraphQLBigInt
big_int_value = big_int_scalar.serialize(1)
