"""Tests for resolving the configured Quirk Release source."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import zipfile
from types import SimpleNamespace

import pytest

from custom_components.ezaiot import quirk_source
from custom_components.ezaiot.managed_quirks import QuirkPackage
from custom_components.ezaiot.quirk_release import (
    QuirkRelease,
    QuirkReleaseError,
    parse_release_manifest_bytes,
    validate_release_package,
)
from custom_components.ezaiot.quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
    async_get_quirk_source,
)


def _release() -> QuirkRelease:
    content = b"QUIRK = 1\n"
    manifest_payload = {
        "manifest_version": 1,
        "version": "1.2.0",
        "released_at": "2026-12-28T00:00:00Z",
        "notes": "Fixes device support.",
        "files": [
            {
                "name": "rti_tek_sthzb.py",
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
        ],
        "supported_devices": [
            {
                "manufacturer": "Rti-Tek",
                "model": "STHZB",
                "file": "rti_tek_sthzb.py",
            }
        ],
    }
    manifest = parse_release_manifest_bytes(
        json.dumps(manifest_payload).encode("utf-8"),
        expected_version="1.2.0",
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("rti_tek_sthzb.py", content)
    package = validate_release_package(buffer.getvalue(), manifest)
    return QuirkRelease(version="1.2.0", manifest=manifest, package=package)


def test_empty_repository_reports_not_configured_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty placeholder reports not configured and skips the session."""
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
    """A configured repository resolves through the GitHub client."""
    release = _release()
    session = SimpleNamespace(name="session")
    created: list[tuple[object, str]] = []

    class FakeClient:
        def __init__(self, provided_session: object, repository: str) -> None:
            created.append((provided_session, repository))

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
        lambda hass: session,
    )
    monkeypatch.setattr(quirk_source, "GitHubQuirkReleaseClient", FakeClient)

    result = asyncio.run(async_get_quirk_source(SimpleNamespace()))

    assert result.status is QuirkSourceStatus.OK
    assert result.release == release
    assert result.package == release.package
    assert isinstance(result.package, QuirkPackage)
    assert created == [(session, "Rti-Tek/ezaiot-quirks")]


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
        quirk_source, "QUIRK_RELEASE_REPOSITORY", "Rti-Tek/ezaiot-quirks"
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
        quirk_source, "QUIRK_RELEASE_REPOSITORY", "Rti-Tek/ezaiot-quirks"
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
