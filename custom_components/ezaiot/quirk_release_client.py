"""GitHub Release client for independent ezAIoT Quirk packages."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import urlsplit

import aiohttp

from .const import (
    RELEASE_MAX_ASSETS,
    RELEASE_MAX_METADATA_BYTES,
    RELEASE_MAX_PACKAGE_BYTES,
    RELEASE_REQUEST_TIMEOUT_SECONDS,
)
from .quirk_release import (
    QuirkRelease,
    QuirkReleaseError,
    loads_strict_json,
    normalize_release_notes,
    parse_version,
    release_asset_name,
    validate_release_package,
    validate_release_timestamp,
)

GITHUB_API_ROOT: Final = "https://api.github.com"
GITHUB_DOWNLOAD_ROOT: Final = "https://github.com"
_RELEASE_TAG_RE: Final = re.compile(
    r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"
)
_REPOSITORY_PART_RE: Final = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GITHUB_JSON_ACCEPT: Final = "application/vnd.github+json"
_DOWNLOAD_ACCEPT: Final = "application/octet-stream"
_STREAM_CHUNK_SIZE: Final = 64 * 1024


@dataclass(frozen=True, slots=True)
class ReleaseAsset:
    """A validated GitHub Release asset selected for download."""

    name: str
    url: str
    size: int


def validate_release_repository(repository: object) -> str:
    """Validate a configured GitHub owner/repository pair."""
    if not isinstance(repository, str):
        raise QuirkReleaseError("release_source_invalid")
    parts = repository.split("/")
    if len(parts) != 2:
        raise QuirkReleaseError("release_source_invalid")
    for part in parts:
        if (
            part in {".", ".."}
            or _REPOSITORY_PART_RE.fullmatch(part) is None
        ):
            raise QuirkReleaseError("release_source_invalid")
    return repository


class GitHubQuirkReleaseClient:
    """Fetch and verify the latest eligible Quirk Release from GitHub."""

    def __init__(self, session: Any, repository: str) -> None:
        """Create a client bound to an explicit GitHub repository."""
        self._session = session
        self._repository = validate_release_repository(repository)
        self._timeout = aiohttp.ClientTimeout(
            total=RELEASE_REQUEST_TIMEOUT_SECONDS
        )

    async def async_fetch_latest(self) -> QuirkRelease:
        """Return the latest fully validated Quirk Release."""
        url = f"{GITHUB_API_ROOT}/repos/{self._repository}/releases/latest"
        metadata = await self._async_get(
            url,
            max_bytes=RELEASE_MAX_METADATA_BYTES,
            accept=_GITHUB_JSON_ACCEPT,
            is_api=True,
        )
        payload = self._parse_metadata(metadata)
        tag, version, published_at, notes = self._extract_release_fields(
            payload
        )
        package_name = release_asset_name(version)
        package_asset = self._select_package_asset(
            payload,
            tag=tag,
            package_name=package_name,
        )
        package_bytes = await self._async_get(
            package_asset.url,
            max_bytes=RELEASE_MAX_PACKAGE_BYTES,
            accept=_DOWNLOAD_ACCEPT,
            is_api=False,
            expected_size=package_asset.size,
        )
        return validate_release_package(
            package_bytes,
            version=version,
            released_at=published_at,
            notes=notes,
        )

    @staticmethod
    def _parse_metadata(metadata: bytes) -> dict[str, Any]:
        try:
            text = metadata.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise QuirkReleaseError("release_invalid_metadata") from exc
        payload = loads_strict_json(
            text, error_code="release_invalid_metadata"
        )
        if not isinstance(payload, dict):
            raise QuirkReleaseError("release_invalid_metadata")
        return payload

    @staticmethod
    def _extract_release_fields(
        payload: dict[str, Any],
    ) -> tuple[str, str, str, str]:
        if payload.get("draft") is True or payload.get("prerelease") is True:
            raise QuirkReleaseError("release_invalid_metadata")
        tag = payload.get("tag_name")
        if not isinstance(tag, str) or _RELEASE_TAG_RE.fullmatch(tag) is None:
            raise QuirkReleaseError("release_invalid_version")
        version = tag.removeprefix("v")
        parse_version(version)
        published_at = validate_release_timestamp(payload.get("published_at"))
        notes = normalize_release_notes(payload.get("body"))
        return tag, version, published_at, notes

    def _select_package_asset(
        self,
        payload: dict[str, Any],
        *,
        tag: str,
        package_name: str,
    ) -> ReleaseAsset:
        assets = payload.get("assets")
        if not isinstance(assets, list) or len(assets) > RELEASE_MAX_ASSETS:
            raise QuirkReleaseError("release_invalid_assets")

        selected: ReleaseAsset | None = None
        for raw in assets:
            if not isinstance(raw, dict):
                raise QuirkReleaseError("release_invalid_assets")
            name = raw.get("name")
            if not isinstance(name, str):
                raise QuirkReleaseError("release_invalid_assets")
            if name != package_name:
                continue
            if selected is not None:
                raise QuirkReleaseError("release_invalid_assets")
            size = raw.get("size")
            if (
                isinstance(size, bool)
                or not isinstance(size, int)
                or not 0 < size <= RELEASE_MAX_PACKAGE_BYTES
            ):
                raise QuirkReleaseError("release_invalid_asset")
            download_url = raw.get("browser_download_url")
            if not self._matches_expected_asset_url(
                download_url,
                tag=tag,
                package_name=package_name,
            ):
                raise QuirkReleaseError("release_invalid_asset")
            selected = ReleaseAsset(
                name=name,
                url=download_url,
                size=size,
            )

        if selected is None:
            raise QuirkReleaseError("release_missing_asset")
        return selected

    def _matches_expected_asset_url(
        self,
        download_url: object,
        *,
        tag: str,
        package_name: str,
    ) -> bool:
        """Match GitHub's download URL while accepting owner/repo case folds."""
        if (
            not isinstance(download_url, str)
            or not download_url.startswith(f"{GITHUB_DOWNLOAD_ROOT}/")
            or "?" in download_url
            or "#" in download_url
            or any(character.isspace() for character in download_url)
        ):
            return False
        parsed = urlsplit(download_url)
        if parsed.scheme != "https" or parsed.netloc != "github.com":
            return False
        owner, repository = self._repository.split("/", 1)
        parts = parsed.path.split("/")
        return (
            len(parts) == 7
            and parts[0] == ""
            and parts[1].casefold() == owner.casefold()
            and parts[2].casefold() == repository.casefold()
            and parts[3] == "releases"
            and parts[4] == "download"
            and parts[5] == tag
            and parts[6] == package_name
        )

    async def _async_get(
        self,
        url: str,
        *,
        max_bytes: int,
        accept: str,
        is_api: bool,
        expected_size: int | None = None,
    ) -> bytes:
        chunks: list[bytes] = []
        total = 0
        try:
            async with self._session.get(
                url,
                headers={"Accept": accept},
                timeout=self._timeout,
            ) as response:
                status = getattr(response, "status", None)
                if status == 404:
                    raise QuirkReleaseError(
                        "release_not_found"
                        if is_api
                        else "release_download_failed"
                    )
                if status != 200:
                    raise QuirkReleaseError(
                        "release_request_failed"
                        if is_api
                        else "release_download_failed"
                    )
                length = getattr(response, "content_length", None)
                if isinstance(length, int) and not isinstance(length, bool):
                    if length > max_bytes:
                        raise QuirkReleaseError("release_response_too_large")
                    if expected_size is not None and length != expected_size:
                        raise QuirkReleaseError(
                            "release_download_size_mismatch"
                        )
                async for chunk in response.content.iter_chunked(
                    _STREAM_CHUNK_SIZE
                ):
                    if not isinstance(chunk, (bytes, bytearray)):
                        raise QuirkReleaseError("release_invalid_response")
                    raw_chunk = bytes(chunk)
                    total += len(raw_chunk)
                    if (
                        expected_size is not None
                        and total > expected_size
                        and expected_size <= max_bytes
                    ):
                        raise QuirkReleaseError(
                            "release_download_size_mismatch"
                        )
                    if total > max_bytes:
                        raise QuirkReleaseError("release_response_too_large")
                    if expected_size is not None and total > expected_size:
                        raise QuirkReleaseError(
                            "release_download_size_mismatch"
                        )
                    chunks.append(raw_chunk)
        except QuirkReleaseError:
            raise
        except Exception as exc:  # noqa: BLE001 - map transport faults safely
            raise QuirkReleaseError(
                "release_request_failed" if is_api else "release_download_failed"
            ) from exc
        if expected_size is not None and total != expected_size:
            raise QuirkReleaseError("release_download_size_mismatch")
        return b"".join(chunks)
