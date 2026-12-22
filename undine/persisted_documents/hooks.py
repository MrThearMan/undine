from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from graphql import GraphQLError, OperationType

from undine.exceptions import GraphQLAPQHashInvalidError
from undine.gql.document import get_operation_definition
from undine.gql.errors import get_error_execution_result
from undine.hooks import HookPriority, LifecycleHook
from undine.http.params import GraphQLRequestParamsParser
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator


class AutomaticPersistedQueriesHook(LifecycleHook):
    """Hook for saving automatic persisted queries."""

    priority: ClassVar[int] = HookPriority.PERSISTED_QUERIES

    @classmethod
    def is_enabled(cls) -> bool:
        return undine_settings.AUTOMATIC_PERSISTED_QUERIES

    def on_execution(self) -> Generator[None, None, None]:
        if "persistedQuery" not in self.context.extensions or "persistedQueryUsed" in self.context.extensions:
            yield
            return

        operation = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        if operation.operation != OperationType.QUERY:
            yield
            return

        try:
            apq_id = GraphQLRequestParamsParser.get_apq_document_id(self.context.extensions)
        except GraphQLError as error:
            self.context.result = get_error_execution_result(error)
            yield
            return

        from undine.persisted_documents.models import PersistedDocument, to_document_id  # noqa: PLC0415

        document_id = to_document_id(self.context.source)
        if document_id != apq_id:
            self.context.result = get_error_execution_result(GraphQLAPQHashInvalidError())
            yield
            return

        PersistedDocument.objects.update_or_create(
            document_id=document_id,
            defaults={"document": self.context.source},
        )

        yield

    async def on_execution_async(self) -> AsyncGenerator[None, None]:
        if "persistedQuery" not in self.context.extensions or "persistedQueryUsed" in self.context.extensions:
            yield
            return

        operation = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        if operation.operation != OperationType.QUERY:
            yield
            return

        try:
            apq_id = GraphQLRequestParamsParser.get_apq_document_id(self.context.extensions)
        except GraphQLError as error:
            self.context.result = get_error_execution_result(error)
            yield
            return

        from undine.persisted_documents.models import PersistedDocument, to_document_id  # noqa: PLC0415

        document_id = to_document_id(self.context.source)
        if document_id != apq_id:
            self.context.result = get_error_execution_result(GraphQLAPQHashInvalidError())
            yield
            return

        await PersistedDocument.objects.aupdate_or_create(
            document_id=document_id,
            defaults={"document": self.context.source},
        )

        yield
