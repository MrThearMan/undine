from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

import pytest
from django.db.models import Q
from django.db.models.fields import CharField
from graphql import DirectiveLocation, GraphQLError, NameNode

from example_project.app.models import Project, Task
from tests.helpers import mock_gql_info, parametrize_helper
from undine import Entrypoint
from undine.exceptions import (
    BulkMutateNeedsImplementationError,
    DirectiveLocationError,
    DirectiveRepeatedError,
    DirectiveVersionError,
    EmptyFilterResult,
    ErrorMessageFormatter,
    ExpressionMultipleOutputFieldError,
    ExpressionNoOutputFieldError,
    FederationEntitiesFieldConflictError,
    FederationFeatureVersionError,
    FederationFieldSetTooComplexError,
    FederationKeyRequiresCustomResolverError,
    FederationMultipleKeysRequireCustomResolverError,
    FederationRequiresNonExternalFieldError,
    FederationRequiresUnknownFieldError,
    FederationServiceFieldConflictError,
    FunctionDispatcherImplementationNotFoundError,
    FunctionDispatcherImproperLiteralError,
    FunctionDispatcherNoArgumentAnnotationError,
    FunctionDispatcherNoArgumentsError,
    FunctionDispatcherNonRuntimeProtocolError,
    FunctionDispatcherRegistrationError,
    FunctionDispatcherUnknownArgumentError,
    FunctionSignatureParsingError,
    GraphQLAPQHashInvalidError,
    GraphQLAPQHashMissingError,
    GraphQLAPQNotSupportedError,
    GraphQLAPQVersionInvalidError,
    GraphQLAPQVersionMissingError,
    GraphQLAPQVersionNotSupportedError,
    GraphQLAsyncAtomicMutationNotSupportedError,
    GraphQLAsyncNotSupportedError,
    GraphQLCannotUseHTTPForMutationsNonPostRequestError,
    GraphQLCannotUseMultipartMixedForMutationsError,
    GraphQLCannotUseMultipartMixedForMutationsNonPostRequestError,
    GraphQLCannotUseMultipartMixedForQueriesError,
    GraphQLCannotUseSSEForMutationsError,
    GraphQLCannotUseSSEForMutationsNonPostRequestError,
    GraphQLCannotUseSSEForQueriesError,
    GraphQLCannotUseWebSocketsForMutationsError,
    GraphQLCannotUseWebSocketsForQueriesError,
    GraphQLChoicesEnumNameCollisionError,
    GraphQLDataLoaderDidNotReturnSortedSequenceError,
    GraphQLDataLoaderOutsideOperationError,
    GraphQLDataLoaderPrimingError,
    GraphQLDataLoaderWrongNumberOfValuesReturnedError,
    GraphQLDuplicatePrimaryKeysError,
    GraphQLDuplicateTypeError,
    GraphQLErrorGroup,
    GraphQLExecutionTimeoutError,
    GraphQLFieldNotNullableError,
    GraphQLFileNotFoundError,
    GraphQLFilePlacingError,
    GraphQLIncrementalDeliveryNotRequestedError,
    GraphQLIncrementalDeliveryNotSupportedError,
    GraphQLInvalidInputDataError,
    GraphQLInvalidOrderDataError,
    GraphQLMissingCalculationArgumentError,
    GraphQLMissingContentTypeError,
    GraphQLMissingDocumentError,
    GraphQLMissingDocumentIDError,
    GraphQLMissingFileMapError,
    GraphQLMissingInstancesToDeleteError,
    GraphQLMissingLookupFieldError,
    GraphQLMissingOperationsError,
    GraphQLMissingQueryError,
    GraphQLModelConstraintViolationError,
    GraphQLModelFieldNotFoundError,
    GraphQLModelNotFoundError,
    GraphQLModelsNotFoundError,
    GraphQLMultipleModelsFoundError,
    GraphQLMutationInputNotFoundError,
    GraphQLMutationInstanceLimitError,
    GraphQLMutationTreeModelMismatchError,
    GraphQLNodeIDFieldTypeError,
    GraphQLNodeInterfaceMissingError,
    GraphQLNodeInvalidGlobalIDError,
    GraphQLNodeMissingIDFieldError,
    GraphQLNodeObjectTypeMissingError,
    GraphQLNodeQueryTypeMissingError,
    GraphQLNodeTypeNotObjectTypeError,
    GraphQLNoExecutionResultError,
    GraphQLOptimizerError,
    GraphQLPaginationArgumentValidationError,
    GraphQLPermissionError,
    GraphQLPersistedDocumentNotFoundError,
    GraphQLPersistedDocumentsNotSupportedError,
    GraphQLPrimaryKeysMissingError,
    GraphQLRelationMultipleInstancesError,
    GraphQLRelationNotNullableError,
    GraphQLRequestDecodingError,
    GraphQLRequestMultipleOperationsNoOperationNameError,
    GraphQLRequestNoOperationError,
    GraphQLRequestOperationNotFoundError,
    GraphQLRequestParseError,
    GraphQLScalarConversionError,
    GraphQLScalarInvalidValueError,
    GraphQLScalarTypeNotSupportedError,
    GraphQLSSEOperationAlreadyExistsError,
    GraphQLSSEOperationIdMissingError,
    GraphQLSSESingleConnectionNotAuthenticatedError,
    GraphQLSSEStreamAlreadyOpenError,
    GraphQLSSEStreamNotFoundError,
    GraphQLSSEStreamNotOpenError,
    GraphQLSSEStreamTokenMissingError,
    GraphQLStatusError,
    GraphQLSubscriptionNoEventStreamError,
    GraphQLSubscriptionTimeoutError,
    GraphQLTooManyFiltersError,
    GraphQLTooManyOrdersError,
    GraphQLTypedDictAnnotatedIncorrectMetadataError,
    GraphQLUnexpectedCalculationArgumentError,
    GraphQLUnexpectedError,
    GraphQLUnexpectedMultiplePayloadsError,
    GraphQLUnionResolveTypeInvalidValueError,
    GraphQLUnionResolveTypeModelNotFoundError,
    GraphQLUnsupportedContentTypeError,
    GraphQLUnsupportedProtocolForSubscriptionsError,
    GraphQLValidationAbortedError,
    GraphQLValidationError,
    InterfaceFieldDoesNotExistError,
    InterfaceFieldNodeIDError,
    InterfaceFieldTypeMismatchError,
    InterfaceTypeFieldNotDeclaredError,
    InterfaceTypeModelsDifferentError,
    InterfaceTypeRequiresMultipleModelsError,
    InvalidDocstringParserError,
    InvalidEntrypointMutationTypeError,
    InvalidGraphQLEnumChoiceKeyError,
    InvalidInputMutationTypeError,
    MismatchingModelError,
    MissingCalculationReturnTypeError,
    MissingDirectiveArgumentError,
    MissingDirectiveLocationsError,
    MissingEntrypointRefError,
    MissingFederationFieldRefError,
    MissingFederationFieldResolverError,
    MissingFederationKeysError,
    MissingFederationReferenceResolverError,
    MissingFunctionAnnotationsError,
    MissingFunctionReturnTypeError,
    MissingModelGenericError,
    MissingUnionQueryTypeGenericError,
    ModelFieldDoesNotExistError,
    ModelFieldNotARelationError,
    ModelFieldNotARelationOfModelError,
    MutateNeedsImplementationError,
    MutationInputDataTypesModuleImportError,
    MutationInputDataTypesModuleNoParentError,
    MutationInputDataTypesModuleNotOverridableError,
    MutationInputDataTypesModuleNotSetError,
    MutationInputDataTypesModuleParentNotPackageError,
    MutationTypeInputDataTypesNoMutationTypesError,
    MutationTypeKindCannotBeDeterminedError,
    NoFunctionParametersError,
    NotCompatibleWithError,
    QueryRootCannotBeHiddenError,
    QueryRootRequiresAlwaysVisibleEntrypointError,
    QueryTypeRequiresSingleModelError,
    RegistryDuplicateError,
    RegistryMissingTypeError,
    UndineError,
    UndineErrorGroup,
    UnexpectedDirectiveArgumentError,
    UnionModelFieldDirectUsageError,
    UnionModelFieldMismatchError,
    UnionTypeModelsDifferentError,
    UnionTypeMultipleTypesError,
    UnionTypeRequiresMultipleModelsError,
    UnsupportedFederationVersionError,
    WebSocketConnectionClosedError,
    WebSocketConnectionInitAlreadyInProgressError,
    WebSocketConnectionInitForbiddenError,
    WebSocketConnectionInitTimeoutError,
    WebSocketEmptyMessageError,
    WebSocketError,
    WebSocketInternalServerError,
    WebSocketInvalidCompleteMessageOperationIdError,
    WebSocketInvalidConnectionInitPayloadError,
    WebSocketInvalidJSONError,
    WebSocketInvalidPingPayloadError,
    WebSocketInvalidPongPayloadError,
    WebSocketInvalidSubscribeOperationIdError,
    WebSocketInvalidSubscribePayloadError,
    WebSocketMissingCompleteMessageOperationIdError,
    WebSocketMissingSubscribeOperationIdError,
    WebSocketMissingSubscribePayloadError,
    WebSocketSubscriberForOperationIdAlreadyExistsError,
    WebSocketTooManyInitialisationRequestsError,
    WebSocketTypeMissingError,
    WebSocketUnauthorizedError,
    WebSocketUnknownMessageTypeError,
    WebSocketUnsupportedSubProtocolError,
)
from undine.typing import GraphQLWebSocketCloseCode

# Testing error message formatter

formatter = ErrorMessageFormatter()


def test_error_formatter__dotpath() -> None:
    value = formatter.format_field(Entrypoint, format_spec="dotpath")
    assert value == "undine.entrypoint.Entrypoint"


def test_error_formatter__module() -> None:
    value = formatter.format_field(Entrypoint, format_spec="module")
    assert value == "undine.entrypoint"


def test_error_formatter__name() -> None:
    value = formatter.format_field(Entrypoint, format_spec="name")
    assert value == "Entrypoint"


def test_error_formatter__qualname() -> None:
    value = formatter.format_field(Entrypoint, format_spec="qualname")
    assert value == "Entrypoint"


def test_error_formatter__comma_sep_or() -> None:
    value = formatter.format_field(["foo", "bar", "baz"], format_spec="comma_sep_or")
    assert value == "'foo', 'bar' or 'baz'"


def test_error_formatter__comma_sep_and() -> None:
    value = formatter.format_field(["foo", "bar", "baz"], format_spec="comma_sep_and")
    assert value == "'foo', 'bar' and 'baz'"


# Testing exception messages


def my_func() -> None: ...


class MyClass: ...


class UndineErrorParams(NamedTuple):
    cls: type[UndineError]
    args: dict[str, Any]
    message: str


@pytest.mark.parametrize(
    **parametrize_helper({
        BulkMutateNeedsImplementationError.__name__: UndineErrorParams(
            cls=BulkMutateNeedsImplementationError,
            args={"mutation_type": "TaskMutation"},
            message="Must implement 'TaskMutation.__bulk_mutate__' to handle related inputs",
        ),
        DirectiveLocationError.__name__: UndineErrorParams(
            cls=DirectiveLocationError,
            args={"directive": "foo", "location": DirectiveLocation.OBJECT},
            message="Directive 'foo' is not allowed in 'OBJECT'",
        ),
        DirectiveRepeatedError.__name__: UndineErrorParams(
            cls=DirectiveRepeatedError,
            args={"directive": "foo"},
            message="Directive 'foo' is not repeatable",
        ),
        DirectiveVersionError.__name__: UndineErrorParams(
            cls=DirectiveVersionError,
            args={"directive": "foo", "min_version": "2.3"},
            message="Federation directive '@foo' requires 'FEDERATION_VERSION' to be at least '2.3'.",
        ),
        EmptyFilterResult.__name__: UndineErrorParams(
            cls=EmptyFilterResult,
            args={},
            message="Filter result should be null.",
        ),
        ExpressionMultipleOutputFieldError.__name__: UndineErrorParams(
            cls=ExpressionMultipleOutputFieldError,
            args={"expr": Q(), "output_fields": [CharField]},
            message=(
                "Could not determine an output field for expression <Q: (AND: )>. "
                "Got multiple possible output fields: "
                "[<class 'django.db.models.fields.CharField'>]."
            ),
        ),
        ExpressionNoOutputFieldError.__name__: UndineErrorParams(
            cls=ExpressionNoOutputFieldError,
            args={"expr": Q()},
            message=(
                "Could not determine an output field for expression <Q: (AND: )>. "
                "No output field found from any source expressions."
            ),
        ),
        FederationEntitiesFieldConflictError.__name__: UndineErrorParams(
            cls=FederationEntitiesFieldConflictError,
            args={"query": MyClass},
            message=(
                "Cannot inject federation '_entities' field: query type 'tests.test_exceptions.MyClass' "
                "already declares an '_entities' entrypoint."
            ),
        ),
        FederationFeatureVersionError.__name__: UndineErrorParams(
            cls=FederationFeatureVersionError,
            args={"feature": "Subscription root type", "min_version": "2.4"},
            message="Federation feature 'Subscription root type' requires 'FEDERATION_VERSION' to be at least '2.4'.",
        ),
        FederationFieldSetTooComplexError.__name__: UndineErrorParams(
            cls=FederationFieldSetTooComplexError,
            args={"fields": "a { b }", "cls": MyClass},
            message=(
                "'@key(fields: 'a { b }')' on 'tests.test_exceptions.MyClass' contains a compound key, "
                "a nested selection or field alias, which the default '__resolve_reference__' does not support. "
                "Define '__resolve_reference__' as a classmethod on the class to handle this key."
            ),
        ),
        FederationKeyRequiresCustomResolverError.__name__: UndineErrorParams(
            cls=FederationKeyRequiresCustomResolverError,
            args={"fields": "foo", "cls": MyClass, "token": "foo"},
            message=(
                "'@key(fields: 'foo')' on 'tests.test_exceptions.MyClass' references field 'foo', "
                "which is not declared on the class. "
                "Define '__resolve_reference__' as a classmethod on the class to handle this key."
            ),
        ),
        FederationMultipleKeysRequireCustomResolverError.__name__: UndineErrorParams(
            cls=FederationMultipleKeysRequireCustomResolverError,
            args={"cls": MyClass},
            message=(
                "'tests.test_exceptions.MyClass' has zero or multiple resolvable '@key' directives. "
                "Define '__resolve_reference__' as a classmethod on the class to handle this."
            ),
        ),
        FederationRequiresNonExternalFieldError.__name__: UndineErrorParams(
            cls=FederationRequiresNonExternalFieldError,
            args={"fields": "foo", "cls": MyClass, "name": "bar", "token": "foo"},
            message=(
                "'@requires(fields: 'foo')' on 'tests.test_exceptions.MyClass.bar' references field 'foo', "
                "which is not marked with '@external'. "
                "Fields listed in '@requires' must carry '@ExternalDirective()' on the same 'FederationType'."
            ),
        ),
        FederationRequiresUnknownFieldError.__name__: UndineErrorParams(
            cls=FederationRequiresUnknownFieldError,
            args={"fields": "foo", "cls": MyClass, "name": "bar", "token": "foo"},
            message=(
                "'@requires(fields: 'foo')' on 'tests.test_exceptions.MyClass.bar' references field 'foo', "
                "which is not declared as a 'FederationField' on the 'FederationType'."
            ),
        ),
        FederationServiceFieldConflictError.__name__: UndineErrorParams(
            cls=FederationServiceFieldConflictError,
            args={"query": MyClass},
            message=(
                "Cannot inject federation '_service' field: query type 'tests.test_exceptions.MyClass' "
                "already declares a '_service' entrypoint."
            ),
        ),
        FunctionDispatcherImplementationNotFoundError.__name__: UndineErrorParams(
            cls=FunctionDispatcherImplementationNotFoundError,
            args={"name": "foo", "key": 1, "cls": MyClass},
            message="'foo' doesn't contain an implementation for 1 (type: tests.test_exceptions.MyClass).",
        ),
        FunctionDispatcherImproperLiteralError.__name__: UndineErrorParams(
            cls=FunctionDispatcherImproperLiteralError,
            args={"arg": "foo"},
            message="Literal argument must be a string, integer, bytes, boolean, enum, or None, got 'foo'.",
        ),
        FunctionDispatcherNoArgumentAnnotationError.__name__: UndineErrorParams(
            cls=FunctionDispatcherNoArgumentAnnotationError,
            args={"func_name": "foo", "name": "bar"},
            message=(
                "Function 'foo' must have a type hint for its first argument so that it can be registered for 'bar'."
            ),
        ),
        FunctionDispatcherNoArgumentsError.__name__: UndineErrorParams(
            cls=FunctionDispatcherNoArgumentsError,
            args={"func_name": "foo", "name": "bar"},
            message="Function 'foo' must have at least one argument so that it can be registered for 'bar'.",
        ),
        FunctionDispatcherNonRuntimeProtocolError.__name__: UndineErrorParams(
            cls=FunctionDispatcherNonRuntimeProtocolError,
            args={"name": "MyProtocol"},
            message="Protocol 'MyProtocol' is not a runtime checkable protocol.",
        ),
        FunctionDispatcherRegistrationError.__name__: UndineErrorParams(
            cls=FunctionDispatcherRegistrationError,
            args={"name": "foo", "value": 1},
            message="Can only register functions with 'foo'. Got 1.",
        ),
        FunctionDispatcherUnknownArgumentError.__name__: UndineErrorParams(
            cls=FunctionDispatcherUnknownArgumentError,
            args={"annotation": "foo"},
            message="Unknown argument: 'foo'",
        ),
        FunctionSignatureParsingError.__name__: UndineErrorParams(
            cls=FunctionSignatureParsingError,
            args={"name": "foo", "func": my_func},
            message=(
                "Type 'foo' is not defined in module 'tests.test_exceptions'. "
                "Check if it's inside a `if TYPE_CHECKING` block or another class/function. "
                "The type needs to be available at the runtime so that "
                "the signature of 'my_func' can be inspected."
            ),
        ),
        GraphQLChoicesEnumNameCollisionError.__name__: UndineErrorParams(
            cls=GraphQLChoicesEnumNameCollisionError,
            args={
                "name": "TaskTypeChoices",
                "source_new": "Task.type",
                "source_existing": "TaskTypeChoices (Task types.)",
            },
            message=(
                "Cannot create GraphQL enum 'TaskTypeChoices' from 'Task.type' because a different type "
                "with that name already exists from 'TaskTypeChoices (Task types.)'. "
                "Rename one of them, or use TextChoicesField so the field reuses the choices class enum."
            ),
        ),
        InterfaceFieldDoesNotExistError.__name__: UndineErrorParams(
            cls=InterfaceFieldDoesNotExistError,
            args={"interface": MyClass, "field": "foo", "model": Task},
            message=(
                "Field 'foo' from interface 'tests.test_exceptions.MyClass' does not exist "
                "on Model 'example_project.app.models.Task'."
            ),
        ),
        InterfaceFieldNodeIDError.__name__: UndineErrorParams(
            cls=InterfaceFieldNodeIDError,
            args={"interface": MyClass},
            message=(
                "Interface 'tests.test_exceptions.MyClass' has a 'id' "
                "should use or inherit `undine.relay.node.NodeIDField`."
            ),
        ),
        InterfaceFieldTypeMismatchError.__name__: UndineErrorParams(
            cls=InterfaceFieldTypeMismatchError,
            args={"interface": MyClass, "field": "foo", "output_type": str, "field_type": int},
            message=(
                "Field 'foo' from interface 'tests.test_exceptions.MyClass' expects type '<class 'str'>' "
                "but Model field generated type '<class 'int'>'"
            ),
        ),
        InterfaceTypeFieldNotDeclaredError.__name__: UndineErrorParams(
            cls=InterfaceTypeFieldNotDeclaredError,
            args={"kind": "Filter", "name": "foo", "field_name": "foo", "interface": MyClass},
            message=(
                "Filter 'foo' references field 'foo' which is not declared as an `InterfaceField` "
                "on `InterfaceType` 'MyClass'"
            ),
        ),
        InterfaceTypeModelsDifferentError.__name__: UndineErrorParams(
            cls=InterfaceTypeModelsDifferentError,
            args={"kind": "FilterSet"},
            message="Cannot add a FilterSet to an InterfaceType with different models",
        ),
        InterfaceTypeRequiresMultipleModelsError.__name__: UndineErrorParams(
            cls=InterfaceTypeRequiresMultipleModelsError,
            args={"kind": "FilterSet"},
            message="Cannot add a FilterSet with a single model to an InterfaceType",
        ),
        InvalidDocstringParserError.__name__: UndineErrorParams(
            cls=InvalidDocstringParserError,
            args={"cls": MyClass},
            message="'tests.test_exceptions.MyClass' does not implement 'DocstringParserProtocol'.",
        ),
        InvalidEntrypointMutationTypeError.__name__: UndineErrorParams(
            cls=InvalidEntrypointMutationTypeError,
            args={"ref": MyClass, "kind": "related"},
            message=(
                "MutationType 'tests.test_exceptions.MyClass' is a 'related' MutationType, "
                "but only 'create', 'update', 'delete', or 'custom' MutationTypes can be used in Entrypoints."
            ),
        ),
        InvalidGraphQLEnumChoiceKeyError.__name__: UndineErrorParams(
            cls=InvalidGraphQLEnumChoiceKeyError,
            args={"key": "x-y", "source": "Task.media"},
            message=(
                "Choice key 'x-y' from 'Task.media' is not a valid GraphQL enum value name. "
                "Names must match /[_A-Za-z][_0-9A-Za-z]*/ and cannot be 'true', 'false', or 'null'."
            ),
        ),
        InvalidInputMutationTypeError.__name__: UndineErrorParams(
            cls=InvalidInputMutationTypeError,
            args={"ref": MyClass, "kind": "create"},
            message=(
                "MutationType 'tests.test_exceptions.MyClass' is a 'create' MutationType, "
                "but only 'related' MutationTypes can be used as Inputs on other MutationTypes."
            ),
        ),
        MismatchingModelError.__name__: UndineErrorParams(
            cls=MismatchingModelError,
            args={"name": "FilterSet", "given_model": Task, "target": "TaskType", "expected_model": Project},
            message=(
                "'FilterSet' model 'example_project.app.models.Task' "
                "does not match 'TaskType' model 'example_project.app.models.Project'."
            ),
        ),
        MissingCalculationReturnTypeError.__name__: UndineErrorParams(
            cls=MissingCalculationReturnTypeError,
            args={"name": "Calc"},
            message=(
                "'Calc' must define the calculation return type using the Generic type argument: "
                "e.g. `class Calc(Calculation[int]):`"
            ),
        ),
        MissingDirectiveArgumentError.__name__: UndineErrorParams(
            cls=MissingDirectiveArgumentError,
            args={"name": "foo", "directive": MyClass},
            message="Missing directive argument 'foo' for directive 'tests.test_exceptions.MyClass'.",
        ),
        MissingDirectiveLocationsError.__name__: UndineErrorParams(
            cls=MissingDirectiveLocationsError,
            args={"name": "MyDirective"},
            message=(
                "'MyDirective' is missing `locations` keyword argument in its class definition: "
                "e.g. `class MyDirective(Directive, locations=[DirectiveLocation.FIELD_DEFINITION])`."
            ),
        ),
        MissingEntrypointRefError.__name__: UndineErrorParams(
            cls=MissingEntrypointRefError,
            args={"name": "foo", "cls": MyClass},
            message="Entrypoint 'foo' in class 'tests.test_exceptions.MyClass' must have a reference.",
        ),
        MissingFederationFieldRefError.__name__: UndineErrorParams(
            cls=MissingFederationFieldRefError,
            args={"name": "foo", "cls": MyClass},
            message="FederationField 'foo' in class 'tests.test_exceptions.MyClass' must have a reference.",
        ),
        MissingFederationFieldResolverError.__name__: UndineErrorParams(
            cls=MissingFederationFieldResolverError,
            args={"cls": MyClass, "name": "bar"},
            message=(
                "FederationField 'tests.test_exceptions.MyClass.bar' has no resolver: "
                "it is not part of any '@key(fields=...)', is not marked with '@ExternalDirective()', "
                "and no '@bar.resolve' function was registered. Add '@bar.resolve' to provide a resolver."
            ),
        ),
        MissingFederationKeysError.__name__: UndineErrorParams(
            cls=MissingFederationKeysError,
            args={"cls": MyClass},
            message=(
                "'tests.test_exceptions.MyClass' must be decorated with at least one '@KeyDirective(fields=...)' "
                "to be a valid Federation entity."
            ),
        ),
        MissingFederationReferenceResolverError.__name__: UndineErrorParams(
            cls=MissingFederationReferenceResolverError,
            args={"cls": MyClass, "name": "bar", "ref": MyClass},
            message=(
                "Field 'tests.test_exceptions.MyClass.bar' references FederationType "
                "'tests.test_exceptions.MyClass' owned by another subgraph. "
                "Add '@bar.resolve' that returns a representation dict (e.g. {'id': ...}) matching "
                "the entity's '@KeyDirective(fields=...)'."
            ),
        ),
        MissingFunctionAnnotationsError.__name__: UndineErrorParams(
            cls=MissingFunctionAnnotationsError,
            args={"missing": ["foo", "bar"], "func": my_func},
            message="Missing type hints for parameters 'foo' and 'bar' in function 'tests.test_exceptions.my_func'.",
        ),
        MissingFunctionReturnTypeError.__name__: UndineErrorParams(
            cls=MissingFunctionReturnTypeError,
            args={"func": my_func},
            message="Missing type hint for return value in function 'tests.test_exceptions.my_func'.",
        ),
        MissingModelGenericError.__name__: UndineErrorParams(
            cls=MissingModelGenericError,
            args={"name": "TaskType", "cls": "QueryType"},
            message="'TaskType' is missing its generic types: `class TaskType(QueryType[MyModel])`.",
        ),
        MissingUnionQueryTypeGenericError.__name__: UndineErrorParams(
            cls=MissingUnionQueryTypeGenericError,
            args={"name": "Searchable"},
            message=(
                "'Searchable' is missing its generic types: `class Searchable(UnionType[QueryType1, QueryType2])`."
            ),
        ),
        ModelFieldDoesNotExistError.__name__: UndineErrorParams(
            cls=ModelFieldDoesNotExistError,
            args={"field": "foo", "model": Task},
            message="Field 'foo' does not exist in model 'example_project.app.models.Task'.",
        ),
        ModelFieldNotARelationError.__name__: UndineErrorParams(
            cls=ModelFieldNotARelationError,
            args={"field": "foo", "model": Task},
            message="Field 'foo' is not a relation in model 'example_project.app.models.Task'.",
        ),
        ModelFieldNotARelationOfModelError.__name__: UndineErrorParams(
            cls=ModelFieldNotARelationOfModelError,
            args={"field": "foo", "model": Task, "related": Project},
            message=(
                "Field 'foo' is not a relation from model 'example_project.app.models.Task' "
                "to model 'example_project.app.models.Project'."
            ),
        ),
        MutateNeedsImplementationError.__name__: UndineErrorParams(
            cls=MutateNeedsImplementationError,
            args={"mutation_type": "TaskMutation"},
            message="Must implement 'TaskMutation.__mutate__' to handle related inputs",
        ),
        MutationInputDataTypesModuleNotSetError.__name__: UndineErrorParams(
            cls=MutationInputDataTypesModuleNotSetError,
            args={},
            message=(
                "The `MUTATION_INPUT_DATA_TYPES_MODULE` setting must be set to "
                "a dotted module path before running this command."
            ),
        ),
        MutationInputDataTypesModuleNoParentError.__name__: UndineErrorParams(
            cls=MutationInputDataTypesModuleNoParentError,
            args={"module_path": "myproj"},
            message=("Cannot resolve target file for module 'myproj': path must include at least one package."),
        ),
        MutationInputDataTypesModuleImportError.__name__: UndineErrorParams(
            cls=MutationInputDataTypesModuleImportError,
            args={
                "parent_path": "myproj",
                "module_path": "myproj.gql_input_types",
                "error": "ModuleNotFoundError: No module named 'myproj'",
            },
            message=(
                "Cannot resolve parent package 'myproj' for module 'myproj.gql_input_types': "
                "ModuleNotFoundError: No module named 'myproj'"
            ),
        ),
        MutationInputDataTypesModuleParentNotPackageError.__name__: UndineErrorParams(
            cls=MutationInputDataTypesModuleParentNotPackageError,
            args={
                "parent_path": "myproj",
                "module_path": "myproj.gql_input_types",
            },
            message="Parent package 'myproj' for module 'myproj.gql_input_types' is not a package.",
        ),
        MutationInputDataTypesModuleNotOverridableError.__name__: UndineErrorParams(
            cls=MutationInputDataTypesModuleNotOverridableError,
            args={
                "target_path": Path("myproj/gql_input_types.py"),
                "marker": "# FOO",
            },
            message=(
                "Refusing to overwrite 'myproj/gql_input_types.py': "
                "its first line does not match the generator marker. "
                "Expected first line: '# FOO'. "
                "Delete the file manually if you are sure it is safe to regenerate."
            ),
        ),
        MutationTypeInputDataTypesNoMutationTypesError.__name__: UndineErrorParams(
            cls=MutationTypeInputDataTypesNoMutationTypesError,
            args={},
            message="No mutation types found in schema",
        ),
        MutationTypeKindCannotBeDeterminedError.__name__: UndineErrorParams(
            cls=MutationTypeKindCannotBeDeterminedError,
            args={"name": "TaskMutation"},
            message="Cannot determine mutation kind for MutationType 'TaskMutation'",
        ),
        NoFunctionParametersError.__name__: UndineErrorParams(
            cls=NoFunctionParametersError,
            args={"func": my_func},
            message="Function 'tests.test_exceptions.my_func' must have at least one argument.",
        ),
        NotCompatibleWithError.__name__: UndineErrorParams(
            cls=NotCompatibleWithError,
            args={"obj": "MyClass", "other": "my_func"},
            message="Cannot use 'MyClass' with 'my_func'",
        ),
        QueryTypeRequiresSingleModelError.__name__: UndineErrorParams(
            cls=QueryTypeRequiresSingleModelError,
            args={"kind": "FilterSet"},
            message="Cannot add a FilterSet with multiple models to a QueryType",
        ),
        QueryRootCannotBeHiddenError.__name__: UndineErrorParams(
            cls=QueryRootCannotBeHiddenError,
            args={"query_root": MyClass},
            message=(
                "Query root type 'MyClass' cannot override '__is_visible__'. The Query root must always be visible."
            ),
        ),
        QueryRootRequiresAlwaysVisibleEntrypointError.__name__: UndineErrorParams(
            cls=QueryRootRequiresAlwaysVisibleEntrypointError,
            args={"query_root": MyClass},
            message=(
                "Query root type 'MyClass' must have at least one entrypoint "
                "without a '@visible' hook so that the schema is never fully hidden."
            ),
        ),
        RegistryDuplicateError.__name__: UndineErrorParams(
            cls=RegistryDuplicateError,
            args={"registry_name": "foo", "key": "bar", "value": "baz"},
            message="'foo' already contains a value for 'bar': 'baz'",
        ),
        RegistryMissingTypeError.__name__: UndineErrorParams(
            cls=RegistryMissingTypeError,
            args={"registry_name": "foo", "key": "bar"},
            message="'foo' doesn't contain an entry for 'bar'",
        ),
        UnexpectedDirectiveArgumentError.__name__: UndineErrorParams(
            cls=UnexpectedDirectiveArgumentError,
            args={"directive": MyClass, "kwargs": {"foo": "bar"}},
            message="Unexpected directive arguments for directive 'tests.test_exceptions.MyClass': {'foo': 'bar'}.",
        ),
        UnionModelFieldDirectUsageError.__name__: UndineErrorParams(
            cls=UnionModelFieldDirectUsageError,
            args={"kind": "FilterSet"},
            message="Cannot use model reference when FilterSet defined for multiple models",
        ),
        UnionModelFieldMismatchError.__name__: UndineErrorParams(
            cls=UnionModelFieldMismatchError,
            args={
                "ref": "foo",
                "type_1": "bar",
                "model_1": MyClass,
                "type_2": "baz",
                "model_2": MyClass,
                "kind": "Filter",
            },
            message=(
                "'foo' is of type 'bar' when converted from model 'tests.test_exceptions.MyClass' "
                "but of type 'baz' when converted from model 'tests.test_exceptions.MyClass'. "
                "Cannot create a Filter due to mismatching types."
            ),
        ),
        UnionTypeModelsDifferentError.__name__: UndineErrorParams(
            cls=UnionTypeModelsDifferentError,
            args={"kind": "FilterSet"},
            message="Cannot add a FilterSet to a UnionType with different models",
        ),
        UnionTypeMultipleTypesError.__name__: UndineErrorParams(
            cls=UnionTypeMultipleTypesError,
            args={"args": [1, 2]},
            message="Union type must have a single non-null type argument, got [1, 2].",
        ),
        UnionTypeRequiresMultipleModelsError.__name__: UndineErrorParams(
            cls=UnionTypeRequiresMultipleModelsError,
            args={"kind": "FilterSet"},
            message="Cannot add a FilterSet with a single model to a UnionType",
        ),
        UnsupportedFederationVersionError.__name__: UndineErrorParams(
            cls=UnsupportedFederationVersionError,
            args={"version": "9.0", "supported_versions": ["2.0", "2.1"]},
            message="'FEDERATION_VERSION' '9.0' is not supported. Supported versions are: '2.0' and '2.1'.",
        ),
    })
)
def test_undine_error(cls, args, message) -> None:
    error = cls(**args)
    assert error.args[0] == message


def test_undine_error_group() -> None:
    error_1 = ValueError("foo")
    error_2 = ValueError("bar")
    error_3 = ValueError("baz")

    group_1 = UndineErrorGroup(errors=[error_1, error_2])
    group_2 = UndineErrorGroup(errors=[group_1, error_3])

    assert list(group_1.flatten()) == [error_1, error_2]
    assert list(group_2.flatten()) == [error_1, error_2, error_3]


def test_undine_error_group__with_kwargs() -> None:
    class MyGroup(UndineErrorGroup):
        msg = "Error: {name}"

    err = MyGroup(errors=[ValueError("test")], name="test_name")
    assert "test_name" in str(err)


class GQLErrorParams(NamedTuple):
    cls: type[GraphQLStatusError]
    args: dict[str, Any]
    message: str
    extensions: dict[str, Any]


@pytest.mark.parametrize(
    **parametrize_helper({
        GraphQLAPQHashInvalidError.__name__: GQLErrorParams(
            cls=GraphQLAPQHashInvalidError,
            args={},
            message="Automated Persisted Query hash is invalid.",
            extensions={"error_code": "APQ_HASH_INVALID", "status_code": 400},
        ),
        GraphQLAPQHashMissingError.__name__: GQLErrorParams(
            cls=GraphQLAPQHashMissingError,
            args={},
            message="Automated Persisted Query hash information is missing.",
            extensions={"error_code": "APQ_HASH_MISSING", "status_code": 400},
        ),
        GraphQLAPQNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLAPQNotSupportedError,
            args={},
            message="Automated Persisted Queries are not supported.",
            extensions={"error_code": "APQ_NOT_SUPPORTED", "status_code": 400},
        ),
        GraphQLAPQVersionInvalidError.__name__: GQLErrorParams(
            cls=GraphQLAPQVersionInvalidError,
            args={},
            message="Automated Persisted Query version information is invalid.",
            extensions={"error_code": "APQ_VERSION_INVALID", "status_code": 400},
        ),
        GraphQLAPQVersionMissingError.__name__: GQLErrorParams(
            cls=GraphQLAPQVersionMissingError,
            args={},
            message="Automated Persisted Query version information is missing.",
            extensions={"error_code": "APQ_VERSION_MISSING", "status_code": 400},
        ),
        GraphQLAPQVersionNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLAPQVersionNotSupportedError,
            args={"version": 2},
            message="Automated Persisted Query version 2 is not supported.",
            extensions={"error_code": "APQ_VERSION_NOT_SUPPORTED", "status_code": 400},
        ),
        GraphQLAsyncAtomicMutationNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLAsyncAtomicMutationNotSupportedError,
            args={},
            message="Atomic mutations are not supported when using async views.",
            extensions={"error_code": "ASYNC_ATOMIC_MUTATION_NOT_SUPPORTED", "status_code": 500},
        ),
        GraphQLAsyncNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLAsyncNotSupportedError,
            args={},
            message="GraphQL execution failed to complete synchronously.",
            extensions={"error_code": "ASYNC_NOT_SUPPORTED", "status_code": 500},
        ),
        GraphQLCannotUseHTTPForMutationsNonPostRequestError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseHTTPForMutationsNonPostRequestError,
            args={},
            message="Cannot use HTTP for mutations if not sent as a POST request.",
            extensions={"error_code": "CANNOT_USE_HTTP_FOR_MUTATIONS_NON_POST_REQUEST", "status_code": 405},
        ),
        GraphQLCannotUseMultipartMixedForMutationsError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseMultipartMixedForMutationsError,
            args={},
            message="Cannot use multipart/mixed for mutations.",
            extensions={"error_code": "CANNOT_USE_MULTIPART_MIXED_FOR_MUTATIONS", "status_code": 405},
        ),
        GraphQLCannotUseMultipartMixedForMutationsNonPostRequestError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseMultipartMixedForMutationsNonPostRequestError,
            args={},
            message="Cannot use multipart/mixed for mutations if not sent as a POST request.",
            extensions={"error_code": "CANNOT_USE_MULTIPART_MIXED_FOR_MUTATIONS_NON_POST_REQUEST", "status_code": 405},
        ),
        GraphQLCannotUseMultipartMixedForQueriesError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseMultipartMixedForQueriesError,
            args={},
            message="Cannot use multipart/mixed for queries.",
            extensions={"error_code": "CANNOT_USE_MULTIPART_MIXED_FOR_QUERIES", "status_code": 405},
        ),
        GraphQLCannotUseSSEForMutationsError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseSSEForMutationsError,
            args={},
            message="Cannot use Server-Sent Events for mutations.",
            extensions={"error_code": "CANNOT_USE_SSE_FOR_MUTATIONS", "status_code": 405},
        ),
        GraphQLCannotUseSSEForMutationsNonPostRequestError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseSSEForMutationsNonPostRequestError,
            args={},
            message="Cannot use Server-Sent Events for mutations if not sent as a POST request.",
            extensions={"error_code": "CANNOT_USE_SSE_FOR_MUTATIONS_NON_POST_REQUEST", "status_code": 405},
        ),
        GraphQLCannotUseSSEForQueriesError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseSSEForQueriesError,
            args={},
            message="Cannot use Server-Sent Events for queries.",
            extensions={"error_code": "CANNOT_USE_SSE_FOR_QUERIES", "status_code": 405},
        ),
        GraphQLCannotUseWebSocketsForMutationsError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseWebSocketsForMutationsError,
            args={},
            message="Cannot use WebSockets for mutations.",
            extensions={"error_code": "CANNOT_USE_WEBSOCKETS_FOR_MUTATIONS", "status_code": 405},
        ),
        GraphQLCannotUseWebSocketsForQueriesError.__name__: GQLErrorParams(
            cls=GraphQLCannotUseWebSocketsForQueriesError,
            args={},
            message="Cannot use WebSockets for queries.",
            extensions={"error_code": "CANNOT_USE_WEBSOCKETS_FOR_QUERIES", "status_code": 405},
        ),
        GraphQLDataLoaderDidNotReturnSortedSequenceError.__name__: GQLErrorParams(
            cls=GraphQLDataLoaderDidNotReturnSortedSequenceError,
            args={"got": set},
            message="DataLoader returned wrong type of object, got 'set' but expected 'list' or 'tuple'",
            extensions={"error_code": "DATA_LOADER_DID_NOT_RETURN_SORTED_SEQUENCE", "status_code": 500},
        ),
        GraphQLDataLoaderOutsideOperationError.__name__: GQLErrorParams(
            cls=GraphQLDataLoaderOutsideOperationError,
            args={},
            message="DataLoader can only be used during a GraphQL operation executed by Undine.",
            extensions={"error_code": "DATA_LOADER_OUTSIDE_OPERATION", "status_code": 500},
        ),
        GraphQLDataLoaderPrimingError.__name__: GQLErrorParams(
            cls=GraphQLDataLoaderPrimingError,
            args={"keys": 1, "values": 2},
            message="Cannot prime DataLoader from 1 keys to 2 values",
            extensions={"error_code": "DATA_LOADER_PRIMING_ERROR", "status_code": 500},
        ),
        GraphQLDataLoaderWrongNumberOfValuesReturnedError.__name__: GQLErrorParams(
            cls=GraphQLDataLoaderWrongNumberOfValuesReturnedError,
            args={"got": 1, "expected": 2},
            message="Wrong number of values returned from a DataLoader, got 1 but expected 2",
            extensions={"error_code": "DATA_LOADER_WRONG_NUMBER_OF_VALUES_RETURNED", "status_code": 500},
        ),
        GraphQLDuplicatePrimaryKeysError.__name__: GQLErrorParams(
            cls=GraphQLDuplicatePrimaryKeysError,
            args={"duplicates": [1, 2]},
            message="Bulk update received instances with duplicate primary keys: [1, 2].",
            extensions={"error_code": "DUPLICATE_PRIMARY_KEYS", "status_code": 400},
        ),
        GraphQLDuplicateTypeError.__name__: GQLErrorParams(
            cls=GraphQLDuplicateTypeError,
            args={"name": "foo", "type_existing": Project, "type_new": Task},
            message=(
                "GraphQL schema already has a known type with the name "
                "'foo': '<class 'example_project.app.models.Project'>'. "
                "Cannot add a new type '<class 'example_project.app.models.Task'>'."
            ),
            extensions={"error_code": "DUPLICATE_TYPE", "status_code": 400},
        ),
        GraphQLExecutionTimeoutError.__name__: GQLErrorParams(
            cls=GraphQLExecutionTimeoutError,
            args={},
            message="GraphQL operation execution timed out",
            extensions={"error_code": "EXECUTION_TIMEOUT", "status_code": 408},
        ),
        GraphQLFieldNotNullableError.__name__: GQLErrorParams(
            cls=GraphQLFieldNotNullableError,
            args={"typename": "TaskType", "field_name": "name"},
            message="'TaskType.name' returned null, but field is not nullable.",
            extensions={"error_code": "FIELD_NOT_NULLABLE", "status_code": 400},
        ),
        GraphQLFileNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLFileNotFoundError,
            args={"key": "foo"},
            message="File for path 'foo' not found in request files.",
            extensions={"error_code": "FILE_NOT_FOUND", "status_code": 400},
        ),
        GraphQLFilePlacingError.__name__: GQLErrorParams(
            cls=GraphQLFilePlacingError,
            args={"value": {"map": {"foo": ["bar"]}}},
            message="Value '{'map': {'foo': ['bar']}}' in file map does not lead to a null value.",
            extensions={"error_code": "FILE_NOT_FOUND", "status_code": 400},
        ),
        GraphQLIncrementalDeliveryNotRequestedError.__name__: GQLErrorParams(
            cls=GraphQLIncrementalDeliveryNotRequestedError,
            args={},
            message=(
                "Executing this GraphQL operation would produce multiple payloads (due to @defer or @stream "
                "directive), but the client did not request incremental delivery. Set the 'Accept' header of "
                "the request to 'multipart/mixed' to receive an incremental response over HTTP."
            ),
            extensions={"error_code": "INCREMENTAL_DELIVERY_NOT_REQUESTED", "status_code": 400},
        ),
        GraphQLIncrementalDeliveryNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLIncrementalDeliveryNotSupportedError,
            args={},
            message="Incremental delivery over HTTP is not supported.",
            extensions={"error_code": "INCREMENTAL_DELIVERY_NOT_SUPPORTED", "status_code": 400},
        ),
        GraphQLInvalidInputDataError.__name__: GQLErrorParams(
            cls=GraphQLInvalidInputDataError,
            args={"field_name": "foo", "data": {"bar": "baz"}, "error": "fizz"},
            message="Invalid input data for field 'foo': {'bar': 'baz'}",
            extensions={"error_code": "INVALID_INPUT_DATA", "status_code": 400},
        ),
        GraphQLInvalidOrderDataError.__name__: GQLErrorParams(
            cls=GraphQLInvalidOrderDataError,
            args={"enum_value": "foo", "orderset": MyClass},
            message=(
                "Order data contains ordering value 'foo' but OrderSet "
                "'tests.test_exceptions.MyClass' doesn't have support an order with that name."
            ),
            extensions={"error_code": "INVALID_ORDER_DATA", "status_code": 400},
        ),
        GraphQLMissingCalculationArgumentError.__name__: GQLErrorParams(
            cls=GraphQLMissingCalculationArgumentError,
            args={"arg": "foo", "name": "bar"},
            message="Missing calculation argument 'foo' for calculation 'bar'.",
            extensions={"error_code": "MISSING_CALCULATION_ARGUMENT", "status_code": 400},
        ),
        GraphQLMissingContentTypeError.__name__: GQLErrorParams(
            cls=GraphQLMissingContentTypeError,
            args={},
            message="Must provide a 'Content-Type' header.",
            extensions={"error_code": "CONTENT_TYPE_MISSING", "status_code": 415},
        ),
        GraphQLMissingDocumentError.__name__: GQLErrorParams(
            cls=GraphQLMissingDocumentError,
            args={},
            message="Could not find GraphQL document or persisted document based on request data.",
            extensions={"error_code": "MISSING_GRAPHQL_DOCUMENT_PARAMETER", "status_code": 400},
        ),
        GraphQLMissingDocumentIDError.__name__: GQLErrorParams(
            cls=GraphQLMissingDocumentIDError,
            args={},
            message="Could not find persisted document based on request data.",
            extensions={"error_code": "MISSING_GRAPHQL_DOCUMENT_PARAMETER", "status_code": 400},
        ),
        GraphQLMissingFileMapError.__name__: GQLErrorParams(
            cls=GraphQLMissingFileMapError,
            args={},
            message="File upload must contain an `map` value.",
            extensions={"error_code": "MISSING_FILE_MAP", "status_code": 400},
        ),
        GraphQLMissingInstancesToDeleteError.__name__: GQLErrorParams(
            cls=GraphQLMissingInstancesToDeleteError,
            args={"given": 1, "to_delete": 0},
            message="Expected 1 instances to delete, but found 0.",
            extensions={"error_code": "MISSING_INSTANCES_TO_DELETE", "status_code": 400},
        ),
        GraphQLMissingLookupFieldError.__name__: GQLErrorParams(
            cls=GraphQLMissingLookupFieldError,
            args={"key": "foo", "model": Task},
            message=(
                "Input data is missing value for the mutation lookup field 'foo'. "
                "Cannot fetch 'example_project.app.models.Task' object for mutation."
            ),
            extensions={"error_code": "LOOKUP_VALUE_MISSING", "status_code": 400},
        ),
        GraphQLMissingOperationsError.__name__: GQLErrorParams(
            cls=GraphQLMissingOperationsError,
            args={},
            message="File upload must contain an `operations` value.",
            extensions={"error_code": "MISSING_OPERATIONS", "status_code": 400},
        ),
        GraphQLMissingQueryError.__name__: GQLErrorParams(
            cls=GraphQLMissingQueryError,
            args={},
            message="Request data must contain a `query` string describing the graphql document.",
            extensions={"error_code": "MISSING_GRAPHQL_QUERY_PARAMETER", "status_code": 400},
        ),
        GraphQLModelConstraintViolationError.__name__: GQLErrorParams(
            cls=GraphQLModelConstraintViolationError,
            args={"message": "Violation"},
            message="Violation",
            extensions={"error_code": "MODEL_CONSTRAINT_VIOLATION", "status_code": 400},
        ),
        GraphQLModelFieldNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLModelFieldNotFoundError,
            args={"field": "name", "value": "foo", "model": Task},
            message="Field 'name' with value 'foo' on model 'example_project.app.models.Task' did not match any row.",
            extensions={"error_code": "MODEL_INSTANCE_NOT_FOUND", "status_code": 404},
        ),
        GraphQLModelNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLModelNotFoundError,
            args={"pk": 1, "model": Task},
            message="Primary key 1 on model 'example_project.app.models.Task' did not match any row.",
            extensions={"error_code": "MODEL_INSTANCE_NOT_FOUND", "status_code": 404},
        ),
        GraphQLModelsNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLModelsNotFoundError,
            args={"missing": [1, 2], "model": Task},
            message="Primary keys '1' and '2' on model 'example_project.app.models.Task' did not match any row.",
            extensions={"error_code": "MODEL_INSTANCE_NOT_FOUND", "status_code": 404},
        ),
        GraphQLMultipleModelsFoundError.__name__: GQLErrorParams(
            cls=GraphQLMultipleModelsFoundError,
            args={"field": "pk", "value": 1, "model": Task},
            message="Field 'pk' with value 1 on model 'example_project.app.models.Task' matched multiple rows.",
            extensions={"error_code": "MULTIPLE_MODEL_INSTANCES_FOUND", "status_code": 404},
        ),
        GraphQLMutationInputNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLMutationInputNotFoundError,
            args={"field_name": "foo", "mutation_type": MyClass},
            message=(
                "Input data contains data for field 'foo' but MutationType "
                "'tests.test_exceptions.MyClass' doesn't have an input with that name."
            ),
            extensions={"error_code": "INVALID_INPUT_DATA", "status_code": 400},
        ),
        GraphQLMutationInstanceLimitError.__name__: GQLErrorParams(
            cls=GraphQLMutationInstanceLimitError,
            args={"limit": 100, "count": 200},
            message="Cannot mutate more than 100 objects in a single request (counted 200).",
            extensions={"error_code": "MUTATION_TOO_MANY_OBJECTS", "status_code": 400},
        ),
        GraphQLMutationTreeModelMismatchError.__name__: GQLErrorParams(
            cls=GraphQLMutationTreeModelMismatchError,
            args={"model_1": Task, "model_2": Project},
            message=(
                "Cannot merge MutationNodes for different models: "
                "'example_project.app.models.Task' and 'example_project.app.models.Project'."
            ),
            extensions={"error_code": "MUTATION_TREE_MODEL_MISMATCH", "status_code": 400},
        ),
        GraphQLNodeIDFieldTypeError.__name__: GQLErrorParams(
            cls=GraphQLNodeIDFieldTypeError,
            args={"typename": "TaskType"},
            message=(
                "The 'id' field of the object type 'TaskType' must be of type 'ID' to comply with the 'Node' interface."
            ),
            extensions={"error_code": "NODE_ID_NOT_GLOBAL_ID", "status_code": 400},
        ),
        GraphQLNodeInterfaceMissingError.__name__: GQLErrorParams(
            cls=GraphQLNodeInterfaceMissingError,
            args={"typename": "TaskType"},
            message="Object type 'TaskType' must implement the 'Node' interface.",
            extensions={"error_code": "NODE_INTERFACE_MISSING", "status_code": 400},
        ),
        GraphQLNodeInvalidGlobalIDError.__name__: GQLErrorParams(
            cls=GraphQLNodeInvalidGlobalIDError,
            args={"value": "foo"},
            message="'foo' is not a valid Global ID.",
            extensions={"error_code": "NODE_INVALID_GLOBAL_ID", "status_code": 400},
        ),
        GraphQLNodeMissingIDFieldError.__name__: GQLErrorParams(
            cls=GraphQLNodeMissingIDFieldError,
            args={"typename": "TaskType"},
            message="The object type 'TaskType' doesn't have an 'id' field.",
            extensions={"error_code": "NODE_QUERY_TYPE_ID_FIELD_MISSING", "status_code": 400},
        ),
        GraphQLNodeObjectTypeMissingError.__name__: GQLErrorParams(
            cls=GraphQLNodeObjectTypeMissingError,
            args={"typename": "TaskType"},
            message="Object type 'TaskType' does not exist in schema.",
            extensions={"error_code": "NODE_MISSING_OBJECT_TYPE", "status_code": 400},
        ),
        GraphQLNodeQueryTypeMissingError.__name__: GQLErrorParams(
            cls=GraphQLNodeQueryTypeMissingError,
            args={"typename": "TaskType"},
            message="Cannot find undine QueryType from object type 'TaskType'.",
            extensions={"error_code": "NODE_QUERY_TYPE_MISSING", "status_code": 400},
        ),
        GraphQLNodeTypeNotObjectTypeError.__name__: GQLErrorParams(
            cls=GraphQLNodeTypeNotObjectTypeError,
            args={"typename": "TaskType"},
            message="Node ID type 'TaskType' is not an object type.",
            extensions={"error_code": "NODE_TYPE_NOT_OBJECT_TYPE", "status_code": 400},
        ),
        GraphQLNoExecutionResultError.__name__: GQLErrorParams(
            cls=GraphQLNoExecutionResultError,
            args={},
            message="No execution result after GraphQL operation.",
            extensions={"error_code": "NO_EXECUTION_RESULT", "status_code": 500},
        ),
        GraphQLOptimizerError.__name__: GQLErrorParams(
            cls=GraphQLOptimizerError,
            args={},
            message="GraphQL optimization failed.",
            extensions={"error_code": "OPTIMIZER_ERROR", "status_code": 500},
        ),
        GraphQLPaginationArgumentValidationError.__name__: GQLErrorParams(
            cls=GraphQLPaginationArgumentValidationError,
            args={},
            message="Invalid pagination arguments.",
            extensions={"error_code": "INVALID_PAGINATION_ARGUMENTS", "status_code": 400},
        ),
        GraphQLPermissionError.__name__: GQLErrorParams(
            cls=GraphQLPermissionError,
            args={},
            message="Permission denied.",
            extensions={"error_code": "PERMISSION_DENIED", "status_code": 403},
        ),
        GraphQLPersistedDocumentNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLPersistedDocumentNotFoundError,
            args={"document_id": "foo"},
            message="Persisted document 'foo' not found.",
            extensions={"error_code": "PERSISTED_DOCUMENT_NOT_FOUND", "status_code": 404},
        ),
        GraphQLPersistedDocumentsNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLPersistedDocumentsNotSupportedError,
            args={},
            message="Server does not support persisted documents.",
            extensions={"error_code": "PERSISTED_DOCUMENTS_NOT_SUPPORTED", "status_code": 400},
        ),
        GraphQLPrimaryKeysMissingError.__name__: GQLErrorParams(
            cls=GraphQLPrimaryKeysMissingError,
            args={"got": 1, "expected": 2},
            message="Bulk update missing primary keys for objects: Got 1, expected 2.",
            extensions={"error_code": "PRIMARY_KEYS_MISSING", "status_code": 400},
        ),
        GraphQLRelationMultipleInstancesError.__name__: GQLErrorParams(
            cls=GraphQLRelationMultipleInstancesError,
            args={"model": Task, "field_name": "name"},
            message=(
                "Field 'example_project.app.models.Task.name' is a one-to-one relation, "
                "but trying to set a new instance to it without handling the current instance. "
                "Check if the related mutation action is set to 'ignore', which is not allowed."
            ),
            extensions={"error_code": "FIELD_ONE_TO_ONE_CONSTRAINT_VIOLATION", "status_code": 500},
        ),
        GraphQLRelationNotNullableError.__name__: GQLErrorParams(
            cls=GraphQLRelationNotNullableError,
            args={"model": Task, "field_name": "name"},
            message=(
                "Field 'example_project.app.models.Task.name' is not nullable. Existing relation cannot be set to null."
            ),
            extensions={"error_code": "RELATION_NOT_NULLABLE", "status_code": 400},
        ),
        GraphQLRequestDecodingError.__name__: GQLErrorParams(
            cls=GraphQLRequestDecodingError,
            args={},
            message="Could not decode request.",
            extensions={"error_code": "REQUEST_DECODING_ERROR", "status_code": 400},
        ),
        GraphQLRequestMultipleOperationsNoOperationNameError.__name__: GQLErrorParams(
            cls=GraphQLRequestMultipleOperationsNoOperationNameError,
            args={},
            message="Must provide operation name if query contains multiple operations.",
            extensions={"error_code": "MISSING_OPERATION_NAME", "status_code": 400},
        ),
        GraphQLRequestNoOperationError.__name__: GQLErrorParams(
            cls=GraphQLRequestNoOperationError,
            args={},
            message="Must provide an operation.",
            extensions={"error_code": "NO_OPERATION", "status_code": 400},
        ),
        GraphQLRequestOperationNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLRequestOperationNotFoundError,
            args={"operation_name": "foo"},
            message="Unknown operation named 'foo'.",
            extensions={"error_code": "OPERATION_NOT_FOUND", "status_code": 400},
        ),
        GraphQLRequestParseError.__name__: GQLErrorParams(
            cls=GraphQLRequestParseError,
            args={},
            message="Could not parse request.",
            extensions={"error_code": "REQUEST_PARSE_ERROR", "status_code": 400},
        ),
        GraphQLScalarConversionError.__name__: GQLErrorParams(
            cls=GraphQLScalarConversionError,
            args={"typename": "foo", "value": 1, "error": "bar"},
            message="'foo' cannot represent value 1: bar",
            extensions={"error_code": "SCALAR_CONVERSION_ERROR", "status_code": 400},
        ),
        GraphQLScalarInvalidValueError.__name__: GQLErrorParams(
            cls=GraphQLScalarInvalidValueError,
            args={"typename": "foo"},
            message="Value is not a valid foo",
            extensions={"error_code": "SCALAR_INVALID_VALUE", "status_code": 400},
        ),
        GraphQLScalarTypeNotSupportedError.__name__: GQLErrorParams(
            cls=GraphQLScalarTypeNotSupportedError,
            args={"input_type": MyClass},
            message="Type 'tests.test_exceptions.MyClass' is not supported",
            extensions={"error_code": "SCALAR_TYPE_NOT_SUPPORTED", "status_code": 400},
        ),
        GraphQLSSEOperationAlreadyExistsError.__name__: GQLErrorParams(
            cls=GraphQLSSEOperationAlreadyExistsError,
            args={},
            message="Operation with ID already exists",
            extensions={"error_code": "SSE_OPERATION_ALREADY_EXISTS", "status_code": 409},
        ),
        GraphQLSSEOperationIdMissingError.__name__: GQLErrorParams(
            cls=GraphQLSSEOperationIdMissingError,
            args={},
            message="Operation ID is missing",
            extensions={"error_code": "SSE_OPERATION_ID_MISSING", "status_code": 400},
        ),
        GraphQLSSESingleConnectionNotAuthenticatedError.__name__: GQLErrorParams(
            cls=GraphQLSSESingleConnectionNotAuthenticatedError,
            args={},
            message="GraphQL over SSE requires authentication in single connection mode",
            extensions={"error_code": "SSE_SINGLE_CONNECTION_NOT_AUTHENTICATED", "status_code": 401},
        ),
        GraphQLSSEStreamAlreadyOpenError.__name__: GQLErrorParams(
            cls=GraphQLSSEStreamAlreadyOpenError,
            args={},
            message="Stream already open",
            extensions={"error_code": "SSE_STREAM_ALREADY_OPEN", "status_code": 409},
        ),
        GraphQLSSEStreamNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLSSEStreamNotFoundError,
            args={},
            message="Stream not found",
            extensions={"error_code": "SSE_STREAM_NOT_FOUND", "status_code": 404},
        ),
        GraphQLSSEStreamNotOpenError.__name__: GQLErrorParams(
            cls=GraphQLSSEStreamNotOpenError,
            args={},
            message="Operation timed out before stream was opened",
            extensions={"error_code": "SSE_STREAM_NOT_OPEN", "status_code": 409},
        ),
        GraphQLSSEStreamTokenMissingError.__name__: GQLErrorParams(
            cls=GraphQLSSEStreamTokenMissingError,
            args={},
            message="Stream token missing",
            extensions={"error_code": "SSE_STREAM_TOKEN_MISSING", "status_code": 400},
        ),
        GraphQLSubscriptionNoEventStreamError.__name__: GQLErrorParams(
            cls=GraphQLSubscriptionNoEventStreamError,
            args={},
            message="Subscription did not return an event stream",
            extensions={"error_code": "NO_EVENT_STREAM", "status_code": 500},
        ),
        GraphQLSubscriptionTimeoutError.__name__: GQLErrorParams(
            cls=GraphQLSubscriptionTimeoutError,
            args={},
            message="Subscription timed out",
            extensions={"error_code": "SUBSCRIPTION_TIMEOUT", "status_code": 408},
        ),
        GraphQLTooManyFiltersError.__name__: GQLErrorParams(
            cls=GraphQLTooManyFiltersError,
            args={"name": "foo", "filter_count": 100, "max_count": 50},
            message="'foo' received 100 filters which is more than the maximum allowed of 50.",
            extensions={"error_code": "TOO_MANY_FILTERS", "status_code": 400},
        ),
        GraphQLTooManyOrdersError.__name__: GQLErrorParams(
            cls=GraphQLTooManyOrdersError,
            args={"name": "foo", "filter_count": 100, "max_count": 50},
            message="'foo' received 100 orders which is more than the maximum allowed of 50.",
            extensions={"error_code": "TOO_MANY_ORDERS", "status_code": 400},
        ),
        GraphQLTypedDictAnnotatedIncorrectMetadataError.__name__: GQLErrorParams(
            cls=GraphQLTypedDictAnnotatedIncorrectMetadataError,
            args={"typed_dict": MyClass, "field": "foo", "expected": MyClass},
            message=(
                "TypedDict 'MyClass' key 'foo' Annotated metadata "
                "must be an instance of 'tests.test_exceptions.MyClass'."
            ),
            extensions={"error_code": "TYPED_DICT_ANNOTATED_INCORRECT_METADATA", "status_code": 500},
        ),
        GraphQLUnexpectedCalculationArgumentError.__name__: GQLErrorParams(
            cls=GraphQLUnexpectedCalculationArgumentError,
            args={"name": "foo", "kwargs": {"bar": "baz"}},
            message="Unexpected calculation arguments for field 'foo': {'bar': 'baz'}.",
            extensions={"error_code": "UNEXPECTED_CALCULATION_ARGUMENT", "status_code": 400},
        ),
        GraphQLUnexpectedError.__name__: GQLErrorParams(
            cls=GraphQLUnexpectedError,
            args={},
            message="Unexpected error in GraphQL execution",
            extensions={"error_code": "UNEXPECTED_ERROR", "status_code": 500},
        ),
        GraphQLUnexpectedMultiplePayloadsError.__name__: GQLErrorParams(
            cls=GraphQLUnexpectedMultiplePayloadsError,
            args={},
            message=(
                "Executing this GraphQL operation would unexpectedly produce multiple payloads "
                "(due to @defer or @stream directive)"
            ),
            extensions={"error_code": "UNEXPECTED_MULTIPLE_PAYLOADS", "status_code": 500},
        ),
        GraphQLUnionResolveTypeInvalidValueError.__name__: GQLErrorParams(
            cls=GraphQLUnionResolveTypeInvalidValueError,
            args={"name": "foo", "value": "bar"},
            message="Union 'foo' doesn't support 'bar' of type 'str'.",
            extensions={"error_code": "UNION_RESOLVE_TYPE_INVALID_VALUE", "status_code": 400},
        ),
        GraphQLUnionResolveTypeModelNotFoundError.__name__: GQLErrorParams(
            cls=GraphQLUnionResolveTypeModelNotFoundError,
            args={"name": "foo", "model": Task},
            message="Union 'foo' doesn't contain a type for model 'example_project.app.models.Task'.",
            extensions={"error_code": "UNION_RESOLVE_TYPE_MODEL_NOT_FOUND", "status_code": 400},
        ),
        GraphQLUnsupportedContentTypeError.__name__: GQLErrorParams(
            cls=GraphQLUnsupportedContentTypeError,
            args={"content_type": "application/example"},
            message="'application/example' is not a supported content type.",
            extensions={"error_code": "UNSUPPORTED_CONTENT_TYPE", "status_code": 415},
        ),
        GraphQLUnsupportedProtocolForSubscriptionsError.__name__: GQLErrorParams(
            cls=GraphQLUnsupportedProtocolForSubscriptionsError,
            args={},
            message="Subscriptions are not supported using this protocol.",
            extensions={"error_code": "UNSUPPORTED_PROTOCOL_FOR_SUBSCRIPTIONS", "status_code": 405},
        ),
        GraphQLValidationAbortedError.__name__: GQLErrorParams(
            cls=GraphQLValidationAbortedError,
            args={},
            message="Too many validation errors, error limit reached. Validation aborted.",
            extensions={"error_code": "VALIDATION_ABORTED", "status_code": 400},
        ),
        GraphQLValidationError.__name__: GQLErrorParams(
            cls=GraphQLValidationError,
            args={},
            message="Validation error.",
            extensions={"error_code": "VALIDATION_ERROR", "status_code": 400},
        ),
    })
)
def test_graphql_error(cls, args, message, extensions) -> None:
    error = cls(**args)
    assert error.message == message
    assert error.extensions == extensions


def test_graphql_error_group() -> None:
    error_1 = GraphQLError("foo")
    error_2 = GraphQLError("bar")
    error_3 = GraphQLError("baz")

    group_1 = GraphQLErrorGroup(errors=[error_1, error_2])
    group_2 = GraphQLErrorGroup(errors=[group_1, error_3])

    assert list(group_1.flatten()) == [error_1, error_2]
    assert list(group_2.flatten()) == [error_1, error_2, error_3]


def test_graphql_error_group__with_kwargs() -> None:
    class MyGroup(GraphQLErrorGroup):
        msg = "Error: {name}"

    err = MyGroup(errors=[GraphQLError("test")], name="test_name")
    assert "test_name" in err.args[0]


def test_graphql_error_group__str() -> None:
    error_1 = GraphQLError("foo")
    error_2 = GraphQLError("bar")
    group = GraphQLErrorGroup(errors=[error_1, error_2])
    result = str(group)
    assert "foo" in result
    assert "bar" in result


def test_graphql_error_group__located() -> None:
    error = GraphQLError("test")
    group = GraphQLErrorGroup(errors=[error])
    group.located(path=["field"], nodes=None)
    assert error.path == ["field"]


def test_graphql_error_group__located__already_set() -> None:
    error = GraphQLError("test", path=["existing"], nodes=[])
    group = GraphQLErrorGroup(errors=[error])
    group.located(path=["field"], nodes=None)
    assert error.path == ["existing"]


def test_graphql_error_group__flatten__non_graphql_error() -> None:
    error = GraphQLError("real")
    # Use a plain Exception that is not GraphQLError and not GraphQLErrorGroup
    other = ValueError("not-graphql")
    group = GraphQLErrorGroup(errors=[error, other])
    result = list(group.flatten())
    assert result == [error]


def test_graphql_error_group__located__nodes_already_set() -> None:
    existing_node = NameNode(value="test")
    error = GraphQLError("test", nodes=[existing_node])
    assert not error.path
    assert error.nodes  # nodes already set

    group = GraphQLErrorGroup(errors=[error])
    group.located(path=["field"], nodes=None)

    assert error.path == ["field"]
    assert existing_node in error.nodes


def test_graphql_status_error__no_code() -> None:
    error = GraphQLStatusError("something went wrong")
    assert "error_code" not in error.extensions
    assert error.extensions["status_code"] == 500  # default status


def test_graphql_status_error__graphql_fields() -> None:
    fields = GraphQLStatusError.graphql_fields()
    assert "message" in fields
    assert "code" in fields
    assert "status" in fields


def test_graphql_status_error__graphql_resolve() -> None:
    error = GraphQLPermissionError()
    result = GraphQLStatusError.graphql_resolve(error, mock_gql_info())
    assert result["message"] == "Permission denied."
    assert result["code"] == "PERMISSION_DENIED"
    assert result["status"] == 403


class WebsocketErrorParams(NamedTuple):
    cls: type[WebSocketError]
    args: dict[str, Any]
    reason: str
    code: GraphQLWebSocketCloseCode


@pytest.mark.parametrize(
    **parametrize_helper({
        "WebSocketConnectionClosedError": WebsocketErrorParams(
            cls=WebSocketConnectionClosedError,
            args={},
            reason="Connection closed",
            code=GraphQLWebSocketCloseCode.NORMAL_CLOSURE,
        ),
        "WebSocketConnectionInitAlreadyInProgressError": WebsocketErrorParams(
            cls=WebSocketConnectionInitAlreadyInProgressError,
            args={},
            reason="Connection initialisation already in progress",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketConnectionInitForbiddenError": WebsocketErrorParams(
            cls=WebSocketConnectionInitForbiddenError,
            args={},
            reason="Forbidden",
            code=GraphQLWebSocketCloseCode.FORBIDDEN,
        ),
        "WebSocketConnectionInitTimeoutError": WebsocketErrorParams(
            cls=WebSocketConnectionInitTimeoutError,
            args={},
            reason="Connection initialisation timeout",
            code=GraphQLWebSocketCloseCode.CONNECTION_INITIALISATION_TIMEOUT,
        ),
        "WebSocketEmptyMessageError": WebsocketErrorParams(
            cls=WebSocketEmptyMessageError,
            args={},
            reason="Received empty message from client",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInternalServerError": WebsocketErrorParams(
            cls=WebSocketInternalServerError,
            args={},
            reason="Internal server error",
            code=GraphQLWebSocketCloseCode.INTERNAL_SERVER_ERROR,
        ),
        "WebSocketInvalidCompleteMessageOperationIdError": WebsocketErrorParams(
            cls=WebSocketInvalidCompleteMessageOperationIdError,
            args={},
            reason="Complete message 'id' must be a string",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInvalidConnectionInitPayloadError": WebsocketErrorParams(
            cls=WebSocketInvalidConnectionInitPayloadError,
            args={},
            reason="ConnectionInit 'payload' must be a valid JSON object",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInvalidJSONError": WebsocketErrorParams(
            cls=WebSocketInvalidJSONError,
            args={},
            reason="WebSocket message must be a valid JSON object",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInvalidPingPayloadError": WebsocketErrorParams(
            cls=WebSocketInvalidPingPayloadError,
            args={},
            reason="Ping 'payload' must be a valid JSON object",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInvalidPongPayloadError": WebsocketErrorParams(
            cls=WebSocketInvalidPongPayloadError,
            args={},
            reason="Pong 'payload' must be a valid JSON object",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInvalidSubscribeOperationIdError": WebsocketErrorParams(
            cls=WebSocketInvalidSubscribeOperationIdError,
            args={},
            reason="Subscription 'id' must be a string",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketInvalidSubscribePayloadError": WebsocketErrorParams(
            cls=WebSocketInvalidSubscribePayloadError,
            args={},
            reason="Subscription 'payload' must be a valid JSON object",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketMissingCompleteMessageOperationIdError": WebsocketErrorParams(
            cls=WebSocketMissingCompleteMessageOperationIdError,
            args={},
            reason="Complete message must contain an 'id' field",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketMissingSubscribeOperationIdError": WebsocketErrorParams(
            cls=WebSocketMissingSubscribeOperationIdError,
            args={},
            reason="Subscribe message must contain an 'id' field",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketMissingSubscribePayloadError": WebsocketErrorParams(
            cls=WebSocketMissingSubscribePayloadError,
            args={},
            reason="Subscribe message must contain an 'payload' field",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketSubscriberForOperationIdAlreadyExistsError": WebsocketErrorParams(
            cls=WebSocketSubscriberForOperationIdAlreadyExistsError,
            args={"id": "foo"},
            reason="Subscriber for foo already exists",
            code=GraphQLWebSocketCloseCode.SUBSCRIBER_ALREADY_EXISTS,
        ),
        "WebSocketTooManyInitialisationRequestsError": WebsocketErrorParams(
            cls=WebSocketTooManyInitialisationRequestsError,
            args={},
            reason="Too many initialisation requests",
            code=GraphQLWebSocketCloseCode.TOO_MANY_INITIALISATION_REQUESTS,
        ),
        "WebSocketTypeMissingError": WebsocketErrorParams(
            cls=WebSocketTypeMissingError,
            args={},
            reason="WebSocket message must contain a 'type' field",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketUnauthorizedError": WebsocketErrorParams(
            cls=WebSocketUnauthorizedError,
            args={},
            reason="Unauthorized",
            code=GraphQLWebSocketCloseCode.UNAUTHORIZED,
        ),
        "WebSocketUnknownMessageTypeError": WebsocketErrorParams(
            cls=WebSocketUnknownMessageTypeError,
            args={"type": "foo"},
            reason="Unknown message type: 'foo'",
            code=GraphQLWebSocketCloseCode.BAD_REQUEST,
        ),
        "WebSocketUnsupportedSubProtocolError": WebsocketErrorParams(
            cls=WebSocketUnsupportedSubProtocolError,
            args={},
            reason="Subprotocol not acceptable",
            code=GraphQLWebSocketCloseCode.SUBPROTOCOL_NOT_ACCEPTABLE,
        ),
    })
)
def test_websocket_error(cls, args, reason, code) -> None:
    error = cls(**args)
    assert error.reason == reason
    assert error.code == code
