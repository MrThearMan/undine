from __future__ import annotations

import dataclasses
import warnings
from typing import TYPE_CHECKING, Any, ClassVar, Unpack

from graphql import DirectiveLocation, GraphQLField, Undefined

from undine.converters import (
    convert_to_description,
    convert_to_field_complexity,
    convert_to_field_ref,
    convert_to_field_resolver,
    convert_to_graphql_argument_map,
    convert_to_graphql_type,
    is_field_nullable,
    is_many,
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
from undine.core.registry import Registry
from undine.core.text import dotpath, get_docstring, to_pascal_case, to_schema_name
from undine.db.instances import get_default_manager
from undine.db.meta import get_model_fields_for_graphql, get_related_name
from undine.directives import CacheRulesDirective, ComplexityDirective, DirectiveList
from undine.exceptions import MissingModelGenericError, QueryTypeOptimizationsRenamedWarning
from undine.gql.error_unions import build_union_with_errors, error_union_resolver_wrapper
from undine.gql.type_registry import get_or_create_graphql_object_type
from undine.parsers.parse_docstring import parse_class_attribute_docstrings
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import Collection, Container

    from django.contrib.contenttypes.fields import GenericForeignKey
    from django.db.models import Model, QuerySet
    from graphql import GraphQLArgumentMap, GraphQLFieldResolver, GraphQLObjectType, GraphQLOutputType

    from undine.filtering import FilterSet
    from undine.optimizer.optimizer import OptimizationData
    from undine.ordering import OrderSet
    from undine.query.interface_type import InterfaceType
    from undine.typing import (
        DjangoRequestProtocol,
        FieldParams,
        FieldPermFunc,
        GQLInfo,
        OptimizerFunc,
        QueryTypeParams,
        RelatedField,
        VisibilityFunc,
    )

__all__ = [
    "Field",
    "LazyGenericForeignKey",
    "LazyRelation",
    "QueryType",
]


class QueryTypeMeta(type):
    """A metaclass that modifies how a `QueryType` is created."""

    # Set in '__new__'
    __model__: type[Model]
    __filterset__: type[FilterSet] | None
    __orderset__: type[OrderSet] | None
    __cache_time__: int | None
    __cache_per_user__: bool
    __field_map__: dict[str, Field]
    __schema_name__: str
    __interfaces__: Collection[type[InterfaceType]]
    __directives__: DirectiveList
    __extensions__: dict[str, Any]
    __attribute_docstrings__: dict[str, str]

    def __new__(
        cls,
        _name: str,
        _bases: tuple[type, ...],
        _attrs: dict[str, Any],
        **kwargs: Unpack[QueryTypeParams],
    ) -> QueryTypeMeta:
        if _name == "QueryType":  # Early return for the `QueryType` class itself.
            return super().__new__(cls, _name, _bases, _attrs)

        try:
            model = QueryTypeMeta.__model__
            del QueryTypeMeta.__model__
        except AttributeError as error:
            raise MissingModelGenericError(name=_name, cls="QueryType") from error

        auto = kwargs.get("auto", undine_settings.AUTOGENERATION)
        exclude = set(kwargs.get("exclude", []))
        if auto:
            exclude |= set(_attrs)
            _attrs |= get_fields_for_model(model, exclude=exclude)

        interfaces = kwargs.get("interfaces", [])

        query_type = super().__new__(cls, _name, _bases, _attrs)

        renamed_optimizations = _attrs.get("__optimizations__")
        if renamed_optimizations is not None:
            warnings.warn(QueryTypeOptimizationsRenamedWarning(query_type=query_type), stacklevel=2)
            if "__optimize__" not in _attrs:
                query_type.__optimize__ = renamed_optimizations  # type: ignore[attr-defined]

        # Members should use `__dunder__` names to avoid name collisions with possible `Field` names.
        query_type.__model__ = model

        query_type.__filterset__ = kwargs.get("filterset")
        if query_type.__filterset__ is not None:
            query_type.__filterset__.__add_to_query_type__(query_type)  # type: ignore[arg-type]

        query_type.__orderset__ = kwargs.get("orderset")
        if query_type.__orderset__ is not None:
            query_type.__orderset__.__add_to_query_type__(query_type)  # type: ignore[arg-type]

        query_type.__field_map__ = get_members(query_type, Field)
        query_type.__schema_name__ = kwargs.get("schema_name", _name)
        query_type.__attribute_docstrings__ = parse_class_attribute_docstrings(query_type)
        query_type.__cache_time__ = kwargs.get("cache_time")
        query_type.__cache_per_user__ = kwargs.get("cache_per_user", False)

        query_type.__interfaces__ = []

        directives = kwargs.get("directives", [])
        query_type.__directives__ = DirectiveList(directives, location=DirectiveLocation.OBJECT)

        query_type.__extensions__ = kwargs.get("extensions", {})
        query_type.__extensions__[undine_settings.QUERY_TYPE_EXTENSIONS_KEY] = query_type

        register = kwargs.get("register", True)
        if register:
            QUERY_TYPE_REGISTRY[model] = query_type  # type: ignore[assignment]

        for name, field in query_type.__field_map__.items():
            field.__connect__(query_type, name)  # type: ignore[arg-type]

        for interface in interfaces:
            interface.__inherit__(query_type)  # type: ignore[arg-type]

        for directive in query_type.__directives__:
            directive.__connected__(query_type)

        return query_type

    def __str__(cls) -> str:
        return undine_settings.SDL_PRINTER.print_object_type(cls.__output_type__())

    def __getitem__[T: Model](cls, model: type[T]) -> type[QueryType[T]]:
        # Note that this should be cleaned up in '__new__',
        # but is not if an error occurs in the class body of the defined 'QueryType'!
        QueryTypeMeta.__model__ = model
        return cls  # type: ignore[return-value]

    def __contains__(cls, item: str) -> bool:
        return item in cls.__field_map__

    def __output_type__(cls) -> GraphQLObjectType:
        """Creates a GraphQL `ObjectType` for this `QueryType`."""
        return get_or_create_graphql_object_type(
            name=cls.__schema_name__,
            fields=FunctionEqualityWrapper(cls.__output_fields__, context=cls),
            interfaces=[interface.__interface__() for interface in cls.__interfaces__],
            description=get_docstring(cls),
            is_type_of=cls.__is_type_of__,
            extensions=cls.__extensions__,
        )

    def __output_fields__(cls) -> dict[str, GraphQLField]:
        """Defer creating fields until all QueryTypes have been registered."""
        return {field.schema_name: field.as_graphql_field() for field in cls.__field_map__.values()}

    def __is_type_of__[T: Model](cls, value: T, info: GQLInfo) -> bool:
        """
        Function for resolving types of abstract GraphQL types like unions.
        Indicates whether the given value belongs to this `QueryType`.
        """
        # Purposely not using `isinstance` here since models can inherit from other models.
        # `__class__` instead of `type()` so that lazy objects like `request.user` match their wrapped model.
        return value.__class__ is cls.__model__


class QueryType[T: Model](metaclass=QueryTypeMeta):
    """
    A class for creating a query in the GraphQL schema based on a Django Model.
    Represents a GraphQL `ObjectType` in the GraphQL schema.

    Must set the Django Model this `QueryType` is for using the Generic type parameter.

    The following parameters can be passed in the class definition:

    `filterset: type[FilterSet] = None`
        `FilterSet` class this `QueryType` uses for filtering.

    `orderset: type[OrderSet] = None`
        `OrderSet` class this `QueryType` uses for ordering.

    `auto: bool = <AUTOGENERATION setting>`
        Whether to add `Field` attributes for all Model fields automatically.

    `exclude: list[str] = []`
        Model fields to exclude from the automatically added `Field` attributes.

    `cache_time: int | None = None`
        How many seconds this `QueryType` can be cached for.

    `cache_per_user: bool = False`
        Whether the `QueryType` is cached per user or not.

    `interfaces: list[type[InterfaceType]] = []`
        Interfaces this `QueryType` should implement.

    `register: bool = True`
        Whether to register the `QueryType` for the given Model.
        Only one `QueryType` can be registered per Model.
        Allows other `QueryTypes` to look up this `QueryType` for linking relations,
        and `MutationTypes` to find out their matching output type.

    `schema_name: str = <class name>`
        Override name for the `ObjectType` for the `QueryType` in the GraphQL schema.

    `directives: list[Directive] = []`
        `Directives` to add to the created `ObjectType`.

    `extensions: dict[str, Any] = {}`
        GraphQL extensions for the created `ObjectType`.

    >>> class TaskType(QueryType[Task]): ...
    """

    # Members should use `__dunder__` names to avoid name collisions with possible `Field` names.

    # Set in metaclass
    __model__: ClassVar[type[Model]]
    __filterset__: ClassVar[type[FilterSet] | None]
    __orderset__: ClassVar[type[OrderSet] | None]
    __cache_time__: ClassVar[int | None]
    __cache_per_user__: ClassVar[bool]
    __field_map__: ClassVar[dict[str, Field]]
    __schema_name__: ClassVar[str]
    __interfaces__: ClassVar[Collection[type[InterfaceType]]]
    __directives__: ClassVar[DirectiveList]
    __extensions__: ClassVar[dict[str, Any]]
    __attribute_docstrings__: ClassVar[dict[str, str]]

    @classmethod
    def __filter_queryset__(cls, queryset: QuerySet[T], info: GQLInfo) -> QuerySet[T]:
        """Filtering that should always be applied when fetching objects through this QueryType."""
        return queryset

    @classmethod
    def __permissions__(cls, instance: T, info: GQLInfo) -> None:
        """Check permissions for accessing an instance through this `QueryType`."""

    @classmethod
    def __optimize__(cls, data: OptimizationData, info: GQLInfo) -> None:
        """
        Hook for modifying the optimization data outside the GraphQL resolver context.
        Can be used to e.g. optimize data for permissions checks.
        """

    @classmethod
    @default_implementation
    def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
        """Determine if the given `QueryType` is visible in the schema."""
        return True

    @classmethod
    def __get_queryset__(cls, info: GQLInfo) -> QuerySet[T]:
        """Base queryset for this `QueryType`."""
        return get_default_manager(cls.__model__).get_queryset()  # type: ignore[return-value]


class Field:
    """
    A class for defining a field for a `QueryType`.
    Represents a field on a GraphQL `ObjectType` for the `QueryType` this is added to.

    >>> class TaskType(QueryType[Task]):
    ...     name = Field()
    """

    def __init__(self, ref: Any = None, **kwargs: Unpack[FieldParams]) -> None:
        """
        Create a new Field.

        :param ref: Reference to build the `Field` from. Must be convertible by the `convert_to_field_ref` function.
                    If not provided, use the name of the attribute this is assigned to in the `QueryType` class.
        :param many: Whether the `Field` should return a non-null list of the referenced type.
        :param nullable: Whether the referenced type can be null.
        :param description: Description for the `Field`.
        :param deprecation_reason: If the `Field` is deprecated, describes the reason for deprecation.
        :param complexity: The complexity of resolving this `Field`.
        :param cache_time: How many seconds this `Field` can be cached for.
        :param cache_per_user: Whether the `Field` is cached per user or not.
        :param field_name: Name of the field in the Django model. If not provided, use the name of the attribute.
        :param schema_name: Actual name of the `Field` in the GraphQL schema. Can be used to alias the `Field`
                            for the schema, or when the desired name is a Python keyword (e.g. `if` or `from`).
        :param errors: List of errors that when raised by the `Field` should be returned as values.
                       If any errors are defined here, the `Field's` return type will be a union with the errors.
        :param directives: GraphQL directives for the `Field`.
        :param extensions: GraphQL extensions for the `Field`.
        """
        self.ref: Any = cache_signature_if_function(ref, depth=1)

        self.many: bool = kwargs.get("many", Undefined)  # type: ignore[assignment]
        self.nullable: bool = kwargs.get("nullable", Undefined)  # type: ignore[assignment]
        self.description: str | None = kwargs.get("description", Undefined)  # type: ignore[assignment]
        self.deprecation_reason: str | None = kwargs.get("deprecation_reason")
        self.complexity: int = kwargs.get("complexity", Undefined)  # type: ignore[assignment]
        self.cache_time: int | None = kwargs.get("cache_time")
        self.cache_per_user: bool = kwargs.get("cache_per_user", False)
        self.field_name: str = kwargs.get("field_name", Undefined)  # type: ignore[assignment]
        self.schema_name: str = kwargs.get("schema_name", Undefined)  # type: ignore[assignment]
        self.errors: list[type[Exception]] = sort_by_mro(kwargs.get("errors", []))

        directives = kwargs.get("directives", [])
        if self.complexity:
            directives.append(ComplexityDirective(value=self.complexity))
        if self.cache_time is not None:
            directives.append(CacheRulesDirective(cache_time=self.cache_time, cache_per_user=self.cache_per_user))

        self.directives = DirectiveList(directives, location=DirectiveLocation.FIELD_DEFINITION)

        self.extensions: dict[str, Any] = kwargs.get("extensions", {})
        self.extensions[undine_settings.FIELD_EXTENSIONS_KEY] = self

        self.resolver_func: GraphQLFieldResolver | None = None
        self.optimizer_func: OptimizerFunc | None = None
        self.permissions_func: FieldPermFunc | None = None
        self.visible_func: VisibilityFunc | None = None

    def __connect__(self, query_type: type[QueryType], name: str) -> None:
        """Connect this `Field` to the given `QueryType` using the given name."""
        self.query_type = query_type
        self.name = name
        self.field_name = self.field_name or name
        self.schema_name = self.schema_name or to_schema_name(name)

        if isinstance(self.ref, str):
            self.field_name = self.ref

        self.ref = convert_to_field_ref(self.ref, caller=self)

        if self.many is Undefined:
            self.many = is_many(self.ref, model=self.query_type.__model__, name=self.field_name)
        if self.nullable is Undefined:
            self.nullable = is_field_nullable(self.ref, caller=self)
        if self.complexity is Undefined and ComplexityDirective not in self.directives:
            self.complexity = convert_to_field_complexity(self.ref, caller=self)
            if self.complexity:
                self.directives.append(ComplexityDirective(value=self.complexity))
        if self.description is Undefined:
            self.description = self.query_type.__attribute_docstrings__.get(name)
            if self.description is None:
                self.description = convert_to_description(self.ref)

        for directive in self.directives:
            directive.__connected__(self)

    def __call__(self, ref: GraphQLFieldResolver, /) -> Field:
        """Called when using as decorator with parenthesis: @Field(...)"""
        self.ref = cache_signature_if_function(ref, depth=1)
        return self

    def __repr__(self) -> str:
        return f"<{dotpath(self.__class__)}(ref={self.ref!r})>"

    def __str__(self) -> str:
        field = self.as_graphql_field()
        return undine_settings.SDL_PRINTER.print_field(self.schema_name, field, indent=False)

    def as_graphql_field(self) -> GraphQLField:
        return GraphQLField(
            type_=self.get_field_type(),
            args=self.get_field_arguments(),
            resolve=self.get_resolver(),
            description=self.description,
            deprecation_reason=self.deprecation_reason,
            extensions=self.extensions,
        )

    def get_field_type(self) -> GraphQLOutputType:
        value = MaybeManyOrNonNull(self.ref, many=self.many, nullable=self.nullable)
        field_type: GraphQLOutputType = convert_to_graphql_type(value, model=self.query_type.__model__)  # type: ignore[assignment]
        if self.errors:
            name = self.query_type.__schema_name__ + to_pascal_case(self.schema_name)
            return build_union_with_errors(name, field_type, self.errors)
        return field_type

    def get_field_arguments(self) -> GraphQLArgumentMap | None:
        return convert_to_graphql_argument_map(self.ref, many=self.many)

    def get_resolver(self) -> GraphQLFieldResolver:
        ref = self.resolver_func if self.resolver_func is not None else self.ref
        resolver = convert_to_field_resolver(ref, caller=self)
        if self.errors:
            return error_union_resolver_wrapper(resolver, self.errors)
        return resolver

    def resolve(self, func: GraphQLFieldResolver | None = None, /) -> GraphQLFieldResolver:
        """
        Decorate a function to add a custom resolver for this Field.

        >>> class TaskType(QueryType[Task]):
        ...     name = Field()
        ...
        ...     @name.resolve
        ...     def resolve_name(self: Task, info: GQLInfo) -> str:
        ...         return self.name
        """
        if func is None:  # Allow `@<field_name>.resolve()`
            return self.resolve
        self.resolver_func = cache_signature_if_function(func, depth=1)
        return func

    def optimize(self, func: OptimizerFunc | None = None, /) -> OptimizerFunc:
        """
        Decorate a function to add custom optimization rules for this Field.

        >>> class TaskType(QueryType[Task]):
        ...     name = Field()
        ...
        ...     @name.optimize
        ...     def optimize_name(self: Field, data: OptimizationData, info: GQLInfo) -> None:
        ...         data.only_fields.add("name")
        """
        if func is None:  # Allow `@<field_name>.optimize()`
            return self.optimize  # type: ignore[return-value]
        self.optimizer_func = get_wrapped_func(func)
        return func

    def permissions(self, func: FieldPermFunc | None = None, /) -> FieldPermFunc:
        """
        Decorate a function to add it as a permission check for this Field.

        >>> class TaskType(QueryType[Task]):
        ...     name = Field()
        ...
        ...     @name.permissions
        ...     def name_permissions(self: Task, info: GQLInfo, value: str) -> None:
        ...         raise GraphQLPermissionError
        """
        if func is None:  # Allow `@<field_name>.permissions()`
            return self.permissions  # type: ignore[return-value]
        self.permissions_func = get_wrapped_func(func)
        return func

    def visible(self, func: VisibilityFunc | None = None, /) -> VisibilityFunc:
        """
        Decorate a function to change the Field's visibility in the schema.
        See the Visibility docs page for details.

        >>> class TaskType(QueryType[Task]):
        ...     name = Field()
        ...
        ...     @name.visible
        ...     def name_visible(self: Field, request: DjangoRequestProtocol) -> bool:
        ...         return False
        """
        if func is None:  # Allow `@<field_name>.visible()`
            return self.visible  # type: ignore[return-value]
        self.visible_func = get_wrapped_func(func)
        return func


def get_fields_for_model(model: type[Model], *, exclude: Container[str] = ()) -> dict[str, Field]:
    """Add undine.Fields for all the given model's fields, except those in the 'exclude' list."""
    result: dict[str, Field] = {}

    for model_field in get_model_fields_for_graphql(model):
        field_name = get_related_name(model_field)  # type: ignore[arg-type]

        is_primary_key = bool(getattr(model_field, "primary_key", False))
        if is_primary_key:
            field_name = "pk"

        if field_name in exclude:
            continue

        result[field_name] = Field(model_field)

    return result


QUERY_TYPE_REGISTRY: Registry[type[Model], type[QueryType]] = Registry()
"""
Maps from a Django Model class to a corresponding `QueryType`.
This allows deferring the creation of field resolvers for related fields,
which would use a `QueryType` that is not created when the field is defined.
"""


@dataclasses.dataclass(frozen=True, slots=True)
class LazyRelation:
    """Represents a lazily evaluated field for a related field."""

    field: RelatedField

    def get_type(self) -> type[QueryType]:

        return QUERY_TYPE_REGISTRY[self.field.related_model]  # type: ignore[index]


@dataclasses.dataclass(frozen=True, slots=True)
class LazyGenericForeignKey:
    """Represents a lazily evaluated Field for a generic foreign key."""

    field: GenericForeignKey

    def get_types(self) -> list[type[QueryType]]:
        from undine.db.meta import generic_relations_for_generic_foreign_key  # noqa: PLC0415

        return [
            QUERY_TYPE_REGISTRY[field.remote_field.related_model]  # type: ignore[index]
            for field in generic_relations_for_generic_foreign_key(self.field)
            if field.remote_field.related_model in QUERY_TYPE_REGISTRY  # type: ignore[operator]
        ]
