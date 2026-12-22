from __future__ import annotations

import hashlib

from django.db.models import CharField, DateTimeField, Model, TextField

from undine.exceptions import GraphQLPersistedDocumentNotFoundError

from .validators import validate_document, validate_document_id

__all__ = [
    "PersistedDocument",
    "PersistedDocumentBase",
    "get_persisted_document",
    "get_persisted_document_async",
    "to_document_id",
]


class PersistedDocumentBase(Model):
    """Persisted document base class."""

    document_id = CharField(max_length=255, primary_key=True, validators=[validate_document_id])
    document = TextField(validators=[validate_document])
    created_at = DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        verbose_name = "persisted document"
        verbose_name_plural = "persisted documents"

    def __str__(self) -> str:
        return f"Persisted document '{self.document_id}'"


class PersistedDocument(PersistedDocumentBase):
    """Persisted document."""

    class Meta(PersistedDocumentBase.Meta):
        swappable = "UNDINE_PERSISTED_DOCUMENTS_MODEL"


def to_document_id(document: str) -> str:
    payload = hashlib.sha256(document.encode("utf-8")).hexdigest()
    return f"sha256:{payload}"


def get_persisted_document(document_id: str) -> str:
    try:
        persisted_document = PersistedDocument.objects.get(document_id=document_id)
    except PersistedDocument.DoesNotExist as error:
        # Add 'code' so that Apollo Client knows what's going on.
        extensions = {"code": "PERSISTED_DOCUMENT_NOT_FOUND"}
        raise GraphQLPersistedDocumentNotFoundError(document_id=document_id, extensions=extensions) from error

    return persisted_document.document


async def get_persisted_document_async(document_id: str) -> str:
    try:
        persisted_document = await PersistedDocument.objects.aget(document_id=document_id)
    except PersistedDocument.DoesNotExist as error:
        # Add 'code' so that Apollo Client knows what's going on.
        extensions = {"code": "PERSISTED_DOCUMENT_NOT_FOUND"}
        raise GraphQLPersistedDocumentNotFoundError(document_id=document_id, extensions=extensions) from error

    return persisted_document.document
