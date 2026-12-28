"""Strict validation for independent Quirk Releases."""

from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime
from typing import Final, NoReturn

from .const import (
    MAX_QUIRK_FILE_BYTES,
    MAX_QUIRK_FILES,
    RELEASE_MANIFEST_NAME,
    RELEASE_MANIFEST_VERSION,
    RELEASE_MAX_MANIFEST_BYTES,
    RELEASE_MAX_NOTES_LENGTH,
    RELEASE_MAX_PACKAGE_BYTES,
    RELEASE_MAX_SUPPORTED_DEVICES,
    RELEASE_PACKAGE_PREFIX,
)
from .managed_quirks import (
    QuirkDeploymentError,
    QuirkPackage,
    validate_filename,
    validate_version,
)

_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")
_MAX_TIMESTAMP_LENGTH: Final = 64
_MAX_MANUFACTURER_LENGTH: Final = 64
_MAX_MODEL_LENGTH: Final = 128
_MANIFEST_KEYS: Final = frozenset(
    {
        "manifest_version",
        "version",
        "released_at",
        "notes",
        "files",
        "supported_devices",
    }
)
_FILE_KEYS: Final = frozenset({"name", "sha256", "size"})
_DEVICE_KEYS: Final = frozenset({"manufacturer", "model", "file"})


class QuirkReleaseError(ValueError):
    """A safe, machine-readable Quirk Release validation failure."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ReleaseFile:
    """One managed Python file declared by a Release manifest."""

    name: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class SupportedDevice:
    """A device signature supported by a managed Quirk file."""

    manufacturer: str
    model: str
    file: str


@dataclass(frozen=True, slots=True)
class ReleaseManifest:
    """Validated manifest describing one Quirk Release."""

    version: str
    released_at: str
    notes: str
    files: tuple[ReleaseFile, ...]
    supported_devices: tuple[SupportedDevice, ...]


@dataclass(frozen=True, slots=True)
class QuirkRelease:
    """A checked Release with its verified, deployable package."""

    version: str
    manifest: ReleaseManifest
    package: QuirkPackage

    @property
    def notes(self) -> str:
        """Return the manifest release notes."""
        return self.manifest.notes


def parse_version(value: object) -> tuple[int, int, int]:
    """Return a comparable strict semver tuple or raise a safe error."""
    try:
        validated = validate_version(value)
    except QuirkDeploymentError as exc:
        raise QuirkReleaseError("invalid_release_version") from exc
    major, minor, patch = (int(part) for part in validated.split("."))
    return major, minor, patch


def is_newer_version(candidate: str, installed: str | None) -> bool:
    """Return True when candidate is strictly newer than installed."""
    candidate_tuple = parse_version(candidate)
    if installed is None:
        return True
    return candidate_tuple > parse_version(installed)


def release_asset_names(version: str) -> tuple[str, str]:
    """Return the expected manifest and package asset names for a version."""
    parse_version(version)
    return RELEASE_MANIFEST_NAME, f"{RELEASE_PACKAGE_PREFIX}{version}.zip"


def _reject_json_constant(value: str) -> NoReturn:
    raise QuirkReleaseError("manifest_invalid_json")


def _strict_object_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise QuirkReleaseError("manifest_invalid_json")
        result[key] = value
    return result


def _loads_strict_json(text: str) -> object:
    try:
        return json.loads(
            text,
            object_pairs_hook=_strict_object_pairs,
            parse_constant=_reject_json_constant,
        )
    except json.JSONDecodeError as exc:
        raise QuirkReleaseError("manifest_invalid_json") from exc


def _manifest_version(value: object) -> str:
    try:
        return validate_version(value)
    except QuirkDeploymentError as exc:
        raise QuirkReleaseError("manifest_invalid_version") from exc


def _manifest_filename(value: object) -> str:
    try:
        return validate_filename(value)
    except QuirkDeploymentError as exc:
        raise QuirkReleaseError("manifest_invalid_filename") from exc


def _manifest_timestamp(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > _MAX_TIMESTAMP_LENGTH
    ):
        raise QuirkReleaseError("manifest_invalid_released_at")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise QuirkReleaseError("manifest_invalid_released_at") from exc
    if parsed.tzinfo is None:
        raise QuirkReleaseError("manifest_invalid_released_at")
    return value


def _manifest_files(value: object) -> tuple[ReleaseFile, ...]:
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= MAX_QUIRK_FILES
    ):
        raise QuirkReleaseError("manifest_invalid_files")
    files: list[ReleaseFile] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            raise QuirkReleaseError("manifest_invalid_file_entry")
        if set(raw) != _FILE_KEYS:
            raise QuirkReleaseError("manifest_unexpected_file_keys")
        name = _manifest_filename(raw["name"])
        if name in seen:
            raise QuirkReleaseError("manifest_duplicate_file")
        seen.add(name)
        sha256 = raw["sha256"]
        if not isinstance(sha256, str) or _SHA256_RE.fullmatch(sha256) is None:
            raise QuirkReleaseError("manifest_invalid_sha256")
        size = raw["size"]
        if (
            isinstance(size, bool)
            or not isinstance(size, int)
            or not 0 <= size <= MAX_QUIRK_FILE_BYTES
        ):
            raise QuirkReleaseError("manifest_invalid_size")
        files.append(ReleaseFile(name=name, sha256=sha256, size=size))
    files.sort(key=lambda item: item.name)
    return tuple(files)


def _manifest_supported_devices(
    value: object, file_names: set[str]
) -> tuple[SupportedDevice, ...]:
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= RELEASE_MAX_SUPPORTED_DEVICES
    ):
        raise QuirkReleaseError("manifest_invalid_supported_devices")
    devices: list[SupportedDevice] = []
    seen: set[tuple[str, str]] = set()
    for raw in value:
        if not isinstance(raw, dict):
            raise QuirkReleaseError("manifest_invalid_device_entry")
        if set(raw) != _DEVICE_KEYS:
            raise QuirkReleaseError("manifest_unexpected_device_keys")
        manufacturer = raw["manufacturer"]
        model = raw["model"]
        if (
            not isinstance(manufacturer, str)
            or not manufacturer.strip()
            or len(manufacturer) > _MAX_MANUFACTURER_LENGTH
        ):
            raise QuirkReleaseError("manifest_invalid_manufacturer")
        if (
            not isinstance(model, str)
            or not model.strip()
            or len(model) > _MAX_MODEL_LENGTH
        ):
            raise QuirkReleaseError("manifest_invalid_model")
        file_name = _manifest_filename(raw["file"])
        if file_name not in file_names:
            raise QuirkReleaseError("manifest_unknown_device_file")
        key = (manufacturer, model)
        if key in seen:
            raise QuirkReleaseError("manifest_duplicate_device")
        seen.add(key)
        devices.append(
            SupportedDevice(
                manufacturer=manufacturer,
                model=model,
                file=file_name,
            )
        )
    return tuple(devices)


def parse_release_manifest_payload(
    payload: object, *, expected_version: str | None = None
) -> ReleaseManifest:
    """Validate one decoded manifest with exact keys and value rules."""
    if not isinstance(payload, dict):
        raise QuirkReleaseError("manifest_not_object")
    if set(payload) != _MANIFEST_KEYS:
        raise QuirkReleaseError("manifest_unexpected_keys")
    manifest_version = payload["manifest_version"]
    if (
        isinstance(manifest_version, bool)
        or not isinstance(manifest_version, int)
        or manifest_version != RELEASE_MANIFEST_VERSION
    ):
        raise QuirkReleaseError("manifest_unsupported_version")
    version = _manifest_version(payload["version"])
    if expected_version is not None:
        expected_tuple = parse_version(expected_version)
        if expected_tuple != parse_version(version):
            raise QuirkReleaseError("manifest_version_mismatch")
    released_at = _manifest_timestamp(payload["released_at"])
    notes = payload["notes"]
    if (
        not isinstance(notes, str)
        or len(notes) > RELEASE_MAX_NOTES_LENGTH
    ):
        raise QuirkReleaseError("manifest_invalid_notes")
    files = _manifest_files(payload["files"])
    devices = _manifest_supported_devices(
        payload["supported_devices"], {item.name for item in files}
    )
    return ReleaseManifest(
        version=version,
        released_at=released_at,
        notes=notes,
        files=files,
        supported_devices=devices,
    )


def parse_release_manifest_bytes(
    data: object, *, expected_version: str | None = None
) -> ReleaseManifest:
    """Decode and validate manifest bytes with strict UTF-8 and JSON."""
    if not isinstance(data, (bytes, bytearray)):
        raise QuirkReleaseError("manifest_invalid_bytes")
    raw = bytes(data)
    if len(raw) > RELEASE_MAX_MANIFEST_BYTES:
        raise QuirkReleaseError("manifest_too_large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise QuirkReleaseError("manifest_invalid_utf8") from exc
    payload = _loads_strict_json(text)
    return parse_release_manifest_payload(
        payload, expected_version=expected_version
    )


def validate_release_package(
    package_bytes: object, manifest: ReleaseManifest
) -> QuirkPackage:
    """Verify a Release ZIP against its manifest and return deployable files."""
    if not isinstance(package_bytes, (bytes, bytearray)):
        raise QuirkReleaseError("package_invalid_zip")
    raw = bytes(package_bytes)
    if len(raw) == 0:
        raise QuirkReleaseError("package_invalid_zip")
    if len(raw) > RELEASE_MAX_PACKAGE_BYTES:
        raise QuirkReleaseError("package_too_large")

    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except (OSError, ValueError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise QuirkReleaseError("package_invalid_zip") from exc

    with archive:
        try:
            infos = archive.infolist()
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            raise QuirkReleaseError("package_invalid_zip") from exc
        if len(infos) > MAX_QUIRK_FILES:
            raise QuirkReleaseError("package_too_many_entries")
        entries: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            if info.is_dir():
                raise QuirkReleaseError("package_invalid_entry")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise QuirkReleaseError("package_invalid_entry")
            if info.flag_bits & 0x1:
                raise QuirkReleaseError("package_encrypted_entry")
            try:
                name = validate_filename(info.filename)
            except QuirkDeploymentError as exc:
                raise QuirkReleaseError("package_invalid_entry") from exc
            if name in entries:
                raise QuirkReleaseError("package_duplicate_entry")
            if info.file_size > MAX_QUIRK_FILE_BYTES:
                raise QuirkReleaseError("package_invalid_size")
            entries[name] = info

        expected_names = {item.name for item in manifest.files}
        if set(entries) != expected_names:
            raise QuirkReleaseError("package_files_mismatch")

        files: dict[str, str] = {}
        for item in manifest.files:
            info = entries[item.name]
            if info.file_size != item.size:
                raise QuirkReleaseError("package_invalid_size")
            try:
                content = archive.read(info)
            except (
                OSError,
                EOFError,
                RuntimeError,
                NotImplementedError,
                ValueError,
                zipfile.BadZipFile,
                zipfile.LargeZipFile,
                zlib.error,
            ) as exc:
                raise QuirkReleaseError("package_read_error") from exc
            if len(content) != item.size:
                raise QuirkReleaseError("package_invalid_size")
            if hashlib.sha256(content).hexdigest() != item.sha256:
                raise QuirkReleaseError("package_checksum_mismatch")
            try:
                files[item.name] = content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise QuirkReleaseError("package_invalid_utf8") from exc

    return QuirkPackage(version=manifest.version, files=files)
