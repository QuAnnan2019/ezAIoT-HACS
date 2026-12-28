"""GitHub Release client for independent ezAIoT Quirk packages."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Final

import aiohttp

from .const import (
    RELEASE_MAX_ASSETS,
    RELEASE_MAX_MANIFEST_BYTES,
    RELEASE_MAX_METADATA_BYTES,
    RELEASE_MAX_PACKAGE_BYTES,
    RELEASE_REQUEST_TIMEOUT_SECONDS,
)
from .quirk_release import (
    QuirkRelease,
    QuirkReleaseError,
    parse_release_manifest_bytes,
    parse_version,
    release_asset_names,
    validate_release_package,
)

GITHUB_API_ROOT: Final = "https://api.github.com"
GITHUB_DOWNLOAD_ROOT: Final = "https://github.com"
_RELEASE_TAG_RE: Final = re.compile(
    r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"
)
_REPOSITORY_PART_RE: Final = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GITHUB_JSON_ACCEPT: Final = "application/vnd.github+json"
_DOWNLOAD_ACCEPT: Final = "application/octet-stream"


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
        tag = self._extract_tag(payload)
        version = tag.removeprefix("v")
        parse_version(version)

        manifest_name, package_name = release_asset_names(version)
        manifest_asset, package_asset = self._select_assets(
            payload,
            tag=tag,
            manifest_name=manifest_name,
            package_name=package_name,
        )

        manifest_bytes = await self._async_get(
            manifest_asset.url,
            max_bytes=RELEASE_MAX_MANIFEST_BYTES,
            accept=_DOWNLOAD_ACCEPT,
            is_api=False,
        )
        if len(manifest_bytes) != manifest_asset.size:
            raise QuirkReleaseError("release_download_size_mismatch")
        manifest = parse_release_manifest_bytes(
            manifest_bytes, expected_version=version
        )

        package_bytes = await self._async_get(
            package_asset.url,
            max_bytes=RELEASE_MAX_PACKAGE_BYTES,
            accept=_DOWNLOAD_ACCEPT,
            is_api=False,
        )
        if len(package_bytes) != package_asset.size:
            raise QuirkReleaseError("release_download_size_mismatch")
        package = validate_release_package(package_bytes, manifest)
        return QuirkRelease(
            version=version,
            manifest=manifest,
            package=package,
        )

    @staticmethod
    def _parse_metadata(metadata: bytes) -> dict[str, Any]:
        try:
            payload = json.loads(metadata.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise QuirkReleaseError("release_invalid_metadata") from exc
        if not isinstance(payload, dict):
            raise QuirkReleaseError("release_invalid_metadata")
        return payload

    @staticmethod
    def _extract_tag(payload: dict[str, Any]) -> str:
        if payload.get("draft") is True or payload.get("prerelease") is True:
            raise QuirkReleaseError("release_invalid_metadata")
        tag = payload.get("tag_name")
        if not isinstance(tag, str) or _RELEASE_TAG_RE.fullmatch(tag) is None:
            raise QuirkReleaseError("release_invalid_version")
        return tag

    def _select_assets(
        self,
        payload: dict[str, Any],
        *,
        tag: str,
        manifest_name: str,
        package_name: str,
    ) -> tuple[ReleaseAsset, ReleaseAsset]:
        assets = payload.get("assets")
        if not isinstance(assets, list) or len(assets) > RELEASE_MAX_ASSETS:
            raise QuirkReleaseError("release_invalid_assets")

        wanted = {
            manifest_name: RELEASE_MAX_MANIFEST_BYTES,
            package_name: RELEASE_MAX_PACKAGE_BYTES,
        }
        selected: dict[str, ReleaseAsset] = {}
        for raw in assets:
            if not isinstance(raw, dict):
                raise QuirkReleaseError("release_invalid_assets")
            name = raw.get("name")
            if name not in wanted:
                continue
            if name in selected:
                raise QuirkReleaseError("release_invalid_assets")
            size = raw.get("size")
            if (
                isinstance(size, bool)
                or not isinstance(size, int)
                or not 0 < size <= wanted[name]
            ):
                raise QuirkReleaseError("release_invalid_asset")
            download_url = raw.get("browser_download_url")
            expected_url = (
                f"{GITHUB_DOWNLOAD_ROOT}/{self._repository}"
                f"/releases/download/{tag}/{name}"
            )
            if not isinstance(download_url, str) or download_url != expected_url:
                raise QuirkReleaseError("release_invalid_asset")
            selected[name] = ReleaseAsset(
                name=name,
                url=download_url,
                size=size,
            )

        manifest_asset = selected.get(manifest_name)
        package_asset = selected.get(package_name)
        if manifest_asset is None or package_asset is None:
            raise QuirkReleaseError("release_missing_asset")
        return manifest_asset, package_asset

    async def _async_get(
        self,
        url: str,
        *,
        max_bytes: int,
        accept: str,
        is_api: bool,
    ) -> bytes:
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
                if (
                    isinstance(length, int)
                    and not isinstance(length, bool)
                    and length > max_bytes
                ):
                    raise QuirkReleaseError("release_response_too_large")
                data = await response.read()
        except QuirkReleaseError:
            raise
        except Exception as exc:  # noqa: BLE001 - map transport faults safely
            raise QuirkReleaseError(
                "release_request_failed" if is_api else "release_download_failed"
            ) from exc
        if not isinstance(data, (bytes, bytearray)):
            raise QuirkReleaseError("release_invalid_response")
        if len(data) > max_bytes:
            raise QuirkReleaseError("release_response_too_large")
        return bytes(data)
