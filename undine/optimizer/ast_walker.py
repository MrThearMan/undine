from __future__ import annotations

import dataclasses
import itertools
from collections import defaultdict
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, TypeGuard

from django.db.models import ForeignKey
from graphql import (
    FieldNode,
    FragmentSpreadNode,
    GraphQLIncludeDirective,
    GraphQLInterfaceType,
    GraphQLObjectType,
    GraphQLSkipDirective,
    GraphQLUnionType,
    InlineFragmentNode,
    get_directive_values,
)
from graphql.execution.collect_fields import get_field_entry_key

from undine.core.text import to_snake_case
from undine.db.meta import get_model_field, is_generic_foreign_key, is_to_many, is_to_one
from undine.exceptions import GraphQLOptimizerError, ModelFieldError
from undine.gql.fragment_arguments import get_collected_field_node_ids, uses_fragment_arguments
from undine.gql.info import copy_info, get_field_def
from undine.gql.types import get_underlying_type, is_typename_metafield
from undine.gql.undine_extensions import get_undine_interface_type, get_undine_query_type
from undine.relay.connection import is_connection, is_edge, is_page_info
from undine.relay.node import is_node_interface
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import Generator

    from django.contrib.contenttypes.fields import GenericForeignKey
    from django.db.models import Field, Model
    from graphql import (
        FragmentDefinitionNode,
        GraphQLAbstractType,
        GraphQLCompositeType,
        GraphQLNamedOutputType,
        GraphQLScalarType,
        SelectionNode,
    )
    from graphql.execution.values import NodeWithDirective, VariableValues

    from undine.typing import GQLInfo, ModelField, ObjectSelections, Selections, ToManyField, ToOneField

__all__ = [
    "AbstractSelections",
    "GraphQLASTWalker",
    "is_relation_id",
    "should_skip_node",
]


class GraphQLASTWalker:  # noqa: PLR0904
    """Class for walking the GraphQL AST and handling the different nodes."""

    def __init__(self, info: GQLInfo, model: type[Model]) -> None:
        self.info = info
        self.model = model

    def run(self) -> None:
        field_type = self.info.parent_type
        field_node = self.info.field_nodes[0]
        self.handle_query_class(field_type, field_node)

    def handle_query_class(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> None:
        field_type: GraphQLCompositeType = self.get_field_type(parent_type, field_node)  # type: ignore[assignment]
        if field_node.selection_set is not None:  # pragma: no branch
            self.handle_selections(field_type, field_node.selection_set.selections)

    def handle_selections(self, parent_type: GraphQLCompositeType, selections: Selections) -> None:
        if isinstance(parent_type, GraphQLInterfaceType | GraphQLUnionType):
            self.handle_abstract_type(parent_type, selections)
            return

        self.handle_object_type(parent_type, selections)  # type: ignore[arg-type]

    def handle_abstract_type(self, parent_type: GraphQLAbstractType, selections: Selections) -> None:
        if is_node_interface(parent_type):
            self.handle_node_interface(parent_type, selections)

        results = self.flatten_abstract_type_selections(selections)

        for type_name, member_selections in results.member_selections.items():
            member_type: GraphQLObjectType = self.info.schema.get_type(type_name)  # type: ignore[assignment]

            member_model = self.get_model(member_type)
            if member_model is None:  # pragma: no cover
                continue

            # Abstract types are only optimized in the top-level of the query.
            # In this case, we only optimize the fragment for the model that was set
            # in Optimizer initialization. Resolvers should run optimizer
            # for each returned concrete type separately.
            if member_model != self.model:
                continue

            fragment_selections = itertools.chain(member_selections, results.field_nodes)
            self.handle_selections(member_type, fragment_selections)

        # If there is no fragment for some concrete implementation of an interface,
        # but some fields have been selected from the interface, we still need to fetch
        # the concrete implementations with the interface fields selected.
        if isinstance(parent_type, GraphQLInterfaceType) and results.field_nodes:
            undine_interface = get_undine_interface_type(parent_type)
            if undine_interface is None:  # pragma: no cover
                return

            types_without_fragments = (
                query_type.__schema_name__
                for query_type in undine_interface.__concrete_implementations__()
                if query_type.__schema_name__ not in results.member_selections
            )

            for type_name in types_without_fragments:
                member_type = self.info.schema.get_type(type_name)  # type: ignore[assignment]

                member_model = self.get_model(member_type)
                if member_model is None:  # pragma: no cover
                    continue

                if member_model != self.model:
                    continue

                self.handle_selections(member_type, results.field_nodes)

    def handle_node_interface(self, parent_type: GraphQLInterfaceType, selections: Selections) -> None: ...

    def handle_object_type(self, parent_type: GraphQLObjectType, selections: ObjectSelections) -> None:
        collected_field_node_ids = self.get_collected_field_node_ids(parent_type)

        for selection in selections:
            if self.should_skip(selection, collected_field_node_ids=collected_field_node_ids):
                continue

            if is_typename_metafield(selection):
                self.handle_typename_metafield(parent_type, selection)
                continue

            if isinstance(selection, FieldNode):
                with self.with_child_info(parent_type, selection):
                    self.handle_field_node(parent_type, selection)

            elif isinstance(selection, FragmentSpreadNode):
                fragment_definition = self.get_fragment_def(selection)
                fragment_selections: ObjectSelections = fragment_definition.selection_set.selections  # type: ignore[assignment]
                self.handle_object_type(parent_type, fragment_selections)

            elif isinstance(selection, InlineFragmentNode):
                self.handle_selections(parent_type, selection.selection_set.selections)

            else:  # pragma: no cover
                msg = f"Unhandled object selection node: '{selection}'"
                raise GraphQLOptimizerError(msg)

    def handle_field_node(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> None:
        if is_connection(parent_type):
            self.handle_connection(parent_type, field_node)
            return

        if is_edge(parent_type):
            self.handle_edge_field(parent_type, field_node)
            return

        if is_page_info(parent_type):
            self.handle_page_info_field(parent_type, field_node)
            return

        field_model = self.get_model(parent_type)
        if field_model is None:  # pragma: no cover
            return

        with self.use_model(field_model):
            self.handle_model_field(parent_type, field_node)

    def handle_typename_metafield(self, parent_type: GraphQLCompositeType, field_node: FieldNode) -> None: ...

    def handle_connection(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> None:
        field_type: GraphQLObjectType = self.get_field_type(parent_type, field_node)  # type: ignore[assignment]

        if field_node.name.value == undine_settings.TOTAL_COUNT_PARAM_NAME:
            self.handle_total_count(field_type, field_node)  # type: ignore[arg-type]
            return

        if field_node.selection_set is not None:  # pragma: no branch
            self.handle_selections(field_type, field_node.selection_set.selections)

    def handle_edge_field(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> None:
        field_type: GraphQLObjectType = self.get_field_type(parent_type, field_node)  # type: ignore[assignment]

        if field_node.selection_set is not None:
            self.handle_selections(field_type, field_node.selection_set.selections)

    def handle_page_info_field(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> None: ...

    def handle_total_count(self, scalar: GraphQLScalarType, field_node: FieldNode) -> None: ...

    def handle_model_field(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> None:
        field_name = to_snake_case(field_node.name.value)

        try:
            field: ModelField | None = get_model_field(model=self.model, lookup=field_name)
        except ModelFieldError:
            field = None

        if field is None:
            self.handle_custom_field(parent_type, field_node)
            return

        if not field.is_relation or is_relation_id(field, field_node):
            self.handle_normal_field(parent_type, field_node, field)  # type: ignore[arg-type]
            return

        if is_generic_foreign_key(field):
            self.handle_generic_foreign_key(parent_type, field_node, field)
            return

        if is_to_one(field):
            self.handle_to_one_field(parent_type, field_node, field)
            return

        if is_to_many(field):
            self.handle_to_many_field(parent_type, field_node, field)
            return

        msg = f"Unhandled field: '{field.name}'"  # pragma: no cover
        raise GraphQLOptimizerError(msg)  # pragma: no cover

    def handle_custom_field(
        self,
        parent_type: GraphQLObjectType,
        field_node: FieldNode,
    ) -> None: ...

    def handle_normal_field(
        self,
        parent_type: GraphQLObjectType,
        field_node: FieldNode,
        field: Field,
    ) -> None: ...

    def handle_to_one_field(
        self,
        parent_type: GraphQLObjectType,
        field_node: FieldNode,
        related_field: ToOneField,
    ) -> None:
        field_type: GraphQLObjectType = self.get_field_type(parent_type, field_node)  # type: ignore[assignment]
        if field_node.selection_set is not None:
            self.handle_selections(field_type, field_node.selection_set.selections)

    def handle_to_many_field(
        self,
        parent_type: GraphQLObjectType,
        field_node: FieldNode,
        related_field: ToManyField,
    ) -> None:
        field_type: GraphQLObjectType = self.get_field_type(parent_type, field_node)  # type: ignore[assignment]
        if field_node.selection_set is not None:
            self.handle_selections(field_type, field_node.selection_set.selections)

    def handle_generic_foreign_key(  # pragma: no cover
        self,
        parent_type: GraphQLObjectType,
        field_node: FieldNode,
        related_field: GenericForeignKey,
    ) -> None:
        field_type: GraphQLUnionType = self.get_field_type(parent_type, field_node)  # type: ignore[assignment]
        if field_node.selection_set is not None:
            self.handle_selections(field_type, field_node.selection_set.selections)

    def get_model(self, object_type: GraphQLObjectType) -> type[Model] | None:
        query_type = get_undine_query_type(object_type)
        if query_type is None:
            return None
        return query_type.__model__

    def get_field_type(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> GraphQLNamedOutputType:
        graphql_field = get_field_def(self.info.schema, parent_type, field_node)
        return get_underlying_type(graphql_field.type)  # type: ignore[return-value,type-var]

    def get_fragment_def(self, fragment_spread: FragmentSpreadNode) -> FragmentDefinitionNode:
        fragment_name = fragment_spread.name.value
        return self.info.fragments[fragment_name]

    def flatten_abstract_type_selections(self, selections: Selections) -> AbstractSelections:
        """Split selections on an abstract type into the ones for every member and the ones for a single member."""
        results = AbstractSelections()

        for selection in selections:
            if self.should_skip(selection, collected_field_node_ids=None):
                continue

            if isinstance(selection, FieldNode):
                results.field_nodes.append(selection)
                continue

            fragment: FragmentDefinitionNode | InlineFragmentNode = (  # type: ignore[assignment]
                self.get_fragment_def(selection) if isinstance(selection, FragmentSpreadNode) else selection  # type: ignore[assignment]
            )

            type_condition = fragment.type_condition
            fragment_selections = fragment.selection_set.selections

            fragment_type = None if type_condition is None else self.info.schema.get_type(type_condition.name.value)

            if isinstance(fragment_type, GraphQLObjectType):
                results.member_selections[fragment_type.name] += fragment_selections
                continue

            # A fragment without a type condition, or one on another abstract type,
            # applies to every member the same way the surrounding selections do.
            fragment_results = self.flatten_abstract_type_selections(fragment_selections)
            results.field_nodes += fragment_results.field_nodes
            for type_name, member_selections in fragment_results.member_selections.items():
                results.member_selections[type_name] += member_selections

        return results

    def get_collected_field_node_ids(self, runtime_type: GraphQLObjectType) -> set[int] | None:
        """
        Get the identities of the field nodes the executor collects for the current field with the given runtime type.
        `None` if the operation doesn't use fragment arguments, since then `@skip` and `@include` can be evaluated
        directly without collecting the fields.
        """
        if not uses_fragment_arguments(self.info):
            return None
        return get_collected_field_node_ids(self.info, runtime_type)

    def should_skip(self, selection: SelectionNode, *, collected_field_node_ids: set[int] | None) -> bool:
        if not uses_fragment_arguments(self.info):
            return should_skip_node(selection, self.info.variable_values)

        # `@skip` and `@include` can refer to fragment variables, which are only known to the executor.
        # Instead of evaluating them, field nodes are checked against the fields the executor collects.
        # Fragments are always walked into, since their field nodes are checked the same way.
        if collected_field_node_ids is None or not isinstance(selection, FieldNode):
            return False
        return id(selection) not in collected_field_node_ids

    @contextmanager
    def use_model(self, model: type[Model]) -> Generator[None, Any, None]:
        orig_model = self.model
        try:
            self.model = model
            yield
        finally:
            self.model = orig_model

    @contextmanager
    def with_child_info(self, parent_type: GraphQLObjectType, field_node: FieldNode) -> Generator[None, None, None]:
        parent_info = self.info

        field_name = field_node.name.value
        field_def = get_field_def(self.info.schema, parent_type, field_node)
        key = get_field_entry_key(field_node)
        path = self.info.path.add_key(key, parent_type.name)

        info = copy_info(
            self.info,
            field_name=field_name,
            field_nodes=[field_node],
            return_type=field_def.type,
            parent_type=parent_type,
            path=path,
        )

        try:
            self.info = info  # type: ignore[assignment]
            yield
        finally:
            self.info = parent_info


def is_relation_id(field: ModelField, field_node: FieldNode) -> TypeGuard[ForeignKey]:
    return isinstance(field, ForeignKey) and field.get_attname() == to_snake_case(field_node.name.value)


def should_skip_node(node: NodeWithDirective, variable_values: VariableValues) -> bool:
    skip_args = get_directive_values(GraphQLSkipDirective, node, variable_values)
    if skip_args is not None and skip_args["if"] is True:
        return True

    include_args = get_directive_values(GraphQLIncludeDirective, node, variable_values)
    return include_args is not None and include_args["if"] is False


@dataclasses.dataclass(slots=True)
class AbstractSelections:
    """Flattened selections for an abstract type."""

    field_nodes: list[FieldNode] = dataclasses.field(default_factory=list)
    """Fields selected on the abstract type itself. These are selected from every member."""

    member_selections: dict[str, list[SelectionNode]] = dataclasses.field(default_factory=lambda: defaultdict(list))
    """Selections meant for a single member, by that member's type name."""
