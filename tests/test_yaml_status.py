"""Tests for effective ZHA YAML configuration checks."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from custom_components.ezaiot import yaml_status
from custom_components.ezaiot.yaml_status import YamlStatus, evaluate_yaml_config


def test_configured_path_matches_after_normalization(tmp_path: Path) -> None:
    """Equivalent spellings of the managed path are accepted."""
    expected = tmp_path / "zha_quirks" / "ezaiot"
    assert (
        evaluate_yaml_config(
            {"zha": {"custom_quirks_path": str(expected)}}, expected
        )
        is YamlStatus.CONFIGURED
    )
    assert (
        evaluate_yaml_config(
            {"zha": {"custom_quirks_path": f"{expected}/"}}, expected
        )
        is YamlStatus.CONFIGURED
    )
    assert (
        evaluate_yaml_config(
            {"zha": {"custom_quirks_path": str(expected / ".." / "ezaiot")}},
            expected,
        )
        is YamlStatus.CONFIGURED
    )


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"zha": None},
        {"zha": {}},
        {"zha": {"custom_quirks_path": None}},
        {"zha": {"custom_quirks_path": ""}},
        {"zha": {"custom_quirks_path": "   "}},
    ],
)
def test_missing_zha_path_is_reported(
    tmp_path: Path, config: object
) -> None:
    """Missing or blank configuration is reported as missing."""
    expected = tmp_path / "zha_quirks" / "ezaiot"
    assert evaluate_yaml_config(config, expected) is YamlStatus.MISSING


def test_other_path_is_mismatch(tmp_path: Path) -> None:
    """A different custom_quirks_path is reported as mismatch."""
    expected = tmp_path / "zha_quirks" / "ezaiot"
    other = tmp_path / "zha_quirks"
    assert (
        evaluate_yaml_config(
            {"zha": {"custom_quirks_path": str(other)}}, expected
        )
        is YamlStatus.MISMATCH
    )
    assert (
        evaluate_yaml_config(
            {"zha": {"custom_quirks_path": 42}}, expected
        )
        is YamlStatus.MISMATCH
    )


@pytest.mark.parametrize("config", [[], "zha", None, 3])
def test_non_mapping_config_is_unreadable(
    tmp_path: Path, config: object
) -> None:
    """Unexpected merged-config types are not treated as configured."""
    expected = tmp_path / "zha_quirks" / "ezaiot"
    assert evaluate_yaml_config(config, expected) is YamlStatus.UNREADABLE


def test_async_get_yaml_status_reads_effective_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The async wrapper delegates to Home Assistant's effective YAML loader."""
    expected = tmp_path / "zha_quirks" / "ezaiot"
    calls: list[object] = []

    async def fake_config(hass: object) -> dict[str, object]:
        calls.append(hass)
        return {"zha": {"custom_quirks_path": str(expected)}}

    monkeypatch.setattr(yaml_status, "async_hass_config_yaml", fake_config)
    result = asyncio.run(
        yaml_status.async_get_yaml_status(object(), expected)
    )

    assert result is YamlStatus.CONFIGURED
    assert len(calls) == 1


def test_async_get_yaml_status_returns_unreadable_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parsing failures are reported as unreadable, never as configured."""
    expected = tmp_path / "zha_quirks" / "ezaiot"

    async def failing_config(hass: object) -> dict[str, object]:
        raise RuntimeError("parser failed")

    monkeypatch.setattr(yaml_status, "async_hass_config_yaml", failing_config)
    result = asyncio.run(
        yaml_status.async_get_yaml_status(object(), expected)
    )

    assert result is YamlStatus.UNREADABLE
