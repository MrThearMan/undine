"""
### mypy_config
[mypy]
plugins = mypy_django_plugin.main, mypy_undine

[mypy.plugins.django-stubs]
django_settings_module = example_project.project.settings

### out
main:14: error: Argument "one" to "TestDirective" has incompatible type "str"; expected "int"  [arg-type]
main:14: error: Argument "two" to "TestDirective" has incompatible type "str"; expected "int | None"  [arg-type]
"""

from graphql import DirectiveLocation, GraphQLNonNull

from example_project.app import models
from undine import Directive, DirectiveArgument, QueryType
from undine.scalars import GraphQLBigInt


class TestDirective(Directive, locations=[DirectiveLocation.OBJECT]):
    one = DirectiveArgument(GraphQLNonNull(GraphQLBigInt))
    two = DirectiveArgument(GraphQLBigInt)


@TestDirective(one="1", two="1")
class TaskType(QueryType[models.Task]): ...
