"""Tests for resolving the configured Quirk Release source."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import zipfile
from types import SimpleNamespace

import pytest

from custom_components.ezaiot import quirk_source
from custom_components.ezaiot.const import QUIRK_RELEASE_REPOSITORY
from custom_components.ezaiot.managed_quirks import QuirkPackage
from custom_components.ezaiot.quirk_release import (
    QuirkRelease,
    QuirkReleaseError,
    validate_release_package,
)
from custom_components.ezaiot.quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
    async_get_quirk_source,
)

REPOSITORY = "quannan2019/zigbee-quircks"
QUIRK_NAME = "rti_tek_sthzb.py"


def _release() -> QuirkRelease:
    content = b"QUIRK = 1\n"
    catalog = {
        "schema_version": 1,
        "quirks": [
            {
                "file": QUIRK_NAME,
                "manufacturer": "Rti-Tek",
                "model": "STHZB",
            }
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "ezaiot-managed-quirks.json",
            json.dumps(catalog).encode("utf-8"),
        )
        archive.writestr(QUIRK_NAME, content)
    return validate_release_package(
        buffer.getvalue(),
        version="1.2.0",
        released_at="2026-12-28T00:00:00Z",
        notes="Fixes device support.",
    )


def test_default_repository_points_to_release_repository() -> None:
    """The integration is configured for the actual Quirk release repo."""
    assert QUIRK_RELEASE_REPOSITORY == REPOSITORY
    assert quirk_source.QUIRK_RELEASE_REPOSITORY == REPOSITORY


def test_empty_repository_reports_not_configured_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicitly disabled source skips the session and reports it."""
    calls: list[str] = []

    def fail_session(hass: object) -> object:
        calls.append("session")
        raise AssertionError("session must not be requested")

    monkeypatch.setattr(quirk_source, "QUIRK_RELEASE_REPOSITORY", "")
    monkeypatch.setattr(
        quirk_source.aiohttp_client, "async_get_clientsession", fail_session
    )

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result == QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED)
    assert calls == []


@pytest.mark.parametrize("repository", ("   ", "\t\n"))
def test_whitespace_repository_reports_not_configured(
    monkeypatch: pytest.MonkeyPatch, repository: str
) -> None:
    """Whitespace is treated as an unset source."""
    monkeypatch.setattr(quirk_source, "QUIRK_RELEASE_REPOSITORY", repository)

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result.status is QuirkSourceStatus.NOT_CONFIGURED


def test_configured_source_returns_verified_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The default repository resolves through the GitHub client."""
    release = _release()
    session = SimpleNamespace(name="session")
    created: list[tuple[object, str]] = []

    class FakeClient:
        def __init__(self, provided_session: object, repository: str) -> None:
            created.append((provided_session, repository))

        async def async_fetch_latest(self) -> QuirkRelease:
            return release

    monkeypatch.setattr(
        quirk_source.aiohttp_client,
        "async_get_clientsession",
        lambda hass: session,
    )
    monkeypatch.setattr(quirk_source, "GitHubQuirkReleaseClient", FakeClient)

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result.status is QuirkSourceStatus.OK
    assert result.release == release
    assert result.package == release.package
    assert isinstance(result.package, QuirkPackage)
    assert created == [(session, REPOSITORY)]


def test_configured_repository_is_trimmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Surrounding whitespace in an override is ignored."""
    release = _release()
    created: list[str] = []

    class FakeClient:
        def __init__(self, session: object, repository: str) -> None:
            created.append(repository)

        async def async_fetch_latest(self) -> QuirkRelease:
            return release

    monkeypatch.setattr(
        quirk_source,
        "QUIRK_RELEASE_REPOSITORY",
        "  Rti-Tek/ezaiot-quirks  ",
    )
    monkeypatch.setattr(
        quirk_source.aiohttp_client,
        "async_get_clientsession",
        lambda hass: SimpleNamespace(),
    )
    monkeypatch.setattr(quirk_source, "GitHubQuirkReleaseClient", FakeClient)

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result.status is QuirkSourceStatus.OK
    assert created == ["Rti-Tek/ezaiot-quirks"]


def test_release_validation_error_returns_error_status(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A safe release error code is logged and becomes an error status."""

    class FailingClient:
        def __init__(self, session: object, repository: str) -> None:
            self.session = session
            self.repository = repository

        async def async_fetch_latest(self) -> QuirkRelease:
            raise QuirkReleaseError("release_not_found")

    monkeypatch.setattr(
        quirk_source, "QUIRK_RELEASE_REPOSITORY", REPOSITORY
    )
    monkeypatch.setattr(
        quirk_source.aiohttp_client,
        "async_get_clientsession",
        lambda hass: SimpleNamespace(),
    )
    monkeypatch.setattr(
        quirk_source, "GitHubQuirkReleaseClient", FailingClient
    )
    caplog.set_level(
        logging.WARNING, logger="custom_components.ezaiot.quirk_source"
    )

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result == QuirkSourceResult(status=QuirkSourceStatus.ERROR)
    assert "release_not_found" in caplog.text


def test_unexpected_source_failure_returns_error_status(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Unexpected exceptions are contained and logged without details."""

    def broken_session(hass: object) -> object:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(
        quirk_source, "QUIRK_RELEASE_REPOSITORY", REPOSITORY
    )
    monkeypatch.setattr(
        quirk_source.aiohttp_client,
        "async_get_clientsession",
        broken_session,
    )
    caplog.set_level(
        logging.WARNING, logger="custom_components.ezaiot.quirk_source"
    )

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result == QuirkSourceResult(status=QuirkSourceStatus.ERROR)
    assert "secret detail" not in caplog.text


def test_result_keeps_legacy_two_field_construction() -> None:
    """Package-only results remain compatible for existing callers."""
    package = QuirkPackage(version="1.2.0", files={"q.py": "QUIRK = 1\n"})
    result = QuirkSourceResult(QuirkSourceStatus.OK, package)
    assert result.package == package
    assert result.release is None
