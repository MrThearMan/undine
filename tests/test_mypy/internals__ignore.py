"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

[mypy.plugins.mypy_undine]
check_internals = true
"""

from undine.utils.text import to_camel_case

to_camel_case("foo_bar")  # type: ignore[undine-internal]
