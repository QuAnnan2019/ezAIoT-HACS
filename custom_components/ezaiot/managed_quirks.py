"""Managed Quirk directory and atomic package deployment."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final
from uuid import uuid4

from .const import (
    BACKUP_DIRNAME,
    BACKUP_MANIFEST_FILENAME,
    MANAGED_QUIRK_DIRNAME,
    MANAGED_QUIRK_SUBDIRNAME,
    MANIFEST_FILENAME,
    MAX_QUIRK_FILE_BYTES,
    MAX_QUIRK_FILES,
)

MANIFEST_VERSION: Final = 1
_VERSION_RE: Final = re.compile(r"^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$")
_SAFE_FILENAME_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,58}\.py$")
_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")


class DirectoryStatus(StrEnum):
    """Filesystem states safe to expose to the panel."""

    READY = "ready"
    MISSING = "missing"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"


class QuirkDeploymentError(ValueError):
    """Raised when a Quirk package cannot be validated or deployed."""


@dataclass(frozen=True, slots=True)
class QuirkPackage:
    """A Quirk package proposed for deployment."""

    version: str
    files: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ManagedFile:
    """A file owned by the ezAIoT managed Quirk package."""

    name: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class ManagedManifest:
    """Ownership record for the managed Quirk package in the home directory."""

    version: str
    files: tuple[ManagedFile, ...]


def managed_directory_path(config_dir: Path) -> Path:
    """Return the managed Quirk directory path below the HA config directory."""
    return Path(config_dir) / MANAGED_QUIRK_DIRNAME / MANAGED_QUIRK_SUBDIRNAME


def directory_status(config_dir: Path) -> DirectoryStatus:
    """Inspect the managed directory without modifying it."""
    path = managed_directory_path(config_dir)
    try:
        if path.is_symlink():
            return DirectoryStatus.INVALID
        if path.exists():
            return DirectoryStatus.READY if path.is_dir() else DirectoryStatus.INVALID
    except OSError:
        return DirectoryStatus.UNAVAILABLE
    return DirectoryStatus.MISSING


def ensure_managed_directory(config_dir: Path) -> DirectoryStatus:
    """Create the managed directory if missing; never replace other objects."""
    path = managed_directory_path(config_dir)
    try:
        if path.is_symlink():
            return DirectoryStatus.INVALID
        if path.exists():
            return DirectoryStatus.READY if path.is_dir() else DirectoryStatus.INVALID
        path.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            return DirectoryStatus.INVALID
    except (FileExistsError, NotADirectoryError):
        return DirectoryStatus.INVALID
    except OSError:
        return DirectoryStatus.UNAVAILABLE
    return DirectoryStatus.READY


def validate_version(value: object) -> str:
    """Validate a strict three-part release version."""
    if not isinstance(value, str) or _VERSION_RE.fullmatch(value) is None:
        raise QuirkDeploymentError("invalid_quirk_version")
    return value


def validate_filename(value: object) -> str:
    """Validate a single safe top-level Python Quirk filename."""
    if (
        not isinstance(value, str)
        or _SAFE_FILENAME_RE.fullmatch(value) is None
        or Path(value).name != value
    ):
        raise QuirkDeploymentError("invalid_quirk_filename")
    return value


def _validate_version(value: object) -> str:
    return validate_version(value)


def _validate_filename(value: object) -> str:
    return validate_filename(value)


def _validate_package(
    package: QuirkPackage,
) -> tuple[ManagedManifest, dict[str, bytes]]:
    """Validate a package and prepare its manifest and encoded file contents."""
    if not isinstance(package, QuirkPackage):
        raise QuirkDeploymentError("invalid_quirk_package")
    version = _validate_version(package.version)
    files = package.files
    if not isinstance(files, Mapping) or not files:
        raise QuirkDeploymentError("empty_quirk_package")
    if len(files) > MAX_QUIRK_FILES:
        raise QuirkDeploymentError("too_many_quirk_files")

    manifest_files: list[ManagedFile] = []
    encoded: dict[str, bytes] = {}
    seen: set[str] = set()
    for raw_name in files:
        if not isinstance(raw_name, str):
            raise QuirkDeploymentError("invalid_quirk_filename")
    for raw_name in sorted(files):
        name = _validate_filename(raw_name)
        if name in seen:
            raise QuirkDeploymentError("duplicate_quirk_filename")
        seen.add(name)
        content = files[raw_name]
        if not isinstance(content, str):
            raise QuirkDeploymentError("invalid_quirk_content")
        data = content.encode("utf-8")
        if len(data) > MAX_QUIRK_FILE_BYTES:
            raise QuirkDeploymentError("quirk_file_too_large")
        manifest_files.append(
            ManagedFile(
                name=name,
                sha256=hashlib.sha256(data).hexdigest(),
                size=len(data),
            )
        )
        encoded[name] = data

    return ManagedManifest(version=version, files=tuple(manifest_files)), encoded


def _manifest_bytes(manifest: ManagedManifest) -> bytes:
    payload = {
        "manifest_version": MANIFEST_VERSION,
        "version": manifest.version,
        "files": [
            {"name": item.name, "sha256": item.sha256, "size": item.size}
            for item in manifest.files
        ],
    }
    return (
        json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def _parse_manifest_payload(payload: object) -> ManagedManifest:
    if not isinstance(payload, dict):
        raise QuirkDeploymentError("manifest_not_object")
    if set(payload) != {"manifest_version", "version", "files"}:
        raise QuirkDeploymentError("manifest_unexpected_keys")
    manifest_version = payload["manifest_version"]
    if (
        not isinstance(manifest_version, int)
        or isinstance(manifest_version, bool)
        or manifest_version != MANIFEST_VERSION
    ):
        raise QuirkDeploymentError("manifest_unsupported_version")
    version = _validate_version(payload["version"])

    raw_files = payload["files"]
    if (
        not isinstance(raw_files, list)
        or not raw_files
        or len(raw_files) > MAX_QUIRK_FILES
    ):
        raise QuirkDeploymentError("manifest_invalid_files")

    files: list[ManagedFile] = []
    seen: set[str] = set()
    for raw_item in raw_files:
        if not isinstance(raw_item, dict):
            raise QuirkDeploymentError("manifest_invalid_file_entry")
        if set(raw_item) != {"name", "sha256", "size"}:
            raise QuirkDeploymentError("manifest_unexpected_file_keys")
        name = _validate_filename(raw_item["name"])
        if name in seen:
            raise QuirkDeploymentError("manifest_duplicate_file")
        seen.add(name)
        sha256 = raw_item["sha256"]
        if not isinstance(sha256, str) or _SHA256_RE.fullmatch(sha256) is None:
            raise QuirkDeploymentError("manifest_invalid_sha256")
        size = raw_item["size"]
        if (
            isinstance(size, bool)
            or not isinstance(size, int)
            or not 0 <= size <= MAX_QUIRK_FILE_BYTES
        ):
            raise QuirkDeploymentError("manifest_invalid_size")
        files.append(ManagedFile(name=name, sha256=sha256, size=size))
    return ManagedManifest(version=version, files=tuple(files))


def _read_manifest_file(manifest_path: Path) -> ManagedManifest | None:
    """Read and parse the manifest; missing returns None, corruption raises."""
    if manifest_path.is_symlink() or (
        manifest_path.exists() and not manifest_path.is_file()
    ):
        raise QuirkDeploymentError("manifest_invalid_path")
    if not manifest_path.exists():
        return None
    try:
        raw = manifest_path.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise QuirkDeploymentError("manifest_unreadable") from exc
    return _parse_manifest_payload(payload)


def _verify_owned_files(
    managed_dir: Path, manifest: ManagedManifest
) -> bool:
    for item in manifest.files:
        path = managed_dir / item.name
        try:
            if path.is_symlink() or not path.is_file():
                return False
            data = path.read_bytes()
        except OSError:
            return False
        if len(data) != item.size:
            return False
        if hashlib.sha256(data).hexdigest() != item.sha256:
            return False
    return True


def read_manifest(config_dir: Path) -> ManagedManifest | None:
    """Return the installed managed package if it exists and passes checks."""
    managed_dir = managed_directory_path(config_dir)
    try:
        if managed_dir.is_symlink() or not managed_dir.is_dir():
            return None
        manifest = _read_manifest_file(managed_dir / MANIFEST_FILENAME)
    except (OSError, QuirkDeploymentError):
        return None
    if manifest is None or not _verify_owned_files(managed_dir, manifest):
        return None
    return manifest


def _atomic_write(path: Path, data: bytes) -> None:
    """Write bytes to a temporary sibling and replace the target atomically."""
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _backup_path(path: Path) -> bytes | None:
    if path.is_symlink():
        raise QuirkDeploymentError("invalid_managed_path")
    if not path.exists():
        return None
    if not path.is_file():
        raise QuirkDeploymentError("invalid_managed_path")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise QuirkDeploymentError("managed_file_unreadable") from exc


def _restore_paths(path: Path, original: bytes | None) -> None:
    if original is None:
        path.unlink(missing_ok=True)
        return
    _atomic_write(path, original)


def _capture_package_files(
    directory: Path, manifest: ManagedManifest, *, error_code: str
) -> dict[str, bytes]:
    """Read and verify every file owned by a manifest."""
    captured: dict[str, bytes] = {}
    for item in manifest.files:
        path = directory / item.name
        try:
            if path.is_symlink() or not path.is_file():
                raise QuirkDeploymentError(error_code)
            data = path.read_bytes()
        except OSError as exc:
            raise QuirkDeploymentError(error_code) from exc
        if len(data) != item.size:
            raise QuirkDeploymentError(error_code)
        if hashlib.sha256(data).hexdigest() != item.sha256:
            raise QuirkDeploymentError(error_code)
        captured[item.name] = data
    return captured


def _write_backup_dir(
    managed_dir: Path,
    manifest: ManagedManifest,
    files: Mapping[str, bytes],
) -> None:
    """Atomically replace the single retained previous managed package."""
    backup_root = managed_dir / BACKUP_DIRNAME
    if backup_root.is_symlink() or (
        backup_root.exists() and not backup_root.is_dir()
    ):
        raise QuirkDeploymentError("invalid_backup_path")

    staging = Path(
        tempfile.mkdtemp(
            prefix=f"{BACKUP_DIRNAME}.tmp-", dir=str(managed_dir)
        )
    )
    retired: Path | None = None
    try:
        for item in manifest.files:
            data = files.get(item.name)
            if (
                data is None
                or len(data) != item.size
                or hashlib.sha256(data).hexdigest() != item.sha256
            ):
                raise QuirkDeploymentError("quirk_backup_failed")
            (staging / item.name).write_bytes(data)
        (staging / BACKUP_MANIFEST_FILENAME).write_bytes(
            _manifest_bytes(manifest)
        )

        if backup_root.exists():
            retired = managed_dir / f"{BACKUP_DIRNAME}.old-{uuid4().hex}"
            os.replace(backup_root, retired)
        try:
            os.replace(staging, backup_root)
        except Exception:
            if retired is not None and retired.exists():
                try:
                    os.replace(retired, backup_root)
                except OSError:
                    pass
            raise
        staging = None  # type: ignore[assignment]
        if retired is not None:
            shutil.rmtree(retired, ignore_errors=True)
            retired = None
    except QuirkDeploymentError:
        raise
    except OSError as exc:
        raise QuirkDeploymentError("quirk_backup_failed") from exc
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def _read_backup_package(
    managed_dir: Path,
) -> tuple[ManagedManifest, dict[str, bytes]]:
    """Return the verified backup manifest and file contents."""
    backup_root = managed_dir / BACKUP_DIRNAME
    if backup_root.is_symlink() or (
        backup_root.exists() and not backup_root.is_dir()
    ):
        raise QuirkDeploymentError("invalid_backup_path")
    if not backup_root.exists():
        raise QuirkDeploymentError("backup_unavailable")
    try:
        manifest = _read_manifest_file(
            backup_root / BACKUP_MANIFEST_FILENAME
        )
    except QuirkDeploymentError as exc:
        raise QuirkDeploymentError("backup_corrupt") from exc
    if manifest is None:
        raise QuirkDeploymentError("backup_unavailable")
    files = _capture_package_files(
        backup_root, manifest, error_code="backup_corrupt"
    )
    return manifest, files


def read_backup_manifest(config_dir: Path) -> ManagedManifest | None:
    """Return the verified backup manifest, or None when unavailable."""
    managed_dir = managed_directory_path(config_dir)
    try:
        if managed_dir.is_symlink() or not managed_dir.is_dir():
            return None
        manifest, _files = _read_backup_package(managed_dir)
    except (OSError, QuirkDeploymentError):
        return None
    return manifest


def deploy_package(config_dir: Path, package: QuirkPackage) -> ManagedManifest:
    """Deploy a validated package into the managed directory atomically.

    Only files owned by the previous managed manifest may be replaced. Files
    that are not listed in the manifest are left untouched, and a collision
    with a new package filename is refused. On any failure the previous
    managed files and manifest are restored.
    """
    new_manifest, encoded = _validate_package(package)
    status = ensure_managed_directory(config_dir)
    if status is not DirectoryStatus.READY:
        raise QuirkDeploymentError(f"managed_directory_{status.value}")

    managed_dir = managed_directory_path(config_dir)
    manifest_path = managed_dir / MANIFEST_FILENAME
    old_manifest = _read_manifest_file(manifest_path)

    old_owned = (
        {item.name for item in old_manifest.files} if old_manifest else set()
    )
    old_files: dict[str, bytes] = {}
    if old_manifest is not None:
        old_files = _capture_package_files(
            managed_dir,
            old_manifest,
            error_code="previous_package_corrupt",
        )
    new_names = set(encoded)

    for name in sorted(new_names):
        target = managed_dir / name
        if target.is_symlink() or target.is_dir():
            raise QuirkDeploymentError("invalid_managed_path")
        if target.exists() and name not in old_owned:
            raise QuirkDeploymentError("unmanaged_file_conflict")

    touched_paths: list[Path] = [manifest_path]
    touched_paths.extend(managed_dir / name for name in sorted(new_names))
    touched_paths.extend(
        managed_dir / name for name in sorted(old_owned - new_names)
    )

    backups: dict[Path, bytes | None] = {}
    for path in touched_paths:
        backups[path] = _backup_path(path)

    try:
        for item in new_manifest.files:
            _atomic_write(managed_dir / item.name, encoded[item.name])
        for name in sorted(old_owned - new_names):
            (managed_dir / name).unlink(missing_ok=True)
        _atomic_write(manifest_path, _manifest_bytes(new_manifest))
    except Exception as exc:
        try:
            for path, original in backups.items():
                _restore_paths(path, original)
        except Exception as rollback_exc:
            raise QuirkDeploymentError(
                "quirk_deployment_rollback_failed"
            ) from rollback_exc
        raise QuirkDeploymentError("quirk_deployment_failed") from exc

    if old_manifest is not None:
        try:
            _write_backup_dir(managed_dir, old_manifest, old_files)
        except Exception as exc:
            try:
                for path, original in backups.items():
                    _restore_paths(path, original)
            except Exception as rollback_exc:
                raise QuirkDeploymentError(
                    "quirk_deployment_rollback_failed"
                ) from rollback_exc
            if isinstance(exc, QuirkDeploymentError) and str(exc) in {
                "invalid_backup_path",
                "quirk_backup_failed",
            }:
                raise
            raise QuirkDeploymentError("quirk_backup_failed") from exc

    return new_manifest


def rollback_package(config_dir: Path) -> ManagedManifest:
    """Restore the previous managed package from the retained backup.

    This is an internal recovery primitive. It is not exposed through the
    panel or WebSocket API.
    """
    status = directory_status(config_dir)
    if status is not DirectoryStatus.READY:
        raise QuirkDeploymentError(f"managed_directory_{status.value}")
    managed_dir = managed_directory_path(config_dir)
    manifest_path = managed_dir / MANIFEST_FILENAME
    current_manifest = _read_manifest_file(manifest_path)
    if current_manifest is None:
        raise QuirkDeploymentError("current_package_missing")
    current_files = _capture_package_files(
        managed_dir, current_manifest, error_code="current_package_corrupt"
    )
    backup_manifest, backup_files = _read_backup_package(managed_dir)

    old_owned = set(current_files)
    target_names = {item.name for item in backup_manifest.files}
    for name in sorted(target_names):
        target = managed_dir / name
        if target.is_symlink() or target.is_dir():
            raise QuirkDeploymentError("invalid_managed_path")
        if target.exists() and name not in old_owned:
            raise QuirkDeploymentError("unmanaged_file_conflict")

    touched_paths: list[Path] = [manifest_path]
    touched_paths.extend(
        managed_dir / name for name in sorted(old_owned | target_names)
    )
    backups: dict[Path, bytes | None] = {}
    for path in touched_paths:
        backups[path] = _backup_path(path)

    try:
        for item in backup_manifest.files:
            _atomic_write(managed_dir / item.name, backup_files[item.name])
        for name in sorted(old_owned - target_names):
            (managed_dir / name).unlink(missing_ok=True)
        _atomic_write(manifest_path, _manifest_bytes(backup_manifest))
    except Exception as exc:
        try:
            for path, original in backups.items():
                _restore_paths(path, original)
        except Exception as rollback_exc:
            raise QuirkDeploymentError(
                "quirk_rollback_rollback_failed"
            ) from rollback_exc
        raise QuirkDeploymentError("quirk_rollback_failed") from exc

    try:
        _write_backup_dir(managed_dir, current_manifest, current_files)
    except Exception as exc:
        try:
            for path, original in backups.items():
                _restore_paths(path, original)
        except Exception as rollback_exc:
            raise QuirkDeploymentError(
                "quirk_rollback_rollback_failed"
            ) from rollback_exc
        if isinstance(exc, QuirkDeploymentError) and str(exc) in {
            "invalid_backup_path",
            "quirk_backup_failed",
        }:
            raise
        raise QuirkDeploymentError("quirk_backup_failed") from exc

    return backup_manifest
