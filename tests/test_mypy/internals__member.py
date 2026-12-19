"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

[mypy.plugins.mypy_undine]
check_internals = true

### out
main:13: error: "undine.dataloaders.DataLoader.should_create_new_batch" is internal to Undine and can change without notice.  [undine-internal]
main:14: error: "undine.dataloaders.DataLoader.reusable_loads" is internal to Undine and can change without notice.  [undine-internal]
main:15: error: "undine.dataloaders.DataLoader._prime_batch" is internal to Undine and can change without notice.  [undine-internal]
main:18: error: "undine.dataloaders.DataLoader.current_batch" is internal to Undine and can change without notice.  [undine-internal]
main:19: error: "undine.dataloaders.DataLoader._request_finished" is internal to Undine and can change without notice.  [undine-internal]
"""

from undine import DataLoader


async def load(keys: list[int]) -> list[str]:  # noqa: RUF029
    return [str(key) for key in keys]


class MyDataLoader(DataLoader[int, str]): ...


loader = DataLoader(load_fn=load)
new_batch = loader.should_create_new_batch
reusable_loads = loader.reusable_loads
loader._prime_batch([], [])

my_loader = MyDataLoader(load_fn=load)
current_batch = my_loader.current_batch
my_loader._request_finished(object)
