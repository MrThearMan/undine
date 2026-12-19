"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

[mypy.plugins.mypy_undine]
check_internals = true

### out
main:5: error: "undine.core.text.to_camel_case" is internal to Undine and can change without notice.  [undine-internal]
main:6: error: "undine.core.text.to_camel_case" is internal to Undine and can change without notice.  [undine-internal]
"""

from undine.core import text
from undine.core.text import to_camel_case

to_camel_case("foo_bar")
text.to_camel_case("foo_bar")
