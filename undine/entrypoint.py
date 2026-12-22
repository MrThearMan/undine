from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Unpack

from graphql import DirectiveLocation, GraphQLField, Undefined

from undine.converters import (
    convert_to_description,
    convert_to_entrypoint_complexity,
    convert_to_entrypoint_ref,
    convert_to_entrypoint_resolver,
    convert_to_entrypoint_subscription,
    convert_to_graphql_argument_map,
    convert_to_graphql_type,
)
from undine.converters.refs import MaybeManyOrNonNull
from undine.core.reflection import (
    FunctionEqualityWrapper,
    cache_signature_if_function,
    default_implementation,
    get_members,
    get_wrapped_func,
    sort_by_mro,
)
from undine.core.text import dotpath, get_docstring, to_pascal_case, to_schema_name
from undine.directives import CacheRulesDirective, ComplexityDirective, DirectiveList
from undine.gql.error_unions import build_union_with_errors, error_union_resolver_wrapper
from undine.gql.type_registry import get_or_create_graphql_object_type
from undine.parsers.parse_docstring import parse_class_attribute_docstrings
from undine.settings import undine_settings

if TYPE_CHECKING:
    from graphql import GraphQLArgumentMap, GraphQLFieldResolver, GraphQLObjectType, GraphQLOutputType

    from undine.typing import (
        DjangoRequestProtocol,
        EntrypointParams,
        EntrypointPermFunc,
        RootTypeParams,
        VisibilityFunc,
    )

__all__ = [
    "Entrypoint",
    "RootType",
    "apply_default_cache_time",
]


def apply_default_cache_time(root_type: type[RootType]) -> None:
    """Give each `Entrypoint` in the given `RootType` the default cache time if it doesn't set one."""
    default_cache_time: int | None = undine_settings.ENTRYPOINT_DEFAULT_CACHE_TIME or None
    if default_cache_time is None:
        return

    for entrypoint in root_type.__entrypoint_map__.values():
        if entrypoint.cache_time is not None:
            continue

        directive = CacheRulesDirective(cache_time=default_cache_time, cache_per_user=entrypoint.cache_per_user)
        entrypoint.directives.append(directive)
        directive.__connected__(entrypoint)


class RootTypeMeta(type):
    """A metaclass that modifies how a `RootType` is created."""

    # Set in '__new__'
    __entrypoint_map__: dict[str, Entrypoint]
    __schema_name__: str
    __directives__: DirectiveList
    __extensions__: dict[str, Any]
    __attribute_docstrings__: dict[str, str]

    def __new__(
        cls,
        _name: str,
        _bases: tuple[type, ...],
        _attrs: dict[str, Any],
        **kwargs: Unpack[RootTypeParams],
    ) -> RootTypeMeta:
        if _name == "RootType":  # Early return for the `RootType` class itself.
            return super().__new__(cls, _name, _bases, _attrs)

        root_type = super().__new__(cls, _name, _bases, _attrs)

        # Members should use `__dunder__` names to avoid name collisions with possible `Entrypoint` names.
        root_type.__entrypoint_map__ = get_members(root_type, Entrypoint)
        root_type.__schema_name__ = kwargs.get("schema_name", _name)
        root_type.__attribute_docstrings__ = parse_class_attribute_docstrings(root_type)

        directives = kwargs.get("directives", [])
        root_type.__directives__ = DirectiveList(directives, location=DirectiveLocation.OBJECT)

        root_type.__extensions__ = kwargs.get("extensions", {})
        root_type.__extensions__[undine_settings.ROOT_TYPE_EXTENSIONS_KEY] = root_type

        for name, entrypoint in root_type.__entrypoint_map__.items():
            entrypoint.__connect__(root_type, name)  # type: ignore[arg-type]

        for directive in root_type.__directives__:
            directive.__connected__(root_type)

        return root_type

    def __str__(cls) -> str:
        return undine_settings.SDL_PRINTER.print_object_type(cls.__output_type__())

    def __contains__(cls, item: str) -> bool:
        return item in cls.__entrypoint_map__

    def __output_type__(cls) -> GraphQLObjectType:
        """Creates the GraphQL `ObjectType` for this `RootType`."""
        return get_or_create_graphql_object_type(
            name=cls.__schema_name__,
            fields=FunctionEqualityWrapper(cls.__output_fields__, context=cls),
            description=get_docstring(cls),
            extensions=cls.__extensions__,
        )

    def __output_fields__(cls) -> dict[str, GraphQLField]:
        return {
            entrypoint.schema_name: entrypoint.as_graphql_field()  # ...
            for entrypoint in cls.__entrypoint_map__.values()
        }


class RootType(metaclass=RootTypeMeta):
    """
    A class for creating a new `RootType` with `Entrypoints`.
    Represents a GraphQL `GraphQLObjectType` at the root of the GraphQL schema.

    The following parameters can be passed in the class definition:

    `schema_name: str = <class name>`
        Override name for the `ObjectType` for this `RootType` in the GraphQL schema.

    `directives: list[Directive] = []`
        `Directives` to add to the created `ObjectType`.

    `extensions: dict[str, Any] = {}`
        GraphQL extensions for the created `ObjectType`.

    >>> class TaskType(QueryType[Task]): ...
    >>>
    >>> class Query(RootType):
    ...     tasks = Entrypoint(TaskType, many=True)
    """

    # Members should use `__dunder__` names to avoid name collisions with possible `Entrypoint` names.

    # Set in metaclass
    __entrypoint_map__: ClassVar[dict[str, Entrypoint]]
    __schema_name__: ClassVar[str]
    __directives__: ClassVar[DirectiveList]
    __extensions__: ClassVar[dict[str, Any]]
    __attribute_docstrings__: ClassVar[dict[str, str]]

    @classmethod
    @default_implementation
    def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
        """Determine if the given `RootType` is visible in the schema. Note: Query `RootType` cannot be hidden."""
        return True


class Entrypoint:
    """
    A class for creating new fields in the `RootTypes` of the GraphQL schema.
    These are the "entry points" at the top level of the GraphQL schema.

    >>> class TaskType(QueryType[Task]): ...
    >>>
    >>> class Query(RootType):
    ...     tasks = Entrypoint(TaskType, many=True)
    """

    def __init__(self, ref: Any = Undefined, **kwargs: Unpack[EntrypointParams]) -> None:
        """
        Create a new `Entrypoint`.

        :param ref: The reference to use for the `Entrypoint`.
        :param many: Whether the `Entrypoint` should return a non-null list of the referenced type.
        :param nullable: Whether the referenced type can be null.
        :param limit: For list Entrypoints, limits the number of objects that are fetched.
        :param description: Description for the `Entrypoint`.
        :param deprecation_reason: If the `Entrypoint` is deprecated, describes the reason for deprecation.
        :param complexity: The complexity of resolving this `Entrypoint` (not the entire query!).
        :param cache_time: How many seconds this `Entrypoint` can be cached for.
        :param cache_per_user: Whether the `Entrypoint` is cached per user or not.
        :param schema_name: Actual name in the GraphQL schema. Only needed if argument name is a python keyword.
        :param errors: List of errors that when raised by the `Entrypoint` should be returned as values.
                       If any errors are defined here, the `Entrypoint's` return type will be a union with the errors.
        :param directives: GraphQL directives for the `Entrypoint`.
        :param extensions: GraphQL extensions for the `Entrypoint`.
        """
        self.ref: Any = cache_signature_if_function(ref, depth=1)

        self.many: bool = kwargs.get("many", False)
        self.nullable: bool = kwargs.get("nullable", False)
        self.limit: int | None = kwargs.get("limit", undine_settings.LIST_ENTRYPOINT_LIMIT)
        self.description: str | None = kwargs.get("description", Undefined)  # type: ignore[assignment]
        self.deprecation_reason: str | None = kwargs.get("deprecation_reason")
        self.complexity: int = kwargs.get("complexity", Undefined)  # type: ignore[assignment]
        self.cache_time: int | None = kwargs.get("cache_time")
        self.cache_per_user: bool = kwargs.get("cache_per_user", False)
        self.schema_name: str = kwargs.get("schema_name", Undefined)  # type: ignore[assignment]
        self.errors: list[type[Exception]] = sort_by_mro(kwargs.get("errors", []))

        directives = kwargs.get("directives", [])
        if self.complexity:
            directives.append(ComplexityDirective(value=self.complexity))
        if self.cache_time is not None:
            directives.append(CacheRulesDirective(cache_time=self.cache_time, cache_per_user=self.cache_per_user))

        self.directives = DirectiveList(directives, location=DirectiveLocation.FIELD_DEFINITION)

        self.extensions: dict[str, Any] = kwargs.get("extensions", {})
        self.extensions[undine_settings.ENTRYPOINT_EXTENSIONS_KEY] = self

        self.resolver_func: GraphQLFieldResolver | None = None
        self.permissions_func: EntrypointPermFunc | None = None
        self.visible_func: VisibilityFunc | None = None

    def __connect__(self, root_type: type[RootType], name: str) -> None:
        """Connect this `Entrypoint` to the given `RootType` using the given name."""
        self.root_type = root_type
        self.name = name
        self.schema_name = self.schema_name or to_schema_name(name)

        self.ref = convert_to_entrypoint_ref(self.ref, caller=self)

        if self.complexity is Undefined and ComplexityDirective not in self.directives:
            self.complexity = convert_to_entrypoint_complexity(self.ref, caller=self)
            if self.complexity:
                self.directives.append(ComplexityDirective(value=self.complexity))

        if self.description is Undefined:
            self.description = self.root_type.__attribute_docstrings__.get(name)
            if self.description is None:
                self.description = convert_to_description(self.ref)

        for directive in self.directives:
            directive.__connected__(self)

    def __call__(self, ref: GraphQLFieldResolver, /) -> Entrypoint:
        """Called when using as decorator with parenthesis: @Entrypoint()"""
        self.ref = cache_signature_if_function(ref, depth=1)
        return self

    def __repr__(self) -> str:
        return f"<{dotpath(self.__class__)}(ref={self.ref!r})>"

    def __str__(self) -> str:
        field = self.as_graphql_field()
        return undine_settings.SDL_PRINTER.print_field(self.schema_name, field, indent=False)

    def __default_cache_time__(self) -> int:
        """Cache time for a `CacheRulesDirective` on this `Entrypoint` that doesn't set one."""
        return undine_settings.ENTRYPOINT_DEFAULT_CACHE_TIME

    def as_graphql_field(self) -> GraphQLField:
        return GraphQLField(
            type_=self.get_field_type(),
            args=self.get_field_arguments(),
            resolve=self.get_resolver(),
            subscribe=self.get_subscription(),
            description=self.description,
            deprecation_reason=self.deprecation_reason,
            extensions=self.extensions,
        )

    def get_field_type(self) -> GraphQLOutputType:
        value = MaybeManyOrNonNull(self.ref, many=self.many, nullable=self.nullable)
        entrypoint_type: GraphQLOutputType = convert_to_graphql_type(value, model=None)  # type: ignore[assignment]
        if self.errors:
            name = self.root_type.__schema_name__ + to_pascal_case(self.schema_name)
            return build_union_with_errors(name, entrypoint_type, self.errors)
        return entrypoint_type

    def get_field_arguments(self) -> GraphQLArgumentMap:
        if self.resolver_func is not None:
            return convert_to_graphql_argument_map(self.resolver_func, many=self.many, entrypoint=True)
        return convert_to_graphql_argument_map(self.ref, many=self.many, entrypoint=True)

    def get_resolver(self) -> GraphQLFieldResolver:
        ref = self.resolver_func if self.resolver_func is not None else self.ref
        resolver = convert_to_entrypoint_resolver(ref, caller=self)
        if self.errors:
            return error_union_resolver_wrapper(resolver, self.errors)
        return resolver

    def get_subscription(self) -> GraphQLFieldResolver | None:
        return convert_to_entrypoint_subscription(self.ref, caller=self)

    def resolve(self, func: GraphQLFieldResolver | None = None, /) -> GraphQLFieldResolver:
        """
        Decorate a function to add a custom resolver for this Entrypoint.

        >>> class Query(RootType):
        ...     task = Entrypoint(TaskType, many=True)
        ...
        ...     @task.resolve
        ...     def resolve_task(self: Any, info: GQLInfo) -> list[Task]:
        ...         qs = Task.objects.filter(name__icontains="foo")
        ...         return optimize_sync(qs, info)
        """
        if func is None:  # Allow `@<entrypoint_name>.resolve()`
            return self.resolve
        self.resolver_func = cache_signature_if_function(func, depth=1)
        return func

    def permissions(self, func: EntrypointPermFunc | None = None, /) -> EntrypointPermFunc:
        """
        Decorate a function to add it as a permission check for this Entrypoint.

        >>> class Query(RootType):
        ...     task = Entrypoint(TaskType, many=True)
        ...
        ...     @task.permissions
        ...     def task_permissions(self: Any, info: GQLInfo, task: Task) -> None:
        ...         raise GraphQLPermissionError
        """
        if func is None:  # Allow `@<entrypoint_name>.permissions()`
            return self.permissions  # type: ignore[return-value]
        self.permissions_func = get_wrapped_func(func)
        return func

    def visible(self, func: VisibilityFunc | None = None, /) -> VisibilityFunc:
        """
        Decorate a function to change the Entrypoint's visibility in the schema.
        See the Visibility docs page for details.

        >>> class Query(RootType):
        ...     task = Entrypoint(TaskType, many=True)
        ...
        ...     @task.visible
        ...     def task_visible(self: Entrypoint, request: DjangoRequestProtocol) -> bool:
        ...         return False
        """
        if func is None:  # Allow `@<entrypoint_name>.visible()`
            return self.visible  # type: ignore[return-value]
        self.visible_func = get_wrapped_func(func)
        return func
