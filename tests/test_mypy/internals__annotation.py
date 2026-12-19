"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

[mypy.plugins.mypy_undine]
check_internals = true

### out
main:5: error: "undine.dataloaders.DataLoaderBatch" is internal to Undine and can change without notice.  [undine-internal]
"""

from undine.dataloaders import DataLoaderBatch


def handle(batch: DataLoaderBatch[int, str]) -> list[DataLoaderBatch[int, str]]:
    return [batch]
