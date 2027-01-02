from __future__ import annotations

import ast
import dataclasses
import difflib
import enum
import importlib
import importlib.util
import inspect
import re
import subprocess
import textwrap
import tomllib
import typing
from functools import cached_property
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.management import BaseCommand, CommandError, CommandParser, get_commands, load_command_class

import undine.typing
from undine import DirectiveArgument
from undine.settings import DEFAULTS

if TYPE_CHECKING:
    from collections.abc import Iterable


class Command(BaseCommand):
    help = "Write snapshots of the public API defined in the contract, or check the code against them."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--check",
            action="store_true",
            default=False,
            help="Compare the code with the snapshots instead of writing them. Exits non-zero on any difference.",
        )
        parser.add_argument(
            "--base",
            default=None,
            metavar="REF",
            help="With --check, compare with the snapshots at this git ref instead of the working tree.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["base"] is not None and not options["check"]:
            raise PublicAPIBaseWithoutCheckError

        contract = load_contract()
        snapshots = build_snapshots(contract)

        mypy_public_api = build_mypy_public_api(contract)

        if not options["check"]:
            old_python_lines = read_snapshot(PYTHON_SNAPSHOT, base=None)
            old_python_snapshot = parse_python_snapshot(old_python_lines)
            old_python_keys = set(old_python_snapshot.keys)
            contract_errors = find_contract_errors(contract=contract, old_snapshot_names=old_python_keys)
            if contract_errors:
                raise PublicAPIContractError(errors=contract_errors)

            for file_name, lines in snapshots.items():
                path = SNAPSHOT_DIR / file_name
                text = join_lines(lines)
                path.write_text(text, encoding="utf-8")
                self.stdout.write(self.style.SUCCESS(f"Wrote {path}"))
            MYPY_PUBLIC_API_PATH.write_text(mypy_public_api, encoding="utf-8")
            self.stdout.write(self.style.SUCCESS(f"Wrote {MYPY_PUBLIC_API_PATH}"))
            return

        report = check_snapshots(
            contract=contract,
            snapshots=snapshots,
            mypy_public_api=mypy_public_api,
            base=options["base"],
        )
        if report.text:
            self.stdout.write(report.text)
        if not report.passed:
            raise PublicAPICheckFailedError

        self.stdout.write(self.style.SUCCESS("Public API snapshots are up to date."))


REPOSITORY_ROOT = settings.BASE_DIR.parent
SNAPSHOT_DIR = REPOSITORY_ROOT / ".agents" / "skills" / "undine-api-review"
CONTRACT_PATH = SNAPSHOT_DIR / "contract.toml"
PYPROJECT_PATH = REPOSITORY_ROOT / "pyproject.toml"
MYPY_PUBLIC_API_PATH = REPOSITORY_ROOT / "mypy_undine" / "public_api.py"

PYTHON_SNAPSHOT = "python.txt"
SETTINGS_SNAPSHOT = "settings.txt"
COMMANDS_SNAPSHOT = "commands.txt"
ENTRY_POINTS_SNAPSHOT = "entry-points.txt"

OWN_PACKAGES = frozenset({"undine", "pytest_undine"})

# Names that Python itself adds to classes. They are not part of any class interface,
# and some of them differ between Python versions.
PYTHON_GENERATED_MEMBERS = frozenset({
    "__abstractmethods__",
    "__annotate__",
    "__annotate_func__",
    "__annotations__",
    "__annotations_cache__",
    "__classcell__",
    "__dataclass_fields__",
    "__dataclass_params__",
    "__dict__",
    "__doc__",
    "__firstlineno__",
    "__hash__",
    "__init_subclass__",
    "__match_args__",
    "__module__",
    "__mutable_keys__",
    "__non_callable_proto_members__",
    "__optional_keys__",
    "__orig_bases__",
    "__orig_class__",
    "__parameters__",
    "__protocol_attrs__",
    "__qualname__",
    "__readonly_keys__",
    "__required_keys__",
    "__slotnames__",
    "__slots__",
    "__static_attributes__",
    "__subclasshook__",
    "__total__",
    "__type_params__",
    "__weakref__",
})

POSITIONAL_KINDS = frozenset({"positional-only", "positional-or-keyword"})
VARIADIC_KINDS = frozenset({"var-positional", "var-keyword"})

BREAKING = "breaking"
RELEASE_NOTE = "release-note"
REVIEW = "review"
SAFE = "safe"
SEVERITY_ORDER = {SAFE: 0, REVIEW: 1, RELEASE_NOTE: 2, BREAKING: 3}
RESULT_WIDTH = max(len(result) for result in SEVERITY_ORDER)

MISSING_ANNOTATION = "?"
MISSING = object()


class OptionalKey:
    """Default value shown for a key that a caller may leave out of an unpacked TypedDict."""

    def __repr__(self) -> str:
        return "<optional>"


OPTIONAL_KEY = OptionalKey()


class PublicAPICheckFailedError(CommandError):
    def __init__(self) -> None:
        super().__init__(
            "Public API check failed. Run `just api` to update the snapshots after reviewing the changes.",
        )


class PublicAPIBaseWithoutCheckError(CommandError):
    def __init__(self) -> None:
        super().__init__("--base can only be used with --check.")


class PublicAPIContractError(CommandError):
    def __init__(self, *, errors: list[str]) -> None:
        lines = "\n".join(f"  {error}" for error in errors)
        super().__init__(f"Fix the contract before writing the snapshots:\n{lines}")


@dataclasses.dataclass(frozen=True, kw_only=True)
class Contract:
    modules: list[str]
    public_names: set[str]
    semi_public_names: set[str]
    internal_names: set[str]
    public_members: set[str]
    semi_public_members: set[str]
    internal_members: set[str]
    overridden: set[str]
    settings: dict[str, str]
    kinds: dict[str, str]

    @property
    def supported_names(self) -> set[str]:
        return self.public_names | self.semi_public_names

    @property
    def supported_members(self) -> set[str]:
        return self.public_members | self.semi_public_members

    @property
    def semi_public(self) -> set[str]:
        return self.semi_public_names | self.semi_public_members


@dataclasses.dataclass(frozen=True, kw_only=True)
class Parameter:
    index: int
    kind: str
    name: str
    annotation: str | None
    default: str | None


@dataclasses.dataclass(kw_only=True)
class CallableEntry:
    header: str
    parameters: list[Parameter] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(frozen=True, kw_only=True)
class Classification:
    result: str
    qualified_name: str
    reason: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class Report:
    passed: bool
    text: str


def load_contract() -> Contract:
    text = CONTRACT_PATH.read_text(encoding="utf-8")
    return parse_contract(text)


def parse_contract(text: str) -> Contract:
    data = tomllib.loads(text)
    return Contract(
        modules=data["modules"]["public"],
        public_names=set(data["names"]["public"]),
        semi_public_names=set(data["names"].get("semi-public", [])),
        internal_names=set(data["names"]["internal"]),
        public_members=set(data["members"]["public"]),
        semi_public_members=set(data["members"].get("semi-public", [])),
        internal_members=set(data["members"]["internal"]),
        overridden=set(data["overridden"]["public"]),
        settings=data["settings"],
        kinds=data["kinds"],
    )


def build_snapshots(contract: Contract) -> dict[str, list[str]]:
    return {
        PYTHON_SNAPSHOT: build_python_snapshot(contract),
        SETTINGS_SNAPSHOT: build_settings_snapshot(contract),
        COMMANDS_SNAPSHOT: build_commands_snapshot(),
        ENTRY_POINTS_SNAPSHOT: build_entry_points_snapshot(),
    }


def check_snapshots(
    *,
    contract: Contract,
    snapshots: dict[str, list[str]],
    mypy_public_api: str,
    base: str | None,
) -> Report:
    old_snapshots = {file_name: read_snapshot(file_name, base=base) for file_name in snapshots}
    old_python_snapshot = parse_python_snapshot(old_snapshots[PYTHON_SNAPSHOT])
    old_python_keys = set(old_python_snapshot.keys)

    # A name that the change removes from the contract keeps its level and its [overridden] entry from before.
    old_contract = read_old_contract(contract=contract, base=base)
    semi_public = contract.semi_public | old_contract.semi_public
    overridden = contract.overridden | old_contract.overridden

    sections: list[str] = []

    contract_errors = find_contract_errors(contract=contract, old_snapshot_names=old_python_keys)
    if contract_errors:
        sections.append("Contract errors:\n" + "\n".join(f"  {error}" for error in contract_errors))

    # The file is generated from the contract, so it is always compared with the working tree.
    old_mypy_public_api = MYPY_PUBLIC_API_PATH.read_text(encoding="utf-8") if MYPY_PUBLIC_API_PATH.is_file() else ""
    changed = old_mypy_public_api != mypy_public_api
    if changed:
        relative_path = MYPY_PUBLIC_API_PATH.relative_to(REPOSITORY_ROOT).as_posix()
        sections.append(f"'{relative_path}' does not match the contract.")

    for file_name, new_lines in snapshots.items():
        old_lines = old_snapshots[file_name]
        if old_lines == new_lines:
            continue

        changed = True
        if file_name == PYTHON_SNAPSHOT:
            classifications = classify_python_changes(
                overridden=overridden,
                semi_public=semi_public,
                old_lines=old_lines,
                new_lines=new_lines,
            )
            sections.append(format_classifications(classifications))

        diff = difflib.unified_diff(old_lines, new_lines, fromfile=file_name, tofile=file_name, lineterm="")
        sections.append("\n".join(diff))

    return Report(passed=not contract_errors and not changed, text="\n\n".join(sections))


def read_old_contract(*, contract: Contract, base: str | None) -> Contract:
    old_contract_lines = read_snapshot(CONTRACT_PATH.name, base=base)
    if not old_contract_lines:
        return contract
    old_contract_text = join_lines(old_contract_lines)
    return parse_contract(old_contract_text)


def build_python_snapshot(contract: Contract) -> list[str]:
    lines: list[str] = []

    for qualified_name in sorted(contract.supported_names):
        value = resolve_name(qualified_name)
        if value is not MISSING:
            lines.extend(describe_name(qualified_name, value))

    for qualified_name in sorted(contract.supported_members):
        owner_name, _, member_name = qualified_name.rpartition(".")
        owner = resolve_name(owner_name)
        if owner is MISSING:
            continue
        owner_members = class_members(owner)
        if member_name in owner_members:
            lines.extend(describe_member(qualified_name, owner=owner, member_name=member_name))

    return lines


def describe_name(qualified_name: str, value: Any) -> list[str]:
    if inspect.ismodule(value):
        return [f"{qualified_name} [module]"]

    if inspect.isclass(value) and issubclass(value, enum.Enum):
        lines = [f"{qualified_name} [enum]"]
        lines.extend(f"{qualified_name}.{member.name} = {normalize_repr(member.value)}" for member in value)
        return lines

    if inspect.isclass(value) and typing.is_typeddict(value):
        return [f"{qualified_name} [TypedDict]", *describe_typed_dict_keys(qualified_name, value)]

    if inspect.isclass(value):
        return [f"{qualified_name} [class]", *describe_class_keywords(qualified_name, value)]

    if (callable(value) and hasattr(value, "__wrapped__")) or inspect.isroutine(value):
        return describe_signature(qualified_name, value)

    return [f"{qualified_name} [{type(value).__name__}]"]


def describe_member(qualified_name: str, *, owner: type, member_name: str) -> list[str]:
    try:
        raw = inspect.getattr_static(owner, member_name)
    except AttributeError:
        return [describe_attribute(qualified_name, owner=owner, member_name=member_name)]

    if isinstance(raw, staticmethod | classmethod | property | cached_property) or inspect.isfunction(raw):
        return describe_member_function(qualified_name, raw)

    return [describe_member_value(qualified_name, raw)]


def describe_attribute(qualified_name: str, *, owner: type, member_name: str) -> str:
    """Attributes that only an annotation or a `self.<name> = ...` assignment creates."""
    instance_attributes = find_instance_attributes(owner)
    annotation = find_class_annotation(owner, member_name)
    if annotation == MISSING_ANNOTATION and member_name in instance_attributes:
        return f"{qualified_name}: {instance_attributes[member_name]} [instance attribute]"
    return f"{qualified_name}: {annotation} [attribute]"


def describe_member_function(qualified_name: str, raw: Any) -> list[str]:
    if isinstance(raw, staticmethod):
        return describe_signature(qualified_name, raw.__func__, marker="staticmethod")

    if isinstance(raw, classmethod):
        return describe_signature(qualified_name, raw.__func__, marker="classmethod")

    if isinstance(raw, property | cached_property):
        getter = raw.fget if isinstance(raw, property) else raw.func
        if getter is None:
            return [f"{qualified_name} [{type(raw).__name__}]"]
        getter_signature = inspect.signature(getter)
        return_annotation = format_annotation(getter_signature.return_annotation)
        return [f"{qualified_name} [{type(raw).__name__}] -> {return_annotation}"]

    return describe_signature(qualified_name, raw)


def describe_member_value(qualified_name: str, raw: Any) -> str:
    if isinstance(raw, DirectiveArgument):
        return f"{qualified_name} [DirectiveArgument] {raw.ref} = {normalize_repr(raw.default_value)}"

    if inspect.isclass(raw):
        return f"{qualified_name} [class]"

    if raw is None or isinstance(raw, str | int | float | bool):
        return f"{qualified_name} = {normalize_repr(raw)}"

    return f"{qualified_name} [{type(raw).__name__}]"


def describe_signature(qualified_name: str, function: Any, *, marker: str | None = None) -> list[str]:
    header_name = f"{qualified_name} [{marker}]" if marker else qualified_name

    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        return [f"{header_name} [callable]"]

    lines = [f"{header_name} -> {format_annotation(signature.return_annotation)}"]
    for index, parameter in enumerate(expand_unpacked_keywords(signature)):
        kind = parameter.kind.name.lower().replace("_", "-")
        text = f"{qualified_name} [{index}] {kind} {parameter.name}"
        if parameter.annotation is not inspect.Parameter.empty:
            text += f": {format_annotation(parameter.annotation)}"
        if parameter.default is not inspect.Parameter.empty:
            text += f" = {normalize_repr(parameter.default)}"
        lines.append(text)
    return lines


def expand_unpacked_keywords(signature: inspect.Signature) -> list[inspect.Parameter]:
    """
    Replace `**kwargs: Unpack[SomeParams]` with one keyword-only parameter per key,
    because the keys are the real parameters that users pass.
    """
    parameters: list[inspect.Parameter] = []
    for parameter in signature.parameters.values():
        typed_dict = find_unpacked_typed_dict(parameter)
        if typed_dict is None:
            parameters.append(parameter)
            continue

        for key in sorted(typed_dict.__required_keys__ | typed_dict.__optional_keys__):
            default = inspect.Parameter.empty if key in typed_dict.__required_keys__ else OPTIONAL_KEY
            keyword = inspect.Parameter(
                key,
                kind=inspect.Parameter.KEYWORD_ONLY,
                annotation=find_class_annotation(typed_dict, key),
                default=default,
            )
            parameters.append(keyword)
    return parameters


def find_unpacked_typed_dict(parameter: inspect.Parameter) -> Any:
    if parameter.kind is not inspect.Parameter.VAR_KEYWORD or not isinstance(parameter.annotation, str):
        return None

    match = re.fullmatch(r"Unpack\[(\w+)\]", parameter.annotation)
    if match is None:
        return None

    # The TypedDicts are imported only for type checking where they are used, but all of them live in `undine.typing`.
    return getattr(undine.typing, match.group(1), None)


def describe_class_keywords(qualified_name: str, cls: type) -> list[str]:
    """Class keyword arguments, such as `auto=True` in `class TaskType(QueryType[Task], auto=True)`."""
    metaclass = type(cls)
    if not is_own(metaclass):
        return []

    signature = inspect.signature(metaclass.__new__)
    for parameter in signature.parameters.values():
        typed_dict = find_unpacked_typed_dict(parameter)
        if typed_dict is not None:
            return describe_typed_dict_keys(f"{qualified_name}[keyword]", typed_dict)
    return []


def describe_typed_dict_keys(prefix: str, typed_dict: Any) -> list[str]:
    lines: list[str] = []
    for key in sorted(typed_dict.__required_keys__ | typed_dict.__optional_keys__):
        annotation = find_class_annotation(typed_dict, key)
        required = "required" if key in typed_dict.__required_keys__ else "optional"
        lines.append(f"{prefix}.{key}: {annotation} [{required}]")
    return lines


def find_class_annotation(cls: type, name: str) -> str:
    for base_class in cls.__mro__:
        annotations = inspect.get_annotations(base_class)
        if name in annotations:
            return format_annotation(annotations[name])
    return MISSING_ANNOTATION


def format_annotation(annotation: Any) -> str:
    if annotation is inspect.Parameter.empty:
        return MISSING_ANNOTATION
    if isinstance(annotation, str):
        return annotation
    # Before Python 3.14, the string annotations of a `TypedDict` are wrapped in `ForwardRef`.
    if isinstance(annotation, typing.ForwardRef):
        return annotation.__forward_arg__
    return inspect.formatannotation(annotation)


def normalize_repr(value: Any) -> str:
    return re.sub(r" at 0x[0-9a-fA-F]+", " at 0x...", repr(value))


MYPY_PUBLIC_API_TEMPLATE = """\
# Generated by `just api` from `.agents/skills/undine-api-review/contract.toml`. Do not edit.
# Full names where public Undine objects and the classes of public members are defined.

from __future__ import annotations

PUBLIC_OBJECTS: frozenset[str] = frozenset({{
{objects}
}})

PUBLIC_MEMBERS: frozenset[str] = frozenset({{
{members}
}})
"""


def build_mypy_public_api(contract: Contract) -> str:
    objects: set[str] = set()
    members: set[str] = set()

    for qualified_name in contract.supported_names:
        value = resolve_name(qualified_name)
        if value is MISSING:
            continue
        definition_name = find_object_definition_name(qualified_name, value)
        objects.add(definition_name)
        if inspect.isclass(value) and issubclass(value, enum.Enum):
            members |= {f"{find_definition_name(value)}.{name}" for name in value.__members__}

    for qualified_name in contract.supported_members:
        owner_name, _, member_name = qualified_name.rpartition(".")
        owner = resolve_name(owner_name)
        if owner is MISSING:
            continue
        defining_class = find_defining_class(owner, member_name=member_name)
        if defining_class is not None:
            members.add(f"{find_definition_name(defining_class)}.{member_name}")

    return MYPY_PUBLIC_API_TEMPLATE.format(objects=format_names(objects), members=format_names(members))


def find_object_definition_name(qualified_name: str, value: Any) -> str:
    """
    The full name that mypy gives to the object. For classes, functions and type aliases, it is the full name
    where they are defined. Other values do not know where they are defined, so follow the imports from the module
    in the contract to the module that assigns the value, like mypy does.
    """
    if inspect.ismodule(value):
        return value.__name__

    definition_name = find_definition_name(value)
    if definition_name is not None:
        return definition_name

    module_name, _, attribute_name = qualified_name.rpartition(".")
    return find_value_definition_name(module_name, attribute_name=attribute_name)


def find_value_definition_name(module_name: str, *, attribute_name: str) -> str:
    module = importlib.import_module(module_name)
    source = inspect.getsource(module)
    tree = ast.parse(source)

    for statement in tree.body:
        if not isinstance(statement, ast.ImportFrom):
            continue
        for alias in statement.names:
            if (alias.asname or alias.name) != attribute_name:
                continue
            relative_name = "." * statement.level + (statement.module or "")
            source_module_name = importlib.util.resolve_name(relative_name, module.__package__)
            return find_value_definition_name(source_module_name, attribute_name=alias.name)

    return f"{module_name}.{attribute_name}"


def find_definition_name(value: Any) -> str | None:
    module_name = getattr(value, "__module__", None)
    name = getattr(value, "__qualname__", None) or getattr(value, "__name__", None)
    if not isinstance(module_name, str) or not isinstance(name, str) or "<" in name:
        return None
    return f"{module_name}.{name}"


def find_defining_class(owner: Any, *, member_name: str) -> type | None:
    """The first class in the MRO that defines the member, like mypy finds it."""
    if not inspect.isclass(owner):
        return None

    for base_class in [*owner.__mro__, *type(owner).__mro__]:
        if not is_own(base_class):
            continue
        if (
            member_name in base_class.__dict__
            or member_name in inspect.get_annotations(base_class)
            or member_name in find_own_instance_attributes(base_class)
        ):
            return base_class
    return None


def format_names(names: set[str]) -> str:
    return "\n".join(f'    "{name}",' for name in sorted(names) if name.split(".")[0] == "undine")


def build_settings_snapshot(contract: Contract) -> list[str]:
    return [
        f"{name} = {normalize_repr(default)} [{contract.settings.get(name, '?')}]"
        for name, default in sorted(DEFAULTS.items())
    ]


def build_commands_snapshot() -> list[str]:
    lines: list[str] = []
    for name, app_name in sorted(get_commands().items()):
        if app_name.split(".")[0] != "undine":
            continue

        command = load_command_class(app_name, name)
        parser = RecordingParser()
        command.add_arguments(parser)

        lines.append(f"{name} [command]")
        for argument in parser.recorded:
            options = sorted(argument.options.items())
            described_options = " ".join(f"{key}={value!r}" for key, value in options if key != "help")
            lines.append(f"{name} {' '.join(argument.flags)} {described_options}".rstrip())
    return lines


def build_entry_points_snapshot() -> list[str]:
    project = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))["project"]
    lines = [
        f"{group}: {name} = {value}"
        for group, entry_points in project.get("entry-points", {}).items()
        for name, value in entry_points.items()
    ]
    lines.extend(f"scripts: {name} = {value}" for name, value in project.get("scripts", {}).items())
    return sorted(lines)


@dataclasses.dataclass(frozen=True, kw_only=True)
class RecordedArgument:
    flags: tuple[str, ...]
    options: dict[str, Any]


class RecordingParser(CommandParser):
    """Records the arguments a command adds, without the arguments that every Django command has."""

    def __init__(self) -> None:
        self.recorded: list[RecordedArgument] = []
        super().__init__(add_help=False)

    def add_argument(self, *args: Any, **kwargs: Any) -> Any:
        self.recorded.append(RecordedArgument(flags=args, options=kwargs))
        return super().add_argument(*args, **kwargs)


def find_contract_errors(*, contract: Contract, old_snapshot_names: set[str]) -> list[str]:
    errors: list[str] = []
    listed_names = contract.supported_names | contract.internal_names

    for module_name in contract.modules:
        errors.extend(find_module_errors(module_name, listed_names=listed_names))

    duplicate_names = find_duplicates(contract.public_names, contract.semi_public_names, contract.internal_names)
    errors.extend(f"Name '{name}' is in more than one [names] list." for name in sorted(duplicate_names))

    duplicate_members = find_duplicates(
        contract.public_members,
        contract.semi_public_members,
        contract.internal_members,
    )
    errors.extend(f"Member '{name}' is in more than one [members] list." for name in sorted(duplicate_members))

    for qualified_name in sorted(listed_names):
        value = resolve_name(qualified_name)
        if value is MISSING and qualified_name not in old_snapshot_names:
            errors.append(f"Name '{qualified_name}' in [names] does not exist.")

    listed_members = contract.supported_members | contract.internal_members
    for qualified_name in sorted(contract.supported_names):
        cls = resolve_name(qualified_name)
        if not is_member_scope_class(cls):
            continue
        errors.extend(
            f"Member '{qualified_name}.{member_name}' is in the public scope but not in [members]."
            for member_name in sorted(class_members(cls))
            if f"{qualified_name}.{member_name}" not in listed_members
        )

    for qualified_name in sorted(listed_members):
        owner_name, _, member_name = qualified_name.rpartition(".")
        owner = resolve_name(owner_name)
        owner_members = class_members(owner) if owner is not MISSING else set()
        if member_name not in owner_members and qualified_name not in old_snapshot_names:
            errors.append(f"Member '{qualified_name}' in [members] does not exist.")

    errors.extend(
        f"Member '{name}' is public, but its class is semi-public."
        for name in sorted(contract.public_members)
        if name.rpartition(".")[0] in contract.semi_public_names
    )

    errors.extend(
        f"Entry '{name}' in [overridden] is not a public or semi-public name or member."
        for name in sorted(contract.overridden - contract.supported_names - contract.supported_members)
    )

    errors.extend(
        f"Setting '{name}' has no kind in [settings]." for name in sorted(DEFAULTS.keys() - contract.settings)
    )
    errors.extend(
        f"Setting '{name}' in [settings] does not exist." for name in sorted(contract.settings.keys() - DEFAULTS.keys())
    )
    errors.extend(
        f"Setting '{name}' has an unknown kind '{kind}'."
        for name, kind in sorted(contract.settings.items())
        if kind not in contract.kinds
    )

    return errors


def find_module_errors(module_name: str, *, listed_names: set[str]) -> list[str]:
    module = resolve_name(module_name)
    if module is MISSING:
        return [f"Module '{module_name}' in [modules] does not exist."]
    if not hasattr(module, "__all__"):
        return [f"Module '{module_name}' in [modules] has no '__all__'."]

    errors: list[str] = []
    for name in module.__all__:
        qualified_name = f"{module_name}.{name}"
        if is_underscore_internal(name):
            errors.append(f"Name '{qualified_name}' has a leading underscore, so it cannot be in '__all__'.")
        elif qualified_name not in listed_names:
            errors.append(f"Name '{qualified_name}' is in the public scope but not in [names].")
    return errors


def find_duplicates(*groups: set[str]) -> set[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for group in groups:
        duplicates |= seen & group
        seen |= group
    return duplicates


def is_member_scope_class(value: Any) -> bool:
    return inspect.isclass(value) and not issubclass(value, enum.Enum) and not typing.is_typeddict(value)


def class_members(cls: Any) -> set[str]:
    """
    Members that the class or its metaclass define in Undine code, including inherited ones.
    Members with a leading underscore are internal, so they are not in the public scope.
    """
    if not inspect.isclass(cls):
        return set()

    names: set[str] = set()
    for base_class in cls.__mro__:
        if is_own(base_class):
            names |= find_dict_members(base_class)
            names |= set(inspect.get_annotations(base_class))
    names |= find_instance_attributes(cls).keys()
    for base_class in type(cls).__mro__:
        if is_own(base_class):
            names |= find_dict_members(base_class)
    return {name for name in names - PYTHON_GENERATED_MEMBERS if not is_underscore_internal(name)}


def is_underscore_internal(name: str) -> bool:
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def find_dict_members(base_class: type) -> set[str]:
    names = {name for name, value in base_class.__dict__.items() if not is_foreign_function(value)}

    # A metaclass from another library, such as Django's 'ModelBase', adds members to the class.
    # They are the API of that library, and they can differ between its versions.
    metaclass = type(base_class)
    if metaclass is not type and not is_own(metaclass):
        names &= find_class_body_names(base_class)
    return names


def find_class_body_names(cls: type) -> set[str]:
    class_definition = parse_class_definition(cls)
    if class_definition is None:
        return set()

    names: set[str] = set()
    for statement in class_definition.body:
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(statement.name)
        for assignment in assignment_targets(statement):
            if isinstance(assignment.target, ast.Name):
                names.add(assignment.target.id)
    return names


def parse_class_definition(cls: type) -> ast.ClassDef | None:
    try:
        source = inspect.getsource(cls)
    except (OSError, TypeError):
        return None

    dedented_source = textwrap.dedent(source)
    module_tree = ast.parse(dedented_source)
    class_definition = module_tree.body[0]
    if not isinstance(class_definition, ast.ClassDef):
        return None
    return class_definition


def find_instance_attributes(cls: Any) -> dict[str, str]:
    """
    Attributes that `self.<name> = ...` assignments create in the methods of Undine classes in the MRO,
    mapped to their annotation. Type checkers see these attributes, but the class `__dict__` does not have them.
    """
    attributes: dict[str, str] = {}
    for base_class in reversed(cls.__mro__):
        if is_own(base_class):
            for name, annotation in find_own_instance_attributes(base_class).items():
                if annotation != MISSING_ANNOTATION or name not in attributes:
                    attributes[name] = annotation
    return attributes


def find_own_instance_attributes(cls: type) -> dict[str, str]:
    class_definition = parse_class_definition(cls)
    if class_definition is None:
        return {}

    attributes: dict[str, str] = {}
    for method in class_definition.body:
        if not isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if not method.args.args or is_static_or_class_method(method):
            continue

        instance_name = method.args.args[0].arg
        for node in ast.walk(method):
            for assignment in assignment_targets(node):
                target = assignment.target
                if not is_instance_attribute(target, instance_name=instance_name):
                    continue
                if assignment.annotation is not None:
                    attributes[target.attr] = ast.unparse(assignment.annotation)
                else:
                    attributes.setdefault(target.attr, MISSING_ANNOTATION)
    return attributes


def is_static_or_class_method(method: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(decorator, ast.Name) and decorator.id in {"staticmethod", "classmethod"}
        for decorator in method.decorator_list
    )


def assignment_targets(node: ast.AST) -> list[AssignmentTarget]:
    if isinstance(node, ast.Assign):
        return [AssignmentTarget(target=target, annotation=None) for target in iterate_targets(node.targets)]
    if isinstance(node, ast.AnnAssign):
        return [AssignmentTarget(target=node.target, annotation=node.annotation)]
    if isinstance(node, ast.AugAssign):
        return [AssignmentTarget(target=node.target, annotation=None)]
    return []


def iterate_targets(targets: Iterable[ast.expr]) -> Iterable[ast.expr]:
    for target in targets:
        if isinstance(target, ast.Tuple | ast.List):
            yield from iterate_targets(target.elts)
        else:
            yield target


def is_instance_attribute(target: ast.expr, *, instance_name: str) -> typing.TypeGuard[ast.Attribute]:
    return isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == instance_name


@dataclasses.dataclass(frozen=True, kw_only=True)
class AssignmentTarget:
    target: ast.expr
    annotation: ast.expr | None


def is_own(value: Any) -> bool:
    return value.__module__.split(".")[0] in OWN_PACKAGES


def is_foreign_function(value: Any) -> bool:
    """Functions that a library puts on Undine classes, such as the `__init__` that `typing.Protocol` adds."""
    return inspect.isfunction(value) and not is_own(value)


def resolve_name(qualified_name: str) -> Any:
    parts = qualified_name.split(".")
    for split in range(len(parts), 0, -1):
        try:
            value = importlib.import_module(".".join(parts[:split]))
        except ImportError:
            continue
        for attribute in parts[split:]:
            try:
                value = inspect.getattr_static(value, attribute)
            except AttributeError:
                return MISSING
        return value
    return MISSING


@dataclasses.dataclass(frozen=True, kw_only=True)
class ParsedPythonSnapshot:
    callables: dict[str, CallableEntry]
    others: dict[str, str]

    @property
    def keys(self) -> Iterable[str]:
        return self.callables.keys() | self.others.keys()


HEADER_PATTERN = re.compile(r"^(?P<name>\S+)(?P<marker> \[(?:classmethod|staticmethod)\])? -> (?P<returns>.*)$")
PARAMETER_PATTERN = re.compile(
    r"^(?P<name>\S+) \[(?P<index>\d+)\] (?P<kind>[a-z-]+) (?P<parameter>\w+)"
    r"(?:: (?P<annotation>.*?))?(?: = (?P<default>.*))?$"
)
KEY_PATTERN = re.compile(r"^[^\s:]+")
# Markers in a snapshot key, such as `[keyword]` in `undine.QueryType[keyword].auto`.
BRACKET_PATTERN = re.compile(r"\[[^\]]*\]")


def parse_python_snapshot(lines: list[str]) -> ParsedPythonSnapshot:
    callables: dict[str, CallableEntry] = {}
    others: dict[str, str] = {}

    for line in lines:
        if match := PARAMETER_PATTERN.match(line):
            entry = callables.setdefault(match["name"], CallableEntry(header=""))
            parameter = Parameter(
                index=int(match["index"]),
                kind=match["kind"],
                name=match["parameter"],
                annotation=match["annotation"],
                default=match["default"],
            )
            entry.parameters.append(parameter)
        elif match := HEADER_PATTERN.match(line):
            entry = callables.setdefault(match["name"], CallableEntry(header=""))
            entry.header = line
        else:
            key = KEY_PATTERN.match(line)
            others[key.group(0) if key else line] = line

    return ParsedPythonSnapshot(callables=callables, others=others)


def classify_python_changes(
    *,
    overridden: set[str],
    semi_public: set[str],
    old_lines: list[str],
    new_lines: list[str],
) -> list[Classification]:
    old = parse_python_snapshot(old_lines)
    new = parse_python_snapshot(new_lines)
    results: list[Classification] = []

    for name in sorted(old.callables.keys() | new.callables.keys()):
        old_entry = old.callables.get(name)
        new_entry = new.callables.get(name)
        if new_entry is None:
            result = REVIEW if name in new.others else BREAKING
            results.append(Classification(result=result, qualified_name=name, reason="callable removed"))
        elif old_entry is None:
            result = REVIEW if name in old.others else SAFE
            results.append(Classification(result=result, qualified_name=name, reason="callable added"))
        elif old_entry != new_entry:
            is_overridden = name in overridden
            results.extend(classify_signature(name, old=old_entry, new=new_entry, overridden=is_overridden))

    for key in sorted(old.others.keys() | new.others.keys()):
        old_line = old.others.get(key)
        new_line = new.others.get(key)
        if old_line == new_line or key in old.callables or key in new.callables:
            continue
        if new_line is None:
            results.append(Classification(result=BREAKING, qualified_name=key, reason="removed"))
        elif old_line is None:
            results.append(Classification(result=SAFE, qualified_name=key, reason="added"))
        elif " = " in old_line and " = " in new_line:
            results.append(Classification(result=BREAKING, qualified_name=key, reason="changed value"))
        else:
            results.append(Classification(result=REVIEW, qualified_name=key, reason="changed"))

    return [lower_semi_public_break(classification, semi_public=semi_public) for classification in results]


def lower_semi_public_break(classification: Classification, *, semi_public: set[str]) -> Classification:
    """A break of semi-public API can come in a minor release, when the release notes list it."""
    if classification.result != BREAKING or not is_semi_public(classification.qualified_name, semi_public=semi_public):
        return classification
    return dataclasses.replace(classification, result=RELEASE_NOTE)


def is_semi_public(qualified_name: str, *, semi_public: set[str]) -> bool:
    """A snapshot key is semi-public when it, or the class that it is a member of, is semi-public."""
    parts = BRACKET_PATTERN.sub("", qualified_name).split(".")
    prefixes = (".".join(parts[:index]) for index in range(len(parts), 0, -1))
    return any(prefix in semi_public for prefix in prefixes)


def classify_signature(
    name: str,
    *,
    old: CallableEntry,
    new: CallableEntry,
    overridden: bool,
) -> list[Classification]:
    results: list[Classification] = []

    def add(*, result: str, reason: str) -> None:
        results.append(Classification(result=result, qualified_name=name, reason=reason))

    if old.header != new.header:
        add(result=REVIEW, reason="changed return annotation or method kind")

    matched_new: set[str] = set()
    old_positional_count = sum(parameter.kind in POSITIONAL_KINDS for parameter in old.parameters)

    for old_parameter in old.parameters:
        new_parameter = match_parameter(old_parameter, new.parameters)
        if new_parameter is None:
            add(result=BREAKING, reason=f"removed parameter '{old_parameter.name}'")
            continue

        matched_new.add(new_parameter.name)
        results.extend(compare_parameters(name, old=old_parameter, new=new_parameter, overridden=overridden))

    for new_parameter in new.parameters:
        if new_parameter.name in matched_new:
            continue
        classification = classify_new_parameter(
            name,
            parameter=new_parameter,
            old_positional_count=old_positional_count,
            overridden=overridden,
        )
        results.append(classification)

    if not results:
        add(result=REVIEW, reason="changed")
    return results


def match_parameter(old_parameter: Parameter, new_parameters: list[Parameter]) -> Parameter | None:
    if old_parameter.kind == "positional-only":
        for new_parameter in new_parameters:
            if new_parameter.index == old_parameter.index and new_parameter.kind == "positional-only":
                return new_parameter
    for new_parameter in new_parameters:
        if new_parameter.name == old_parameter.name:
            return new_parameter
    return None


def compare_parameters(name: str, *, old: Parameter, new: Parameter, overridden: bool) -> list[Classification]:
    changes: list[Classification] = []
    label = f"parameter '{old.name}'"

    def add(*, result: str, reason: str) -> None:
        changes.append(Classification(result=result, qualified_name=name, reason=reason))

    if old.name != new.name:
        add(result=BREAKING if overridden else SAFE, reason=f"renamed positional-only {label} to '{new.name}'")

    if old.kind != new.kind:
        kind_result = classify_kind_change(old_kind=old.kind, new_kind=new.kind, overridden=overridden)
        add(result=kind_result, reason=f"{label}: {old.kind} to {new.kind}")
    elif old.kind in POSITIONAL_KINDS and old.index != new.index:
        add(result=BREAKING, reason=f"{label} moved from position {old.index} to {new.index}")

    # For an overridden callable, Undine can leave out an optional argument, so every override that requires it breaks.
    if old.default is None and new.default is not None:
        add(result=BREAKING if overridden else SAFE, reason=f"{label} required to optional")
    elif old.default is not None and new.default is None:
        add(result=SAFE if overridden else BREAKING, reason=f"{label} optional to required")
    elif old.default != new.default:
        add(result=SAFE if overridden else BREAKING, reason=f"{label} default {old.default} to {new.default}")

    if old.annotation != new.annotation:
        add(result=REVIEW, reason=f"{label} annotation {old.annotation} to {new.annotation}")

    return changes


def classify_kind_change(*, old_kind: str, new_kind: str, overridden: bool) -> str:
    if old_kind == "positional-or-keyword" and new_kind in {"keyword-only", "positional-only"}:
        return SAFE if overridden else BREAKING
    # For an overridden callable, Undine can now pass the argument in the other way, which existing overrides reject.
    if new_kind == "positional-or-keyword" and old_kind in {"keyword-only", "positional-only"}:
        return BREAKING if overridden else SAFE
    return BREAKING


def classify_new_parameter(
    name: str,
    *,
    parameter: Parameter,
    old_positional_count: int,
    overridden: bool,
) -> Classification:
    label = f"parameter '{parameter.name}'"
    if parameter.kind in VARIADIC_KINDS:
        result, reason = BREAKING if overridden else SAFE, f"new {parameter.kind} {label}"
    elif parameter.default is None:
        result, reason = BREAKING, f"new required {label}"
    elif overridden:
        result, reason = BREAKING, f"new {label} on an overridden callable"
    elif parameter.kind == "keyword-only":
        result, reason = SAFE, f"new keyword-only {label} with a default"
    elif parameter.index >= old_positional_count:
        result, reason = SAFE, f"new positional {label} with a default, at the end"
    else:
        result, reason = BREAKING, f"new positional {label} before others"
    return Classification(result=result, qualified_name=name, reason=reason)


def format_classifications(classifications: list[Classification]) -> str:
    worst_by_name: dict[str, str] = {}
    for classification in classifications:
        current = worst_by_name.get(classification.qualified_name, SAFE)
        if SEVERITY_ORDER[classification.result] >= SEVERITY_ORDER[current]:
            worst_by_name[classification.qualified_name] = classification.result

    lines = ["Python API changes (worst result per name first):"]
    for name, result in sorted(worst_by_name.items(), key=lambda item: (-SEVERITY_ORDER[item[1]], item[0])):
        reasons = "; ".join(
            classification.reason for classification in classifications if classification.qualified_name == name
        )
        lines.append(f"  {result:<{RESULT_WIDTH}} {name}: {reasons}")
    return "\n".join(lines)


def read_snapshot(file_name: str, *, base: str | None) -> list[str]:
    path = SNAPSHOT_DIR / file_name
    if base is None:
        if not path.is_file():
            return []
        return path.read_text(encoding="utf-8").splitlines()

    relative_path = path.relative_to(REPOSITORY_ROOT).as_posix()
    result = subprocess.run(  # noqa: S603
        ["git", "show", f"{base}:{relative_path}"],  # noqa: S607
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return []
    return result.stdout.splitlines()


def join_lines(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"
