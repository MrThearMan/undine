from __future__ import annotations

import dataclasses
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, ClassVar

from django.http.request import MediaType

from undine.core.reflection import is_list_of
from undine.exceptions import (
    GraphQLAPQHashInvalidError,
    GraphQLAPQHashMissingError,
    GraphQLAPQNotSupportedError,
    GraphQLAPQVersionInvalidError,
    GraphQLAPQVersionMissingError,
    GraphQLAPQVersionNotSupportedError,
    GraphQLMissingContentTypeError,
    GraphQLMissingDocumentError,
    GraphQLMissingDocumentIDError,
    GraphQLMissingFileMapError,
    GraphQLMissingOperationsError,
    GraphQLMissingQueryError,
    GraphQLPersistedDocumentsNotSupportedError,
    GraphQLRequestDecodingError,
    GraphQLUnsupportedContentTypeError,
)
from undine.http.files import place_files
from undine.http.request import decode_body, load_json_dict, parse_json_body
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from django.core.files.uploadedfile import UploadedFile

    from undine.typing import DjangoRequestProtocol

__all__ = [
    "GraphQLHttpParams",
    "GraphQLRequestParamsParser",
    "register_document_lookup",
]


class GraphQLRequestParamsParser:
    """Parse GraphQLParams from a given HttpRequest."""

    document_lookup: ClassVar[Callable[[str], str] | None] = None
    """Finds a persisted document by its ID. Set with 'register_document_lookup'."""

    document_lookup_async: ClassVar[Callable[[str], Awaitable[str]] | None] = None
    """Async version of 'document_lookup'."""

    @classmethod
    def run(cls, request: DjangoRequestProtocol) -> GraphQLHttpParams:
        data = cls.parse_body(request)
        return cls.get_graphql_params(data)

    @classmethod
    async def run_async(cls, request: DjangoRequestProtocol) -> GraphQLHttpParams:
        data = cls.parse_body(request)
        return await cls.get_graphql_params_async(data)

    @classmethod
    def parse_body(cls, request: DjangoRequestProtocol) -> dict[str, str]:
        if request.method == "GET":
            return request.GET.dict()  # type: ignore[return-value]

        if not request.content_type:
            raise GraphQLMissingContentTypeError

        content_type = MediaType(request.content_type)
        charset = str(content_type.params.get("charset", "utf-8"))

        if content_type.main_type == "application":
            if content_type.sub_type == "json":
                return parse_json_body(request.body, charset=charset)
            if content_type.sub_type == "graphql":
                return {"query": decode_body(request.body, charset=charset)}

        # 'QUERY' is a safe method, so it should not upload files.
        # Django also does not parse 'QUERY' request bodies into 'request.POST'.
        if request.method == "QUERY":
            raise GraphQLUnsupportedContentTypeError(content_type=content_type)

        if content_type.main_type == "application" and content_type.sub_type == "x-www-form-urlencoded":
            return request.POST.dict()  # type: ignore[return-value]

        if (
            undine_settings.FILE_UPLOAD_ENABLED
            and content_type.main_type == "multipart"
            and content_type.sub_type == "form-data"
        ):
            if request.FILES:
                return cls.parse_file_uploads(request.POST.dict(), request.FILES.dict())  # type: ignore[arg-type]
            return request.POST.dict()  # type: ignore[return-value]

        raise GraphQLUnsupportedContentTypeError(content_type=content_type)

    @classmethod
    def parse_file_uploads(cls, post_data: dict[str, str], files: dict[str, UploadedFile]) -> dict[str, Any]:
        operations = cls.get_operations(post_data)
        files_map = cls.get_map(post_data)
        place_files(operations, files_map, files)
        return operations

    @classmethod
    def get_operations(cls, post_data: dict[str, str]) -> dict[str, Any]:
        operations: str | None = post_data.get("operations")
        if not isinstance(operations, str):
            raise GraphQLMissingOperationsError

        return load_json_dict(
            operations,
            decode_error_msg="The `operations` value must be a JSON object.",
            type_error_msg="The `operations` value is not a mapping.",
        )

    @classmethod
    def get_map(cls, post_data: dict[str, str]) -> dict[str, list[str]]:
        files_map_str: str | None = post_data.get("map")
        if not isinstance(files_map_str, str):
            raise GraphQLMissingFileMapError

        files_map = load_json_dict(
            files_map_str,
            decode_error_msg="The `map` value must be a JSON object.",
            type_error_msg="The `map` value is not a mapping.",
        )

        for value in files_map.values():
            if not is_list_of(value, str, allow_empty=True):
                msg = "The `map` value is not a mapping from string to list of strings."
                raise GraphQLRequestDecodingError(msg)

        return files_map

    @classmethod
    def get_graphql_params(cls, data: dict[str, Any]) -> GraphQLHttpParams:
        extensions = cls.get_operation_extensions(data)
        document = cls.parse_document(data, extensions)
        variables = cls.get_operation_variables(data)
        operation_name = cls.get_operation_name(data)

        return GraphQLHttpParams(
            document=document,
            variables=variables,
            operation_name=operation_name,
            extensions=extensions,
        )

    @classmethod
    async def get_graphql_params_async(cls, data: dict[str, Any]) -> GraphQLHttpParams:
        extensions = cls.get_operation_extensions(data)
        document = await cls.parse_document_async(data, extensions)
        variables = cls.get_operation_variables(data)
        operation_name = cls.get_operation_name(data)

        return GraphQLHttpParams(
            document=document,
            variables=variables,
            operation_name=operation_name,
            extensions=extensions,
        )

    @classmethod
    def get_operation_name(cls, data: dict[str, Any]) -> str | None:
        return _get_string_parameter(data.get("operationName"), type_error_msg="Operation name must be a string.")

    @classmethod
    def get_operation_variables(cls, data: dict[str, Any]) -> dict[str, Any]:
        return _get_json_map_parameter(
            data.get("variables"),
            decode_error_msg="Variables are invalid JSON.",
            type_error_msg="Variables must be a mapping.",
        )

    @classmethod
    def get_operation_extensions(cls, data: dict[str, Any]) -> dict[str, Any]:
        return _get_json_map_parameter(
            data.get("extensions"),
            decode_error_msg="Extensions are invalid JSON.",
            type_error_msg="Extensions must be a mapping.",
        )

    @classmethod
    def get_query(cls, data: dict[str, Any]) -> str | None:
        return _get_string_parameter(data.get("query"), type_error_msg="The `query` parameter must be a string.")

    @classmethod
    def get_document_id(cls, data: dict[str, Any]) -> str | None:
        return _get_string_parameter(data.get("documentId"), type_error_msg="Document ID must be a string.")

    @classmethod
    def parse_document(cls, data: dict[str, Any], extensions: dict[str, Any]) -> str:
        if not undine_settings.PERSISTED_DOCUMENTS_ONLY:
            query = cls.get_query(data)
            if query is not None:
                return query

            if cls.document_lookup is None:
                raise GraphQLMissingQueryError

        if cls.document_lookup is None:
            # Add 'code' so that Apollo Client knows what's going on.
            extensions = {"code": "PERSISTED_QUERY_NOT_SUPPORTED"}
            raise GraphQLPersistedDocumentsNotSupportedError(extensions=extensions)

        document_id = cls.get_document_id(data)
        if document_id is None:
            document_id = cls.get_apq_document_id(extensions)

        if not document_id:
            if undine_settings.PERSISTED_DOCUMENTS_ONLY:
                raise GraphQLMissingDocumentIDError
            raise GraphQLMissingDocumentError

        return cls.document_lookup(document_id)

    @classmethod
    async def parse_document_async(cls, data: dict[str, Any], extensions: dict[str, Any]) -> str:
        if not undine_settings.PERSISTED_DOCUMENTS_ONLY:
            query = cls.get_query(data)
            if query is not None:
                return query

            if cls.document_lookup_async is None:
                raise GraphQLMissingQueryError

        if cls.document_lookup_async is None:
            # Add 'code' so that Apollo Client knows what's going on.
            extensions = {"code": "PERSISTED_QUERY_NOT_SUPPORTED"}
            raise GraphQLPersistedDocumentsNotSupportedError(extensions=extensions)

        document_id = cls.get_document_id(data)
        if document_id is None:
            document_id = cls.get_apq_document_id(extensions)

        if not document_id:
            if undine_settings.PERSISTED_DOCUMENTS_ONLY:
                raise GraphQLMissingDocumentIDError
            raise GraphQLMissingDocumentError

        return await cls.document_lookup_async(document_id)

    @classmethod
    def get_apq_document_id(cls, extensions: dict[str, Any]) -> str | None:
        persisted_query: Any = extensions.get("persistedQuery")
        if persisted_query is None:
            return None

        if not isinstance(persisted_query, dict):
            msg = "The `persistedQuery` extension must be a mapping."
            raise GraphQLRequestDecodingError(msg, status=HTTPStatus.UNPROCESSABLE_ENTITY)

        if not undine_settings.AUTOMATIC_PERSISTED_QUERIES:
            # Add 'code' so that Apollo Client knows what's going on.
            extensions = {"code": "PERSISTED_QUERY_NOT_SUPPORTED"}
            raise GraphQLAPQNotSupportedError(extensions=extensions)

        version: int | None = persisted_query.get("version")
        if version is None:
            raise GraphQLAPQVersionMissingError

        if not isinstance(version, int):
            raise GraphQLAPQVersionInvalidError

        if version != 1:
            raise GraphQLAPQVersionNotSupportedError(version=version)

        sha256_hash: str | None = persisted_query.get("sha256Hash")
        if sha256_hash is None:
            raise GraphQLAPQHashMissingError

        if not isinstance(sha256_hash, str):
            raise GraphQLAPQHashInvalidError

        # Mark the persisted query as used so that we won't try to save it again.
        extensions["persistedQueryUsed"] = True

        return f"sha256:{sha256_hash}"


def register_document_lookup(
    *,
    lookup: Callable[[str], str],
    lookup_async: Callable[[str], Awaitable[str]],
) -> None:
    """Set how requests find persisted documents by their ID. Used by the persisted documents app."""
    GraphQLRequestParamsParser.document_lookup = lookup
    GraphQLRequestParamsParser.document_lookup_async = lookup_async


@dataclasses.dataclass(frozen=True, slots=True)
class GraphQLHttpParams:
    """Holds the parameters from a GraphQL HTTP request."""

    document: str
    variables: dict[str, Any]
    operation_name: str | None
    extensions: dict[str, Any]


def _get_json_map_parameter(value: Any, *, decode_error_msg: str, type_error_msg: str) -> dict[str, Any]:
    if value is None:
        return {}

    # GET requests and form data send maps as JSON strings.
    if isinstance(value, str):
        # An empty string is the same as a missing parameter.
        # See: https://http-spec.graphql.org/September2026/#sec-GET
        if not value:
            return {}

        return load_json_dict(
            value,
            decode_error_msg=decode_error_msg,
            type_error_msg=type_error_msg,
            decode_error_status=HTTPStatus.UNPROCESSABLE_ENTITY,
        )

    if not isinstance(value, dict):
        raise GraphQLRequestDecodingError(type_error_msg, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    return value


def _get_string_parameter(value: Any, *, type_error_msg: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise GraphQLRequestDecodingError(type_error_msg, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    # An empty string is the same as a missing parameter.
    return value or None
