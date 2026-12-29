"""Tests for managed Quirk initialization during integration setup."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from custom_components.ezaiot import managed_quirks as mq
from custom_components.ezaiot import quirk_lifecycle
from custom_components.ezaiot.const import DOMAIN
from custom_components.ezaiot.quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
)


class FakeHass:
    """Minimal hass stand-in for executor and config access."""

    def __init__(self, config_dir: Path) -> None:
        self.config = SimpleNamespace(config_dir=str(config_dir))
        self.data: dict[str, Any] = {}

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


def _package(version: str = "1.2.0") -> mq.QuirkPackage:
    return mq.QuirkPackage(
        version=version,
        files={"rti_tek_sthzb.py": f"QUIRK = '{version}'\n"},
    )


def test_unconfigured_source_creates_directory_only(
    tmp_path: Path,
) -> None:
    """An explicitly unconfigured source creates only the directory."""
    hass = FakeHass(tmp_path)

    async def unconfigured(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED)

    result = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, unconfigured)
    )

    assert result is QuirkSourceStatus.NOT_CONFIGURED
    managed = mq.managed_directory_path(tmp_path)
    assert managed.is_dir()
    assert list(managed.glob("*.py")) == []
    assert mq.read_manifest(tmp_path) is None
    assert (
        hass.data[DOMAIN][quirk_lifecycle.DATA_QUIRK_SOURCE_STATUS]
        is QuirkSourceStatus.NOT_CONFIGURED
    )


def test_provider_package_is_deployed_once(tmp_path: Path) -> None:
    """A provided package is deployed and never replaced by later setups."""
    hass = FakeHass(tmp_path)
    calls: list[object] = []

    async def loader(loader_hass: object) -> QuirkSourceResult:
        calls.append(loader_hass)
        return QuirkSourceResult(
            status=QuirkSourceStatus.OK, package=_package("1.2.0")
        )

    first = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, loader)
    )
    assert first is QuirkSourceStatus.OK
    managed = mq.managed_directory_path(tmp_path)
    assert (managed / "rti_tek_sthzb.py").read_text(encoding="utf-8") == (
        "QUIRK = '1.2.0'\n"
    )
    assert mq.read_manifest(tmp_path) is not None

    async def other_loader(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(
            status=QuirkSourceStatus.OK, package=_package("9.9.9")
        )

    second = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, other_loader)
    )
    assert second is QuirkSourceStatus.OK
    assert len(calls) == 1
    assert mq.read_manifest(tmp_path).version == "1.2.0"  # type: ignore[union-attr]
    hass.data[DOMAIN].clear()
    third = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, other_loader)
    )
    assert third is QuirkSourceStatus.OK
    assert mq.read_manifest(tmp_path).version == "1.2.0"  # type: ignore[union-attr]


def test_provider_errors_are_recorded_without_raising(tmp_path: Path) -> None:
    """A raising provider does not fail integration setup."""
    hass = FakeHass(tmp_path)

    async def failing_loader(loader_hass: object) -> QuirkSourceResult:
        raise RuntimeError("network down")

    result = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, failing_loader)
    )
    assert result is QuirkSourceStatus.ERROR
    assert (
        hass.data[DOMAIN][quirk_lifecycle.DATA_QUIRK_SOURCE_STATUS]
        is QuirkSourceStatus.ERROR
    )
    assert list(mq.managed_directory_path(tmp_path).glob("*.py")) == []


def test_invalid_provider_values_are_error(tmp_path: Path) -> None:
    """Invalid provider outputs are treated as source errors."""
    hass = FakeHass(tmp_path)

    async def invalid_result(loader_hass: object) -> object:
        return None

    async def missing_package(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(status=QuirkSourceStatus.OK, package=None)

    async def source_error(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(status=QuirkSourceStatus.ERROR)

    for loader in (invalid_result, missing_package, source_error):
        result = asyncio.run(
            quirk_lifecycle.async_initialize_managed_quirks(hass, loader)  # type: ignore[arg-type]
        )
        assert result is QuirkSourceStatus.ERROR


def test_invalid_package_from_provider_is_error(tmp_path: Path) -> None:
    """Deployment validation failures are reported as source errors."""
    hass = FakeHass(tmp_path)

    async def bad_package(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(
            status=QuirkSourceStatus.OK,
            package=mq.QuirkPackage(
                version="1.2.0", files={"../evil.py": "x"}
            ),
        )

    result = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, bad_package)
    )
    assert result is QuirkSourceStatus.ERROR
    assert list(mq.managed_directory_path(tmp_path).glob("*.py")) == []


def test_existing_invalid_directory_is_reported_without_fetch(
    tmp_path: Path,
) -> None:
    """A file at the managed path blocks initialization without overwriting."""
    managed = mq.managed_directory_path(tmp_path)
    managed.parent.mkdir(parents=True)
    managed.write_text("user file", encoding="utf-8")
    hass = FakeHass(tmp_path)
    called = False

    async def loader(loader_hass: object) -> QuirkSourceResult:
        nonlocal called
        called = True
        return QuirkSourceResult(status=QuirkSourceStatus.OK)

    result = asyncio.run(
        quirk_lifecycle.async_initialize_managed_quirks(hass, loader)
    )
    assert result is QuirkSourceStatus.ERROR
    assert called is False
    assert managed.read_text(encoding="utf-8") == "user file"
