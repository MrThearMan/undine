from __future__ import annotations

from http import HTTPStatus
from pathlib import PurePath
from string import Formatter
from typing import TYPE_CHECKING, Any, ClassVar, Self

from graphql import GraphQLError, GraphQLField, GraphQLInt, GraphQLNonNull, GraphQLString

from undine.typing import GraphQLWebSocketCloseCode, UndineErrorCodes

if TYPE_CHECKING:
    from collections.abc import Collection, Generator, Sequence

    from graphql import GraphQLErrorExtensions, Node, Source

    from undine.typing import GQLInfo

__all__ = [
    "EmptyFilterResult",
    "GraphQLErrorGroup",
    "GraphQLPermissionError",
    "GraphQLStatusError",
    "GraphQLValidationError",
]


class ErrorMessageFormatter(Formatter):
    """Formatter for error strings."""

    def format_field(self, value: Any, format_spec: str) -> str:
        from undine.core.text import comma_sep_str, dotpath  # noqa: PLC0415

        # Render paths consistently across platforms.
        if isinstance(value, PurePath):
            value = value.as_posix()

        if format_spec == "dotpath":
            return dotpath(value)
        if format_spec == "module":
            return value.__module__
        if format_spec == "name":
            return value.__name__
        if format_spec == "qualname":
            return value.__qualname__
        if format_spec == "type":
            return type(value).__name__
        if format_spec == "comma_sep_or":
            return comma_sep_str(value, last_sep="or", quote=True)
        if format_spec == "comma_sep_and":
            return comma_sep_str(value, last_sep="and", quote=True)

        return super().format_field(value, format_spec)


class ContinueConsumer(Exception):  # noqa: N818
    """Raised in SSE integration to keep consumer alive for streaming responses."""


class NoRequestCaching(Exception):  # noqa: N818
    """Raised in RequestCacheCalculator to escape early if no caching is needed."""


# Undine Errors


class UndineError(Exception):
    """Base class for all undine errors."""

    msg: ClassVar[str] = ""
    error_formatter = ErrorMessageFormatter()

    def __init__(
        self,
        msg: str = "",
        **kwargs: Any,
    ) -> None:
        msg = msg or self.msg
        if kwargs:
            msg = self.error_formatter.format(msg, **kwargs)
        super().__init__(msg)


class UndineErrorGroup(ExceptionGroup):
    """Base class for all undine exception groups."""

    msg: ClassVar[str] = ""
    error_formatter = ErrorMessageFormatter()

    def __new__(
        cls,
        errors: Sequence[Exception],
        *,
        msg: str = "",
        **kwargs: Any,
    ) -> Self:
        msg = msg or cls.msg
        if kwargs:
            msg = cls.error_formatter.format(msg, **kwargs)
        return super().__new__(UndineErrorGroup, msg, errors)  # type: ignore[return-value]

    def __init__(self, errors: Sequence[Exception], *, msg: str = "", **kwargs: Any) -> None:
        super().__init__(msg, errors)

    def flatten(self) -> Generator[Exception, None, None]:
        """Flatten the errors inside the `UndineErrorGroup`."""
        for error in self.exceptions:
            if isinstance(error, UndineErrorGroup):
                yield from error.flatten()
            elif isinstance(error, Exception):  # pragma: no branch
                yield error


class BulkMutateNeedsImplementationError(UndineError):
    """Error raised if a MutationType '__bulk_mutate__' method is not implemented when it should be."""

    msg = "Must implement '{mutation_type}.__bulk_mutate__' to handle related inputs"


class ChannelLayerMissingError(UndineError):
    """Error raised if a channel layer is needed but none has been configured."""

    msg = "No channel layer has been configured for the alias {alias!r}"


class DirectiveLocationError(UndineError):
    """Error raised if Directive is passed to a location it cannot be used in."""

    msg = "Directive {directive!r} is not allowed in {location.name!r}"


class DirectiveRepeatedError(UndineError):
    """Error raised if Directive is passed multiple times to one location when it is not repeatable."""

    msg = "Directive {directive!r} is not repeatable"


class DirectiveVersionError(UndineError):
    """Error raised if a federation directive is used against a lower `FEDERATION_VERSION` setting."""

    msg = "Federation directive '@{directive}' requires 'FEDERATION_VERSION' to be at least {min_version!r}."


class EmptyFilterResult(UndineError):  # noqa: N818
    """Error that should be raised when using a filter should result in an empty queryset."""

    msg = "Filter result should be null."


class ExpressionMultipleOutputFieldError(UndineError):
    """Error raised if an expression has multiple possible output fields."""

    msg = (
        "Could not determine an output field for expression {expr!r}. "
        "Got multiple possible output fields: {output_fields}."
    )


class ExpressionNoOutputFieldError(UndineError):
    """Error raised if an output field cannot be determined for an expression."""

    msg = (
        "Could not determine an output field for expression {expr!r}. "
        "No output field found from any source expressions."
    )


class FederationEntitiesFieldConflictError(UndineError):
    """Error raised if the user's query type already declares an '_entities' entrypoint."""

    msg = (
        "Cannot inject federation '_entities' field: query type '{query:dotpath}' already "
        "declares an '_entities' entrypoint."
    )


class FederationFeatureVersionError(UndineError):
    """Error raised if a federation feature is used against a lower `FEDERATION_VERSION` setting."""

    msg = "Federation feature {feature!r} requires 'FEDERATION_VERSION' to be at least {min_version!r}."


class FederationFieldSetTooComplexError(UndineError):
    """Error raised if a `@KeyDirective` `fields` FieldSet is too complex for the default resolver."""

    msg = (
        "'@key(fields: {fields!r})' on '{cls:dotpath}' contains a compound key, a nested selection or field alias, "
        "which the default '__resolve_reference__' does not support. "
        "Define '__resolve_reference__' as a classmethod on the class to handle this key."
    )


class FederationKeyRequiresCustomResolverError(UndineError):
    """Error raised if a `@KeyDirective` `fields` token cannot be mapped to a declared field."""

    msg = (
        "'@key(fields: {fields!r})' on '{cls:dotpath}' references field {token!r}, "
        "which is not declared on the class. "
        "Define '__resolve_reference__' as a classmethod on the class to handle this key."
    )


class FederationMultipleKeysRequireCustomResolverError(UndineError):
    """Error raised if a `QueryType` has multiple resolvable `@KeyDirective`s without a custom resolver."""

    msg = (
        "'{cls:dotpath}' has zero or multiple resolvable '@key' directives. "
        "Define '__resolve_reference__' as a classmethod on the class to handle this."
    )


class FederationRequiresNonExternalFieldError(UndineError):
    """Error raised if a `@RequiresDirective` on a `FederationField` references a non-`@external` field."""

    msg = (
        "'@requires(fields: {fields!r})' on '{cls:dotpath}.{name}' references field {token!r}, "
        "which is not marked with '@external'. "
        "Fields listed in '@requires' must carry '@ExternalDirective()' on the same 'FederationType'."
    )


class FederationRequiresUnknownFieldError(UndineError):
    """Error raised if a `@RequiresDirective` on a `FederationField` references an unknown field."""

    msg = (
        "'@requires(fields: {fields!r})' on '{cls:dotpath}.{name}' references field {token!r}, "
        "which is not declared as a 'FederationField' on the 'FederationType'."
    )


class FederationServiceFieldConflictError(UndineError):
    """Error raised if the user's query type already declares a '_service' entrypoint."""

    msg = (
        "Cannot inject federation '_service' field: query type '{query:dotpath}' already "
        "declares a '_service' entrypoint."
    )


class FunctionDispatcherError(UndineError):
    """Error raised for `FunctionDispatcher` errors."""


class FunctionDispatcherImplementationNotFoundError(FunctionDispatcherError):
    """Error raised when `FunctionDispatcher` cannot find an implementation for a given key."""

    msg = "'{name}' doesn't contain an implementation for {key!r} (type: {cls:dotpath})."


class FunctionDispatcherImproperLiteralError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    with a Literal that has an invalid value.
    """

    msg = "Literal argument must be a string, integer, bytes, boolean, enum, or None, got {arg!r}."


class FunctionDispatcherNoArgumentAnnotationError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    with a function that doesn't have a type hint for its first argument.
    """

    msg = (
        "Function '{func_name}' must have a type hint for its first argument so that it can be registered for '{name}'."
    )


class FunctionDispatcherNoArgumentsError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    with a function that doesn't have any arguments.
    """

    msg = "Function '{func_name}' must have at least one argument so that it can be registered for '{name}'."


class FunctionDispatcherNonRuntimeProtocolError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    with a protocol that hasn't been decorated with `@runtime_checkable`.
    """

    msg = "Protocol '{name}' is not a runtime checkable protocol."


class FunctionDispatcherRegistrationError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    that is something other than a function.
    """

    msg = "Can only register functions with '{name}'. Got {value!r}."


class FunctionDispatcherUnknownArgumentError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    with an unknown argument type.
    """

    msg = "Unknown argument: {annotation!r}"


class FunctionSignatureParsingError(UndineError):
    """Error raised if a function signature cannot be inspected because a type hint is missing at runtime."""

    msg = (
        "Type '{name}' is not defined in module '{func:module}'. "
        "Check if it's inside a `if TYPE_CHECKING` block or another class/function. "
        "The type needs to be available at the runtime so that the signature of '{func:qualname}' can be inspected."
    )


class GraphQLChoicesEnumNameCollisionError(UndineError):
    """
    Error raised when a CharField-generated choices enum name collides with
    another GraphQL enum (for example a TextChoices class) with different contents.
    """

    msg = (
        "Cannot create GraphQL enum '{name}' from '{source_new}' because a different type "
        "with that name already exists from '{source_existing}'. "
        "Rename one of them, or use TextChoicesField so the field reuses the choices class enum."
    )


class InterfaceFieldDoesNotExistError(UndineError):
    """
    Error raised when a QueryType is trying to inherit a field from an InterfaceType,
    but the field doesn't exist on the Model.
    """

    msg = "Field '{field}' from interface '{interface:dotpath}' does not exist on Model '{model:dotpath}'."


class InterfaceFieldNodeIDError(UndineError):
    """
    Error raised when an InterfaceType is trying to inherit Node, but it has an "id" field
    that is not a `NodeIDField`.
    """

    msg = "Interface '{interface:dotpath}' has a 'id' should use or inherit `undine.relay.node.NodeIDField`."


class InterfaceFieldTypeMismatchError(UndineError):
    """
    Error raised when a QueryType is trying to inherit a field from an InterfaceType,
    but its converted GraphQL type doesn't match the GraphQL type converted from the matching Model field.
    """

    msg = (
        "Field '{field}' from interface '{interface:dotpath}' expects type '{output_type}' "
        "but Model field generated type '{field_type}'"
    )


class InterfaceTypeFieldNotDeclaredError(UndineError):
    """
    Error raised when a `Filter` or `Order` on an `InterfaceType`-level `FilterSet` / `OrderSet`
    references a field that is not declared as an `InterfaceField` on the `InterfaceType`.
    Only fields declared on the interface are guaranteed to exist on all implementing `QueryTypes`.
    """

    msg = (
        "{kind} '{name}' references field '{field_name}' which is not declared as an `InterfaceField` "
        "on `InterfaceType` '{interface:name}'"
    )


class InterfaceTypeModelsDifferentError(UndineError):
    """Error raised when a FilterSet or OrderSet is added to an InterfaceType with different models."""

    msg = "Cannot add a {kind} to an InterfaceType with different models"


class InterfaceTypeRequiresMultipleModelsError(UndineError):
    """Error raised when a FilterSet or OrderSet with a single model is added to an InterfaceType."""

    msg = "Cannot add a {kind} with a single model to an InterfaceType"


class InvalidDocstringParserError(UndineError):
    """Error raised when an invalid docstring parser is provided."""

    msg = "'{cls:dotpath}' does not implement 'DocstringParserProtocol'."


class InvalidEntrypointMutationTypeError(UndineError):
    """Error raised when trying to create an `Entrypoint` using a `MutationType` with an unknown `kind`."""

    msg = (
        "MutationType '{ref:dotpath}' is a '{kind}' MutationType, "
        "but only 'create', 'update', 'delete', or 'custom' MutationTypes can be used in Entrypoints."
    )


class InvalidGraphQLEnumChoiceKeyError(UndineError):
    """Error raised when a choice key is not a valid GraphQL enum value name."""

    msg = (
        "Choice key '{key}' from '{source}' is not a valid GraphQL enum value name. "
        "Names must match /[_A-Za-z][_0-9A-Za-z]*/ and cannot be 'true', 'false', or 'null'."
    )


class InvalidInputMutationTypeError(UndineError):
    """Error raised when trying to create an `Input` using a `MutationType` with a `kind` other than 'related'."""

    msg = (
        "MutationType '{ref:dotpath}' is a '{kind}' MutationType, "
        "but only 'related' MutationTypes can be used as Inputs on other MutationTypes."
    )


class MismatchingModelError(UndineError):
    """
    Error raised if provided model for `FilterSet` or `OrderSet`
    doesn't match model of the given `QueryType`.
    """

    msg = "'{name}' model '{given_model:dotpath}' does not match '{target}' model '{expected_model:dotpath}'."


class MissingCalculationReturnTypeError(UndineError):
    """Error raised if a calculation class doesn't define a return type."""

    msg = (
        "'{name}' must define the calculation return type using the Generic type argument: "
        "e.g. `class {name}(Calculation[int]):`"
    )


class MissingDirectiveArgumentError(UndineError):
    """Error raised if a directive argument is missing."""

    msg = "Missing directive argument '{name}' for directive '{directive:dotpath}'."


class MissingDirectiveLocationsError(UndineError):
    """Error raised if no locations are provided to `Directive`."""

    msg = (
        "'{name}' is missing `locations` keyword argument in its class definition: "
        "e.g. `class {name}(Directive, locations=[DirectiveLocation.FIELD_DEFINITION])`."
    )


class MissingEntrypointRefError(UndineError):
    """Error raised when an entrypoint is missing a reference."""

    msg = "Entrypoint '{name}' in class '{cls:dotpath}' must have a reference."


class MissingFederationFieldRefError(UndineError):
    """Error raised when a `FederationField` is missing a reference."""

    msg = "FederationField '{name}' in class '{cls:dotpath}' must have a reference."


class MissingFederationFieldResolverError(UndineError):
    """Error raised when a `FederationField` cannot be resolved via any of the three-case dispatch rules."""

    msg = (
        "FederationField '{cls:dotpath}.{name}' has no resolver: it is not part of any '@key(fields=...)', "
        "is not marked with '@ExternalDirective()', and no '@{name}.resolve' function was registered. "
        "Add '@{name}.resolve' to provide a resolver."
    )


class MissingFederationKeysError(UndineError):
    """Error raised when a `FederationType` is missing at least one `@KeyDirective`."""

    msg = (
        "'{cls:dotpath}' must be decorated with at least one '@KeyDirective(fields=...)' to be a valid "
        "Federation entity."
    )


class MissingFederationReferenceResolverError(UndineError):
    """Error raised when a `Field` references a `FederationType` but has no resolver."""

    msg = (
        "Field '{cls:dotpath}.{name}' references FederationType '{ref:dotpath}' owned by another subgraph. "
        "Add '@{name}.resolve' that returns a representation dict (e.g. {{'id': ...}}) matching the "
        "entity's '@KeyDirective(fields=...)'."
    )


class MissingFunctionAnnotationsError(UndineError):
    """Error raised if a function is missing type annotations for its parameters."""

    msg = "Missing type hints for parameters {missing:comma_sep_and} in function '{func:dotpath}'."


class MissingFunctionReturnTypeError(UndineError):
    """Error raised if a function is missing a type hint for its return value."""

    msg = "Missing type hint for return value in function '{func:dotpath}'."


class MissingModelGenericError(UndineError):
    """Error raised if no model is provided to `QueryType`, `MutationType`, `FilterSet`, or `OrderSet`."""

    msg = "'{name}' is missing its generic types: `class {name}({cls}[MyModel])`."


class MissingUnionQueryTypeGenericError(UndineError):
    """Error raised if no models are provided to `UnionType`."""

    msg = "'{name}' is missing its generic types: `class {name}(UnionType[QueryType1, QueryType2])`."


class ModelFieldError(UndineError): ...  # pragma: no branch


class ModelFieldDoesNotExistError(ModelFieldError):
    """Error raised if a field does not exist in the given model."""

    msg = "Field '{field}' does not exist in model '{model:dotpath}'."


class ModelFieldNotARelationError(ModelFieldError):
    """Error raised if a field is not a relation in the given model."""

    msg = "Field '{field}' is not a relation in model '{model:dotpath}'."


class ModelFieldNotARelationOfModelError(ModelFieldError):
    """Error raised if a field is not a relation from the given model to the given related model."""

    msg = "Field '{field}' is not a relation from model '{model:dotpath}' to model '{related:dotpath}'."


class MutateNeedsImplementationError(UndineError):
    """Error raised if a MutationType '__mutate__' method is not implemented when it should be."""

    msg = "Must implement '{mutation_type}.__mutate__' to handle related inputs"


class MutationInputDataTypesModuleNotSetError(UndineError):
    """Error raised if the generate_mutation_input_types is run without setting `MUTATION_INPUT_DATA_TYPES_MODULE`."""

    msg = (
        "The `MUTATION_INPUT_DATA_TYPES_MODULE` setting must be set to "
        "a dotted module path before running this command."
    )


class MutationInputDataTypesModuleNoParentError(UndineError):
    """Error raised if module set by `MUTATION_INPUT_DATA_TYPES_MODULE` is not within a package."""

    msg = "Cannot resolve target file for module '{module_path}': path must include at least one package."


class MutationInputDataTypesModuleImportError(UndineError):
    """Error raised if module set by `MUTATION_INPUT_DATA_TYPES_MODULE` cannot be imported."""

    msg = "Cannot resolve parent package '{parent_path}' for module '{module_path}': {error}"


class MutationInputDataTypesModuleParentNotPackageError(UndineError):
    """Error raised if the parent of module set by `MUTATION_INPUT_DATA_TYPES_MODULE` is not a package."""

    msg = "Parent package '{parent_path}' for module '{module_path}' is not a package."


class MutationInputDataTypesModuleNotOverridableError(UndineError):
    """Error raised if the module set by `MUTATION_INPUT_DATA_TYPES_MODULE` is not code-generated."""

    msg = (
        "Refusing to overwrite '{target_path}': its first line does not match the generator marker. "
        "Expected first line: '{marker}'. "
        "Delete the file manually if you are sure it is safe to regenerate."
    )


class MutationTypeInputDataTypesNoMutationTypesError(UndineError):
    """Error raised if mutation type input data generation could not find any mutation types."""

    msg = "No mutation types found in schema"


class MutationTypeKindCannotBeDeterminedError(UndineError):
    """Error raised if mutation type cannot determine its kind automatically."""

    msg = "Cannot determine mutation kind for MutationType '{name}'"


class NoFunctionParametersError(UndineError):
    """Error raised if a function does not contain a parameter to parse type from."""

    msg = "Function '{func:dotpath}' must have at least one argument."


class NotCompatibleWithError(UndineError):
    """Error raised if a given object is not compatible with some other object."""

    msg = "Cannot use '{obj}' with '{other}'"


class PersistedDocumentsNotInstalledError(UndineError):
    """Error raised when a persisted documents setting is on, but the persisted documents app is not installed."""

    msg = "Setting '{setting}' requires 'undine.persisted_documents' in 'INSTALLED_APPS'."


class QueryTypeRequiresSingleModelError(UndineError):
    """Error raised when a FilterSet or OrderSet with multiple models is added to a QueryType."""

    msg = "Cannot add a {kind} with multiple models to a QueryType"


class RegistryDuplicateError(UndineError):
    """Error raised if trying to register a value for the same key twice."""

    msg = "'{registry_name}' already contains a value for '{key}': '{value}'"


class RegistryMissingTypeError(UndineError):
    """Error raised when a Registry doesn't contain an entry for a given key."""

    msg = "'{registry_name}' doesn't contain an entry for '{key}'"


class SchemaVisibilityInvariantError(UndineError):
    """Base class for errors raised when a schema violates a visibility compile-time invariant."""


class QueryRootCannotBeHiddenError(SchemaVisibilityInvariantError):
    """Raised when a `RootType` used as the Query root overrides `__is_visible__`."""

    msg = "Query root type '{query_root:name}' cannot override '__is_visible__'. The Query root must always be visible."


class QueryRootRequiresAlwaysVisibleEntrypointError(SchemaVisibilityInvariantError):
    """Raised when every entrypoint on the Query root has a `@visible` hook."""

    msg = (
        "Query root type '{query_root:name}' must have at least one entrypoint "
        "without a '@visible' hook so that the schema is never fully hidden."
    )


class UnexpectedDirectiveArgumentError(UndineError):
    """Error raised if a directive argument is unexpected."""

    msg = "Unexpected directive arguments for directive '{directive:dotpath}': {kwargs}."


class UnionModelFieldDirectUsageError(UndineError):
    """
    Error raised when trying to create a Filter or an Order from a model field directly,
    but the corresponding FilterSet or OrderSet contains many models.
    """

    msg = "Cannot use model reference when {kind} defined for multiple models"


class UnionModelFieldMismatchError(UndineError):
    """
    Error raised when trying to create a Filter or an Order from a string reference,
    and the corresponding FilterSet or OrderSet contains multiple models,
    but the string references convert to different graphql types.
    """

    msg = (
        "'{ref}' is of type '{type_1}' when converted from model '{model_1:dotpath}' "
        "but of type '{type_2}' when converted from model '{model_2:dotpath}'. "
        "Cannot create a {kind} due to mismatching types."
    )


class UnionTypeModelsDifferentError(UndineError):
    """Error raised when a FilterSet or OrderSet is added to a UnionType with different models."""

    msg = "Cannot add a {kind} to a UnionType with different models"


class UnionTypeMultipleTypesError(FunctionDispatcherError):
    """
    Error raised when trying to register an implementation for a `FunctionDispatcher`
    with a Union type that has more than one non-null type.
    """

    msg = "Union type must have a single non-null type argument, got {args}."


class UnionTypeRequiresMultipleModelsError(UndineError):
    """Error raised when a FilterSet or OrderSet with a single model is added to a UnionType."""

    msg = "Cannot add a {kind} with a single model to a UnionType"


class UnsupportedFederationVersionError(UndineError):
    """Error raised if `FEDERATION_VERSION` is not in `SUPPORTED_FEDERATION_VERSIONS`."""

    msg = (
        "'FEDERATION_VERSION' {version!r} is not supported. Supported versions are: {supported_versions:comma_sep_and}."
    )


# GraphQL Errors


class GraphQLStatusError(GraphQLError):
    """Base error for GraphQL error in Undine."""

    msg: ClassVar[str] = ""
    status: ClassVar[int] = HTTPStatus.INTERNAL_SERVER_ERROR
    code: ClassVar[str | None] = None
    error_formatter = ErrorMessageFormatter()

    def __init__(
        self,
        message: str = "",
        *,
        status: int | None = None,
        code: str | None = None,
        nodes: Collection[Node] | Node | None = None,
        source: Source | None = None,
        positions: Collection[int] | None = None,
        path: Collection[str | int] | None = None,
        original_error: Exception | None = None,
        extensions: GraphQLErrorExtensions | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the GraphQL Error with some extra information.

        :param message: A message describing the Error for debugging purposes.
        :param status: HTTP status code.
        :param code: Unique error code.
        :param nodes: A list of GraphQL AST Nodes corresponding to this error
        :param source: The source GraphQL document for the first location of this error.
        :param positions: A list of character offsets within the source GraphQL document which correspond
                          to this error.
        :param path: A list of field names and array indexes describing the JSON-path into the execution
                     response which corresponds to this error.
        :param original_error: The original error thrown from a field resolver during execution.
        :param extensions: Extension fields to add to the formatted error.
        """
        status = status or self.status
        code = code or self.code

        message = message or self.msg
        if kwargs:
            message = self.error_formatter.format(message, **kwargs)

        extensions = extensions or {}
        extensions["status_code"] = status
        if code is not None:
            extensions["error_code"] = code

        super().__init__(
            message=message,
            nodes=nodes,
            source=source,
            positions=positions,
            path=path,
            original_error=original_error,
            extensions=extensions,
        )

    @staticmethod
    def graphql_fields() -> dict[str, GraphQLField]:
        """Return the GraphQL fields for this error for field unions."""
        return {
            "message": GraphQLField(GraphQLNonNull(GraphQLString)),
            "code": GraphQLField(GraphQLString),
            "status": GraphQLField(GraphQLInt),
        }

    @staticmethod
    def graphql_resolve(root: GraphQLStatusError, info: GQLInfo, **kwargs: Any) -> dict[str, Any]:  # noqa: ARG004
        """Resolve the given GraphQL error for field unions."""
        extensions = root.extensions or {}
        return {
            "message": root.message,
            "code": extensions.get("error_code"),
            "status": extensions.get("status_code"),
        }


class GraphQLErrorGroup(ExceptionGroup):
    """Exception group for GraphQL errors."""

    msg: ClassVar[str] = ""
    error_formatter = ErrorMessageFormatter()

    # Need to override both __new__ and __init__ so that keyword arguments can be used.

    def __new__(
        cls,
        errors: Sequence[GraphQLError | GraphQLErrorGroup],
        *,
        msg: str = "",
        **kwargs: Any,
    ) -> Self:
        msg = msg or cls.msg
        if kwargs:
            msg = cls.error_formatter.format(msg, **kwargs)
        return super().__new__(GraphQLErrorGroup, msg, errors)  # type: ignore[return-value]

    def __init__(self, errors: Sequence[GraphQLError | GraphQLErrorGroup], *, msg: str = "", **kwargs: Any) -> None:
        super().__init__(msg, errors)

    def __str__(self) -> str:
        return "\n\n".join(str(error) for error in self.flatten())

    def flatten(self) -> Generator[GraphQLError, None, None]:
        """Iterate errors while flattening nested errors groups."""
        for error in self.exceptions:
            if isinstance(error, GraphQLErrorGroup):
                yield from error.flatten()
            elif isinstance(error, GraphQLError):
                yield error

    def located(self, path: list[str | int] | None = None, nodes: list[Node] | None = None) -> Self:
        """Set location information to all errors."""
        for error in self.flatten():
            if not error.path:
                error.path = path
            if not error.nodes:
                error.nodes = nodes
        return self


class GraphQLAPQHashInvalidError(GraphQLStatusError):
    """Error raised when automated persisted query is sent with an invalid hash."""

    msg = "Automated Persisted Query hash is invalid."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.APQ_HASH_INVALID


class GraphQLAPQHashMissingError(GraphQLStatusError):
    """Error raised when automated persisted query is sent without a hash."""

    msg = "Automated Persisted Query hash information is missing."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.APQ_HASH_MISSING


class GraphQLAPQNotSupportedError(GraphQLStatusError):
    """Error raised when automated persisted query is not supported."""

    msg = "Automated Persisted Queries are not supported."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.APQ_NOT_SUPPORTED


class GraphQLAPQVersionInvalidError(GraphQLStatusError):
    """Error raised when automated persisted query is sent with an invalid version."""

    msg = "Automated Persisted Query version information is invalid."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.APQ_VERSION_INVALID


class GraphQLAPQVersionMissingError(GraphQLStatusError):
    """Error raised when automated persisted query is sent without a version."""

    msg = "Automated Persisted Query version information is missing."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.APQ_VERSION_MISSING


class GraphQLAPQVersionNotSupportedError(GraphQLStatusError):
    """Error raised when automated persisted query is sent using an unsupported version."""

    msg = "Automated Persisted Query version {version} is not supported."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.APQ_VERSION_NOT_SUPPORTED


class GraphQLAsyncAtomicMutationNotSupportedError(GraphQLStatusError):
    """Error raised when trying to use atomic mutations with async views."""

    msg = "Atomic mutations are not supported when using async views."
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.ASYNC_ATOMIC_MUTATION_NOT_SUPPORTED


class GraphQLAsyncNotSupportedError(GraphQLStatusError):
    """Error raised when a GraphQL request should be resolved asynchronously but server does not support it."""

    msg = "GraphQL execution failed to complete synchronously."
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.ASYNC_NOT_SUPPORTED


class GraphQLCannotUseHTTPForMutationsNonPostRequestError(GraphQLStatusError):
    """Error raised when a mutation operation is executed using HTTP but not sent over HTTP POST."""

    msg = "Cannot use HTTP for mutations if not sent as a POST request."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_HTTP_FOR_MUTATIONS_NON_POST_REQUEST


class GraphQLCannotUseMultipartMixedForMutationsError(GraphQLStatusError):
    """Error raised when a mutation operation is executed over multipart/mixed HTTP."""

    msg = "Cannot use multipart/mixed for mutations."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_MULTIPART_MIXED_FOR_MUTATIONS


class GraphQLCannotUseMultipartMixedForMutationsNonPostRequestError(GraphQLStatusError):
    """Error raised when a mutation operation is executed over multipart/mixed HTTP not sent over HTTP POST."""

    msg = "Cannot use multipart/mixed for mutations if not sent as a POST request."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_MULTIPART_MIXED_FOR_MUTATIONS_NON_POST_REQUEST


class GraphQLCannotUseMultipartMixedForQueriesError(GraphQLStatusError):
    """Error raised when a query operation is executed over multipart/mixed HTTP."""

    msg = "Cannot use multipart/mixed for queries."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_MULTIPART_MIXED_FOR_QUERIES


class GraphQLCannotUseSSEForMutationsError(GraphQLStatusError):
    """Error raised when a mutation operation is executed over Server-Sent Events."""

    msg = "Cannot use Server-Sent Events for mutations."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_SSE_FOR_MUTATIONS


class GraphQLCannotUseSSEForMutationsNonPostRequestError(GraphQLStatusError):
    """Error raised when a mutation operation is executed over Server-Sent Events not sent over HTTP POST."""

    msg = "Cannot use Server-Sent Events for mutations if not sent as a POST request."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_SSE_FOR_MUTATIONS_NON_POST_REQUEST


class GraphQLCannotUseSSEForQueriesError(GraphQLStatusError):
    """Error raised when a query operation is executed over Server-Sent Events."""

    msg = "Cannot use Server-Sent Events for queries."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_SSE_FOR_QUERIES


class GraphQLCannotUseWebSocketsForMutationsError(GraphQLStatusError):
    """Error raised when a mutation operation is executed over WebSockets."""

    msg = "Cannot use WebSockets for mutations."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_WEBSOCKETS_FOR_MUTATIONS


class GraphQLCannotUseWebSocketsForQueriesError(GraphQLStatusError):
    """Error raised when a query operation is executed over WebSockets."""

    msg = "Cannot use WebSockets for queries."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.CANNOT_USE_WEBSOCKETS_FOR_QUERIES


class GraphQLDataLoaderDidNotReturnSortedSequenceError(GraphQLStatusError):
    """Error raised when a data loader returns a non-sorted sequence."""

    msg = "DataLoader returned wrong type of object, got '{got:name}' but expected 'list' or 'tuple'"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.DATA_LOADER_DID_NOT_RETURN_SORTED_SEQUENCE


class GraphQLDataLoaderOutsideOperationError(GraphQLStatusError):
    """Error raised when a data loader is used outside a GraphQL operation."""

    msg = "DataLoader can only be used during a GraphQL operation executed by Undine."
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.DATA_LOADER_OUTSIDE_OPERATION


class GraphQLDataLoaderPrimingError(GraphQLStatusError):
    """Error raised when trying to prime keys and values of different lengths."""

    msg = "Cannot prime DataLoader from {keys} keys to {values} values"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.DATA_LOADER_PRIMING_ERROR


class GraphQLDataLoaderWrongNumberOfValuesReturnedError(GraphQLStatusError):
    """Error raised when a data loader returns the wrong number of values."""

    msg = "Wrong number of values returned from a DataLoader, got {got} but expected {expected}"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.DATA_LOADER_WRONG_NUMBER_OF_VALUES_RETURNED


class GraphQLDuplicatePrimaryKeysError(GraphQLStatusError):
    """Error raised when bulk update receives instances with duplicate primary keys."""

    msg = "Bulk update received instances with duplicate primary keys: {duplicates}."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.DUPLICATE_PRIMARY_KEYS


class GraphQLDuplicateTypeError(GraphQLStatusError):
    """Error raised when trying to create a type in the GraphQL schema with the same name as an existing type."""

    msg = (
        "GraphQL schema already has a known type with the name '{name}': '{type_existing!r}'. "
        "Cannot add a new type '{type_new!r}'."
    )
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.DUPLICATE_TYPE


class GraphQLExecutionTimeoutError(GraphQLStatusError):
    """Error raised when the execution of a GraphQL operation takes longer than allowed."""

    msg = "GraphQL operation execution timed out"
    status = HTTPStatus.REQUEST_TIMEOUT
    code = UndineErrorCodes.EXECUTION_TIMEOUT


class GraphQLFieldNotNullableError(GraphQLStatusError):
    """Error raised when field result is null, but the field is not nullable."""

    msg = "'{typename}.{field_name}' returned null, but field is not nullable."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.FIELD_NOT_NULLABLE


class GraphQLFileNotFoundError(GraphQLStatusError):
    """Error raised when a file is not found in the GraphQL request files map."""

    msg = "File for path '{key}' not found in request files."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.FILE_NOT_FOUND


class GraphQLFilePlacingError(GraphQLStatusError):
    """Error raised when placing uploaded files to request data fails."""

    msg = "Value '{value}' in file map does not lead to a null value."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.FILE_NOT_FOUND


class GraphQLIncrementalDeliveryNotRequestedError(GraphQLStatusError):
    """Error raised when an operation requires incremental delivery, but the client didn't request it."""

    msg = (
        "Executing this GraphQL operation would produce multiple payloads (due to @defer or @stream "
        "directive), but the client did not request incremental delivery. Set the 'Accept' header of "
        "the request to 'multipart/mixed' to receive an incremental response over HTTP."
    )
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.INCREMENTAL_DELIVERY_NOT_REQUESTED


class GraphQLIncrementalDeliveryNotSupportedError(GraphQLStatusError):
    """Error raised when incremental delivery is not supported by the server."""

    msg = "Incremental delivery over HTTP is not supported."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.INCREMENTAL_DELIVERY_NOT_SUPPORTED


class GraphQLInvalidInputDataError(GraphQLStatusError):
    """Error raised when a mutation receives invalid input data for some input."""

    msg = "Invalid input data for field {field_name!r}: {data!r}"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.INVALID_INPUT_DATA


class GraphQLInvalidOrderDataError(GraphQLStatusError):
    """Error raised when a mutation receives invalid order data for an OrderSet."""

    msg = (
        "Order data contains ordering value '{enum_value}' but OrderSet '{orderset:dotpath}' "
        "doesn't have support an order with that name."
    )
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.INVALID_ORDER_DATA


class GraphQLMissingCalculationArgumentError(GraphQLStatusError):
    """Error raised if a calculation argument is missing."""

    msg = "Missing calculation argument '{arg}' for calculation '{name}'."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MISSING_CALCULATION_ARGUMENT


class GraphQLMissingContentTypeError(GraphQLStatusError):
    """Error raised when a request is made without a content type."""

    msg = "Must provide a 'Content-Type' header."
    status = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    code = UndineErrorCodes.CONTENT_TYPE_MISSING


class GraphQLMissingDocumentError(GraphQLStatusError):
    """Error raised if a graphql document could not be found from the request."""

    msg = "Could not find GraphQL document or persisted document based on request data."
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    code = UndineErrorCodes.MISSING_GRAPHQL_DOCUMENT_PARAMETER


class GraphQLMissingDocumentIDError(GraphQLStatusError):
    """Error raised if persisted document id is missing from the request."""

    msg = "Could not find persisted document based on request data."
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    code = UndineErrorCodes.MISSING_GRAPHQL_DOCUMENT_PARAMETER


class GraphQLMissingFileMapError(GraphQLStatusError):
    """Error raised when parsing file upload data doesn't contain a `map` files mapping."""

    msg = "File upload must contain an `map` value."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MISSING_FILE_MAP


class GraphQLMissingInstancesToDeleteError(GraphQLStatusError):
    """Error raised when bulk delete cannot find all instances given to it for deletion."""

    msg = "Expected {given} instances to delete, but found {to_delete}."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MISSING_INSTANCES_TO_DELETE


class GraphQLMissingLookupFieldError(GraphQLStatusError):
    """Error raised when a lookup field is missing from the mutation input data for fetching the mutated instance."""

    msg = (
        "Input data is missing value for the mutation lookup field '{key}'. "
        "Cannot fetch '{model:dotpath}' object for mutation."
    )
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.LOOKUP_VALUE_MISSING


class GraphQLMissingOperationsError(GraphQLStatusError):
    """Error raised when parsing file upload data doesn't contain an `operations` data mapping."""

    msg = "File upload must contain an `operations` value."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MISSING_OPERATIONS


class GraphQLMissingQueryError(GraphQLStatusError):
    """Error raised when query string is missing from the request."""

    msg = "Request data must contain a `query` string describing the graphql document."
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    code = UndineErrorCodes.MISSING_GRAPHQL_QUERY_PARAMETER


class GraphQLModelConstraintViolationError(GraphQLStatusError):
    """Error raised when a mutation violates a model constraint."""

    msg = "Model constraint violation"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MODEL_CONSTRAINT_VIOLATION


class GraphQLModelFieldNotFoundError(GraphQLStatusError):
    """Error raised when a model lookup by a specific field fails to find a matching row."""

    msg = "Field {field!r} with value {value!r} on model '{model:dotpath}' did not match any row."
    status = HTTPStatus.NOT_FOUND
    code = UndineErrorCodes.MODEL_INSTANCE_NOT_FOUND


class GraphQLModelNotFoundError(GraphQLStatusError):
    """Error raised when a model lookup fails to find a matching row."""

    msg = "Primary key {pk!r} on model '{model:dotpath}' did not match any row."
    status = HTTPStatus.NOT_FOUND
    code = UndineErrorCodes.MODEL_INSTANCE_NOT_FOUND


class GraphQLModelsNotFoundError(GraphQLStatusError):
    """Error raised when model lookup doesn't find expected number of matching rows."""

    msg = "Primary keys {missing:comma_sep_and} on model '{model:dotpath}' did not match any row."
    status = HTTPStatus.NOT_FOUND
    code = UndineErrorCodes.MODEL_INSTANCE_NOT_FOUND


class GraphQLMultipleModelsFoundError(GraphQLStatusError):
    """Error raised when model lookup finds multiple matching rows."""

    msg = "Field {field!r} with value {value!r} on model '{model:dotpath}' matched multiple rows."
    status = HTTPStatus.NOT_FOUND
    code = UndineErrorCodes.MULTIPLE_MODEL_INSTANCES_FOUND


class GraphQLMutationInputNotFoundError(GraphQLStatusError):
    """Error raised when mutation receives input data for a field that doesn't exist in the MutationType."""

    msg = (
        "Input data contains data for field '{field_name}' but MutationType '{mutation_type:dotpath}' "
        "doesn't have an input with that name."
    )
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.INVALID_INPUT_DATA


class GraphQLMutationInstanceLimitError(GraphQLStatusError):
    """Error raised when mutation contains too many objects."""

    msg = "Cannot mutate more than {limit} objects in a single request (counted {count})."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MUTATION_TOO_MANY_OBJECTS


class GraphQLMutationTreeModelMismatchError(GraphQLStatusError):
    """Error raised when trying to merge mutation nodes with different models."""

    msg = "Cannot merge MutationNodes for different models: '{model_1:dotpath}' and '{model_2:dotpath}'."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MUTATION_TREE_MODEL_MISMATCH


class GraphQLNodeIDFieldTypeError(GraphQLStatusError):
    """Error raised when a Node request `id` field type is not the Global ID type."""

    msg = "The 'id' field of the object type '{typename}' must be of type 'ID' to comply with the 'Node' interface."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_ID_NOT_GLOBAL_ID


class GraphQLNodeInterfaceMissingError(GraphQLStatusError):
    """Error raised when a Node request ObjectType does not implement the Node interface."""

    msg = "Object type '{typename}' must implement the 'Node' interface."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_INTERFACE_MISSING


class GraphQLNodeInvalidGlobalIDError(GraphQLStatusError):
    """Error raised when a Node request `id` is not a valid Global ID."""

    msg = "'{value}' is not a valid Global ID."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_INVALID_GLOBAL_ID


class GraphQLNodeMissingIDFieldError(GraphQLStatusError):
    """Error raised when a Node request ObjectType does not contain an `id` field."""

    msg = "The object type '{typename}' doesn't have an 'id' field."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_QUERY_TYPE_ID_FIELD_MISSING


class GraphQLNodeObjectTypeMissingError(GraphQLStatusError):
    """Error raised when a Node request `id` is for an ObjectType that does not exist in the schema."""

    msg = "Object type '{typename}' does not exist in schema."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_MISSING_OBJECT_TYPE


class GraphQLNodeQueryTypeMissingError(GraphQLStatusError):
    """Error raised when a Node request ObjectType does not contain an extension for its undine QueryType."""

    msg = "Cannot find undine QueryType from object type '{typename}'."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_QUERY_TYPE_MISSING


class GraphQLNodeTypeNotObjectTypeError(GraphQLStatusError):
    """Error raised when a Node request `id` is for a type that is not an ObjectType."""

    msg = "Node ID type '{typename}' is not an object type."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NODE_TYPE_NOT_OBJECT_TYPE


class GraphQLNoExecutionResultError(GraphQLStatusError):
    """Error raised when no execution result exists after the GraphQL execution."""

    msg = "No execution result after GraphQL operation."
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.NO_EXECUTION_RESULT


class GraphQLOptimizerError(GraphQLStatusError):
    """Error raised during the optimization compilation process."""

    msg = "GraphQL optimization failed."
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.OPTIMIZER_ERROR


class GraphQLPaginationArgumentValidationError(GraphQLStatusError):
    """Error raised for invalid pagination arguments."""

    msg = "Invalid pagination arguments."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.INVALID_PAGINATION_ARGUMENTS


class GraphQLPermissionError(GraphQLStatusError):
    """Error raised when a permission check fails."""

    msg = "Permission denied."  # Users should add their own message.
    status = HTTPStatus.FORBIDDEN
    code = UndineErrorCodes.PERMISSION_DENIED


class GraphQLPersistedDocumentNotFoundError(GraphQLStatusError):
    """Error raised when a persisted document matching some document id does not exist."""

    msg = "Persisted document {document_id!r} not found."
    status = HTTPStatus.NOT_FOUND
    code = UndineErrorCodes.PERSISTED_DOCUMENT_NOT_FOUND


class GraphQLPersistedDocumentsNotSupportedError(GraphQLStatusError):
    """Error raised when trying to execute a persisted document without the correct app installed."""

    msg = "Server does not support persisted documents."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.PERSISTED_DOCUMENTS_NOT_SUPPORTED


class GraphQLPrimaryKeysMissingError(GraphQLStatusError):
    """Error raised when bulk update did not receive primary keys for all input dicts."""

    msg = "Bulk update missing primary keys for objects: Got {got}, expected {expected}."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.PRIMARY_KEYS_MISSING


class GraphQLRelationMultipleInstancesError(GraphQLStatusError):
    """
    Error raised when trying to change the reverse one-to-one relation
    to another instance without changing the current related object.
    Should only happen as a misconfiguration of the related mutation type.
    """

    msg = (
        "Field '{model:dotpath}.{field_name}' is a one-to-one relation, "
        "but trying to set a new instance to it without handling the current instance. "
        "Check if the related mutation action is set to 'ignore', which is not allowed."
    )
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.FIELD_ONE_TO_ONE_CONSTRAINT_VIOLATION


class GraphQLRelationNotNullableError(GraphQLStatusError):
    """Error raised when trying to update a relation to null, but the relation is not nullable."""

    msg = "Field '{model:dotpath}.{field_name}' is not nullable. Existing relation cannot be set to null."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.RELATION_NOT_NULLABLE


class GraphQLRequestDecodingError(GraphQLStatusError):
    """Error raised when a request content cannot be decoded to python data."""

    msg = "Could not decode request."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.REQUEST_DECODING_ERROR


class GraphQLRequestMultipleOperationsNoOperationNameError(GraphQLStatusError):
    """
    Error raised when user tries to execute multiple operations
    through an HTTP GET request without an operation name.
    """

    msg = "Must provide operation name if query contains multiple operations."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.MISSING_OPERATION_NAME


class GraphQLRequestNoOperationError(GraphQLStatusError):
    """Error raised when no operation definition can be found in the request."""

    msg = "Must provide an operation."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.NO_OPERATION


class GraphQLRequestOperationNotFoundError(GraphQLStatusError):
    """Error raised when operation matching given operation name cannot be found in the request."""

    msg = "Unknown operation named '{operation_name}'."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.OPERATION_NOT_FOUND


class GraphQLRequestParseError(GraphQLStatusError):
    """Error raised when a request content cannot be parsed to the expected format."""

    msg = "Could not parse request."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.REQUEST_PARSE_ERROR


class GraphQLScalarConversionError(GraphQLStatusError):
    """Error raised when a value cannot be converted to a GraphQL type."""

    msg = "'{typename}' cannot represent value {value}: {error}"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.SCALAR_CONVERSION_ERROR


class GraphQLScalarInvalidValueError(GraphQLStatusError):
    """Error raised when a scalar cannot parse or serialize a given value."""

    msg = "Value is not a valid {typename}"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.SCALAR_INVALID_VALUE


class GraphQLScalarTypeNotSupportedError(GraphQLStatusError):
    """Error raised when a scalar does not support a given type."""

    msg = "Type '{input_type:dotpath}' is not supported"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.SCALAR_TYPE_NOT_SUPPORTED


class GraphQLSSEOperationAlreadyExistsError(GraphQLStatusError):
    """
    Error raised when an SSE request is trying to execute an operation
    with an ID that already has an operation in the stream.
    """

    msg = "Operation with ID already exists"
    status = HTTPStatus.CONFLICT
    code = UndineErrorCodes.SSE_OPERATION_ALREADY_EXISTS


class GraphQLSSEOperationIdMissingError(GraphQLStatusError):
    """Error raised when an SSE request is missing operationId query parameter."""

    msg = "Operation ID is missing"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.SSE_OPERATION_ID_MISSING


class GraphQLSSESingleConnectionNotAuthenticatedError(GraphQLStatusError):
    """Error raised when an SSE request is unauthenticated."""

    msg = "GraphQL over SSE requires authentication in single connection mode"
    status = HTTPStatus.UNAUTHORIZED
    code = UndineErrorCodes.SSE_SINGLE_CONNECTION_NOT_AUTHENTICATED


class GraphQLSSEStreamAlreadyOpenError(GraphQLStatusError):
    """Error raised when an SSE request is trying to open a stream when it has already been opened."""

    msg = "Stream already open"
    status = HTTPStatus.CONFLICT
    code = UndineErrorCodes.SSE_STREAM_ALREADY_OPEN


class GraphQLSSEStreamNotFoundError(GraphQLStatusError):
    """Error raised for an SSE request when a stream doesn't exist."""

    msg = "Stream not found"
    status = HTTPStatus.NOT_FOUND
    code = UndineErrorCodes.SSE_STREAM_NOT_FOUND


class GraphQLSSEStreamNotOpenError(GraphQLStatusError):
    """Error raised for an SSE request when a stream did not open before the operation timeout."""

    msg = "Operation timed out before stream was opened"
    status = HTTPStatus.CONFLICT
    code = UndineErrorCodes.SSE_STREAM_NOT_OPEN


class GraphQLSSEStreamTokenMissingError(GraphQLStatusError):
    """Error raised for an SSE request when a stream token is missing."""

    msg = "Stream token missing"
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.SSE_STREAM_TOKEN_MISSING


class GraphQLSubscriptionNoEventStreamError(GraphQLStatusError):
    """Error raised when a subscription does not return an event stream."""

    msg = "Subscription did not return an event stream"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.NO_EVENT_STREAM


class GraphQLSubscriptionBacklogFullError(GraphQLStatusError):
    """Error raised when a subscriber cannot keep up with the rate of incoming events."""

    msg = "Subscriber cannot keep up with the rate of incoming events"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.SUBSCRIPTION_BACKLOG_FULL


class GraphQLSubscriptionTimeoutError(GraphQLStatusError):
    """Error raised when a subscription times out."""

    msg = "Subscription timed out"
    status = HTTPStatus.REQUEST_TIMEOUT
    code = UndineErrorCodes.SUBSCRIPTION_TIMEOUT


class GraphQLTooManyFiltersError(GraphQLStatusError):
    """Error raised when too many filters are used for a single `FilterSet`."""

    msg = "{name!r} received {filter_count} filters which is more than the maximum allowed of {max_count}."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.TOO_MANY_FILTERS


class GraphQLTooManyOrdersError(GraphQLStatusError):
    """Error raised when too many orders are used for a single `OrderSet`."""

    msg = "{name!r} received {filter_count} orders which is more than the maximum allowed of {max_count}."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.TOO_MANY_ORDERS


class GraphQLTypedDictAnnotatedIncorrectMetadataError(GraphQLStatusError):
    """Error raised when a TypedDict key is annotated with an incorrect metadata."""

    msg = "TypedDict '{typed_dict:name}' key '{field}' Annotated metadata must be an instance of '{expected:dotpath}'."
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.TYPED_DICT_ANNOTATED_INCORRECT_METADATA


class GraphQLUnexpectedCalculationArgumentError(GraphQLStatusError):
    """Error raised if a calculation argument is unexpected."""

    msg = "Unexpected calculation arguments for field '{name}': {kwargs}."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.UNEXPECTED_CALCULATION_ARGUMENT


class GraphQLUnexpectedError(GraphQLStatusError):
    """Error raised when an unexpected error occurs."""

    msg = "Unexpected error in GraphQL execution"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.UNEXPECTED_ERROR


class GraphQLUnexpectedMultiplePayloadsError(GraphQLStatusError):
    """Error raised when a GraphQL request returns multiple payloads when it shouldn't."""

    msg = (
        "Executing this GraphQL operation would unexpectedly produce multiple payloads "
        "(due to @defer or @stream directive)"
    )
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    code = UndineErrorCodes.UNEXPECTED_MULTIPLE_PAYLOADS


class GraphQLUnionResolveTypeInvalidValueError(GraphQLStatusError):
    """Error raised when a union resolver fails to resolve a type for an invalid value."""

    msg = "Union '{name}' doesn't support {value!r} of type '{value:type}'."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.UNION_RESOLVE_TYPE_INVALID_VALUE


class GraphQLUnionResolveTypeModelNotFoundError(GraphQLStatusError):
    """Error raised when a union resolver fails to resolve a type for a given model."""

    msg = "Union '{name}' doesn't contain a type for model '{model:dotpath}'."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.UNION_RESOLVE_TYPE_MODEL_NOT_FOUND


class GraphQLUnsupportedContentTypeError(GraphQLStatusError):
    """Error raised when a request is made with an unsupported content type."""

    msg = "'{content_type}' is not a supported content type."
    status = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    code = UndineErrorCodes.UNSUPPORTED_CONTENT_TYPE


class GraphQLUnsupportedProtocolForSubscriptionsError(GraphQLStatusError):
    """Error raised when a subscription operation is executed using a protocol that does not support it."""

    msg = "Subscriptions are not supported using this protocol."
    status = HTTPStatus.METHOD_NOT_ALLOWED
    code = UndineErrorCodes.UNSUPPORTED_PROTOCOL_FOR_SUBSCRIPTIONS


class GraphQLValidationAbortedError(GraphQLStatusError):
    """Error raised when the validation step of the GraphQL request is aborted, e.g., due to too many errors."""

    msg = "Too many validation errors, error limit reached. Validation aborted."
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.VALIDATION_ABORTED


class GraphQLValidationError(GraphQLStatusError):
    """Error meant to be raised for validation errors during mutations."""

    msg = "Validation error."  # Users should add their own message.
    status = HTTPStatus.BAD_REQUEST
    code = UndineErrorCodes.VALIDATION_ERROR


# WebSocket errors


class WebSocketError(Exception):
    """Base class for all websocket errors."""

    reason: str
    code: GraphQLWebSocketCloseCode

    error_formatter = ErrorMessageFormatter()

    def __init__(
        self,
        reason: str | None = None,
        code: GraphQLWebSocketCloseCode | int | None = None,
        **kwargs: Any,
    ) -> None:
        reason = reason or self.reason
        if kwargs:
            reason = self.error_formatter.format(reason, **kwargs)

        self.reason = reason
        self.code = GraphQLWebSocketCloseCode(code or self.code)


class WebSocketConnectionClosedError(WebSocketError):
    reason = "Connection closed"
    code = GraphQLWebSocketCloseCode.NORMAL_CLOSURE


class WebSocketConnectionInitAlreadyInProgressError(WebSocketError):
    reason = "Connection initialisation already in progress"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketConnectionInitForbiddenError(WebSocketError):
    reason = "Forbidden"
    code = GraphQLWebSocketCloseCode.FORBIDDEN


class WebSocketConnectionInitTimeoutError(WebSocketError):
    reason = "Connection initialisation timeout"
    code = GraphQLWebSocketCloseCode.CONNECTION_INITIALISATION_TIMEOUT


class WebSocketEmptyMessageError(WebSocketError):
    reason = "Received empty message from client"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInternalServerError(WebSocketError):
    reason = "Internal server error"
    code = GraphQLWebSocketCloseCode.INTERNAL_SERVER_ERROR


class WebSocketInvalidCompleteMessageOperationIdError(WebSocketError):
    reason = "Complete message 'id' must be a string"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInvalidConnectionInitPayloadError(WebSocketError):
    reason = "ConnectionInit 'payload' must be a valid JSON object"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInvalidJSONError(WebSocketError):
    reason = "WebSocket message must be a valid JSON object"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInvalidPingPayloadError(WebSocketError):
    reason = "Ping 'payload' must be a valid JSON object"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInvalidPongPayloadError(WebSocketError):
    reason = "Pong 'payload' must be a valid JSON object"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInvalidSubscribeOperationIdError(WebSocketError):
    reason = "Subscription 'id' must be a string"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketInvalidSubscribePayloadError(WebSocketError):
    reason = "Subscription 'payload' must be a valid JSON object"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketMissingCompleteMessageOperationIdError(WebSocketError):
    reason = "Complete message must contain an 'id' field"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketMissingSubscribeOperationIdError(WebSocketError):
    reason = "Subscribe message must contain an 'id' field"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketMissingSubscribePayloadError(WebSocketError):
    reason = "Subscribe message must contain an 'payload' field"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketSubscriberForOperationIdAlreadyExistsError(WebSocketError):
    reason = "Subscriber for {id} already exists"
    code = GraphQLWebSocketCloseCode.SUBSCRIBER_ALREADY_EXISTS


class WebSocketTooManyInitialisationRequestsError(WebSocketError):
    reason = "Too many initialisation requests"
    code = GraphQLWebSocketCloseCode.TOO_MANY_INITIALISATION_REQUESTS


class WebSocketTypeMissingError(WebSocketError):
    reason = "WebSocket message must contain a 'type' field"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketUnauthorizedError(WebSocketError):
    reason = "Unauthorized"
    code = GraphQLWebSocketCloseCode.UNAUTHORIZED


class WebSocketUnknownMessageTypeError(WebSocketError):
    reason = "Unknown message type: {type!r}"
    code = GraphQLWebSocketCloseCode.BAD_REQUEST


class WebSocketUnsupportedSubProtocolError(WebSocketError):
    reason = "Subprotocol not acceptable"
    code = GraphQLWebSocketCloseCode.SUBPROTOCOL_NOT_ACCEPTABLE


# Undine Warnings


class UndineDeprecationWarning(DeprecationWarning):
    """Base class for all undine deprecation warnings."""

    msg: ClassVar[str] = ""
    error_formatter = ErrorMessageFormatter()

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(self.error_formatter.format(self.msg, **kwargs))


class QueryTypeOptimizationsRenamedWarning(UndineDeprecationWarning):
    """Warning raised if a QueryType overrides the renamed 'QueryType.__optimizations__' method."""

    msg = (
        "'QueryType.__optimizations__' has been renamed to 'QueryType.__optimize__'. "
        "Rename the method in '{query_type:dotpath}'. "
        "Support for '__optimizations__' will be removed in a future release."
    )


class SentrySDK2DeprecationWarning(UndineDeprecationWarning):
    """Warning raised if the Sentry integration is used with sentry-sdk 2.x."""

    msg = (
        "Support for sentry-sdk 2.x in the Sentry integration is deprecated, "
        "and will be removed in a future release. Upgrade to sentry-sdk 3.x."
    )
