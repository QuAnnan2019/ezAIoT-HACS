"""Offline tests for the GitHub Quirk Release client."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import zipfile
from typing import Any

import aiohttp
import pytest

from custom_components.ezaiot import quirk_release_client as client_module
from custom_components.ezaiot.const import (
    RELEASE_MAX_ASSETS,
    RELEASE_MAX_MANIFEST_BYTES,
    RELEASE_MAX_METADATA_BYTES,
    RELEASE_MAX_PACKAGE_BYTES,
)
from custom_components.ezaiot.quirk_release import QuirkReleaseError

REPOSITORY = "Rti-Tek/ezaiot-quirks"
VERSION = "1.2.0"
TAG = f"v{VERSION}"
API_URL = (
    f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
)
MANIFEST_NAME = "ezaiot-quirks-manifest-v1.json"
PACKAGE_NAME = f"ezaiot-zha-managed-quirks-v{VERSION}.zip"
MANIFEST_URL = (
    f"https://github.com/{REPOSITORY}/releases/download/{TAG}/{MANIFEST_NAME}"
)
PACKAGE_URL = (
    f"https://github.com/{REPOSITORY}/releases/download/{TAG}/{PACKAGE_NAME}"
)
QUIRK_NAME = "rti_tek_sthzb.py"
QUIRK_CONTENT = b"QUIRK = 1\n"


def _manifest_payload(
    *, version: str = VERSION, files: dict[str, bytes] | None = None
) -> dict[str, Any]:
    files = files or {QUIRK_NAME: QUIRK_CONTENT}
    first = sorted(files)[0]
    return {
        "manifest_version": 1,
        "version": version,
        "released_at": "2026-12-28T00:00:00Z",
        "notes": "Improves ezAIoT device support.",
        "files": [
            {
                "name": name,
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
            for name, content in sorted(files.items())
        ],
        "supported_devices": [
            {"manufacturer": "Rti-Tek", "model": "STHZB", "file": first}
        ],
    }


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _valid_raw() -> dict[str, bytes]:
    manifest = json.dumps(_manifest_payload()).encode("utf-8")
    package = _zip_bytes({QUIRK_NAME: QUIRK_CONTENT})
    return {"manifest": manifest, "package": package}


def _release_payload(
    *, manifest_size: int, package_size: int
) -> dict[str, Any]:
    return {
        "tag_name": TAG,
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": MANIFEST_NAME,
                "size": manifest_size,
                "browser_download_url": MANIFEST_URL,
            },
            {
                "name": PACKAGE_NAME,
                "size": package_size,
                "browser_download_url": PACKAGE_URL,
            },
        ],
    }


class FakeResponse:
    """Minimal aiohttp response double for downloads."""

    def __init__(
        self,
        status: int = 200,
        body: object = b"",
        *,
        content_length: object = None,
        read_error: Exception | None = None,
        enter_error: Exception | None = None,
    ) -> None:
        self.status = status
        self._body = body
        self.content_length = content_length
        self._read_error = read_error
        self._enter_error = enter_error
        self.read_called = False

    async def __aenter__(self) -> FakeResponse:
        if self._enter_error is not None:
            raise self._enter_error
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def read(self) -> object:
        self.read_called = True
        if self._read_error is not None:
            raise self._read_error
        return self._body


class FakeSession:
    """Route each URL to a canned response and record requests."""

    def __init__(self, responses: dict[str, object]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, dict[str, str], aiohttp.ClientTimeout]] = []

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeout: aiohttp.ClientTimeout,
    ) -> object:
        self.calls.append((url, headers, timeout))
        response = self._responses[url]
        if isinstance(response, Exception):
            raise response
        return response


def _metadata_response(payload: object) -> FakeResponse:
    return FakeResponse(body=json.dumps(payload).encode("utf-8"))


def _valid_responses() -> tuple[dict[str, object], dict[str, bytes]]:
    raw = _valid_raw()
    responses: dict[str, object] = {
        API_URL: _metadata_response(
            _release_payload(
                manifest_size=len(raw["manifest"]),
                package_size=len(raw["package"]),
            )
        ),
        MANIFEST_URL: FakeResponse(body=raw["manifest"]),
        PACKAGE_URL: FakeResponse(body=raw["package"]),
    }
    return responses, raw


def test_fetch_latest_downloads_and_verifies_release() -> None:
    """The client fetches metadata, manifest and package in order."""
    responses, raw = _valid_responses()
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION
    assert release.notes == "Improves ezAIoT device support."
    assert release.package.version == VERSION
    assert release.package.files == {QUIRK_NAME: QUIRK_CONTENT.decode("utf-8")}
    assert [call[0] for call in session.calls] == [
        API_URL,
        MANIFEST_URL,
        PACKAGE_URL,
    ]
    assert session.calls[0][1] == {"Accept": "application/vnd.github+json"}
    assert session.calls[1][1] == {"Accept": "application/octet-stream"}
    assert session.calls[2][1] == {"Accept": "application/octet-stream"}
    assert all(call[2].total == 30 for call in session.calls)


def test_fetch_latest_tolerates_unrelated_assets() -> None:
    """Additional release assets are ignored when names do not match."""
    responses, raw = _valid_responses()
    payload = _release_payload(
        manifest_size=len(raw["manifest"]),
        package_size=len(raw["package"]),
    )
    payload["assets"].extend(
        [
            {
                "name": "checksums.txt",
                "size": 12,
                "browser_download_url": "https://example.invalid/checksums",
            },
            {
                "name": "ezaiot-zha-managed-quirks-v1.1.0.zip",
                "size": 10,
                "browser_download_url": "https://example.invalid/old",
            },
        ]
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION
    assert len(session.calls) == 3


@pytest.mark.parametrize(
    "repository",
    (
        "",
        "owner",
        "owner/repo/extra",
        "/repo",
        "owner/",
        "owner/.",
        "owner/..",
        "../repo",
        "own er/repo",
        "owner/re?po",
        "owner/" + "a" * 101,
        None,
        123,
    ),
)
def test_repository_validation_rejects_unsafe_values(repository: object) -> None:
    """Only strict GitHub owner/repository pairs are accepted."""
    with pytest.raises(QuirkReleaseError, match="release_source_invalid"):
        client_module.validate_release_repository(repository)


@pytest.mark.parametrize(
    "repository",
    ("Rti-Tek/ezaiot-quirks", "a.b_c-d/e.f_g-h", "owner/" + "a" * 100),
)
def test_repository_validation_accepts_github_names(repository: str) -> None:
    """Syntactically valid GitHub repository names are preserved."""
    assert client_module.validate_release_repository(repository) == repository


@pytest.mark.parametrize(
    ("status", "code"),
    ((404, "release_not_found"), (500, "release_request_failed")),
)
def test_api_status_errors(status: int, code: str) -> None:
    """Non-success API statuses map to safe error codes."""
    response = FakeResponse(status=status)
    session = FakeSession({API_URL: response})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match=code):
        asyncio.run(client.async_fetch_latest())

    assert response.read_called is False
    assert len(session.calls) == 1


@pytest.mark.parametrize(
    "failure",
    (
        aiohttp.ClientError("offline"),
        FakeResponse(enter_error=aiohttp.ClientError("timeout")),
        FakeResponse(read_error=aiohttp.ClientError("reset")),
    ),
)
def test_api_transport_errors(failure: object) -> None:
    """Transport faults during metadata retrieval are reported safely."""
    session = FakeSession({API_URL: failure})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_request_failed"):
        asyncio.run(client.async_fetch_latest())


@pytest.mark.parametrize(
    "response",
    (
        FakeResponse(body=b"x", content_length=RELEASE_MAX_METADATA_BYTES + 1),
        FakeResponse(body=b"x" * (RELEASE_MAX_METADATA_BYTES + 1)),
    ),
)
def test_api_response_size_limit(response: FakeResponse) -> None:
    """Metadata larger than the limit is rejected before download."""
    session = FakeSession({API_URL: response})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_response_too_large"):
        asyncio.run(client.async_fetch_latest())


def test_api_response_size_limit_from_content_length_skips_read() -> None:
    """A declared oversized length stops the request before reading."""
    response = FakeResponse(
        body=b"small",
        content_length=RELEASE_MAX_METADATA_BYTES + 1,
    )
    session = FakeSession({API_URL: response})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_response_too_large"):
        asyncio.run(client.async_fetch_latest())

    assert response.read_called is False


@pytest.mark.parametrize(
    ("body", "code"),
    (
        (b"\xff\xfe", "release_invalid_metadata"),
        (b"{not json", "release_invalid_metadata"),
        (b"[]", "release_invalid_metadata"),
        (b'"text"', "release_invalid_metadata"),
        ("text", "release_invalid_response"),
        (None, "release_invalid_response"),
    ),
)
def test_api_invalid_responses(body: object, code: str) -> None:
    """Invalid metadata bodies are rejected without leaking details."""
    session = FakeSession({API_URL: FakeResponse(body=body)})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match=code) as exc_info:
        asyncio.run(client.async_fetch_latest())

    assert str(exc_info.value) == code


def _mutate_metadata(mutator: Any) -> dict[str, object]:
    raw = _valid_raw()
    payload = _release_payload(
        manifest_size=len(raw["manifest"]),
        package_size=len(raw["package"]),
    )
    mutator(payload)
    return {API_URL: _metadata_response(payload)}


@pytest.mark.parametrize(
    ("mutator", "code"),
    (
        (lambda p: p.update(draft=True), "release_invalid_metadata"),
        (lambda p: p.update(prerelease=True), "release_invalid_metadata"),
        (lambda p: p.pop("tag_name"), "release_invalid_version"),
        (lambda p: p.update(tag_name=VERSION), "release_invalid_version"),
        (lambda p: p.update(tag_name="v1.2"), "release_invalid_version"),
        (lambda p: p.update(tag_name="v01.2.0"), "release_invalid_version"),
        (
            lambda p: p.update(tag_name="v1.2.0-rc1"),
            "release_invalid_version",
        ),
        (lambda p: p.update(tag_name=123), "release_invalid_version"),
        (lambda p: p.pop("assets"), "release_invalid_assets"),
        (lambda p: p.update(assets="none"), "release_invalid_assets"),
        (lambda p: p.update(assets=[None]), "release_invalid_assets"),
        (
            lambda p: p.update(
                assets=[
                    *p["assets"],
                    *[
                        {"name": f"extra_{i}.txt", "size": 1}
                        for i in range(RELEASE_MAX_ASSETS - 1)
                    ],
                ]
            ),
            "release_invalid_assets",
        ),
        (
            lambda p: p["assets"].append(dict(p["assets"][0])),
            "release_invalid_assets",
        ),
        (
            lambda p: p["assets"][0].update(size=0),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(size=-1),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(size=True),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(size="10"),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                size=RELEASE_MAX_MANIFEST_BYTES + 1
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][1].update(
                size=RELEASE_MAX_PACKAGE_BYTES + 1
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=MANIFEST_URL.replace(
                    "https://", "http://"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][1].update(
                browser_download_url=PACKAGE_URL.replace(
                    REPOSITORY, "other/repo"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][1].update(
                browser_download_url=PACKAGE_URL.replace(
                    "/releases/download/v1.2.0/", "/releases/download/v1.1.0/"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(browser_download_url=None),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"].pop(0),
            "release_missing_asset",
        ),
        (
            lambda p: p["assets"].pop(1),
            "release_missing_asset",
        ),
    ),
)
def test_release_metadata_is_strictly_validated(
    mutator: Any, code: str
) -> None:
    """Unsafe release metadata never reaches the download stage."""
    session = FakeSession(_mutate_metadata(mutator))
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match=code):
        asyncio.run(client.async_fetch_latest())

    assert [call[0] for call in session.calls] == [API_URL]


def test_assets_list_at_limit_is_accepted() -> None:
    """The configured asset count is inclusive and unrelated items count."""
    responses, raw = _valid_responses()
    payload = _release_payload(
        manifest_size=len(raw["manifest"]),
        package_size=len(raw["package"]),
    )
    payload["assets"].extend(
        {"name": f"extra_{i}.txt", "size": 1}
        for i in range(RELEASE_MAX_ASSETS - 2)
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION


@pytest.mark.parametrize(
    ("target", "response", "code"),
    (
        ("manifest", FakeResponse(status=404), "release_download_failed"),
        ("manifest", FakeResponse(status=500), "release_download_failed"),
        ("manifest", aiohttp.ClientError("offline"), "release_download_failed"),
        (
            "manifest",
            FakeResponse(body=b"x", content_length=RELEASE_MAX_MANIFEST_BYTES + 1),
            "release_response_too_large",
        ),
        (
            "manifest",
            FakeResponse(body=b"x" * (RELEASE_MAX_MANIFEST_BYTES + 1)),
            "release_response_too_large",
        ),
        (
            "package",
            FakeResponse(status=404),
            "release_download_failed",
        ),
        (
            "package",
            FakeResponse(body=b"x", content_length=RELEASE_MAX_PACKAGE_BYTES + 1),
            "release_response_too_large",
        ),
    ),
)
def test_download_failures_are_reported_safely(
    target: str, response: object, code: str
) -> None:
    """Manifest and package download failures keep actionable codes."""
    responses, _raw = _valid_responses()
    url = MANIFEST_URL if target == "manifest" else PACKAGE_URL
    responses[url] = response
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match=code):
        asyncio.run(client.async_fetch_latest())

    expected_calls = [API_URL, MANIFEST_URL]
    if target == "package":
        expected_calls.append(PACKAGE_URL)
    assert [call[0] for call in session.calls] == expected_calls


def test_download_size_must_match_declared_asset_size() -> None:
    """Downloaded bytes must match the GitHub asset size exactly."""
    responses, raw = _valid_responses()
    payload = _release_payload(
        manifest_size=len(raw["manifest"]),
        package_size=len(raw["package"]) + 1,
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_download_size_mismatch"):
        asyncio.run(client.async_fetch_latest())

    assert [call[0] for call in session.calls] == [
        API_URL,
        MANIFEST_URL,
        PACKAGE_URL,
    ]


def test_downloaded_manifest_version_must_match_tag() -> None:
    """A manifest declaring another version is rejected after download."""
    responses, _raw = _valid_responses()
    wrong = json.dumps(_manifest_payload(version="1.3.0")).encode("utf-8")
    responses[MANIFEST_URL] = FakeResponse(body=wrong)
    payload = _release_payload(
        manifest_size=len(wrong),
        package_size=len(_valid_raw()["package"]),
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="manifest_version_mismatch"):
        asyncio.run(client.async_fetch_latest())

    assert [call[0] for call in session.calls] == [API_URL, MANIFEST_URL]


def test_downloaded_package_content_must_match_manifest() -> None:
    """A tampered package with the declared size still fails verification."""
    responses, raw = _valid_responses()
    tampered = _zip_bytes({QUIRK_NAME: b"QUIRK = 9\n"})
    responses[PACKAGE_URL] = FakeResponse(body=tampered)
    payload = _release_payload(
        manifest_size=len(raw["manifest"]),
        package_size=len(tampered),
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError) as exc_info:
        asyncio.run(client.async_fetch_latest())

    assert exc_info.value.code in {
        "package_checksum_mismatch",
        "package_invalid_size",
    }
