from __future__ import annotations

from contextlib import suppress
from typing import Any

from django.db.models import F, Model, Q
from graphql import GraphQLNamedType, GraphQLWrappingType

from undine.converters import convert_to_description
from undine.converters.refs import LazyLambda, TypeRef
from undine.core.reflection import is_namedtuple
from undine.core.text import get_docstring
from undine.parsers.parse_docstring import docstring_parser
from undine.query.interface_type import InterfaceField
from undine.query.pagination import OffsetPagination
from undine.query.query_type import LazyGenericForeignKey, LazyRelation
from undine.relay import Connection
from undine.subscriptions.signals import SignalSubscription
from undine.typing import CombinableExpression, ModelField


@convert_to_description.register
def _(ref: Any, **kwargs: Any) -> Any:
    docstring = get_docstring(ref)
    return docstring_parser.parse_body(docstring)


@convert_to_description.register
def _(ref: ModelField, **kwargs: Any) -> Any:
    help_text = getattr(ref, "help_text", None) or None
    if help_text is None:
        return None
    return str(help_text)


@convert_to_description.register
def _(_: type[Model], **kwargs: Any) -> Any:
    return None


@convert_to_description.register
def _(_: CombinableExpression | F | Q, **kwargs: Any) -> Any:
    return None


@convert_to_description.register
def _(_: TypeRef, **kwargs: Any) -> Any:
    return None


@convert_to_description.register
def _(ref: type[tuple], **kwargs: Any) -> Any:
    if not is_namedtuple(ref):
        return None

    # For NamedTuples, don't use the generated docstring.
    default_doc = ref.__name__ + str(ref._fields).replace("'", "")
    if ref.__doc__ == default_doc:
        return None

    return ref.__doc__


@convert_to_description.register
def _(ref: LazyRelation, **kwargs: Any) -> Any:
    return convert_to_description(ref.field)


@convert_to_description.register
def _(ref: LazyGenericForeignKey, **kwargs: Any) -> Any:
    return convert_to_description(ref.field)


@convert_to_description.register
def _(_: LazyLambda, **kwargs: Any) -> Any:
    return None


@convert_to_description.register
def _(_: GraphQLNamedType, **kwargs: Any) -> Any:
    return None


@convert_to_description.register
def _(ref: GraphQLWrappingType, **kwargs: Any) -> Any:
    return convert_to_description(ref.of_type)


@convert_to_description.register
def _(ref: Connection, **kwargs: Any) -> Any:
    return ref.description


@convert_to_description.register
def _(ref: OffsetPagination, **kwargs: Any) -> Any:
    if ref.description is not None:
        return ref.description
    if ref.interface_type:
        return convert_to_description(ref.interface_type, **kwargs)
    if ref.union_type:
        return convert_to_description(ref.union_type, **kwargs)
    return convert_to_description(ref.query_type, **kwargs)


@convert_to_description.register
def _(ref: InterfaceField, **kwargs: Any) -> Any:
    return ref.description


@convert_to_description.register
def _(ref: SignalSubscription, **kwargs: Any) -> Any:
    return ref.description


with suppress(ImportError):  # pragma: no cover
    from undine.db.full_text_search import PostgresFTS

    @convert_to_description.register
    def _(_: PostgresFTS, **kwargs: Any) -> Any:
        return None
