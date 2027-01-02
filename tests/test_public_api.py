from __future__ import annotations

import dataclasses
import sys
import types
from collections.abc import Callable
from io import StringIO
from typing import Any, NamedTuple

import pytest
from django.core.management import call_command

from example_project.app.management.commands.public_api import (
    BREAKING,
    RELEASE_NOTE,
    REVIEW,
    SAFE,
    Classification,
    PublicAPIBaseWithoutCheckError,
    class_members,
    classify_python_changes,
    describe_signature,
    describe_typed_dict_keys,
    find_contract_errors,
    load_contract,
)
from tests.helpers import (
    ClassKeywordsEmpty,
    ClassKeywordsNew,
    ClassKeywordsOld,
    exact,
    parametrize_helper,
    signature_changed_default,
    signature_keyword_only,
    signature_new_args,
    signature_new_keyword_only_with_default,
    signature_new_kwargs,
    signature_new_positional_before_others,
    signature_new_positional_with_default_at_end,
    signature_new_required,
    signature_no_parameters,
    signature_one_optional_parameter,
    signature_one_parameter,
    signature_positional_only,
    signature_renamed,
    signature_renamed_positional_only,
    signature_reordered,
    signature_two_parameters,
    signature_wider_return,
    signature_wider_type,
    worst_result,
)
from undine import DataLoader
from undine.persisted_documents.models import PersistedDocument

NAME = "example.function"


def test_public_api__check__snapshots_up_to_date() -> None:
    stdout = StringIO()

    call_command("public_api", check=True, stdout=stdout)

    assert stdout.getvalue() == "Public API snapshots are up to date.\n"


def test_public_api__base_without_check() -> None:
    with pytest.raises(PublicAPIBaseWithoutCheckError, match=exact("--base can only be used with --check.")):
        call_command("public_api", base="HEAD")


class SignatureChangeParams(NamedTuple):
    old: Callable[..., Any]
    new: Callable[..., Any]
    called: str
    overridden: str


@pytest.mark.parametrize(
    **parametrize_helper({
        "new keyword-only parameter with a default": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_new_keyword_only_with_default,
            called=SAFE,
            overridden=BREAKING,
        ),
        "new positional parameter with a default, at the end": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_new_positional_with_default_at_end,
            called=SAFE,
            overridden=BREAKING,
        ),
        "new positional parameter before others": SignatureChangeParams(
            old=signature_one_optional_parameter,
            new=signature_new_positional_before_others,
            called=BREAKING,
            overridden=BREAKING,
        ),
        "new required parameter": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_new_required,
            called=BREAKING,
            overridden=BREAKING,
        ),
        "removed parameter": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_no_parameters,
            called=BREAKING,
            overridden=BREAKING,
        ),
        "renamed parameter": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_renamed,
            called=BREAKING,
            overridden=BREAKING,
        ),
        "renamed positional-only parameter": SignatureChangeParams(
            old=signature_positional_only,
            new=signature_renamed_positional_only,
            called=SAFE,
            overridden=BREAKING,
        ),
        "reordered positional parameters": SignatureChangeParams(
            old=signature_two_parameters,
            new=signature_reordered,
            called=BREAKING,
            overridden=BREAKING,
        ),
        "positional-or-keyword to keyword-only": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_keyword_only,
            called=BREAKING,
            overridden=SAFE,
        ),
        "positional-or-keyword to positional-only": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_positional_only,
            called=BREAKING,
            overridden=SAFE,
        ),
        "keyword-only to positional-or-keyword": SignatureChangeParams(
            old=signature_keyword_only,
            new=signature_one_parameter,
            called=SAFE,
            overridden=BREAKING,
        ),
        "positional-only to positional-or-keyword": SignatureChangeParams(
            old=signature_positional_only,
            new=signature_one_parameter,
            called=SAFE,
            overridden=BREAKING,
        ),
        "required to optional": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_one_optional_parameter,
            called=SAFE,
            overridden=BREAKING,
        ),
        "changed default value": SignatureChangeParams(
            old=signature_one_optional_parameter,
            new=signature_changed_default,
            called=BREAKING,
            overridden=SAFE,
        ),
        "new *args": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_new_args,
            called=SAFE,
            overridden=BREAKING,
        ),
        "new **kwargs": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_new_kwargs,
            called=SAFE,
            overridden=BREAKING,
        ),
        "changed parameter type": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_wider_type,
            called=REVIEW,
            overridden=REVIEW,
        ),
        "changed return type": SignatureChangeParams(
            old=signature_one_parameter,
            new=signature_wider_return,
            called=REVIEW,
            overridden=REVIEW,
        ),
    }),
)
def test_classify_python_changes__signature(
    old: Callable[..., Any],
    new: Callable[..., Any],
    called: str,
    overridden: str,
) -> None:
    old_lines = describe_signature(NAME, old)
    new_lines = describe_signature(NAME, new)

    called_results = classify_python_changes(
        overridden=set(), semi_public=set(), old_lines=old_lines, new_lines=new_lines
    )
    overridden_results = classify_python_changes(
        overridden={NAME},
        semi_public=set(),
        old_lines=old_lines,
        new_lines=new_lines,
    )

    assert worst_result(called_results) == called
    assert worst_result(overridden_results) == overridden


class TypedDictChangeParams(NamedTuple):
    old: type
    new: type
    result: str


@pytest.mark.parametrize(
    **parametrize_helper({
        "new key": TypedDictChangeParams(old=ClassKeywordsOld, new=ClassKeywordsNew, result=SAFE),
        "removed key": TypedDictChangeParams(old=ClassKeywordsOld, new=ClassKeywordsEmpty, result=BREAKING),
    }),
)
def test_classify_python_changes__class_keywords(old: type, new: type, result: str) -> None:
    old_lines = describe_typed_dict_keys("example.QueryType[keyword]", old)
    new_lines = describe_typed_dict_keys("example.QueryType[keyword]", new)

    results = classify_python_changes(overridden=set(), semi_public=set(), old_lines=old_lines, new_lines=new_lines)

    assert worst_result(results) == result


def test_classify_python_changes__callable_added() -> None:
    new_lines = describe_signature(NAME, signature_one_parameter)

    results = classify_python_changes(overridden=set(), semi_public=set(), old_lines=[], new_lines=new_lines)

    assert results == [Classification(result=SAFE, qualified_name=NAME, reason="callable added")]


def test_classify_python_changes__callable_removed() -> None:
    old_lines = describe_signature(NAME, signature_one_parameter)

    results = classify_python_changes(overridden=set(), semi_public=set(), old_lines=old_lines, new_lines=[])

    assert results == [Classification(result=BREAKING, qualified_name=NAME, reason="callable removed")]


def test_classify_python_changes__semi_public_break_needs_release_note() -> None:
    old_lines = describe_signature(NAME, signature_one_parameter)

    results = classify_python_changes(overridden=set(), semi_public={NAME}, old_lines=old_lines, new_lines=[])

    assert results == [Classification(result=RELEASE_NOTE, qualified_name=NAME, reason="callable removed")]


def test_classify_python_changes__semi_public_class_member() -> None:
    old_lines = describe_signature("example.Class.method", signature_one_parameter)

    results = classify_python_changes(
        overridden=set(),
        semi_public={"example.Class"},
        old_lines=old_lines,
        new_lines=[],
    )

    assert results == [
        Classification(result=RELEASE_NOTE, qualified_name="example.Class.method", reason="callable removed"),
    ]


def test_find_contract_errors__module_without_all() -> None:
    contract = dataclasses.replace(load_contract(), modules=[__name__])

    errors = find_contract_errors(contract=contract, old_snapshot_names=set())

    assert errors == [f"Module '{__name__}' in [modules] has no '__all__'."]


def test_find_contract_errors__underscore_name_in_all(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("example_module")
    module.__all__ = ["_internal"]
    monkeypatch.setitem(sys.modules, "example_module", module)
    contract = dataclasses.replace(load_contract(), modules=["example_module"])

    errors = find_contract_errors(contract=contract, old_snapshot_names=set())

    assert errors == ["Name 'example_module._internal' has a leading underscore, so it cannot be in '__all__'."]


def test_class_members__skip_members_that_another_library_adds() -> None:
    # Django's 'ModelBase' adds 'objects', 'DoesNotExist' and others, and Django 6.0 adds 'NotUpdated'.
    members = class_members(PersistedDocument)

    assert members == {"Meta", "__str__", "created_at", "document", "document_id"}


def test_class_members__skip_members_with_a_leading_underscore() -> None:
    members = class_members(DataLoader)

    underscore_members = {member for member in members if member.startswith("_")}

    assert underscore_members == {"__init__"}
