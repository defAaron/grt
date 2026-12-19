"""Stage 5c packaging: console scripts resolve and the frozen split ships as package data."""

from __future__ import annotations

import importlib
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())


@pytest.mark.parametrize(
    "script, target",
    [
        ("grt-eval", "model.eval.__main__:main"),
        ("grt-features", "model.features.core:main"),
        ("grt-export-eval", "model.eval.export:main"),
    ],
)
def test_stage_5c_console_scripts_resolve(script, target):
    assert PYPROJECT["project"]["scripts"][script] == target
    module, func = target.split(":")
    assert callable(getattr(importlib.import_module(module), func))


def test_frozen_split_is_package_data():
    from model.eval.split import DEFAULT_SPEC_PATH

    patterns = PYPROJECT["tool"]["setuptools"]["package-data"]["model.eval"]
    assert DEFAULT_SPEC_PATH.name in patterns
    assert DEFAULT_SPEC_PATH.parent == ROOT / "model" / "eval"
    assert DEFAULT_SPEC_PATH.is_file()
