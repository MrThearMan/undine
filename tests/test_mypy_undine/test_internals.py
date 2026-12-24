from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

import pytest
from mypy.options import Options

from mypy_undine.internals import read_check_internals_option
from tests.helpers import parametrize_helper

if TYPE_CHECKING:
    from pathlib import Path


class ConfigParams(NamedTuple):
    file_name: str
    contents: str
    expected: bool


@pytest.mark.parametrize(
    **parametrize_helper({
        "ini on": ConfigParams(
            file_name="mypy.ini",
            contents="[mypy]\n\n[mypy.plugins.mypy_undine]\ncheck_internals = true\n",
            expected=True,
        ),
        "ini off": ConfigParams(
            file_name="mypy.ini",
            contents="[mypy]\n\n[mypy.plugins.mypy_undine]\ncheck_internals = false\n",
            expected=False,
        ),
        "ini missing": ConfigParams(
            file_name="mypy.ini",
            contents="[mypy]\n",
            expected=False,
        ),
        "pyproject on": ConfigParams(
            file_name="pyproject.toml",
            contents="[tool.mypy]\n\n[tool.mypy_undine]\ncheck_internals = true\n",
            expected=True,
        ),
        "pyproject off": ConfigParams(
            file_name="pyproject.toml",
            contents="[tool.mypy]\n\n[tool.mypy_undine]\ncheck_internals = false\n",
            expected=False,
        ),
        "pyproject missing": ConfigParams(
            file_name="pyproject.toml",
            contents="[tool.mypy]\n",
            expected=False,
        ),
    }),
)
def test_read_check_internals_option(tmp_path: Path, file_name: str, contents: str, expected: bool) -> None:
    config_file = tmp_path / file_name
    config_file.write_text(contents, encoding="utf-8")

    options = Options()
    options.config_file = str(config_file)

    assert read_check_internals_option(options) is expected


def test_read_check_internals_option__no_config_file() -> None:
    options = Options()
    options.config_file = None

    assert read_check_internals_option(options) is False


class InvalidConfigParams(NamedTuple):
    file_name: str
    contents: str
    error: str


@pytest.mark.parametrize(
    **parametrize_helper({
        "ini": InvalidConfigParams(
            file_name="mypy.ini",
            contents="[mypy]\n\n[mypy.plugins.mypy_undine]\ncheck_internals = maybe\n",
            error="'check_internals' in [mypy.plugins.mypy_undine] must be true or false.",
        ),
        "pyproject": InvalidConfigParams(
            file_name="pyproject.toml",
            contents='[tool.mypy]\n\n[tool.mypy_undine]\ncheck_internals = "yes"\n',
            error="'check_internals' in [tool.mypy_undine] must be true or false.",
        ),
    }),
)
def test_read_check_internals_option__invalid_value(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    file_name: str,
    contents: str,
    error: str,
) -> None:
    config_file = tmp_path / file_name
    config_file.write_text(contents, encoding="utf-8")

    options = Options()
    options.config_file = str(config_file)

    with pytest.raises(SystemExit) as exception_info:
        read_check_internals_option(options)

    assert exception_info.value.code == 2
    assert capsys.readouterr().err == f"usage: (mypy_undine) mypy [-h]\n(mypy_undine) mypy: error: {error}\n"
