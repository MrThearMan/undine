from __future__ import annotations

import sys
from typing import TYPE_CHECKING, NamedTuple
from unittest.mock import patch

import pytest
from django.apps import apps

from tests.helpers import exact, parametrize_helper
from undine.exceptions import PersistedDocumentsNotInstalledError

if TYPE_CHECKING:
    from undine.apps import UndineConfig


def get_undine_config() -> UndineConfig:
    return apps.get_app_config("undine")  # type: ignore[return-value]


def test_apps__patch_debug_toolbar_if_installed__debug_toolbar_installed() -> None:
    config = get_undine_config()

    path = "undine.integrations.debug_toolbar.monkeypatch_middleware"
    with patch(path) as mock_patch:
        config.patch_debug_toolbar_if_installed()

    mock_patch.assert_called_once()


def test_apps__patch_debug_toolbar_if_installed__not_in_installed_apps() -> None:
    config = get_undine_config()

    path = "undine.integrations.debug_toolbar.monkeypatch_middleware"
    with patch.object(apps, "is_installed", return_value=False), patch(path) as mock_patch:
        config.patch_debug_toolbar_if_installed()

    mock_patch.assert_not_called()


def test_apps__patch_debug_toolbar_if_installed__import_error() -> None:
    config = get_undine_config()

    saved_module = sys.modules.pop("undine.integrations.debug_toolbar", None)
    try:
        sys.modules["undine.integrations.debug_toolbar"] = None  # type: ignore[assignment]
        config.patch_debug_toolbar_if_installed()
    finally:
        if saved_module is not None:
            sys.modules["undine.integrations.debug_toolbar"] = saved_module
        else:
            sys.modules.pop("undine.integrations.debug_toolbar", None)


def test_apps__patch_debug_toolbar_if_installed__runtime_error() -> None:
    config = get_undine_config()

    class _RaisesRuntimeError:
        def __getattr__(self, name: str) -> None:
            msg = "debug toolbar not in INSTALLED_APPS"
            raise RuntimeError(msg)

    saved_module = sys.modules.pop("undine.integrations.debug_toolbar", None)
    try:
        sys.modules["undine.integrations.debug_toolbar"] = _RaisesRuntimeError()  # type: ignore[assignment]
        config.patch_debug_toolbar_if_installed()
    finally:
        if saved_module is not None:
            sys.modules["undine.integrations.debug_toolbar"] = saved_module
        else:
            sys.modules.pop("undine.integrations.debug_toolbar", None)


def test_apps__check_persisted_documents_installed__installed(undine_settings) -> None:
    undine_settings.PERSISTED_DOCUMENTS_ONLY = True

    config = get_undine_config()
    config.check_persisted_documents_installed()


def test_apps__check_persisted_documents_installed__not_installed__settings_off(undine_settings) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = False
    undine_settings.PERSISTED_DOCUMENTS_ONLY = False

    config = get_undine_config()
    with patch.object(apps, "is_installed", return_value=False):
        config.check_persisted_documents_installed()


class SettingParams(NamedTuple):
    setting: str


@pytest.mark.parametrize(
    **parametrize_helper({
        "automatic persisted queries": SettingParams(setting="AUTOMATIC_PERSISTED_QUERIES"),
        "persisted documents only": SettingParams(setting="PERSISTED_DOCUMENTS_ONLY"),
    }),
)
def test_apps__check_persisted_documents_installed__not_installed__setting_on(undine_settings, setting) -> None:
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = False
    undine_settings.PERSISTED_DOCUMENTS_ONLY = False
    setattr(undine_settings, setting, True)

    config = get_undine_config()

    msg = f"Setting '{setting}' requires 'undine.persisted_documents' in 'INSTALLED_APPS'."
    not_installed = patch.object(apps, "is_installed", return_value=False)
    with not_installed, pytest.raises(PersistedDocumentsNotInstalledError, match=exact(msg)):
        config.check_persisted_documents_installed()
