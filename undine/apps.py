from __future__ import annotations

from importlib import import_module
from pathlib import Path

from django.apps import AppConfig, apps
from graphql import GraphQLWrappingType

import undine.converters
from undine.caching.hooks import ParseCacheHook, RequestCacheHook, ValidationCacheHook, VisibilityCacheHook
from undine.exceptions import PersistedDocumentsNotInstalledError
from undine.gql.type_registry import register_builtins
from undine.lifecycle.atomic_mutation import AtomicMutationHook
from undine.lifecycle.managers import register_lifecycle_hook
from undine.settings import undine_settings


class UndineConfig(AppConfig):
    name = "undine"
    label = "undine"
    verbose_name = "undine"

    def ready(self) -> None:
        self.patch_graphql_wrapping_object()
        self.register_additional_types()
        self.register_lifecycle_hooks()
        self.register_converters()
        self.patch_debug_toolbar_if_installed()
        self.check_persisted_documents_installed()

    def patch_graphql_wrapping_object(self) -> None:
        """Set wrapping types to compare their wrapped types."""

        def wrapping_eq(self_: GraphQLWrappingType, other: object) -> bool:
            if not isinstance(other, type(self_)):
                return NotImplemented
            return self_.of_type == other.of_type

        GraphQLWrappingType.__eq__ = wrapping_eq  # type: ignore[method-assign,assignment]

    def register_additional_types(self) -> None:
        register_builtins()

    def register_lifecycle_hooks(self) -> None:
        register_lifecycle_hook(AtomicMutationHook)
        register_lifecycle_hook(ParseCacheHook)
        register_lifecycle_hook(RequestCacheHook)
        register_lifecycle_hook(ValidationCacheHook)
        register_lifecycle_hook(VisibilityCacheHook)

    def register_converters(self) -> None:
        """Import all converter implementation modules to register the implementations to the converters."""
        converter_dir = Path(undine.converters.__file__).resolve().parent
        lib_root = converter_dir.parent.parent

        for file in converter_dir.glob("impl/*.py"):
            import_path = file.relative_to(lib_root).as_posix().replace("/", ".").removesuffix(".py")
            import_module(import_path)

    def patch_debug_toolbar_if_installed(self) -> None:
        """Patch `django-debug-toolbar` to work with Undine if it's installed."""
        # Importing the toolbar's middleware when it's not in `INSTALLED_APPS` raises
        # `ImproperlyConfigured` on debug-toolbar 9.0.0+, so check this before importing.
        if not apps.is_installed("debug_toolbar"):
            return

        try:
            from undine.integrations.debug_toolbar import monkeypatch_middleware  # noqa: PLC0415

        # `ImportError` raised if debug-toolbar is not installed in Python environment
        # `RuntimeError` raised by debug-toolbar before 9.0.0 if it's not installed in Django project
        except (ImportError, RuntimeError):
            return

        monkeypatch_middleware()

    def check_persisted_documents_installed(self) -> None:
        """Check that the persisted documents app is installed if a setting needs it."""
        if apps.is_installed("undine.persisted_documents"):
            return

        for setting in ("AUTOMATIC_PERSISTED_QUERIES", "PERSISTED_DOCUMENTS_ONLY"):
            if getattr(undine_settings, setting):
                raise PersistedDocumentsNotInstalledError(setting=setting)
