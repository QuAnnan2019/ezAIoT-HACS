"""Strict validation for independent Quirk Releases."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import stat
import struct
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime
from typing import Final, NoReturn

from .const import (
    MAX_QUIRK_FILE_BYTES,
    MAX_QUIRK_FILES,
    RELEASE_CATALOG_NAME,
    RELEASE_CATALOG_SCHEMA_VERSION,
    RELEASE_MAX_CATALOG_BYTES,
    RELEASE_MAX_DEVICE_SIGNATURES,
    RELEASE_MAX_NOTES_LENGTH,
    RELEASE_MAX_PACKAGE_BYTES,
    RELEASE_MAX_PACKAGE_ENTRIES,
    RELEASE_MAX_UNCOMPRESSED_BYTES,
    RELEASE_PACKAGE_PREFIX,
)
from .managed_quirks import (
    QuirkDeploymentError,
    QuirkPackage,
    validate_filename,
    validate_version,
)

_MAX_TIMESTAMP_LENGTH: Final = 64
_MAX_MANUFACTURER_LENGTH: Final = 64
_MAX_MODEL_LENGTH: Final = 128
_ZIP_READ_CHUNK_SIZE: Final = 64 * 1024
_CATALOG_KEYS: Final = frozenset({"schema_version", "quirks"})
_QUIRK_KEYS: Final = frozenset({"file", "manufacturer", "model"})
_ZIP_OPEN_ERRORS: Final = (
    OSError,
    EOFError,
    ValueError,
    OverflowError,
    struct.error,
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
)
_ZIP_READ_ERRORS: Final = (
    OSError,
    EOFError,
    RuntimeError,
    NotImplementedError,
    ValueError,
    struct.error,
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
    zlib.error,
)


class QuirkReleaseError(ValueError):
    """A safe, machine-readable Quirk Release validation failure."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ReleaseFile:
    """One managed Python file computed from a Release ZIP."""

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


def release_asset_name(version: str) -> str:
    """Return the expected package asset name for a version."""
    parse_version(version)
    return f"{RELEASE_PACKAGE_PREFIX}{version}.zip"


def validate_release_timestamp(value: object) -> str:
    """Validate a non-empty timezone-aware ISO 8601 release timestamp."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > _MAX_TIMESTAMP_LENGTH
    ):
        raise QuirkReleaseError("release_invalid_published_at")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise QuirkReleaseError("release_invalid_published_at") from exc
    if parsed.tzinfo is None:
        raise QuirkReleaseError("release_invalid_published_at")
    return value


def normalize_release_notes(value: object) -> str:
    """Validate GitHub Release body text and truncate it to the notes limit."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise QuirkReleaseError("release_invalid_notes")
    return value[:RELEASE_MAX_NOTES_LENGTH]


def loads_strict_json(text: str, *, error_code: str) -> object:
    """Decode strict JSON, rejecting duplicate keys and non-finite constants."""

    def _reject_constant(_value: str) -> NoReturn:
        raise QuirkReleaseError(error_code)

    def _strict_object_pairs(
        pairs: list[tuple[str, object]],
    ) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise QuirkReleaseError(error_code)
            result[key] = value
        return result

    try:
        return json.loads(
            text,
            object_pairs_hook=_strict_object_pairs,
            parse_constant=_reject_constant,
        )
    except QuirkReleaseError:
        raise
    except (json.JSONDecodeError, TypeError, ValueError, RecursionError) as exc:
        raise QuirkReleaseError(error_code) from exc


def _catalog_filename(value: object) -> str:
    try:
        return validate_filename(value)
    except QuirkDeploymentError as exc:
        raise QuirkReleaseError("catalog_invalid_filename") from exc


def _catalog_manufacturer(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > _MAX_MANUFACTURER_LENGTH
    ):
        raise QuirkReleaseError("catalog_invalid_manufacturer")
    return value


def _catalog_model(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > _MAX_MODEL_LENGTH
    ):
        raise QuirkReleaseError("catalog_invalid_model")
    return value


def parse_release_catalog_payload(
    payload: object,
) -> tuple[SupportedDevice, ...]:
    """Validate one decoded in-package catalog with exact keys and values."""
    if not isinstance(payload, dict):
        raise QuirkReleaseError("catalog_not_object")
    if set(payload) != _CATALOG_KEYS:
        raise QuirkReleaseError("catalog_unexpected_keys")
    schema_version = payload["schema_version"]
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != RELEASE_CATALOG_SCHEMA_VERSION
    ):
        raise QuirkReleaseError("catalog_unsupported_version")
    raw_quirks = payload["quirks"]
    if (
        not isinstance(raw_quirks, list)
        or not 1 <= len(raw_quirks) <= RELEASE_MAX_DEVICE_SIGNATURES
    ):
        raise QuirkReleaseError("catalog_invalid_quirks")

    devices: list[SupportedDevice] = []
    seen_file_names: dict[str, str] = {}
    seen_devices: set[tuple[str, str]] = set()
    for raw in raw_quirks:
        if not isinstance(raw, dict):
            raise QuirkReleaseError("catalog_invalid_quirk_entry")
        if set(raw) != _QUIRK_KEYS:
            raise QuirkReleaseError("catalog_unexpected_quirk_keys")
        file_name = _catalog_filename(raw["file"])
        folded_name = file_name.casefold()
        previous_name = seen_file_names.get(folded_name)
        if previous_name is not None and previous_name != file_name:
            raise QuirkReleaseError("catalog_duplicate_file")
        manufacturer = _catalog_manufacturer(raw["manufacturer"])
        model = _catalog_model(raw["model"])
        device_key = (manufacturer, model)
        if device_key in seen_devices:
            raise QuirkReleaseError("catalog_duplicate_device")
        seen_file_names[folded_name] = file_name
        seen_devices.add(device_key)
        devices.append(
            SupportedDevice(
                manufacturer=manufacturer,
                model=model,
                file=file_name,
            )
        )
    return tuple(devices)


def parse_release_catalog_bytes(data: object) -> tuple[SupportedDevice, ...]:
    """Decode and validate catalog bytes with strict UTF-8 and JSON."""
    if not isinstance(data, (bytes, bytearray)):
        raise QuirkReleaseError("catalog_invalid_bytes")
    raw = bytes(data)
    if len(raw) > RELEASE_MAX_CATALOG_BYTES:
        raise QuirkReleaseError("catalog_too_large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise QuirkReleaseError("catalog_invalid_utf8") from exc
    payload = loads_strict_json(text, error_code="catalog_invalid_json")
    return parse_release_catalog_payload(payload)


def _validate_zip_entries(
    infos: list[zipfile.ZipInfo],
) -> dict[str, zipfile.ZipInfo]:
    if len(infos) > RELEASE_MAX_PACKAGE_ENTRIES:
        raise QuirkReleaseError("package_too_many_entries")
    entries: dict[str, zipfile.ZipInfo] = {}
    seen_casefold: set[str] = set()
    total_size = 0
    for info in infos:
        if info.is_dir():
            raise QuirkReleaseError("package_invalid_entry")
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode) or stat.S_IFMT(mode) not in (
            0,
            stat.S_IFREG,
        ):
            raise QuirkReleaseError("package_invalid_entry")
        if info.flag_bits & 0x1:
            raise QuirkReleaseError("package_encrypted_entry")
        if info.compress_type not in (
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        ):
            raise QuirkReleaseError("package_unsupported_compression")
        name = info.filename
        if name != RELEASE_CATALOG_NAME:
            try:
                name = validate_filename(name)
            except QuirkDeploymentError as exc:
                raise QuirkReleaseError("package_invalid_entry") from exc
        folded_name = name.casefold()
        if folded_name in seen_casefold:
            raise QuirkReleaseError("package_duplicate_entry")
        seen_casefold.add(folded_name)
        if (
            isinstance(info.file_size, bool)
            or not isinstance(info.file_size, int)
            or info.file_size < 0
        ):
            raise QuirkReleaseError("package_invalid_size")
        if name == RELEASE_CATALOG_NAME:
            if info.file_size > RELEASE_MAX_CATALOG_BYTES:
                raise QuirkReleaseError("catalog_too_large")
        elif info.file_size > MAX_QUIRK_FILE_BYTES:
            raise QuirkReleaseError("package_invalid_size")
        total_size += info.file_size
        entries[name] = info
    if total_size > RELEASE_MAX_UNCOMPRESSED_BYTES:
        raise QuirkReleaseError("package_uncompressed_too_large")
    if RELEASE_CATALOG_NAME not in entries:
        raise QuirkReleaseError("package_missing_catalog")
    return entries


def _read_zip_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    max_bytes: int,
    remaining_total: int,
    size_code: str,
) -> bytes:
    """Read a member with a bounded probe size, then verify its declared size."""
    stream_limit = min(max_bytes, remaining_total)
    probe = copy.copy(info)
    # Never trust the central-directory size as the decompression bound. The
    # probe lets ZipExtFile read one byte past the allowed limit, which is
    # enough to reject an oversized stream while still bounded in memory.
    probe.file_size = stream_limit + 1
    chunks: list[bytes] = []
    length = 0
    try:
        with archive.open(probe) as stream:
            while True:
                chunk = stream.read(_ZIP_READ_CHUNK_SIZE)
                if not chunk:
                    break
                if not isinstance(chunk, (bytes, bytearray)):
                    raise QuirkReleaseError("package_read_error")
                raw_chunk = bytes(chunk)
                length += len(raw_chunk)
                if length > stream_limit:
                    if max_bytes <= remaining_total:
                        raise QuirkReleaseError(size_code)
                    raise QuirkReleaseError("package_uncompressed_too_large")
                chunks.append(raw_chunk)
    except QuirkReleaseError:
        raise
    except _ZIP_READ_ERRORS as exc:
        raise QuirkReleaseError("package_read_error") from exc
    if length != info.file_size:
        raise QuirkReleaseError("package_invalid_size")
    return b"".join(chunks)


def validate_release_package(
    package_bytes: object,
    *,
    version: str,
    released_at: str,
    notes: str,
) -> QuirkRelease:
    """Validate one Release ZIP and build its manifest and deployable package."""
    parse_version(version)
    validated_released_at = validate_release_timestamp(released_at)
    validated_notes = normalize_release_notes(notes)
    if not isinstance(package_bytes, (bytes, bytearray)):
        raise QuirkReleaseError("package_invalid_zip")
    raw = bytes(package_bytes)
    if len(raw) == 0:
        raise QuirkReleaseError("package_invalid_zip")
    if len(raw) > RELEASE_MAX_PACKAGE_BYTES:
        raise QuirkReleaseError("package_too_large")

    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except _ZIP_OPEN_ERRORS as exc:
        raise QuirkReleaseError("package_invalid_zip") from exc

    with archive:
        try:
            infos = archive.infolist()
        except _ZIP_OPEN_ERRORS as exc:
            raise QuirkReleaseError("package_invalid_zip") from exc
        entries = _validate_zip_entries(infos)
        catalog_info = entries[RELEASE_CATALOG_NAME]
        py_infos = {
            name: info
            for name, info in entries.items()
            if name != RELEASE_CATALOG_NAME
        }
        if not py_infos:
            raise QuirkReleaseError("package_missing_files")
        if len(py_infos) > MAX_QUIRK_FILES:
            raise QuirkReleaseError("package_too_many_entries")

        remaining_total = RELEASE_MAX_UNCOMPRESSED_BYTES
        catalog_raw = _read_zip_member(
            archive,
            catalog_info,
            max_bytes=RELEASE_MAX_CATALOG_BYTES,
            remaining_total=remaining_total,
            size_code="catalog_too_large",
        )
        remaining_total -= len(catalog_raw)
        devices = parse_release_catalog_bytes(catalog_raw)
        if {device.file for device in devices} != set(py_infos):
            raise QuirkReleaseError("catalog_files_mismatch")

        release_files: list[ReleaseFile] = []
        files: dict[str, str] = {}
        for name in sorted(py_infos):
            info = py_infos[name]
            content = _read_zip_member(
                archive,
                info,
                max_bytes=MAX_QUIRK_FILE_BYTES,
                remaining_total=remaining_total,
                size_code="package_invalid_size",
            )
            remaining_total -= len(content)
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise QuirkReleaseError("package_invalid_utf8") from exc
            release_files.append(
                ReleaseFile(
                    name=name,
                    sha256=hashlib.sha256(content).hexdigest(),
                    size=len(content),
                )
            )
            files[name] = text

    manifest = ReleaseManifest(
        version=version,
        released_at=validated_released_at,
        notes=validated_notes,
        files=tuple(release_files),
        supported_devices=devices,
    )
    package = QuirkPackage(version=version, files=files)
    return QuirkRelease(version=version, manifest=manifest, package=package)
