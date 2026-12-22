from __future__ import annotations

from django.apps import AppConfig


class UndinePersistedDocumentsConfig(AppConfig):
    """
    Add persisted documents to Undine as defined by the GraphQL over HTTP spec.
    See: https://github.com/graphql/graphql-over-http/blob/persisted-documents-get-url/spec/Appendix%20A%20--%20Persisted%20Documents.md
    """

    name = "undine.persisted_documents"
    label = "persisted_documents"
    verbose_name = "persisted documents"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from undine.hook_managers import register_lifecycle_hook  # noqa: PLC0415
        from undine.http.params import GraphQLRequestParamsParser  # noqa: PLC0415
        from undine.persisted_documents.hooks import AutomaticPersistedQueriesHook  # noqa: PLC0415
        from undine.persisted_documents.models import get_persisted_document, get_persisted_document_async  # noqa: PLC0415

        register_lifecycle_hook(AutomaticPersistedQueriesHook)
        GraphQLRequestParamsParser.document_lookup = get_persisted_document
        GraphQLRequestParamsParser.document_lookup_async = get_persisted_document_async
