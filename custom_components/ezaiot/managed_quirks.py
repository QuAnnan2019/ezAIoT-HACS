"""Managed Quirk directory and atomic package deployment."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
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
_DEPLOY_JOURNAL_DIRNAME: Final = ".ezaiot-deploy"
_DEPLOY_JOURNAL_TMP_PREFIX: Final = f"{_DEPLOY_JOURNAL_DIRNAME}.tmp-"
_DEPLOY_JOURNAL_DONE_PREFIX: Final = f"{_DEPLOY_JOURNAL_DIRNAME}.done-"
_DEPLOY_JOURNAL_STATE_FILENAME: Final = "state.json"
_DEPLOY_JOURNAL_PREVIOUS_MANIFEST: Final = "previous-manifest.json"
_DEPLOY_JOURNAL_PREVIOUS_DIRNAME: Final = "previous"
_DEPLOY_JOURNAL_TARGET_MANIFEST: Final = "target-manifest.json"
_DEPLOY_JOURNAL_VERSION: Final = 1
_VERSION_RE: Final = re.compile(r"^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$")
_SAFE_FILENAME_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,58}\.py$")
_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")
_STATE_LOCK = threading.RLock()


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
        folded_name = name.casefold()
        if folded_name in seen:
            raise QuirkDeploymentError("duplicate_quirk_filename")
        seen.add(folded_name)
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
        folded_name = name.casefold()
        if folded_name in seen:
            raise QuirkDeploymentError("manifest_duplicate_file")
        seen.add(folded_name)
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
    """Return the installed package, recovering an interrupted deployment."""
    managed_dir = managed_directory_path(config_dir)
    try:
        if managed_dir.is_symlink() or not managed_dir.is_dir():
            return None
        with _STATE_LOCK:
            _recover_deployment(managed_dir)
            manifest = _read_manifest_file(managed_dir / MANIFEST_FILENAME)
            if manifest is None or not _verify_owned_files(
                managed_dir, manifest
            ):
                return None
    except (OSError, QuirkDeploymentError):
        return None
    return manifest


def _fsync_directory(directory: Path) -> None:
    """Persist directory entries after a rename or unlink where supported."""
    if os.name == "nt":
        return
    unsupported = {
        errno.EBADF,
        errno.EINVAL,
        errno.EACCES,
        getattr(errno, "ENOTSUP", errno.EINVAL),
    }
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        fd = os.open(directory, flags)
    except OSError as exc:
        if exc.errno in unsupported:
            return
        raise
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in unsupported:
            raise
    finally:
        os.close(fd)


def _write_durable(path: Path, data: bytes) -> None:
    """Write a new file and flush it to the storage device."""
    with path.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _unlink_durable(path: Path) -> None:
    """Remove a file and persist the removal where supported."""
    path.unlink(missing_ok=True)
    _fsync_directory(path.parent)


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
        _fsync_directory(path.parent)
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
        _unlink_durable(path)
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
            _write_durable(staging / item.name, data)
        _write_durable(
            staging / BACKUP_MANIFEST_FILENAME,
            _manifest_bytes(manifest)
        )
        _fsync_directory(staging)

        if backup_root.exists():
            retired = managed_dir / f"{BACKUP_DIRNAME}.old-{uuid4().hex}"
            os.replace(backup_root, retired)
        try:
            os.replace(staging, backup_root)
            _fsync_directory(managed_dir)
        except Exception as exc:
            if retired is not None and retired.exists():
                restored = _restore_retired_backup(
                    managed_dir, backup_root, retired
                )
                if not restored:
                    raise QuirkDeploymentError(
                        "quirk_backup_recovery_failed"
                    ) from exc
            elif backup_root.exists():
                try:
                    shutil.rmtree(backup_root)
                except OSError as cleanup_exc:
                    raise QuirkDeploymentError(
                        "quirk_backup_recovery_failed"
                    ) from cleanup_exc
            raise
        staging = None  # type: ignore[assignment]
        try:
            _cleanup_backup_leftovers(managed_dir)
        except Exception:
            # Retired copies are no longer the canonical backup.
            pass
    except QuirkDeploymentError:
        raise
    except OSError as exc:
        raise QuirkDeploymentError("quirk_backup_failed") from exc
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def _restore_retired_backup(
    managed_dir: Path, backup_root: Path, retired: Path
) -> bool:
    """Restore a retired backup even when a replacement directory exists."""
    try:
        _read_backup_from_directory(retired)
    except QuirkDeploymentError:
        return False
    displaced: Path | None = None
    try:
        if backup_root.exists():
            displaced = managed_dir / f"{BACKUP_DIRNAME}.failed-{uuid4().hex}"
            os.replace(backup_root, displaced)
        os.replace(retired, backup_root)
    except OSError:
        # Keep whichever complete backup is still reachable. If moving the
        # old one failed after displacing the new one, put the new one back.
        if (
            displaced is not None
            and displaced.exists()
            and not backup_root.exists()
        ):
            try:
                os.replace(displaced, backup_root)
            except OSError:
                pass
        return False
    if displaced is not None and displaced.exists():
        try:
            shutil.rmtree(displaced, ignore_errors=True)
        except OSError:
            pass
    try:
        _fsync_directory(managed_dir)
    except OSError:
        # The old backup is at its canonical path. The caller reports the
        # rotation failure, while the next read can still use this backup.
        pass
    return True


def _backup_root_is_verified(managed_dir: Path) -> bool:
    """Return whether the canonical backup is a complete verified package."""
    try:
        _read_backup_package(managed_dir)
    except QuirkDeploymentError:
        return False
    return True


def _cleanup_backup_leftovers(managed_dir: Path) -> None:
    """Remove backup staging and, when safe, retired or displaced copies."""
    canonical_ready = _backup_root_is_verified(managed_dir)
    prefixes = (
        f"{BACKUP_DIRNAME}.tmp-",
        f"{BACKUP_DIRNAME}.old-",
        f"{BACKUP_DIRNAME}.failed-",
    )
    removed = False
    for entry in managed_dir.iterdir():
        if not entry.name.startswith(prefixes):
            continue
        if entry.is_symlink() or not entry.is_dir():
            continue
        if not canonical_ready:
            if not entry.name.startswith(f"{BACKUP_DIRNAME}.tmp-"):
                continue
            try:
                _read_backup_from_directory(entry)
            except QuirkDeploymentError:
                pass
            else:
                continue
        shutil.rmtree(entry, ignore_errors=True)
        removed = True
    if removed:
        _fsync_directory(managed_dir)


def _cleanup_backup_leftovers_safely(managed_dir: Path) -> None:
    """Best-effort cleanup after the active and backup packages commit."""
    try:
        _cleanup_backup_leftovers(managed_dir)
    except Exception:
        # Retired directories are outside the canonical backup path. Cleanup
        # failure must not undo a committed active package or backup.
        pass


def _find_retired_backup(
    managed_dir: Path,
    *,
    manifest: ManagedManifest | None = None,
    files: Mapping[str, bytes] | None = None,
) -> Path | None:
    """Return the exact verified retired directory matching a package."""
    for entry in sorted(managed_dir.iterdir(), key=lambda item: item.name):
        if (
            not entry.name.startswith(f"{BACKUP_DIRNAME}.old-")
            or entry.is_symlink()
            or not entry.is_dir()
        ):
            continue
        try:
            retired_manifest, retired_files = _read_backup_from_directory(
                entry
            )
        except QuirkDeploymentError:
            continue
        if manifest is not None and (
            retired_manifest != manifest or retired_files != files
        ):
            continue
        return entry
    return None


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


def _read_backup_from_directory(
    directory: Path,
) -> tuple[ManagedManifest, dict[str, bytes]]:
    """Verify a retired backup directory without changing its name."""
    if directory.is_symlink() or not directory.is_dir():
        raise QuirkDeploymentError("backup_corrupt")
    try:
        manifest = _read_manifest_file(directory / BACKUP_MANIFEST_FILENAME)
    except QuirkDeploymentError as exc:
        raise QuirkDeploymentError("backup_corrupt") from exc
    if manifest is None:
        raise QuirkDeploymentError("backup_corrupt")
    files = _capture_package_files(
        directory, manifest, error_code="backup_corrupt"
    )
    return manifest, files


def read_backup_manifest(config_dir: Path) -> ManagedManifest | None:
    """Return the verified backup manifest, or None when unavailable."""
    managed_dir = managed_directory_path(config_dir)
    try:
        if managed_dir.is_symlink() or not managed_dir.is_dir():
            return None
        with _STATE_LOCK:
            manifest, _files = _read_backup_package(managed_dir)
    except (OSError, QuirkDeploymentError):
        return None
    return manifest


@dataclass(frozen=True, slots=True)
class _DeploymentJournal:
    """Durable undo data for an active deployment transaction."""

    previous_manifest: ManagedManifest | None
    previous_manifest_bytes: bytes | None
    previous_files: Mapping[str, bytes]
    target_manifest: ManagedManifest
    target_manifest_bytes: bytes


def _read_journal_entry(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise QuirkDeploymentError("deployment_recovery_failed")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise QuirkDeploymentError("deployment_recovery_failed") from exc


def _parse_journal_manifest(raw: bytes) -> ManagedManifest:
    try:
        payload = json.loads(raw.decode("utf-8"))
        return _parse_manifest_payload(payload)
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        QuirkDeploymentError,
    ) as exc:
        raise QuirkDeploymentError("deployment_recovery_failed") from exc


def _parse_journal_state(raw: bytes) -> bool:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise QuirkDeploymentError("deployment_recovery_failed") from exc
    if not isinstance(payload, dict) or set(payload) != {
        "journal_version",
        "has_previous",
    }:
        raise QuirkDeploymentError("deployment_recovery_failed")
    version = payload["journal_version"]
    has_previous = payload["has_previous"]
    if (
        isinstance(version, bool)
        or version != _DEPLOY_JOURNAL_VERSION
        or not isinstance(has_previous, bool)
    ):
        raise QuirkDeploymentError("deployment_recovery_failed")
    return has_previous


def _capture_journal_files(
    directory: Path, manifest: ManagedManifest
) -> dict[str, bytes]:
    if directory.is_symlink() or not directory.is_dir():
        raise QuirkDeploymentError("deployment_recovery_failed")
    expected = {item.name for item in manifest.files}
    try:
        entries = {entry.name for entry in directory.iterdir()}
    except OSError as exc:
        raise QuirkDeploymentError("deployment_recovery_failed") from exc
    if entries != expected:
        raise QuirkDeploymentError("deployment_recovery_failed")
    captured: dict[str, bytes] = {}
    for item in manifest.files:
        path = directory / item.name
        data = _read_journal_entry(path)
        if len(data) != item.size:
            raise QuirkDeploymentError("deployment_recovery_failed")
        if hashlib.sha256(data).hexdigest() != item.sha256:
            raise QuirkDeploymentError("deployment_recovery_failed")
        captured[item.name] = data
    return captured


def _load_deployment_journal(
    managed_dir: Path,
) -> _DeploymentJournal | None:
    journal_dir = managed_dir / _DEPLOY_JOURNAL_DIRNAME
    if journal_dir.is_symlink() or (
        journal_dir.exists() and not journal_dir.is_dir()
    ):
        raise QuirkDeploymentError("deployment_recovery_failed")
    if not journal_dir.exists():
        return None

    state = _parse_journal_state(
        _read_journal_entry(journal_dir / _DEPLOY_JOURNAL_STATE_FILENAME)
    )
    target_bytes = _read_journal_entry(
        journal_dir / _DEPLOY_JOURNAL_TARGET_MANIFEST
    )
    target_manifest = _parse_journal_manifest(target_bytes)
    if target_bytes != _manifest_bytes(target_manifest):
        raise QuirkDeploymentError("deployment_recovery_failed")

    previous_manifest_path = (
        journal_dir / _DEPLOY_JOURNAL_PREVIOUS_MANIFEST
    )
    previous_dir = journal_dir / _DEPLOY_JOURNAL_PREVIOUS_DIRNAME
    if not state:
        if (
            previous_manifest_path.is_symlink()
            or previous_manifest_path.exists()
            or previous_dir.is_symlink()
            or previous_dir.exists()
        ):
            raise QuirkDeploymentError("deployment_recovery_failed")
        return _DeploymentJournal(
            previous_manifest=None,
            previous_manifest_bytes=None,
            previous_files={},
            target_manifest=target_manifest,
            target_manifest_bytes=target_bytes,
        )

    previous_bytes = _read_journal_entry(previous_manifest_path)
    previous_manifest = _parse_journal_manifest(previous_bytes)
    previous_files = _capture_journal_files(
        previous_dir, previous_manifest
    )
    return _DeploymentJournal(
        previous_manifest=previous_manifest,
        previous_manifest_bytes=previous_bytes,
        previous_files=previous_files,
        target_manifest=target_manifest,
        target_manifest_bytes=target_bytes,
    )


def _publish_deployment_journal(
    managed_dir: Path,
    previous_manifest: ManagedManifest | None,
    previous_manifest_bytes: bytes | None,
    previous_files: Mapping[str, bytes],
    target_manifest: ManagedManifest,
    *,
    error_code: str,
) -> None:
    """Atomically publish undo data before any active file is changed."""
    journal_dir = managed_dir / _DEPLOY_JOURNAL_DIRNAME
    if journal_dir.is_symlink() or journal_dir.exists():
        raise QuirkDeploymentError("deployment_recovery_failed")
    state_bytes = (
        json.dumps(
            {
                "journal_version": _DEPLOY_JOURNAL_VERSION,
                "has_previous": previous_manifest is not None,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    try:
        staging = Path(
            tempfile.mkdtemp(
                prefix=_DEPLOY_JOURNAL_TMP_PREFIX, dir=str(managed_dir)
            )
        )
    except OSError as exc:
        raise QuirkDeploymentError(error_code) from exc
    try:
        _write_durable(
            staging / _DEPLOY_JOURNAL_STATE_FILENAME, state_bytes
        )
        _write_durable(
            staging / _DEPLOY_JOURNAL_TARGET_MANIFEST,
            _manifest_bytes(target_manifest),
        )
        if previous_manifest is not None:
            if previous_manifest_bytes is None:
                raise QuirkDeploymentError(error_code)
            _write_durable(
                staging / _DEPLOY_JOURNAL_PREVIOUS_MANIFEST,
                previous_manifest_bytes,
            )
            previous_dir = staging / _DEPLOY_JOURNAL_PREVIOUS_DIRNAME
            previous_dir.mkdir()
            for item in previous_manifest.files:
                data = previous_files.get(item.name)
                if (
                    data is None
                    or len(data) != item.size
                    or hashlib.sha256(data).hexdigest() != item.sha256
                ):
                    raise QuirkDeploymentError(error_code)
                _write_durable(previous_dir / item.name, data)
            _fsync_directory(previous_dir)
        _fsync_directory(staging)
        os.replace(staging, journal_dir)
        staging = None  # type: ignore[assignment]
        _fsync_directory(managed_dir)
    except QuirkDeploymentError:
        raise
    except OSError as exc:
        raise QuirkDeploymentError(error_code) from exc
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def _finalize_deployment_journal(managed_dir: Path) -> None:
    """Retire the journal atomically so cleanup cannot half-delete it."""
    journal_dir = managed_dir / _DEPLOY_JOURNAL_DIRNAME
    if not journal_dir.exists() and not journal_dir.is_symlink():
        return
    done = managed_dir / f"{_DEPLOY_JOURNAL_DONE_PREFIX}{uuid4().hex}"
    os.replace(journal_dir, done)
    _fsync_directory(managed_dir)
    if not done.is_symlink() and done.is_dir():
        shutil.rmtree(done, ignore_errors=True)
        _fsync_directory(managed_dir)


def _cleanup_transaction_leftovers(managed_dir: Path) -> None:
    prefixes = (
        _DEPLOY_JOURNAL_TMP_PREFIX,
        _DEPLOY_JOURNAL_DONE_PREFIX,
    )
    removed = False
    for entry in managed_dir.iterdir():
        if not entry.name.startswith(prefixes):
            continue
        if entry.is_symlink() or not entry.is_dir():
            continue
        shutil.rmtree(entry, ignore_errors=True)
        removed = True
    if removed:
        _fsync_directory(managed_dir)


def _matches_target_file(path: Path, item: ManagedFile) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return (
        len(data) == item.size
        and hashlib.sha256(data).hexdigest() == item.sha256
    )


def _active_matches_target(
    managed_dir: Path,
    target_manifest: ManagedManifest,
    target_manifest_bytes: bytes,
) -> bool:
    manifest_path = managed_dir / MANIFEST_FILENAME
    try:
        if manifest_path.is_symlink() or not manifest_path.is_file():
            return False
        raw = manifest_path.read_bytes()
    except OSError:
        return False
    if raw != target_manifest_bytes:
        return False
    return _verify_owned_files(managed_dir, target_manifest)


def _rollback_active_from_journal(
    managed_dir: Path, journal: _DeploymentJournal
) -> None:
    """Restore the pre-transaction package from a published undo journal."""
    manifest_path = managed_dir / MANIFEST_FILENAME
    previous = journal.previous_manifest
    previous_names = (
        {item.name for item in previous.files} if previous is not None else set()
    )
    if previous is not None:
        previous_bytes = journal.previous_manifest_bytes
        if previous_bytes is None:
            raise QuirkDeploymentError("deployment_recovery_failed")
        for item in previous.files:
            data = journal.previous_files.get(item.name)
            if data is None:
                raise QuirkDeploymentError("deployment_recovery_failed")
            _atomic_write(managed_dir / item.name, data)
        _atomic_write(manifest_path, previous_bytes)
    else:
        try:
            raw = (
                manifest_path.read_bytes()
                if manifest_path.is_file() and not manifest_path.is_symlink()
                else None
            )
        except OSError:
            raw = None
        if raw == journal.target_manifest_bytes:
            _unlink_durable(manifest_path)

    for item in journal.target_manifest.files:
        if item.name in previous_names:
            continue
        path = managed_dir / item.name
        if _matches_target_file(path, item):
            _unlink_durable(path)


def _ensure_recovered_backup(
    managed_dir: Path,
    previous_manifest: ManagedManifest,
    previous_files: Mapping[str, bytes],
) -> None:
    backup_root = managed_dir / BACKUP_DIRNAME
    if backup_root.is_symlink() or (
        backup_root.exists() and not backup_root.is_dir()
    ):
        raise QuirkDeploymentError("invalid_backup_path")
    matches = False
    if backup_root.exists():
        try:
            existing_manifest, existing_files = _read_backup_package(
                managed_dir
            )
            matches = (
                existing_manifest == previous_manifest
                and existing_files == previous_files
            )
        except QuirkDeploymentError:
            matches = False
    if matches:
        try:
            _cleanup_backup_leftovers(managed_dir)
        except Exception:
            pass
        return
    retired = _find_retired_backup(
        managed_dir, manifest=previous_manifest, files=previous_files
    )
    if retired is not None:
        _restore_retired_backup_path(managed_dir, retired)
        return
    _write_backup_dir(managed_dir, previous_manifest, previous_files)


def _restore_retired_backup_path(managed_dir: Path, retired: Path) -> None:
    """Restore one already-verified retired backup directory."""
    backup_root = managed_dir / BACKUP_DIRNAME
    try:
        _read_backup_from_directory(retired)
    except QuirkDeploymentError as exc:
        raise QuirkDeploymentError("deployment_recovery_failed") from exc

    displaced: Path | None = None
    try:
        if backup_root.exists():
            displaced = managed_dir / f"{BACKUP_DIRNAME}.failed-{uuid4().hex}"
            os.replace(backup_root, displaced)
        os.replace(retired, backup_root)
    except OSError as exc:
        if (
            displaced is not None
            and displaced.exists()
            and not backup_root.exists()
        ):
            try:
                os.replace(displaced, backup_root)
            except OSError:
                pass
        raise QuirkDeploymentError("deployment_recovery_failed") from exc

    if displaced is not None and displaced.exists():
        shutil.rmtree(displaced, ignore_errors=True)
    try:
        _fsync_directory(managed_dir)
    except OSError:
        pass
    try:
        _cleanup_backup_leftovers(managed_dir)
    except OSError:
        pass


def _recover_deployment(managed_dir: Path) -> None:
    """Finish or undo an interrupted deployment using its journal.

    The canonical target manifest together with verified target files is the
    commit point. Before it, the previous package is restored; after it, only
    the retained backup still needs to be rotated.
    """
    journal = _load_deployment_journal(managed_dir)
    if journal is None:
        _cleanup_transaction_leftovers(managed_dir)
        _cleanup_backup_leftovers_safely(managed_dir)
        return
    try:
        committed = _active_matches_target(
            managed_dir,
            journal.target_manifest,
            journal.target_manifest_bytes,
        )
        if committed:
            if journal.previous_manifest is not None:
                _ensure_recovered_backup(
                    managed_dir,
                    journal.previous_manifest,
                    journal.previous_files,
                )
        else:
            if not _backup_root_is_verified(managed_dir):
                retired = _find_retired_backup(managed_dir)
                if retired is not None:
                    _restore_retired_backup_path(managed_dir, retired)
            _rollback_active_from_journal(managed_dir, journal)
        _finalize_deployment_journal(managed_dir)
    except QuirkDeploymentError:
        raise
    except OSError as exc:
        raise QuirkDeploymentError("deployment_recovery_failed") from exc
    _cleanup_transaction_leftovers(managed_dir)
    _cleanup_backup_leftovers_safely(managed_dir)


def deploy_package(config_dir: Path, package: QuirkPackage) -> ManagedManifest:
    """Deploy a validated package into the managed directory atomically.

    Only files owned by the previous managed manifest may be replaced. Files
    that are not listed in the manifest are left untouched, and a collision
    with a new package filename is refused. On any failure the previous
    managed files and manifest are restored. A durable undo journal restores
    the same state after an interrupted process or power loss.
    """
    new_manifest, encoded = _validate_package(package)
    with _STATE_LOCK:
        status = ensure_managed_directory(config_dir)
        if status is not DirectoryStatus.READY:
            raise QuirkDeploymentError(f"managed_directory_{status.value}")

        managed_dir = managed_directory_path(config_dir)
        _recover_deployment(managed_dir)
        _cleanup_backup_leftovers_safely(managed_dir)
        manifest_path = managed_dir / MANIFEST_FILENAME
        old_manifest = _read_manifest_file(manifest_path)

        old_owned = (
            {item.name for item in old_manifest.files}
            if old_manifest
            else set()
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

        if old_manifest is not None:
            backup_root = managed_dir / BACKUP_DIRNAME
            if backup_root.is_symlink() or (
                backup_root.exists() and not backup_root.is_dir()
            ):
                raise QuirkDeploymentError("invalid_backup_path")

        touched_paths: list[Path] = [manifest_path]
        touched_paths.extend(
            managed_dir / name for name in sorted(new_names)
        )
        touched_paths.extend(
            managed_dir / name for name in sorted(old_owned - new_names)
        )

        backups: dict[Path, bytes | None] = {}
        for path in touched_paths:
            backups[path] = _backup_path(path)

        _publish_deployment_journal(
            managed_dir,
            old_manifest,
            backups[manifest_path],
            old_files,
            new_manifest,
            error_code="quirk_deployment_failed",
        )

        backup_error: Exception | None = None
        try:
            for item in new_manifest.files:
                _atomic_write(managed_dir / item.name, encoded[item.name])
            for name in sorted(old_owned - new_names):
                _unlink_durable(managed_dir / name)
            _atomic_write(manifest_path, _manifest_bytes(new_manifest))
            if old_manifest is not None:
                try:
                    _write_backup_dir(
                        managed_dir, old_manifest, old_files
                    )
                except Exception as exc:
                    backup_error = exc
                    raise
        except Exception as exc:
            if (
                isinstance(exc, QuirkDeploymentError)
                and str(exc) == "quirk_backup_recovery_failed"
            ):
                # Keep the durable journal so a later recovery can reconcile
                # the backup paths without losing either reachable package.
                raise
            try:
                for path, original in backups.items():
                    _restore_paths(path, original)
            except Exception as rollback_exc:
                raise QuirkDeploymentError(
                    "quirk_deployment_rollback_failed"
                ) from rollback_exc
            try:
                _finalize_deployment_journal(managed_dir)
            except OSError:
                pass
            if backup_error is not None:
                if isinstance(exc, QuirkDeploymentError) and str(exc) in {
                    "invalid_backup_path",
                    "quirk_backup_failed",
                    "quirk_backup_recovery_failed",
                }:
                    raise
                raise QuirkDeploymentError("quirk_backup_failed") from exc
            raise QuirkDeploymentError("quirk_deployment_failed") from exc

        try:
            _finalize_deployment_journal(managed_dir)
        except OSError:
            pass
        _cleanup_backup_leftovers_safely(managed_dir)
        return new_manifest


def rollback_package(config_dir: Path) -> ManagedManifest:
    """Restore the previous managed package from the retained backup.

    This is an internal recovery primitive. It is not exposed through the
    panel or WebSocket API.
    """
    with _STATE_LOCK:
        status = directory_status(config_dir)
        if status is not DirectoryStatus.READY:
            raise QuirkDeploymentError(f"managed_directory_{status.value}")
        managed_dir = managed_directory_path(config_dir)
        _recover_deployment(managed_dir)
        _cleanup_backup_leftovers_safely(managed_dir)
        manifest_path = managed_dir / MANIFEST_FILENAME
        current_manifest = _read_manifest_file(manifest_path)
        if current_manifest is None:
            raise QuirkDeploymentError("current_package_missing")
        current_files = _capture_package_files(
            managed_dir,
            current_manifest,
            error_code="current_package_corrupt",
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
            managed_dir / name
            for name in sorted(old_owned | target_names)
        )
        backups: dict[Path, bytes | None] = {}
        for path in touched_paths:
            backups[path] = _backup_path(path)

        _publish_deployment_journal(
            managed_dir,
            current_manifest,
            backups[manifest_path],
            current_files,
            backup_manifest,
            error_code="quirk_rollback_failed",
        )

        backup_error: Exception | None = None
        try:
            for item in backup_manifest.files:
                _atomic_write(
                    managed_dir / item.name, backup_files[item.name]
                )
            for name in sorted(old_owned - target_names):
                _unlink_durable(managed_dir / name)
            _atomic_write(manifest_path, _manifest_bytes(backup_manifest))
            try:
                _write_backup_dir(
                    managed_dir, current_manifest, current_files
                )
            except Exception as exc:
                backup_error = exc
                raise
        except Exception as exc:
            if (
                isinstance(exc, QuirkDeploymentError)
                and str(exc) == "quirk_backup_recovery_failed"
            ):
                raise
            try:
                for path, original in backups.items():
                    _restore_paths(path, original)
            except Exception as rollback_exc:
                raise QuirkDeploymentError(
                    "quirk_rollback_rollback_failed"
                ) from rollback_exc
            try:
                _finalize_deployment_journal(managed_dir)
            except OSError:
                pass
            if backup_error is not None:
                if isinstance(exc, QuirkDeploymentError) and str(exc) in {
                    "invalid_backup_path",
                    "quirk_backup_failed",
                    "quirk_backup_recovery_failed",
                }:
                    raise
                raise QuirkDeploymentError("quirk_backup_failed") from exc
            raise QuirkDeploymentError("quirk_rollback_failed") from exc

        try:
            _finalize_deployment_journal(managed_dir)
        except OSError:
            pass
        _cleanup_backup_leftovers_safely(managed_dir)
        return backup_manifest
