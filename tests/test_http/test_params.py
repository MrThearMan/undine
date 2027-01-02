from __future__ import annotations

import json
import urllib.parse

import pytest
from asgiref.sync import sync_to_async
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.http import QueryDict

from tests.factories import PersistedDocumentFactory
from tests.helpers import MockRequest, create_graphql_multipart_spec_request, create_multipart_form_data_request, exact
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
    GraphQLPersistedDocumentNotFoundError,
    GraphQLPersistedDocumentsNotSupportedError,
    GraphQLRequestDecodingError,
    GraphQLStatusError,
    GraphQLUnsupportedContentTypeError,
)
from undine.http.params import GraphQLHttpParams, GraphQLRequestParamsParser
from undine.persisted_documents.models import to_document_id


@pytest.fixture
def _no_persisted_documents(monkeypatch) -> None:
    """Act as if the persisted documents app is not installed."""
    monkeypatch.setattr(GraphQLRequestParamsParser, "document_lookup", None)
    monkeypatch.setattr(GraphQLRequestParamsParser, "document_lookup_async", None)


def test_parse_graphql_params() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"query": "query MyQuery { hello }", "variables": {}}',
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


async def test_parse_graphql_params__async() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"query": "query MyQuery { hello }", "variables": {}}',
    )

    params = await GraphQLRequestParamsParser.run_async(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__get_request() -> None:
    data = {
        "query": "query MyQuery { hello }",
        "variables": "{}",
        "operationName": "MyQuery",
        "extensions": "{}",
    }
    query = urllib.parse.urlencode(data, quote_via=urllib.parse.quote)

    request = MockRequest(
        method="GET",
        GET=QueryDict(query, encoding="utf-8"),
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name == "MyQuery"
    assert params.extensions == {}


def test_parse_graphql_params__no_content_type_header() -> None:
    data = {
        "query": "query MyQuery { hello }",
        "variables": "{}",
    }
    query = urllib.parse.urlencode(data, quote_via=urllib.parse.quote)

    request = MockRequest(
        method="POST",
        GET=QueryDict(query, encoding="utf-8"),
        content_type=None,
    )

    with pytest.raises(GraphQLMissingContentTypeError):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__json_content__decode_error() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b"\xd3\x01Z\x05\xce\x18i\xaa\xadA\xfe)\\\xcc\xf7C",
    )

    msg = "Could not decode body with encoding 'utf-8'."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__json_content__not_json() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"query": query MyQuery { hello }',
    )

    msg = "Could not load JSON body."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__json_content__not_dict() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'[{"query": "query MyQuery { hello }"}]',
    )

    msg = "JSON body should convert to a dictionary."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__graphql_content() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/graphql",
        body=b"query MyQuery { hello }",
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__query_method__json_content() -> None:
    request = MockRequest(
        method="QUERY",
        content_type="application/json",
        body=b'{"query": "query MyQuery { hello }", "variables": {"value": 1}}',
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {"value": 1}
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__query_method__graphql_content() -> None:
    request = MockRequest(
        method="QUERY",
        content_type="application/graphql",
        body=b"query MyQuery { hello }",
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__query_method__url_parameters_ignored() -> None:
    request = MockRequest(
        method="QUERY",
        content_type="application/json",
        body=b"",
    )
    request.GET.appendlist("query", "query MyQuery { hello }")

    msg = "Could not load JSON body."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__query_method__form_urlencoded_content() -> None:
    data = {"query": "query MyQuery { hello }"}
    query = urllib.parse.urlencode(data, quote_via=urllib.parse.quote)

    request = MockRequest(
        method="QUERY",
        content_type="application/x-www-form-urlencoded",
        body=query.encode("utf-8"),
        POST=QueryDict(query, encoding="utf-8"),
    )

    msg = "'application/x-www-form-urlencoded' is not a supported content type."
    with pytest.raises(GraphQLUnsupportedContentTypeError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__query_method__multipart_content() -> None:
    data: dict[str, str | bytes] = {"query": "query MyQuery { hello }"}
    request = create_multipart_form_data_request(data=data)
    request.method = "QUERY"

    msg = f"'{request.content_type}' is not a supported content type."
    with pytest.raises(GraphQLUnsupportedContentTypeError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__form_urlencoded_content() -> None:
    data = {
        "query": "query MyQuery { hello }",
        "variables": "{}",
    }
    query = urllib.parse.urlencode(data, quote_via=urllib.parse.quote)

    request = MockRequest(
        method="POST",
        content_type="application/x-www-form-urlencoded",
        POST=QueryDict(query, encoding="utf-8"),
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__multipart_content() -> None:
    data: dict[str, str | bytes] = {
        "query": "query MyQuery { hello }",
        "variables": "{}",
    }
    request = create_multipart_form_data_request(data=data)

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__multipart_content__file_upload() -> None:
    request = create_graphql_multipart_spec_request()

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "mutation($file: File!) { files(files: $file) { id } }"
    assert params.variables is not None
    assert list(params.variables.keys()) == ["file"]
    assert isinstance(params.variables["file"], InMemoryUploadedFile)
    assert params.operation_name is None
    assert params.extensions == {}


def test_parse_graphql_params__multipart_content__file_upload__missing_operations() -> None:
    request = create_graphql_multipart_spec_request(operations=None)

    with pytest.raises(GraphQLMissingOperationsError):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__multipart_content__file_upload__operations_not_a_mapping() -> None:
    request = create_graphql_multipart_spec_request(operations="hello world")

    msg = "The `operations` value is not a mapping."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__multipart_content__file_upload__missing_map() -> None:
    request = create_graphql_multipart_spec_request(operations_map=None)

    with pytest.raises(GraphQLMissingFileMapError):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__multipart_content__file_upload__map_not_a_mapping() -> None:
    request = create_graphql_multipart_spec_request(operations_map="hello world")

    msg = "The `map` value is not a mapping."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__multipart_content__file_upload__values_must_be_a_list() -> None:
    request = create_graphql_multipart_spec_request(operations_map={"0": "variables.file"})

    msg = "The `map` value is not a mapping from string to list of strings."
    with pytest.raises(GraphQLRequestDecodingError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__unsupported_content() -> None:
    request = MockRequest(
        method="POST",
        content_type="text/plain",
    )

    msg = "'text/plain' is not a supported content type."
    with pytest.raises(GraphQLStatusError, match=exact(msg)):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.usefixtures(_no_persisted_documents.__name__)
def test_parse_graphql_params__mising_query() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"variables": {}}',
    )

    with pytest.raises(GraphQLMissingQueryError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.usefixtures(_no_persisted_documents.__name__)
def test_parse_graphql_params__null_query() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"query": null, "variables": {}}',
    )

    with pytest.raises(GraphQLMissingQueryError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__persisted_documents() -> None:
    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"documentId": "1", "variables": {}}',
    )

    params = GraphQLRequestParamsParser.run(request)

    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


@pytest.mark.django_db
def test_parse_graphql_params__persisted_documents__no_document_id() -> None:
    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"variables": {}}',
    )

    with pytest.raises(GraphQLMissingDocumentError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__persisted_documents__no_document_matching_id() -> None:
    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"documentId": "2", "variables": {}}',
    )

    with pytest.raises(GraphQLPersistedDocumentNotFoundError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__persisted_documents__only__no_document_id(undine_settings) -> None:
    undine_settings.PERSISTED_DOCUMENTS_ONLY = True

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"variables": {}}',
    )

    with pytest.raises(GraphQLMissingDocumentIDError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__persisted_documents__only__query_ignored(undine_settings) -> None:
    undine_settings.PERSISTED_DOCUMENTS_ONLY = True

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"query": "query OtherQuery { hello }", "documentId": "1", "variables": {}}',
    )

    params = GraphQLRequestParamsParser.run(request)

    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


@pytest.mark.django_db
def test_parse_graphql_params__persisted_documents__only__query_ignored__no_document_id(undine_settings) -> None:
    undine_settings.PERSISTED_DOCUMENTS_ONLY = True

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"query": "query OtherQuery { hello }", "variables": {}}',
    )

    with pytest.raises(GraphQLMissingDocumentIDError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db(transaction=True)
async def test_parse_graphql_params__persisted_document__async() -> None:
    await sync_to_async(PersistedDocumentFactory.create)(document_id="1", document="query MyQuery { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"documentId": "1"}',
    )

    params = await GraphQLRequestParamsParser.run_async(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {}


@pytest.mark.django_db
def test_parse_graphql_params__aqp__not_enabled(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = False

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")
    body = {"extensions": {"persistedQuery": {"version": 1, "sha256Hash": "1"}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    with pytest.raises(GraphQLAPQNotSupportedError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__aqp(undine_settings) -> None:

    document = "query MyQuery { hello }"
    document_id = to_document_id(document)
    PersistedDocumentFactory.create(document_id=document_id, document=document)

    sha_hash = document_id.split(":")[1]
    body = {"extensions": {"persistedQuery": {"version": 1, "sha256Hash": sha_hash}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    params = GraphQLRequestParamsParser.run(request)

    assert isinstance(params, GraphQLHttpParams)
    assert params.document == "query MyQuery { hello }"
    assert params.variables == {}
    assert params.operation_name is None
    assert params.extensions == {"persistedQuery": {"version": 1, "sha256Hash": sha_hash}, "persistedQueryUsed": True}


@pytest.mark.django_db
def test_parse_graphql_params__aqp__version_missing(undine_settings) -> None:

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")
    body = {"extensions": {"persistedQuery": {"sha256Hash": "1"}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    with pytest.raises(GraphQLAPQVersionMissingError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__aqp__invalid_version(undine_settings) -> None:

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")
    body = {"extensions": {"persistedQuery": {"version": "foo", "sha256Hash": "1"}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    with pytest.raises(GraphQLAPQVersionInvalidError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__aqp__unsupported_version(undine_settings) -> None:

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")
    body = {"extensions": {"persistedQuery": {"version": 2, "sha256Hash": "1"}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    with pytest.raises(GraphQLAPQVersionNotSupportedError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__aqp__hash_missing(undine_settings) -> None:

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")
    body = {"extensions": {"persistedQuery": {"version": 1}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    with pytest.raises(GraphQLAPQHashMissingError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db
def test_parse_graphql_params__aqp__invalid_hash(undine_settings) -> None:

    PersistedDocumentFactory.create(document_id="1", document="query MyQuery { hello }")
    body = {"extensions": {"persistedQuery": {"version": 1, "sha256Hash": 1}}}

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=json.dumps(body).encode("utf-8"),
    )

    with pytest.raises(GraphQLAPQHashInvalidError):
        GraphQLRequestParamsParser.run(request)


def test_parse_graphql_params__unsupported_application_content_type() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/xml",
        body=b"<query>hello</query>",
    )

    with pytest.raises(GraphQLUnsupportedContentTypeError):
        GraphQLRequestParamsParser.run(request)


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures(_no_persisted_documents.__name__)
async def test_parse_graphql_params__async__no_query__persisted_docs_not_installed() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"variables": {}}',
    )

    with pytest.raises(GraphQLMissingQueryError):
        await GraphQLRequestParamsParser.run_async(request)


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures(_no_persisted_documents.__name__)
async def test_parse_graphql_params__async__persisted_docs_only__not_installed(undine_settings) -> None:
    undine_settings.PERSISTED_DOCUMENTS_ONLY = True

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"variables": {}}',
    )

    with pytest.raises(GraphQLPersistedDocumentsNotSupportedError):
        await GraphQLRequestParamsParser.run_async(request)


@pytest.mark.django_db(transaction=True)
async def test_parse_graphql_params__async__persisted_documents_only__no_document_id(undine_settings) -> None:
    undine_settings.PERSISTED_DOCUMENTS_ONLY = True

    await sync_to_async(PersistedDocumentFactory.create)(document_id="1", document="query { hello }")

    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"variables": {}}',
    )

    with pytest.raises(GraphQLMissingDocumentIDError):
        await GraphQLRequestParamsParser.run_async(request)


@pytest.mark.django_db(transaction=True)
async def test_parse_graphql_params__async__persisted_document__not_found() -> None:
    request = MockRequest(
        method="POST",
        content_type="application/json",
        body=b'{"documentId": "nonexistent", "variables": {}}',
    )

    with pytest.raises(GraphQLPersistedDocumentNotFoundError):
        await GraphQLRequestParamsParser.run_async(request)
