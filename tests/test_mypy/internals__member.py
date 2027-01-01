"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

[mypy.plugins.mypy_undine]
check_internals = true

### out
main:13: error: "undine.dataloaders.DataLoader.priming_links" is internal to Undine and can change without notice.  [undine-internal]
main:14: error: "undine.dataloaders.DataLoader.lock_group" is internal to Undine and can change without notice.  [undine-internal]
main:15: error: "undine.dataloaders.DataLoader._get_state" is internal to Undine and can change without notice.  [undine-internal]
main:18: error: "undine.dataloaders.DataLoader._get_open_batch" is internal to Undine and can change without notice.  [undine-internal]
main:19: error: "undine.dataloaders.DataLoader._get_operation_lock" is internal to Undine and can change without notice.  [undine-internal]
main:20: error: "undine.dataloaders.DataLoader._prime_batch" is internal to Undine and can change without notice.  [undine-internal]
"""

from undine import DataLoader


async def load(keys: list[int]) -> list[str]:  # noqa: RUF029
    return [str(key) for key in keys]


class MyDataLoader(DataLoader[int, str]): ...


loader = DataLoader(load_fn=load)
links = loader.priming_links
group = loader.lock_group
state = loader._get_state()

my_loader = MyDataLoader(load_fn=load)
batch = my_loader._get_open_batch(state)
lock = my_loader._get_operation_lock({})
my_loader._prime_batch(state, keys=[], values=[])
