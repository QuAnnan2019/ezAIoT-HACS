"""Tests for the documented Quirk self-report instrumentation pattern."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from custom_components.ezaiot import quirk_runtime
from custom_components.ezaiot.device_status import build_panel_devices
from custom_components.ezaiot.managed_quirks import DirectoryStatus
from custom_components.ezaiot.quirk_source import QuirkSourceStatus
from custom_components.ezaiot.state_machine import PanelState, build_panel_status
from custom_components.ezaiot.yaml_status import YamlStatus

FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "instrumented_quirk.py"
)
IEEE_A = "00:11:22:33:44:55:66:77"


def _load_fixture() -> ModuleType:
    """Load the fixture the way zhaquirks loads an arbitrary Quirk file."""
    module_name = "ezaiot_instrumented_quirk_under_test"
    spec = importlib.util.spec_from_file_location(module_name, FIXTURE_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(module_name, None)
    return module


def _zha_device() -> Any:
    return SimpleNamespace(
        id="dev-1",
        name="Living room valve",
        manufacturer="Rti-Tek",
        model="STHZB",
        identifiers={("zha", IEEE_A)},
    )


def _status(module: ModuleType, installed_version: str):
    devices = build_panel_devices(
        [_zha_device()],
        [],
        quirk_runtime.snapshot(),
        installed_version,
    )
    return build_panel_status(
        devices=devices,
        yaml_status=YamlStatus.CONFIGURED,
        directory_status=DirectoryStatus.READY,
        installed_version=installed_version,
        source_status=QuirkSourceStatus.OK,
    ), devices


def test_instrumented_quirk_reports_version_and_source_file() -> None:
    """Instantiating the Quirk device class records IEEE, version and file."""
    quirk_runtime.clear()
    try:
        module = _load_fixture()
        module.ReportingQuirkDevice(IEEE_A)

        record = quirk_runtime.snapshot()[IEEE_A]
        assert record.version == module.EZAIOT_QUIRK_VERSION == "1.2.0"
        assert Path(record.source_file) == FIXTURE_PATH
    finally:
        quirk_runtime.clear()


def test_self_report_advances_device_to_step4_only_for_matching_version() -> None:
    """The report joins to the device registry and gates step 4 by version."""
    quirk_runtime.clear()
    try:
        module = _load_fixture()
        module.ReportingQuirkDevice(IEEE_A)

        status, devices = _status(module, "1.2.0")

        assert devices[0].status == "ready"
        assert status.state is PanelState.STEP4
        assert status.steps.restart.value == "done"

        stale_status, stale_devices = _status(module, "1.3.0")
        assert stale_devices[0].status == "pending"
        assert stale_status.state is PanelState.STEP3
    finally:
        quirk_runtime.clear()


def test_reporting_failure_never_breaks_quirk_instantiation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing or broken integration runtime must not raise from the Quirk."""
    quirk_runtime.clear()

    def failing_report(*args: object, **kwargs: object) -> bool:
        raise RuntimeError("runtime unavailable")

    monkeypatch.setattr(quirk_runtime, "report_applied", failing_report)
    try:
        module = _load_fixture()
        device = module.ReportingQuirkDevice(IEEE_A)
        assert device.ieee == IEEE_A
        assert quirk_runtime.snapshot() == {}
    finally:
        quirk_runtime.clear()
