"""Tests for the PRD 5.2 guide state machine."""

from __future__ import annotations

import json

import pytest

from custom_components.ezaiot.device_status import PanelDevice
from custom_components.ezaiot.managed_quirks import DirectoryStatus
from custom_components.ezaiot.quirk_source import QuirkSourceStatus
from custom_components.ezaiot.restart_manager import RestartState
from custom_components.ezaiot.state_machine import (
    PanelError,
    PanelState,
    StepState,
    build_panel_status,
)
from custom_components.ezaiot.yaml_status import YamlStatus


def _device(status: str = "pending") -> PanelDevice:
    return PanelDevice(
        device_id="dev-1",
        name="Living room valve",
        manufacturer="Rti-Tek",
        model="STHZB",
        entity_count=3,
        status=status,
    )


def _build(
    *,
    devices: tuple[PanelDevice, ...] = (_device(),),
    yaml_state: YamlStatus = YamlStatus.MISSING,
    directory: DirectoryStatus = DirectoryStatus.READY,
    installed_version: str | None = "1.2.0",
    source: QuirkSourceStatus = QuirkSourceStatus.OK,
):
    return build_panel_status(
        devices=devices,
        yaml_status=yaml_state,
        directory_status=directory,
        installed_version=installed_version,
        source_status=source,
    )


def test_scenario_a_wins_with_no_devices() -> None:
    """No ezAIoT devices always yields scenario A, even with other faults."""
    status = _build(
        devices=(),
        directory=DirectoryStatus.INVALID,
        installed_version=None,
        source=QuirkSourceStatus.NOT_CONFIGURED,
        yaml_state=YamlStatus.MISSING,
    )
    assert status.state is PanelState.SCENARIO_A
    assert status.error is None
    assert status.steps.release_quirks is StepState.ERROR
    assert status.steps.configure_yaml is StepState.TODO
    assert status.devices == ()


@pytest.mark.parametrize(
    ("directory", "error"),
    [
        (DirectoryStatus.MISSING, PanelError.MANAGED_DIRECTORY_MISSING),
        (DirectoryStatus.INVALID, PanelError.MANAGED_DIRECTORY_INVALID),
        (
            DirectoryStatus.UNAVAILABLE,
            PanelError.MANAGED_DIRECTORY_UNAVAILABLE,
        ),
    ],
)
def test_directory_faults_are_error_state(
    directory: DirectoryStatus, error: PanelError
) -> None:
    """Managed directory faults block progression with a specific code."""
    status = _build(directory=directory, installed_version=None)
    assert status.state is PanelState.ERROR
    assert status.error is error
    assert status.steps.release_quirks is StepState.ERROR


@pytest.mark.parametrize(
    ("source", "error"),
    [
        (
            QuirkSourceStatus.NOT_CONFIGURED,
            PanelError.QUIRK_SOURCE_NOT_CONFIGURED,
        ),
        (QuirkSourceStatus.ERROR, PanelError.QUIRK_SOURCE_ERROR),
        (QuirkSourceStatus.OK, PanelError.QUIRK_NOT_INSTALLED),
    ],
)
def test_missing_installed_package_is_error_state(
    source: QuirkSourceStatus, error: PanelError
) -> None:
    """Devices cannot progress without a deployed managed Quirk package."""
    status = _build(installed_version=None, source=source)
    assert status.state is PanelState.ERROR
    assert status.error is error


@pytest.mark.parametrize(
    "yaml_state",
    [YamlStatus.MISSING, YamlStatus.MISMATCH, YamlStatus.UNREADABLE],
)
def test_non_configured_yaml_is_step2(yaml_state: YamlStatus) -> None:
    """Any YAML state other than configured keeps the user on step 2."""
    status = _build(yaml_state=yaml_state)
    assert status.state is PanelState.STEP2
    assert status.error is None
    assert status.steps.release_quirks is StepState.DONE
    assert status.steps.configure_yaml is StepState.TODO
    assert status.steps.restart is StepState.TODO
    assert status.steps.reconfigure is StepState.TODO


def test_configured_yaml_with_pending_devices_is_step3() -> None:
    """Correct YAML waits for a verified Quirk load before step 4."""
    status = _build(yaml_state=YamlStatus.CONFIGURED)
    assert status.state is PanelState.STEP3
    assert status.error is None
    assert status.steps.configure_yaml is StepState.DONE
    assert status.steps.restart is StepState.TODO
    assert status.devices[0].status == "pending"


def test_ready_device_enters_step4_even_if_yaml_now_mismatches() -> None:
    """An already loaded Quirk takes priority over a later YAML edit."""
    status = _build(
        devices=(_device("ready"),),
        yaml_state=YamlStatus.MISMATCH,
    )
    assert status.state is PanelState.STEP4
    assert status.error is None
    assert status.steps.restart is StepState.DONE
    assert status.steps.reconfigure is StepState.TODO


def test_installed_package_is_not_blocked_by_placeholder_source() -> None:
    """An installed package remains usable while the source is unconfigured."""
    status = _build(
        source=QuirkSourceStatus.NOT_CONFIGURED,
        yaml_state=YamlStatus.MISSING,
    )
    assert status.state is PanelState.STEP2
    assert status.error is None
    assert status.steps.release_quirks is StepState.DONE


def test_payload_contract_and_redaction() -> None:
    """The serialized payload has the documented keys and no raw IEEE."""
    status = _build(yaml_state=YamlStatus.CONFIGURED)
    payload = status.to_payload()

    assert payload["domain"] == "ezaiot"
    assert payload["version"] == "0.1.0"
    assert payload["state"] == "step3"
    assert payload["error"] is None
    assert payload["steps"] == {
        "release_quirks": "done",
        "configure_yaml": "done",
        "restart": "todo",
        "reconfigure": "todo",
    }
    assert payload["yaml"] == {
        "status": "configured",
        "expected_path": "/config/zha_quirks/ezaiot/",
    }
    assert payload["quirks"] == {
        "directory": "ready",
        "installed_version": "1.2.0",
        "source_status": "ok",
    }
    assert payload["devices"][0]["status"] == "pending"
    assert payload["links"] == {
        "support_email": "support@ezaiot.com",
        "amazon_url": None,
    }
    assert payload["restart"] == {
        "requested": False,
        "requested_at": None,
        "last_restart_at": None,
    }
    dumped = json.dumps(payload)
    assert "00:11:22:33:44:55:66:77" not in dumped
    assert "custom_quirks_path" not in dumped


def test_restart_state_is_exposed_without_changing_step() -> None:
    """Persisted restart metadata is included but never advances the guide."""
    restart = RestartState(
        requested_at="2026-12-28T04:00:00+00:00",
        last_restart_at="2026-12-20T01:02:03+00:00",
    )
    status = build_panel_status(
        devices=(_device(),),
        yaml_status=YamlStatus.CONFIGURED,
        directory_status=DirectoryStatus.READY,
        installed_version="1.2.0",
        source_status=QuirkSourceStatus.OK,
        restart=restart,
    )
    payload = status.to_payload()
    assert payload["state"] == "step3"
    assert payload["restart"] == restart.to_payload()
