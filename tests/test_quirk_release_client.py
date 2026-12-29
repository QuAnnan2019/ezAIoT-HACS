"""Offline tests for the GitHub Quirk Release client."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import zipfile
from collections.abc import AsyncIterator
from typing import Any

import aiohttp
import pytest

from custom_components.ezaiot import quirk_release_client as client_module
from custom_components.ezaiot.const import (
    RELEASE_CATALOG_NAME,
    RELEASE_MAX_ASSETS,
    RELEASE_MAX_METADATA_BYTES,
    RELEASE_MAX_NOTES_LENGTH,
    RELEASE_MAX_PACKAGE_BYTES,
)
from custom_components.ezaiot.quirk_release import QuirkReleaseError

REPOSITORY = "quannan2019/zigbee-quircks"
VERSION = "1.2.0"
TAG = f"v{VERSION}"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
PACKAGE_NAME = f"ezaiot-zha-managed-quirks-v{VERSION}.zip"
PACKAGE_URL = (
    f"https://github.com/{REPOSITORY}/releases/download/{TAG}/{PACKAGE_NAME}"
)
OLD_MANIFEST_NAME = "ezaiot-quirks-manifest-v1.json"
QUIRK_NAME = "rti_tek_sthzb.py"
QUIRK_CONTENT = b"QUIRK = 1\n"
RELEASED_AT = "2026-12-28T12:34:56Z"
BODY = "Improves ezAIoT device support."


def _catalog_payload(
    files: dict[str, bytes] | None = None,
    *,
    quirks: list[dict[str, Any]] | None = None,
    schema_version: object = 1,
) -> dict[str, Any]:
    if quirks is None:
        files = files if files is not None else {QUIRK_NAME: QUIRK_CONTENT}
        quirks = [
            {
                "file": name,
                "manufacturer": "Rti-Tek",
                "model": "STHZB" if index == 0 else f"MODEL-{index}",
            }
            for index, name in enumerate(sorted(files))
        ]
    return {"schema_version": schema_version, "quirks": quirks}


def _package_bytes(
    files: dict[str, bytes] | None = None,
    *,
    catalog_payload: object | None = None,
) -> bytes:
    files = files if files is not None else {QUIRK_NAME: QUIRK_CONTENT}
    if catalog_payload is None:
        catalog_payload = _catalog_payload(files)
    catalog = json.dumps(catalog_payload).encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(RELEASE_CATALOG_NAME, catalog)
        for name, content in sorted(files.items()):
            archive.writestr(name, content)
    return buffer.getvalue()


def _release_payload(
    *,
    package_size: int,
    tag: str = TAG,
    published_at: object = RELEASED_AT,
    body: object = BODY,
    assets: object = None,
) -> dict[str, Any]:
    if assets is None:
        assets = [
            {
                "name": PACKAGE_NAME,
                "size": package_size,
                "browser_download_url": PACKAGE_URL,
            }
        ]
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "published_at": published_at,
        "body": body,
        "assets": assets,
    }


class FakeContent:
    """Minimal aiohttp stream reader double with chunk tracking."""

    def __init__(
        self,
        body: object,
        *,
        chunks: list[object] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._body = body
        self._chunks = chunks
        self._error = error
        self.iterated = False
        self.yielded: list[int] = []

    async def iter_chunked(self, chunk_size: int) -> AsyncIterator[object]:
        self.iterated = True
        if self._error is not None:
            raise self._error
        if self._chunks is not None:
            for chunk in self._chunks:
                self.yielded.append(
                    len(chunk) if isinstance(chunk, (bytes, bytearray)) else 0
                )
                yield chunk
            return
        if isinstance(self._body, (bytes, bytearray)):
            raw = bytes(self._body)
            for index in range(0, len(raw), chunk_size):
                chunk = raw[index : index + chunk_size]
                self.yielded.append(len(chunk))
                yield chunk
            return
        self.yielded.append(0)
        yield self._body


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
        chunks: list[object] | None = None,
    ) -> None:
        self.status = status
        self.content_length = content_length
        self._enter_error = enter_error
        self.content = FakeContent(body, chunks=chunks, error=read_error)

    async def __aenter__(self) -> FakeResponse:
        if self._enter_error is not None:
            raise self._enter_error
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False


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


def _valid_responses() -> tuple[dict[str, object], bytes]:
    package = _package_bytes()
    responses: dict[str, object] = {
        API_URL: _metadata_response(
            _release_payload(package_size=len(package))
        ),
        PACKAGE_URL: FakeResponse(
            body=package,
            content_length=len(package),
        ),
    }
    return responses, package


def test_fetch_latest_downloads_single_zip_and_verifies_release() -> None:
    """The client fetches metadata and exactly one ZIP package."""
    responses, package = _valid_responses()
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION
    assert release.manifest.released_at == RELEASED_AT
    assert release.notes == BODY
    assert release.manifest.files[0].name == QUIRK_NAME
    assert release.manifest.files[0].size == len(QUIRK_CONTENT)
    assert release.manifest.files[0].sha256 == (
        hashlib.sha256(QUIRK_CONTENT).hexdigest()
    )
    assert release.manifest.supported_devices[0].manufacturer == "Rti-Tek"
    assert release.manifest.supported_devices[0].model == "STHZB"
    assert release.package.version == VERSION
    assert release.package.files == {QUIRK_NAME: QUIRK_CONTENT.decode("utf-8")}
    assert RELEASE_CATALOG_NAME not in release.package.files
    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]
    assert session.calls[0][1] == {"Accept": "application/vnd.github+json"}
    assert session.calls[1][1] == {"Accept": "application/octet-stream"}
    assert all(call[2].total == 30 for call in session.calls)
    assert len(package) > 0


def test_fetch_latest_ignores_unrelated_assets_and_old_manifest() -> None:
    """Unrelated assets, including the old manifest name, are ignored."""
    responses, package = _valid_responses()
    payload = _release_payload(package_size=len(package))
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
            {
                "name": OLD_MANIFEST_NAME,
                "size": 0,
                "browser_download_url": "https://example.invalid/manifest",
            },
        ]
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION
    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]


@pytest.mark.parametrize(
    "canonical_repository",
    ("Quannan2019/zigbee-quircks", "quannan2019/Zigbee-Quircks"),
)
def test_owner_and_repository_case_are_ignored_in_download_url(
    canonical_repository: str,
) -> None:
    """GitHub's canonical owner/repo case is accepted in asset URLs."""
    responses, package = _valid_responses()
    canonical_url = PACKAGE_URL.replace(REPOSITORY, canonical_repository)
    payload = _release_payload(package_size=len(package))
    payload["assets"][0]["browser_download_url"] = canonical_url
    responses[API_URL] = _metadata_response(payload)
    responses[canonical_url] = responses.pop(PACKAGE_URL)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION
    assert [call[0] for call in session.calls] == [API_URL, canonical_url]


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
    (
        "quannan2019/zigbee-quircks",
        "Rti-Tek/ezaiot-quirks",
        "a.b_c-d/e.f_g-h",
        "owner/" + "a" * 100,
    ),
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

    assert response.content.iterated is False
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


def test_api_response_size_limit_from_content_length_skips_stream() -> None:
    """A declared oversized length stops the request before reading."""
    response = FakeResponse(
        body=b"small",
        content_length=RELEASE_MAX_METADATA_BYTES + 1,
    )
    session = FakeSession({API_URL: response})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_response_too_large"):
        asyncio.run(client.async_fetch_latest())

    assert response.content.iterated is False


def test_metadata_stream_without_content_length_stops_at_limit() -> None:
    """An oversized stream without Content-Length stops at the limit."""
    response = FakeResponse(
        content_length=None,
        chunks=[b"x" * 100_000] * 4,
    )
    session = FakeSession({API_URL: response})
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_response_too_large"):
        asyncio.run(client.async_fetch_latest())

    assert response.content.iterated is True
    assert len(response.content.yielded) == 3
    assert len(response.content.yielded) < 4


def test_package_stream_without_content_length_stops_at_expected_size() -> None:
    """A package stream stops when it exceeds the declared asset size."""
    responses, _package = _valid_responses()
    responses[API_URL] = _metadata_response(_release_payload(package_size=25))
    response = FakeResponse(
        content_length=None,
        chunks=[b"x" * 10] * 4,
    )
    responses[PACKAGE_URL] = response
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_download_size_mismatch"):
        asyncio.run(client.async_fetch_latest())

    assert len(response.content.yielded) == 3
    assert len(response.content.yielded) < 4
    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]


@pytest.mark.parametrize(
    ("body", "code"),
    (
        (b"\xff\xfe", "release_invalid_metadata"),
        (b"{not json", "release_invalid_metadata"),
        (b"[]", "release_invalid_metadata"),
        (b'"text"', "release_invalid_metadata"),
        (b'{"a":1,"a":2}', "release_invalid_metadata"),
        (b'{"a":NaN}', "release_invalid_metadata"),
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
    package = _package_bytes()
    payload = _release_payload(package_size=len(package))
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
        (
            lambda p: p.pop("published_at"),
            "release_invalid_published_at",
        ),
        (
            lambda p: p.update(published_at="not-a-date"),
            "release_invalid_published_at",
        ),
        (
            lambda p: p.update(published_at="2026-12-28T12:34:56"),
            "release_invalid_published_at",
        ),
        (
            lambda p: p.update(published_at=123),
            "release_invalid_published_at",
        ),
        (
            lambda p: p.update(published_at="x" * 65),
            "release_invalid_published_at",
        ),
        (lambda p: p.update(body=123), "release_invalid_notes"),
        (lambda p: p.update(body=[]), "release_invalid_notes"),
        (lambda p: p.pop("assets"), "release_invalid_assets"),
        (lambda p: p.update(assets="none"), "release_invalid_assets"),
        (lambda p: p.update(assets=[None]), "release_invalid_assets"),
        (
            lambda p: p.update(
                assets=[
                    *p["assets"],
                    *[
                        {"name": f"extra_{i}.txt", "size": 1}
                        for i in range(RELEASE_MAX_ASSETS)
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
                size=RELEASE_MAX_PACKAGE_BYTES + 1
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    "https://", "http://"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    REPOSITORY, "other/repo"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    "/releases/download/v1.2.0/",
                    "/releases/download/v1.1.0/",
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(browser_download_url=None),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL + "?download=1"
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL + "#fragment"
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL + "\n"
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    "/releases/download/", "/releases/download/extra/"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    "/releases/download/", "/releases/Download/"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    "/v1.2.0/", "/V1.2.0/"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    PACKAGE_NAME,
                    "Ezaiot-zha-managed-quirks-v1.2.0.zip",
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"][0].update(
                browser_download_url=PACKAGE_URL.replace(
                    "https://github.com/", "https://github.com.evil/"
                )
            ),
            "release_invalid_asset",
        ),
        (
            lambda p: p["assets"].pop(0),
            "release_missing_asset",
        ),
        (
            lambda p: p.update(
                assets=[
                    {
                        "name": OLD_MANIFEST_NAME,
                        "size": 10,
                        "browser_download_url": "https://example.invalid",
                    }
                ]
            ),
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


def test_empty_and_long_release_body_are_handled() -> None:
    """Null/empty bodies normalize; overlong bodies truncate to the limit."""
    responses, package = _valid_responses()
    for body, expected in (
        (None, ""),
        ("", ""),
        ("x" * (RELEASE_MAX_NOTES_LENGTH + 20), "x" * RELEASE_MAX_NOTES_LENGTH),
    ):
        responses[API_URL] = _metadata_response(
            _release_payload(package_size=len(package), body=body)
        )
        session = FakeSession(responses)
        client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

        release = asyncio.run(client.async_fetch_latest())

        assert release.notes == expected


def test_missing_release_body_normalizes_to_empty() -> None:
    """A Release payload without a body field normalizes to empty notes."""
    responses, package = _valid_responses()
    payload = _release_payload(package_size=len(package))
    payload.pop("body")
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.notes == ""


def test_assets_list_at_limit_is_accepted() -> None:
    """The configured asset count is inclusive and unrelated items count."""
    responses, package = _valid_responses()
    payload = _release_payload(package_size=len(package))
    payload["assets"].extend(
        {"name": f"extra_{i}.txt", "size": 1}
        for i in range(RELEASE_MAX_ASSETS - 1)
    )
    responses[API_URL] = _metadata_response(payload)
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    release = asyncio.run(client.async_fetch_latest())

    assert release.version == VERSION


@pytest.mark.parametrize(
    ("response", "code"),
    (
        (FakeResponse(status=404), "release_download_failed"),
        (FakeResponse(status=500), "release_download_failed"),
        (aiohttp.ClientError("offline"), "release_download_failed"),
        (
            FakeResponse(enter_error=aiohttp.ClientError("timeout")),
            "release_download_failed",
        ),
        (
            FakeResponse(read_error=aiohttp.ClientError("reset")),
            "release_download_failed",
        ),
        (
            FakeResponse(
                body=b"x",
                content_length=RELEASE_MAX_PACKAGE_BYTES + 1,
            ),
            "release_response_too_large",
        ),
        (
            FakeResponse(body=b"x" * (RELEASE_MAX_PACKAGE_BYTES + 1)),
            "release_download_size_mismatch",
        ),
    ),
)
def test_download_failures_are_reported_safely(
    response: object, code: str
) -> None:
    """Package download failures keep actionable codes and one attempt."""
    responses, _package = _valid_responses()
    responses[PACKAGE_URL] = response
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match=code):
        asyncio.run(client.async_fetch_latest())

    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]


def test_content_length_mismatch_stops_before_stream() -> None:
    """A Content-Length differing from the asset size is rejected early."""
    responses, package = _valid_responses()
    response = FakeResponse(
        body=package,
        content_length=len(package) + 1,
    )
    responses[PACKAGE_URL] = response
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_download_size_mismatch"):
        asyncio.run(client.async_fetch_latest())

    assert response.content.iterated is False
    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]


def test_download_size_must_match_declared_asset_size() -> None:
    """Actual downloaded bytes must match the GitHub asset size exactly."""
    responses, package = _valid_responses()
    responses[PACKAGE_URL] = FakeResponse(body=package + b"x")
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="release_download_size_mismatch"):
        asyncio.run(client.async_fetch_latest())

    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]


def test_invalid_package_content_is_rejected_without_retry() -> None:
    """A parsed package failure happens once and never re-downloads."""
    responses, package = _valid_responses()
    bad_package = _package_bytes(
        catalog_payload=_catalog_payload(schema_version=2)
    )
    responses[API_URL] = _metadata_response(
        _release_payload(package_size=len(bad_package))
    )
    responses[PACKAGE_URL] = FakeResponse(
        body=bad_package,
        content_length=len(bad_package),
    )
    session = FakeSession(responses)
    client = client_module.GitHubQuirkReleaseClient(session, REPOSITORY)

    with pytest.raises(QuirkReleaseError, match="catalog_unsupported_version"):
        asyncio.run(client.async_fetch_latest())

    assert len(package) > 0
    assert [call[0] for call in session.calls] == [API_URL, PACKAGE_URL]
