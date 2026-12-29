"""Shared pytest helpers."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION_DIR = ROOT / "custom_components" / "ezaiot"

# The release validator rejects bytecode caches inside the integration tree.
sys.dont_write_bytecode = True

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def quirk_runtime() -> Iterator[ModuleType]:
    """Load quirk_runtime directly so the Home Assistant package is not imported."""
    module_name = "ezaiot_quirk_runtime_under_test"
    spec = importlib.util.spec_from_file_location(
        module_name, INTEGRATION_DIR / "quirk_runtime.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(module_name, None)
