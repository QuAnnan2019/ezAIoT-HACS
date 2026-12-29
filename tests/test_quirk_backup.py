"""Tests for retained managed Quirk backups and internal rollback."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.ezaiot import managed_quirks as mq
from custom_components.ezaiot.const import (
    BACKUP_DIRNAME,
    BACKUP_MANIFEST_FILENAME,
)


def _package(
    version: str, files: dict[str, str]
) -> mq.QuirkPackage:
    return mq.QuirkPackage(version=version, files=files)


def _v12() -> mq.QuirkPackage:
    return _package(
        "1.2.0",
        {"rti_old.py": "old\n", "rti_shared.py": "v1\n"},
    )


def _v13() -> mq.QuirkPackage:
    return _package(
        "1.3.0",
        {"rti_new.py": "new\n", "rti_shared.py": "v2\n"},
    )


def _v14() -> mq.QuirkPackage:
    return _package(
        "1.4.0",
        {"rti_new.py": "newer\n", "rti_shared.py": "v3\n"},
    )


def _backup_root(tmp_path: Path) -> Path:
    return mq.managed_directory_path(tmp_path) / BACKUP_DIRNAME


class _SimulatedPowerLoss(BaseException):
    """Abort a deployment without running its in-process rollback."""


def _transaction_residue(tmp_path: Path) -> list[str]:
    managed = mq.managed_directory_path(tmp_path)
    return [
        entry.name
        for entry in managed.iterdir()
        if entry.name.startswith(mq._DEPLOY_JOURNAL_DIRNAME)
    ]


def _backup_names(tmp_path: Path) -> set[str]:
    return {entry.name for entry in _backup_root(tmp_path).iterdir()}


def _residual_temp_names(tmp_path: Path) -> list[str]:
    managed = mq.managed_directory_path(tmp_path)
    return [
        entry.name
        for entry in managed.iterdir()
        if entry.name.startswith(f"{BACKUP_DIRNAME}.tmp-")
        or entry.name.startswith(f"{BACKUP_DIRNAME}.old-")
    ]


def test_first_deploy_creates_no_backup(tmp_path: Path) -> None:
    """There is no previous managed package to retain yet."""
    mq.deploy_package(tmp_path, _v12())

    assert not _backup_root(tmp_path).exists()
    assert mq.read_backup_manifest(tmp_path) is None


def test_upgrade_retains_verified_previous_package_only(tmp_path: Path) -> None:
    """An upgrade stores the previous managed files and leaves user files."""
    mq.deploy_package(tmp_path, _v12())
    managed = mq.managed_directory_path(tmp_path)
    (managed / "user_notes.txt").write_text("mine", encoding="utf-8")

    active = mq.deploy_package(tmp_path, _v13())

    assert active.version == "1.3.0"
    assert mq.read_manifest(tmp_path) == active
    assert (managed / "rti_old.py").exists() is False
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    assert (managed / "user_notes.txt").read_text(encoding="utf-8") == "mine"

    backup_manifest = mq.read_backup_manifest(tmp_path)
    assert backup_manifest is not None
    assert backup_manifest.version == "1.2.0"
    assert [item.name for item in backup_manifest.files] == [
        "rti_old.py",
        "rti_shared.py",
    ]
    backup = _backup_root(tmp_path)
    assert _backup_names(tmp_path) == {
        BACKUP_MANIFEST_FILENAME,
        "rti_old.py",
        "rti_shared.py",
    }
    assert (backup / "rti_old.py").read_text(encoding="utf-8") == "old\n"
    assert (backup / "rti_shared.py").read_text(encoding="utf-8") == "v1\n"
    stored = json.loads(
        (backup / BACKUP_MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    assert stored["version"] == "1.2.0"
    assert len(stored["files"]) == 2
    assert _residual_temp_names(tmp_path) == []


def test_repeated_upgrades_keep_only_the_latest_previous_package(
    tmp_path: Path,
) -> None:
    """Each deployment replaces the single retained backup atomically."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())

    mq.deploy_package(tmp_path, _v14())

    backup = _backup_root(tmp_path)
    backup_manifest = mq.read_backup_manifest(tmp_path)
    assert backup_manifest is not None
    assert backup_manifest.version == "1.3.0"
    assert _backup_names(tmp_path) == {
        BACKUP_MANIFEST_FILENAME,
        "rti_new.py",
        "rti_shared.py",
    }
    assert (backup / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    assert (backup / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert _residual_temp_names(tmp_path) == []


def test_rollback_restores_previous_package_and_swaps_backup(
    tmp_path: Path,
) -> None:
    """Rollback restores the backup and retains the replaced package."""
    mq.deploy_package(tmp_path, _v12())
    managed = mq.managed_directory_path(tmp_path)
    (managed / "user_notes.txt").write_text("mine", encoding="utf-8")
    mq.deploy_package(tmp_path, _v13())

    restored = mq.rollback_package(tmp_path)

    assert restored.version == "1.2.0"
    assert mq.read_manifest(tmp_path) == restored
    assert (managed / "rti_old.py").read_text(encoding="utf-8") == "old\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v1\n"
    assert (managed / "rti_new.py").exists() is False
    assert (managed / "user_notes.txt").read_text(encoding="utf-8") == "mine"

    swapped = mq.read_backup_manifest(tmp_path)
    assert swapped is not None
    assert swapped.version == "1.3.0"
    assert _backup_names(tmp_path) == {
        BACKUP_MANIFEST_FILENAME,
        "rti_new.py",
        "rti_shared.py",
    }
    assert (_backup_root(tmp_path) / "rti_shared.py").read_text(
        encoding="utf-8"
    ) == "v2\n"
    assert _residual_temp_names(tmp_path) == []

    restored_again = mq.rollback_package(tmp_path)

    assert restored_again.version == "1.3.0"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert (managed / "rti_old.py").exists() is False
    back_to_v12 = mq.read_backup_manifest(tmp_path)
    assert back_to_v12 is not None
    assert back_to_v12.version == "1.2.0"


def test_rollback_without_backup_fails_without_changes(tmp_path: Path) -> None:
    """A fresh install has nothing to roll back to."""
    mq.deploy_package(tmp_path, _v12())
    before = mq.read_manifest(tmp_path)

    with pytest.raises(mq.QuirkDeploymentError, match="backup_unavailable"):
        mq.rollback_package(tmp_path)

    assert mq.read_manifest(tmp_path) == before


def test_rollback_rejects_tampered_backup_file(tmp_path: Path) -> None:
    """A backup file that no longer matches its checksum is refused."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    (_backup_root(tmp_path) / "rti_old.py").write_text(
        "tampered\n", encoding="utf-8"
    )
    active_before = mq.read_manifest(tmp_path)

    with pytest.raises(mq.QuirkDeploymentError, match="backup_corrupt"):
        mq.rollback_package(tmp_path)

    assert mq.read_manifest(tmp_path) == active_before
    assert mq.read_backup_manifest(tmp_path) is None


def test_rollback_rejects_corrupt_backup_manifest(tmp_path: Path) -> None:
    """An unreadable backup manifest reports the backup as corrupt."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    (_backup_root(tmp_path) / BACKUP_MANIFEST_FILENAME).write_text(
        "{not json", encoding="utf-8"
    )

    with pytest.raises(mq.QuirkDeploymentError, match="backup_corrupt"):
        mq.rollback_package(tmp_path)

    assert mq.read_backup_manifest(tmp_path) is None


def test_rollback_refuses_unmanaged_file_conflict(tmp_path: Path) -> None:
    """Rollback never overwrites a file the active package does not own."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    unmanaged = managed / "rti_old.py"
    unmanaged.write_text("user file", encoding="utf-8")
    active_before = mq.read_manifest(tmp_path)

    with pytest.raises(mq.QuirkDeploymentError, match="unmanaged_file_conflict"):
        mq.rollback_package(tmp_path)

    assert mq.read_manifest(tmp_path) == active_before
    assert unmanaged.read_text(encoding="utf-8") == "user file"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"


def test_rollback_failure_restores_active_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write failure during rollback leaves the active package intact."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    real_atomic_write = mq._atomic_write
    failed = False

    def flaky_atomic_write(path: Path, data: bytes) -> None:
        nonlocal failed
        if not failed and path.name == "rti_shared.py":
            failed = True
            raise OSError("disk full")
        real_atomic_write(path, data)

    monkeypatch.setattr(mq, "_atomic_write", flaky_atomic_write)

    with pytest.raises(mq.QuirkDeploymentError, match="quirk_rollback_failed"):
        mq.rollback_package(tmp_path)

    managed = mq.managed_directory_path(tmp_path)
    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.3.0"
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    assert (managed / "rti_old.py").exists() is False
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"


def test_rollback_backup_rotation_failure_restores_active_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failing to retain the replaced package reverts the restored files."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    real_write_backup = mq._write_backup_dir

    def flaky_write_backup(
        managed_dir: Path,
        manifest: mq.ManagedManifest,
        files: dict[str, bytes],
    ) -> None:
        if manifest.version == "1.3.0":
            raise OSError("disk full")
        real_write_backup(managed_dir, manifest, files)

    monkeypatch.setattr(mq, "_write_backup_dir", flaky_write_backup)

    with pytest.raises(mq.QuirkDeploymentError, match="quirk_backup_failed"):
        mq.rollback_package(tmp_path)

    managed = mq.managed_directory_path(tmp_path)
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    assert (managed / "rti_old.py").exists() is False
    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.3.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"


def test_upgrade_failure_to_write_backup_restores_previous_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If retaining the old package fails, deployment is undone."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    real_write_backup = mq._write_backup_dir

    def failing_write_backup(
        managed_dir: Path,
        manifest: mq.ManagedManifest,
        files: dict[str, bytes],
    ) -> None:
        if manifest.version == "1.3.0":
            raise OSError("disk full")
        real_write_backup(managed_dir, manifest, files)

    monkeypatch.setattr(mq, "_write_backup_dir", failing_write_backup)

    with pytest.raises(mq.QuirkDeploymentError, match="quirk_backup_failed"):
        mq.deploy_package(tmp_path, _v14())

    managed = mq.managed_directory_path(tmp_path)
    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.3.0"
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"
    assert _residual_temp_names(tmp_path) == []


def test_backup_swap_fsync_failure_restores_original_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after installing the new backup keeps the old backup."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    real_fsync_directory = mq._fsync_directory
    failed = False

    def fail_after_backup_swap(directory: Path) -> None:
        nonlocal failed
        if (
            not failed
            and directory == managed
            and (managed / BACKUP_DIRNAME).is_dir()
            and (
                (managed / BACKUP_DIRNAME / BACKUP_MANIFEST_FILENAME)
                .read_text(encoding="utf-8")
                .find('\"version\":\"1.3.0\"')
                >= 0
            )
            and list(managed.glob(f"{BACKUP_DIRNAME}.old-*"))
        ):
            failed = True
            raise OSError("directory sync failed")
        real_fsync_directory(directory)

    monkeypatch.setattr(mq, "_fsync_directory", fail_after_backup_swap)

    with pytest.raises(mq.QuirkDeploymentError, match="quirk_backup_failed"):
        mq.deploy_package(tmp_path, _v14())

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.3.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"
    assert (_backup_root(tmp_path) / "rti_shared.py").read_text(
        encoding="utf-8"
    ) == "v1\n"
    assert not any(
        entry.name.startswith(f"{BACKUP_DIRNAME}.failed-")
        for entry in managed.iterdir()
    )
    assert _residual_temp_names(tmp_path) == []


def test_backup_retire_fsync_failure_keeps_original_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failure after retiring the old backup restores its canonical path."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    real_fsync_directory = mq._fsync_directory
    failed = False

    def fail_after_retire(directory: Path) -> None:
        nonlocal failed
        retired = list(managed.glob(f"{BACKUP_DIRNAME}.old-*"))
        if not failed and directory == managed and retired:
            failed = True
            raise OSError("directory sync failed after retire")
        real_fsync_directory(directory)

    monkeypatch.setattr(mq, "_fsync_directory", fail_after_retire)

    with pytest.raises(mq.QuirkDeploymentError, match="quirk_backup_failed"):
        mq.deploy_package(tmp_path, _v14())

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.3.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"
    assert not any(
        entry.name.startswith(f"{BACKUP_DIRNAME}.old-")
        for entry in managed.iterdir()
    )
    assert _backup_names(tmp_path) == {
        BACKUP_MANIFEST_FILENAME,
        "rti_old.py",
        "rti_shared.py",
    }
    assert _residual_temp_names(tmp_path) == []


def test_backup_cleanup_failure_after_commit_keeps_new_package_and_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cleanup failure after commit does not roll back active files."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    real_rmtree = mq.shutil.rmtree
    failed = False

    def fail_retired_cleanup(
        path: Path, *args: object, **kwargs: object
    ) -> None:
        nonlocal failed
        candidate = Path(path)
        if (
            not failed
            and candidate.parent == managed
            and candidate.name.startswith(f"{BACKUP_DIRNAME}.old-")
            and candidate.exists()
        ):
            failed = True
            raise _SimulatedPowerLoss
        real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(mq.shutil, "rmtree", fail_retired_cleanup)
    with pytest.raises(_SimulatedPowerLoss):
        mq.deploy_package(tmp_path, _v14())

    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    monkeypatch.setattr(mq.shutil, "rmtree", real_rmtree)
    deployed = mq.read_manifest(tmp_path)
    assert deployed is not None
    assert deployed.version == "1.4.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.3.0"
    assert _transaction_residue(tmp_path) == []
    assert _residual_temp_names(tmp_path) == []


def test_recovery_selects_matching_retired_backup_among_multiple(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery restores the verified matching old directory, not sorted[0]."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)

    corrupt = managed / f"{BACKUP_DIRNAME}.old-aaa-corrupt"
    corrupt.mkdir()
    (corrupt / BACKUP_MANIFEST_FILENAME).write_text(
        "{not json", encoding="utf-8"
    )
    matching = managed / f"{BACKUP_DIRNAME}.old-zzz-matching"
    matching.mkdir()
    (matching / BACKUP_MANIFEST_FILENAME).write_bytes(
        (managed / mq.MANIFEST_FILENAME).read_bytes()
    )
    for source in managed.glob("*.py"):
        (matching / source.name).write_bytes(source.read_bytes())

    real_write_backup = mq._write_backup_dir

    def crash_before_backup(
        managed_dir: Path,
        manifest: mq.ManagedManifest,
        files: dict[str, bytes],
    ) -> None:
        if manifest.version == "1.3.0":
            raise _SimulatedPowerLoss
        real_write_backup(managed_dir, manifest, files)

    monkeypatch.setattr(mq, "_write_backup_dir", crash_before_backup)
    with pytest.raises(_SimulatedPowerLoss):
        mq.deploy_package(tmp_path, _v14())
    monkeypatch.setattr(mq, "_write_backup_dir", real_write_backup)

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.4.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.3.0"
    assert (managed / BACKUP_DIRNAME / "rti_shared.py").read_text(
        encoding="utf-8"
    ) == "v2\n"
    assert _residual_temp_names(tmp_path) == []
    assert _transaction_residue(tmp_path) == []


def test_failed_backup_cleanup_is_removed_on_next_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A displaced backup left by failed cleanup is removed once safe."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    real_fsync_directory = mq._fsync_directory
    fail_swap = True

    def fail_after_backup_swap(directory: Path) -> None:
        nonlocal fail_swap
        if (
            fail_swap
            and directory == managed
            and (managed / BACKUP_DIRNAME).is_dir()
            and (
                (managed / BACKUP_DIRNAME / BACKUP_MANIFEST_FILENAME)
                .read_text(encoding="utf-8")
                .find('\"version\":\"1.3.0\"')
                >= 0
            )
            and list(managed.glob(f"{BACKUP_DIRNAME}.old-*"))
        ):
            fail_swap = False
            raise OSError("directory sync failed")
        real_fsync_directory(directory)

    real_rmtree = mq.shutil.rmtree
    fail_failed_cleanup = True

    def fail_failed_rmtree(
        path: Path, *args: object, **kwargs: object
    ) -> None:
        nonlocal fail_failed_cleanup
        candidate = Path(path)
        if (
            fail_failed_cleanup
            and candidate.parent == managed
            and candidate.name.startswith(f"{BACKUP_DIRNAME}.failed-")
        ):
            fail_failed_cleanup = False
            raise OSError("failed backup cleanup error")
        real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(mq, "_fsync_directory", fail_after_backup_swap)
    monkeypatch.setattr(mq.shutil, "rmtree", fail_failed_rmtree)
    with pytest.raises(mq.QuirkDeploymentError, match="quirk_backup_failed"):
        mq.deploy_package(tmp_path, _v14())

    failed_dirs = list(managed.glob(f"{BACKUP_DIRNAME}.failed-*"))
    assert failed_dirs
    assert mq.read_backup_manifest(tmp_path) is not None
    assert mq.read_backup_manifest(tmp_path).version == "1.2.0"  # type: ignore[union-attr]

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.3.0"
    assert not list(managed.glob(f"{BACKUP_DIRNAME}.failed-*"))


def test_cleanup_preserves_only_reachable_failed_backup(
    tmp_path: Path,
) -> None:
    """Cleanup keeps a failed copy while no canonical backup exists."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    failed = managed / f"{BACKUP_DIRNAME}.failed-only"
    _backup_root(tmp_path).rename(failed)

    mq.read_manifest(tmp_path)

    assert failed.is_dir()
    assert (failed / BACKUP_MANIFEST_FILENAME).is_file()
    assert (failed / "rti_old.py").read_text(encoding="utf-8") == "old\n"


def test_cleanup_preserves_only_complete_backup_in_tmp(
    tmp_path: Path,
) -> None:
    """A complete backup moved into a tmp directory is not deleted."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    tmp_backup = managed / f"{BACKUP_DIRNAME}.tmp-only-complete"
    _backup_root(tmp_path).rename(tmp_backup)

    mq.read_manifest(tmp_path)

    assert tmp_backup.is_dir()
    assert (tmp_backup / BACKUP_MANIFEST_FILENAME).is_file()
    assert (tmp_backup / "rti_old.py").read_text(encoding="utf-8") == "old\n"
    assert not _backup_root(tmp_path).exists()


def test_cleanup_removes_incomplete_tmp_without_canonical_backup(
    tmp_path: Path,
) -> None:
    """An incomplete tmp directory is removed even without canonical backup."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    saved = tmp_path / "saved-backup"
    _backup_root(tmp_path).rename(saved)
    incomplete = managed / f"{BACKUP_DIRNAME}.tmp-incomplete"
    incomplete.mkdir()
    (incomplete / BACKUP_MANIFEST_FILENAME).write_text(
        "{not json", encoding="utf-8"
    )

    mq.read_manifest(tmp_path)

    assert not incomplete.exists()
    assert saved.is_dir()


def test_cleanup_removes_tmp_once_canonical_backup_is_complete(
    tmp_path: Path,
) -> None:
    """A complete canonical backup makes stale tmp copies removable."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    stale_tmp = managed / f"{BACKUP_DIRNAME}.tmp-complete-stale"
    _backup_root(tmp_path).rename(stale_tmp)
    # Recreate a valid canonical backup while the complete tmp copy remains.
    canonical = _backup_root(tmp_path)
    canonical.mkdir()
    for entry in stale_tmp.iterdir():
        (canonical / entry.name).write_bytes(entry.read_bytes())
    assert mq.read_backup_manifest(tmp_path) is not None

    mq.read_manifest(tmp_path)

    assert not stale_tmp.exists()
    assert _backup_root(tmp_path).is_dir()


def test_backup_recovery_failure_journal_resolves_on_next_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery failure keeps the journal and later settles deterministically."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    backup_root = _backup_root(tmp_path)
    real_fsync_directory = mq._fsync_directory
    fsync_failed = False
    real_replace = mq.os.replace
    restore_failed = False

    def fail_after_backup_swap(directory: Path) -> None:
        nonlocal fsync_failed
        if (
            not fsync_failed
            and directory == managed
            and backup_root.is_dir()
            and (
                (backup_root / BACKUP_MANIFEST_FILENAME)
                .read_text(encoding="utf-8")
                .find('\"version\":\"1.3.0\"')
                >= 0
            )
            and list(managed.glob(f"{BACKUP_DIRNAME}.old-*"))
        ):
            fsync_failed = True
            raise OSError("directory sync failed")
        real_fsync_directory(directory)

    def fail_retired_restore(source: object, target: object) -> None:
        nonlocal restore_failed
        source_path = Path(source)
        target_path = Path(target)
        if (
            not restore_failed
            and target_path == backup_root
            and source_path.name.startswith(f"{BACKUP_DIRNAME}.old-")
        ):
            restore_failed = True
            raise OSError("cannot restore retired backup")
        real_replace(source, target)

    monkeypatch.setattr(mq, "_fsync_directory", fail_after_backup_swap)
    monkeypatch.setattr(mq.os, "replace", fail_retired_restore)

    with pytest.raises(
        mq.QuirkDeploymentError, match="quirk_backup_recovery_failed"
    ):
        mq.deploy_package(tmp_path, _v14())

    # The committed active package and journal remain for deterministic
    # recovery; nothing is silently marked complete.
    stored = json.loads(
        (managed / mq.MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    assert stored["version"] == "1.4.0"
    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    monkeypatch.setattr(mq, "_fsync_directory", real_fsync_directory)
    monkeypatch.setattr(mq.os, "replace", real_replace)

    real_finalize = mq._finalize_deployment_journal

    def fail_finalize(managed_dir: Path) -> None:
        raise OSError("journal finalize failed")

    monkeypatch.setattr(mq, "_finalize_deployment_journal", fail_finalize)
    assert mq.read_manifest(tmp_path) is None
    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    monkeypatch.setattr(mq, "_finalize_deployment_journal", real_finalize)

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.4.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.3.0"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v3\n"
    assert _transaction_residue(tmp_path) == []
    assert _residual_temp_names(tmp_path) == []


def test_backup_path_occupied_by_file_is_rejected_and_rolled_back(
    tmp_path: Path,
) -> None:
    """A non-directory backup path blocks upgrades without clobbering it."""
    mq.deploy_package(tmp_path, _v12())
    managed = mq.managed_directory_path(tmp_path)
    blocker = managed / BACKUP_DIRNAME
    blocker.write_text("user data", encoding="utf-8")

    with pytest.raises(mq.QuirkDeploymentError, match="invalid_backup_path"):
        mq.deploy_package(tmp_path, _v13())

    assert blocker.read_text(encoding="utf-8") == "user data"
    assert (managed / "rti_old.py").read_text(encoding="utf-8") == "old\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v1\n"
    assert (managed / "rti_new.py").exists() is False
    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.2.0"
    assert mq.read_backup_manifest(tmp_path) is None


def test_backup_path_symlink_is_rejected_and_rolled_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A symlink at the backup path blocks upgrades safely."""
    mq.deploy_package(tmp_path, _v12())
    managed = mq.managed_directory_path(tmp_path)
    backup = managed / BACKUP_DIRNAME
    backup.mkdir()
    real_is_symlink = Path.is_symlink
    monkeypatch.setattr(
        Path,
        "is_symlink",
        lambda self: self == backup or real_is_symlink(self),
    )

    with pytest.raises(mq.QuirkDeploymentError, match="invalid_backup_path"):
        mq.deploy_package(tmp_path, _v13())

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.2.0"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v1\n"
    assert (managed / "rti_new.py").exists() is False


def test_corrupt_previous_package_blocks_upgrade_before_writes(
    tmp_path: Path,
) -> None:
    """A tampered active package is never silently replaced or backed up."""
    mq.deploy_package(tmp_path, _v12())
    managed = mq.managed_directory_path(tmp_path)
    (managed / "rti_shared.py").write_text("bad\n", encoding="utf-8")

    with pytest.raises(
        mq.QuirkDeploymentError, match="previous_package_corrupt"
    ):
        mq.deploy_package(tmp_path, _v13())

    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "bad\n"
    assert (managed / "rti_old.py").read_text(encoding="utf-8") == "old\n"
    assert (managed / "rti_new.py").exists() is False
    assert not _backup_root(tmp_path).exists()
    stored = json.loads(
        (managed / mq.MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    assert stored["version"] == "1.2.0"


def test_read_backup_manifest_handles_missing_or_invalid_paths(
    tmp_path: Path,
) -> None:
    """Inspection returns None instead of raising for unusable backups."""
    assert mq.read_backup_manifest(tmp_path) is None
    mq.deploy_package(tmp_path, _v12())
    managed = mq.managed_directory_path(tmp_path)
    blocker = managed / BACKUP_DIRNAME
    blocker.write_text("not a directory", encoding="utf-8")
    assert mq.read_backup_manifest(tmp_path) is None
    blocker.unlink()
    mq.deploy_package(tmp_path, _v13())
    (_backup_root(tmp_path) / "rti_old.py").unlink()
    assert mq.read_backup_manifest(tmp_path) is None


def test_interrupted_upgrade_after_commit_completes_backup_on_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Power loss after the manifest commit still leaves a valid backup."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    real_write_backup = mq._write_backup_dir

    def crashing_write_backup(
        managed_dir: Path,
        manifest: mq.ManagedManifest,
        files: dict[str, bytes],
    ) -> None:
        if manifest.version == "1.3.0":
            raise _SimulatedPowerLoss
        real_write_backup(managed_dir, manifest, files)

    monkeypatch.setattr(mq, "_write_backup_dir", crashing_write_backup)

    with pytest.raises(_SimulatedPowerLoss):
        mq.deploy_package(tmp_path, _v14())

    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    monkeypatch.setattr(mq, "_write_backup_dir", real_write_backup)

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.4.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.3.0"
    assert _backup_names(tmp_path) == {
        BACKUP_MANIFEST_FILENAME,
        "rti_new.py",
        "rti_shared.py",
    }
    assert (_backup_root(tmp_path) / "rti_shared.py").read_text(
        encoding="utf-8"
    ) == "v2\n"
    assert _residual_temp_names(tmp_path) == []
    assert _transaction_residue(tmp_path) == []


def test_recovery_after_backup_retire_interruption_restores_one_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery replaces a retired backup and removes rotation leftovers."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    real_write_backup = mq._write_backup_dir
    managed = mq.managed_directory_path(tmp_path)

    def interrupted_backup(
        managed_dir: Path,
        manifest: mq.ManagedManifest,
        files: dict[str, bytes],
    ) -> None:
        if manifest.version == "1.3.0":
            retired = managed_dir / f"{BACKUP_DIRNAME}.old-interrupted"
            (managed_dir / BACKUP_DIRNAME).rename(retired)
            raise _SimulatedPowerLoss
        real_write_backup(managed_dir, manifest, files)

    monkeypatch.setattr(mq, "_write_backup_dir", interrupted_backup)

    with pytest.raises(_SimulatedPowerLoss):
        mq.deploy_package(tmp_path, _v14())

    assert not _backup_root(tmp_path).exists()
    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    monkeypatch.setattr(mq, "_write_backup_dir", real_write_backup)

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.4.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.3.0"
    assert _backup_names(tmp_path) == {
        BACKUP_MANIFEST_FILENAME,
        "rti_new.py",
        "rti_shared.py",
    }
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v3\n"
    assert _residual_temp_names(tmp_path) == []
    assert _transaction_residue(tmp_path) == []


def test_interrupted_rollback_recovers_current_package_and_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A partially restored backup rolls back to the active package."""
    mq.deploy_package(tmp_path, _v12())
    current = mq.deploy_package(tmp_path, _v13())
    managed = mq.managed_directory_path(tmp_path)
    real_atomic_write = mq._atomic_write
    calls = 0

    def crashing_atomic_write(path: Path, data: bytes) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise _SimulatedPowerLoss
        real_atomic_write(path, data)

    monkeypatch.setattr(mq, "_atomic_write", crashing_atomic_write)

    with pytest.raises(_SimulatedPowerLoss):
        mq.rollback_package(tmp_path)

    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    assert mq.read_manifest(tmp_path) == current
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2\n"
    assert not (managed / "rti_old.py").exists()
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.2.0"
    assert _transaction_residue(tmp_path) == []

    restored = mq.rollback_package(tmp_path)
    assert restored.version == "1.2.0"
    assert mq.read_manifest(tmp_path) == restored
    assert (managed / "rti_old.py").read_text(encoding="utf-8") == "old\n"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v1\n"
    assert not (managed / "rti_new.py").exists()
    swapped = mq.read_backup_manifest(tmp_path)
    assert swapped is not None
    assert swapped.version == "1.3.0"
    assert _residual_temp_names(tmp_path) == []
    assert _transaction_residue(tmp_path) == []


def test_interrupted_rollback_after_commit_completes_backup_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery finishes rotating the replaced package into the backup."""
    mq.deploy_package(tmp_path, _v12())
    mq.deploy_package(tmp_path, _v13())
    real_write_backup = mq._write_backup_dir
    managed = mq.managed_directory_path(tmp_path)

    def crashing_write_backup(
        managed_dir: Path,
        manifest: mq.ManagedManifest,
        files: dict[str, bytes],
    ) -> None:
        if manifest.version == "1.3.0":
            raise _SimulatedPowerLoss
        real_write_backup(managed_dir, manifest, files)

    monkeypatch.setattr(mq, "_write_backup_dir", crashing_write_backup)

    with pytest.raises(_SimulatedPowerLoss):
        mq.rollback_package(tmp_path)

    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    monkeypatch.setattr(mq, "_write_backup_dir", real_write_backup)

    active = mq.read_manifest(tmp_path)
    assert active is not None
    assert active.version == "1.2.0"
    backup = mq.read_backup_manifest(tmp_path)
    assert backup is not None
    assert backup.version == "1.3.0"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v1\n"
    assert not (managed / "rti_new.py").exists()
    assert (_backup_root(tmp_path) / "rti_shared.py").read_text(
        encoding="utf-8"
    ) == "v2\n"
    assert _residual_temp_names(tmp_path) == []
    assert _transaction_residue(tmp_path) == []
