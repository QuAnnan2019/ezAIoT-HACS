"""Contracts for managed Quirk directory and YAML prerequisites."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.ezaiot.quirk_prerequisites import (
    DirectoryStatus,
    ManagedQuirkPrerequisites,
    YamlStatus,
)
from custom_components.ezaiot.release_deployer import UnsignedReleaseDeployer


def _prerequisites(tmp_path: Path) -> ManagedQuirkPrerequisites:
    hass = SimpleNamespace(config=SimpleNamespace(config_dir=str(tmp_path)))
    return ManagedQuirkPrerequisites(hass, UnsignedReleaseDeployer(tmp_path))


def test_directory_status_is_missing_for_absent_managed_path(tmp_path: Path) -> None:
    assert _prerequisites(tmp_path).directory_status() is DirectoryStatus.MISSING


def test_directory_status_is_ready_for_a_real_directory(tmp_path: Path) -> None:
    (tmp_path / "zha_quirks" / "ezaiot").mkdir(parents=True)

    assert _prerequisites(tmp_path).directory_status() is DirectoryStatus.READY


def test_directory_status_rejects_a_file_at_managed_path(tmp_path: Path) -> None:
    managed_path = tmp_path / "zha_quirks" / "ezaiot"
    managed_path.parent.mkdir()
    managed_path.write_text("not a directory", encoding="utf-8")

    assert _prerequisites(tmp_path).directory_status() is DirectoryStatus.INVALID


@pytest.mark.skipif(not hasattr(Path, "symlink_to"), reason="symlinks unsupported")
def test_directory_status_rejects_a_symlink_at_managed_path(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    managed_path = tmp_path / "zha_quirks" / "ezaiot"
    managed_path.parent.mkdir()
    try:
        managed_path.symlink_to(target, target_is_directory=True)
    except OSError as err:
        pytest.skip(f"symlink creation unavailable: {err}")

    assert _prerequisites(tmp_path).directory_status() is DirectoryStatus.INVALID


async def test_yaml_status_accepts_the_configured_managed_path(tmp_path: Path) -> None:
    prerequisites = _prerequisites(tmp_path)
    with patch(
        "custom_components.ezaiot.quirk_prerequisites.async_hass_config_yaml",
        return_value={
            "zha": {"custom_quirks_path": str(tmp_path / "zha_quirks" / "ezaiot")}
        },
    ):
        assert await prerequisites.async_yaml_status() is YamlStatus.CONFIGURED


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, YamlStatus.MISSING),
        ({"zha": {}}, YamlStatus.MISSING),
        ({"zha": {"custom_quirks_path": 1}}, YamlStatus.MISSING),
        ({"zha": {"custom_quirks_path": "/config/another"}}, YamlStatus.MISMATCH),
    ],
)
async def test_yaml_status_reports_missing_or_mismatched_paths(
    tmp_path: Path, config: dict[str, object], expected: YamlStatus
) -> None:
    prerequisites = _prerequisites(tmp_path)
    with patch(
        "custom_components.ezaiot.quirk_prerequisites.async_hass_config_yaml",
        return_value=config,
    ):
        assert await prerequisites.async_yaml_status() is expected


async def test_yaml_status_reports_an_unreadable_configuration(tmp_path: Path) -> None:
    prerequisites = _prerequisites(tmp_path)
    with patch(
        "custom_components.ezaiot.quirk_prerequisites.async_hass_config_yaml",
        side_effect=HomeAssistantError("invalid YAML"),
    ):
        assert await prerequisites.async_yaml_status() is YamlStatus.UNREADABLE
