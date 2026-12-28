"""Pure guide state-machine logic for the ezAIoT panel."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

from .const import EXPECTED_QUIRK_PATH, INTEGRATION_VERSION, SUPPORT_EMAIL
from .device_status import PanelDevice
from .managed_quirks import DirectoryStatus
from .quirk_source import QuirkSourceStatus
from .restart_manager import RestartState
from .yaml_status import YamlStatus


class PanelState(StrEnum):
    """States of the panel home guide (PRD 5.2)."""

    SCENARIO_A = "scenario_a"
    STEP2 = "step2"
    STEP3 = "step3"
    STEP4 = "step4"
    ERROR = "error"


class StepState(StrEnum):
    """Display state of a single setup step."""

    TODO = "todo"
    DONE = "done"
    ERROR = "error"


class PanelError(StrEnum):
    """Stable error codes the panel can map to translated guidance."""

    MANAGED_DIRECTORY_MISSING = "managed_directory_missing"
    MANAGED_DIRECTORY_INVALID = "managed_directory_invalid"
    MANAGED_DIRECTORY_UNAVAILABLE = "managed_directory_unavailable"
    QUIRK_SOURCE_NOT_CONFIGURED = "quirk_source_not_configured"
    QUIRK_SOURCE_ERROR = "quirk_source_error"
    QUIRK_NOT_INSTALLED = "quirk_not_installed"


_DIRECTORY_ERRORS: Final = {
    DirectoryStatus.MISSING: PanelError.MANAGED_DIRECTORY_MISSING,
    DirectoryStatus.INVALID: PanelError.MANAGED_DIRECTORY_INVALID,
    DirectoryStatus.UNAVAILABLE: PanelError.MANAGED_DIRECTORY_UNAVAILABLE,
}


@dataclass(frozen=True, slots=True)
class PanelSteps:
    """Completion state of the four setup steps."""

    release_quirks: StepState
    configure_yaml: StepState
    restart: StepState
    reconfigure: StepState

    def to_payload(self) -> dict[str, str]:
        return {
            "release_quirks": self.release_quirks.value,
            "configure_yaml": self.configure_yaml.value,
            "restart": self.restart.value,
            "reconfigure": self.reconfigure.value,
        }


@dataclass(frozen=True, slots=True)
class PanelStatus:
    """Complete, redacted status payload consumed by the sidebar panel."""

    domain: str
    version: str
    state: PanelState
    error: PanelError | None
    steps: PanelSteps
    yaml_status: YamlStatus
    expected_path: str
    directory_status: DirectoryStatus
    installed_version: str | None
    source_status: QuirkSourceStatus
    devices: tuple[PanelDevice, ...]
    restart: RestartState = RestartState()

    def to_payload(self) -> dict[str, Any]:
        """Return the stable JSON contract documented in docs/api-status.md."""
        return {
            "domain": self.domain,
            "version": self.version,
            "state": self.state.value,
            "error": self.error.value if self.error else None,
            "steps": self.steps.to_payload(),
            "yaml": {
                "status": self.yaml_status.value,
                "expected_path": self.expected_path,
            },
            "quirks": {
                "directory": self.directory_status.value,
                "installed_version": self.installed_version,
                "source_status": self.source_status.value,
            },
            "devices": [device.to_payload() for device in self.devices],
            "links": {
                "support_email": SUPPORT_EMAIL,
                "amazon_url": None,
            },
            "restart": self.restart.to_payload(),
        }


def _resolve_error(
    directory: DirectoryStatus,
    source: QuirkSourceStatus,
) -> PanelError:
    if directory is not DirectoryStatus.READY:
        return _DIRECTORY_ERRORS.get(
            directory, PanelError.MANAGED_DIRECTORY_UNAVAILABLE
        )
    if source is QuirkSourceStatus.NOT_CONFIGURED:
        return PanelError.QUIRK_SOURCE_NOT_CONFIGURED
    if source is QuirkSourceStatus.ERROR:
        return PanelError.QUIRK_SOURCE_ERROR
    return PanelError.QUIRK_NOT_INSTALLED


def build_panel_status(
    *,
    devices: Sequence[PanelDevice],
    yaml_status: YamlStatus,
    directory_status: DirectoryStatus,
    installed_version: str | None,
    source_status: QuirkSourceStatus,
    expected_path: str = EXPECTED_QUIRK_PATH,
    integration_version: str = INTEGRATION_VERSION,
    restart: RestartState | None = None,
) -> PanelStatus:
    """Compute the panel state using the priority rules from PRD 5.2."""
    any_ready = any(device.status == "ready" for device in devices)
    release_done = (
        directory_status is DirectoryStatus.READY
        and installed_version is not None
    )
    steps = PanelSteps(
        release_quirks=StepState.DONE if release_done else StepState.ERROR,
        configure_yaml=(
            StepState.DONE
            if yaml_status is YamlStatus.CONFIGURED
            else StepState.TODO
        ),
        restart=StepState.DONE if any_ready else StepState.TODO,
        reconfigure=StepState.TODO,
    )

    error: PanelError | None = None
    if not devices:
        state = PanelState.SCENARIO_A
    elif directory_status is not DirectoryStatus.READY:
        state = PanelState.ERROR
        error = _resolve_error(directory_status, source_status)
    elif installed_version is None:
        state = PanelState.ERROR
        error = _resolve_error(directory_status, source_status)
    elif any_ready:
        state = PanelState.STEP4
    elif yaml_status is YamlStatus.CONFIGURED:
        state = PanelState.STEP3
    else:
        state = PanelState.STEP2

    return PanelStatus(
        domain="ezaiot",
        version=integration_version,
        state=state,
        error=error,
        steps=steps,
        yaml_status=yaml_status,
        expected_path=expected_path,
        directory_status=directory_status,
        installed_version=installed_version,
        source_status=source_status,
        devices=tuple(devices),
        restart=restart or RestartState(),
    )
