from __future__ import annotations

from typing import TYPE_CHECKING, Any, Unpack

from graphql import GraphQLResolveInfo, get_argument_values

from undine.gql.fragment_arguments import get_fragment_variable_values

if TYPE_CHECKING:
    from graphql import FieldNode, GraphQLField, GraphQLObjectType, GraphQLSchema
    from graphql.pyutils import Path

    from undine.typing import GQLInfo, GQLInfoDict

__all__ = [
    "copy_info",
    "get_arguments",
    "get_field_path_identifier",
    "get_queried_field_name",
]


def get_arguments(info: GQLInfo) -> dict[str, Any]:
    """Get input arguments for the current field from the GraphQL resolve info."""
    graphql_field = info.parent_type.fields[info.field_name]
    fragment_variable_values = get_fragment_variable_values(info)
    return get_argument_values(graphql_field, info.field_nodes[0], info.variable_values, fragment_variable_values)


def get_queried_field_name(original_name: str, info: GQLInfo) -> str:
    """Get the name of a field in the current query."""
    return original_name if info.path.key == info.field_name else info.path.key  # type: ignore[return-value]


def get_field_path_identifier(path: Path) -> str:
    """Get the field path of the current field."""
    return ".".join(key for key in path.as_list() if isinstance(key, str))


def get_field_def(schema: GraphQLSchema, parent_type: GraphQLObjectType, field_node: FieldNode) -> GraphQLField:
    return schema.get_field(parent_type=parent_type, field_name=field_node.name.value)  # type: ignore[return-value]


async def pre_evaluate_request_user(info: GQLInfo) -> None:
    """
    Fetches the request user from the context and caches it to the request.
    This is a workaround when current user is required in an async event loop,
    but the function itself is not async.
    """
    # '_current_user' would be set by 'django.contrib.auth.middleware.get_user' when calling 'request.user'
    info.context.request._cached_user = await info.context.request.auser()  # type: ignore[attr-defined]  # noqa: SLF001


def copy_info(info: GQLInfo, **kwargs: Unpack[GQLInfoDict]) -> GQLInfo:
    return GraphQLResolveInfo(  # type: ignore[return-value]
        field_name=kwargs.get("field_name", info.field_name),
        field_nodes=kwargs.get("field_nodes", info.field_nodes),
        return_type=kwargs.get("return_type", info.return_type),
        parent_type=kwargs.get("parent_type", info.parent_type),
        path=kwargs.get("path", info.path),
        schema=kwargs.get("schema", info.schema),
        fragments=kwargs.get("fragments", info.fragments),
        root_value=kwargs.get("root_value", info.root_value),
        operation=kwargs.get("operation", info.operation),
        variable_values=kwargs.get("variable_values", info.variable_values),
        context=kwargs.get("context", info.context),
        is_awaitable=kwargs.get("is_awaitable", info.is_awaitable),
        abort_signal=kwargs.get("abort_signal", info.abort_signal),
        async_helpers=kwargs.get("async_helpers", info.async_helpers),
    )
