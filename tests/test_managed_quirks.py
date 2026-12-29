"""Tests for managed Quirk directory handling and package deployment."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from custom_components.ezaiot import managed_quirks as mq
from custom_components.ezaiot.const import (
    BACKUP_DIRNAME,
    MANAGED_QUIRK_DIRNAME,
    MANAGED_QUIRK_SUBDIRNAME,
    MANIFEST_FILENAME,
    MAX_QUIRK_FILE_BYTES,
    MAX_QUIRK_FILES,
)

VERSION = "1.2.0"


class _SimulatedPowerLoss(BaseException):
    """Abort a deployment without running its in-process rollback."""


def _transaction_residue(tmp_path: Path) -> list[str]:
    managed = mq.managed_directory_path(tmp_path)
    return [
        entry.name
        for entry in managed.iterdir()
        if entry.name.startswith(mq._DEPLOY_JOURNAL_DIRNAME)
    ]


def _package(
    version: str = VERSION,
    files: dict[str, str] | None = None,
) -> mq.QuirkPackage:
    return mq.QuirkPackage(
        version=version,
        files=files if files is not None else {"rti_tek_sthzb.py": "QUIRK = 1\n"},
    )


def test_directory_status_reports_missing_then_ready(tmp_path: Path) -> None:
    """Setup creates the managed directory once and preserves user files."""
    assert mq.directory_status(tmp_path) is mq.DirectoryStatus.MISSING

    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.READY
    managed = mq.managed_directory_path(tmp_path)
    assert managed == tmp_path / MANAGED_QUIRK_DIRNAME / MANAGED_QUIRK_SUBDIRNAME
    assert managed.is_dir()

    notes = managed / "notes.txt"
    notes.write_text("keep me", encoding="utf-8")
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.READY
    assert notes.read_text(encoding="utf-8") == "keep me"


def test_file_at_managed_path_is_invalid_and_untouched(tmp_path: Path) -> None:
    """A regular file at the managed path is reported and never replaced."""
    managed = mq.managed_directory_path(tmp_path)
    managed.parent.mkdir(parents=True)
    managed.write_text("user file", encoding="utf-8")

    assert mq.directory_status(tmp_path) is mq.DirectoryStatus.INVALID
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.INVALID
    assert managed.read_text(encoding="utf-8") == "user file"


def test_symlink_at_managed_path_is_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A symlink at the managed path is rejected without creating a directory."""
    managed = mq.managed_directory_path(tmp_path)
    managed.parent.mkdir(parents=True)
    target = tmp_path / "outside"
    target.mkdir()
    real_is_symlink = Path.is_symlink
    monkeypatch.setattr(
        Path,
        "is_symlink",
        lambda self: self == managed or real_is_symlink(self),
    )

    assert mq.directory_status(tmp_path) is mq.DirectoryStatus.INVALID
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.INVALID
    assert not managed.exists()


def test_unavailable_when_directory_cannot_be_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An OSError while creating the directory becomes unavailable."""

    def fail_mkdir(self: Path, *args: object, **kwargs: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "mkdir", fail_mkdir)
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.UNAVAILABLE


def test_deploy_writes_files_and_manifest_and_keeps_user_files(
    tmp_path: Path,
) -> None:
    """A valid package is deployed with a verifiable ownership manifest."""
    managed = mq.managed_directory_path(tmp_path)
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.READY
    user_file = managed / "user_notes.txt"
    user_file.write_text("mine", encoding="utf-8")
    package = _package(
        files={
            "rti_tek_sthzb.py": "QUIRK = 'sthzb'\n",
            "rti_tek_etrv.py": "QUIRK = 'etrv'\n",
        }
    )

    manifest = mq.deploy_package(tmp_path, package)

    assert manifest.version == VERSION
    assert [item.name for item in manifest.files] == [
        "rti_tek_etrv.py",
        "rti_tek_sthzb.py",
    ]
    for item in manifest.files:
        data = (managed / item.name).read_bytes()
        assert len(data) == item.size
        assert hashlib.sha256(data).hexdigest() == item.sha256
    assert mq.read_manifest(tmp_path) == manifest
    assert user_file.read_text(encoding="utf-8") == "mine"
    stored = json.loads(
        (managed / MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    assert stored["manifest_version"] == mq.MANIFEST_VERSION
    assert stored["version"] == VERSION


def test_redeploy_replaces_owned_files_and_removes_stale_owned_files(
    tmp_path: Path,
) -> None:
    """Redeployment updates owned files and drops files no longer in the set."""
    managed = mq.managed_directory_path(tmp_path)
    mq.deploy_package(
        tmp_path,
        _package(
            version="1.2.0",
            files={"rti_old.py": "old", "rti_shared.py": "v1"},
        ),
    )
    (managed / "user_notes.txt").write_text("mine", encoding="utf-8")

    second = mq.deploy_package(
        tmp_path,
        _package(
            version="1.3.0",
            files={"rti_new.py": "new", "rti_shared.py": "v2"},
        ),
    )

    assert second.version == "1.3.0"
    assert (managed / "rti_old.py").exists() is False
    assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new"
    assert (managed / "rti_shared.py").read_text(encoding="utf-8") == "v2"
    assert (managed / "user_notes.txt").read_text(encoding="utf-8") == "mine"
    assert mq.read_manifest(tmp_path) == second


def test_unmanaged_file_conflict_refuses_deployment(tmp_path: Path) -> None:
    """Deployment never overwrites a file that is not in the old manifest."""
    managed = mq.managed_directory_path(tmp_path)
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.READY
    user_file = managed / "rti_tek_sthzb.py"
    user_file.write_text("# user copy", encoding="utf-8")

    with pytest.raises(
        mq.QuirkDeploymentError, match="unmanaged_file_conflict"
    ):
        mq.deploy_package(tmp_path, _package())

    assert user_file.read_text(encoding="utf-8") == "# user copy"
    assert not (managed / MANIFEST_FILENAME).exists()


@pytest.mark.parametrize(
    ("package", "code"),
    [
        (_package(version="1.2"), "invalid_quirk_version"),
        (_package(version="1.2.0-rc1"), "invalid_quirk_version"),
        (_package(files={}), "empty_quirk_package"),
        (_package(files={"../evil.py": "x"}), "invalid_quirk_filename"),
        (_package(files={"sub/evil.py": "x"}), "invalid_quirk_filename"),
        (_package(files={"/abs.py": "x"}), "invalid_quirk_filename"),
        (_package(files={"evil.txt": "x"}), "invalid_quirk_filename"),
        (_package(files={".hidden.py": "x"}), "invalid_quirk_filename"),
        (
            _package(files={"Foo.py": "x", "foo.py": "y"}),
            "duplicate_quirk_filename",
        ),
        (
            _package(files={"rti_tek.py": b"bytes"}),  # type: ignore[dict-item]
            "invalid_quirk_content",
        ),
        (
            _package(files={"rti_tek.py": "x" * (MAX_QUIRK_FILE_BYTES + 1)}),
            "quirk_file_too_large",
        ),
        (
            _package(
                files={
                    f"rti_{index}.py": "x"
                    for index in range(MAX_QUIRK_FILES + 1)
                }
            ),
            "too_many_quirk_files",
        ),
        (
            _package(files={1: "x"}),  # type: ignore[dict-item]
            "invalid_quirk_filename",
        ),
    ],
)
def test_invalid_packages_are_rejected_without_writes(
    tmp_path: Path, package: mq.QuirkPackage, code: str
) -> None:
    """Invalid packages fail validation before touching the filesystem."""
    with pytest.raises(mq.QuirkDeploymentError, match=code):
        mq.deploy_package(tmp_path, package)

    managed = mq.managed_directory_path(tmp_path)
    if managed.exists():
        assert list(managed.glob("*.py")) == []
        assert not (managed / MANIFEST_FILENAME).exists()


def test_manifest_parser_rejects_casefold_duplicate_filenames() -> None:
    """Case-insensitive filename collisions are refused by manifest parsing."""
    payload = {
        "manifest_version": mq.MANIFEST_VERSION,
        "version": VERSION,
        "files": [
            {"name": "Foo.py", "sha256": "0" * 64, "size": 0},
            {"name": "foo.py", "sha256": "0" * 64, "size": 0},
        ],
    }
    with pytest.raises(
        mq.QuirkDeploymentError, match="manifest_duplicate_file"
    ):
        mq._parse_manifest_payload(payload)


def test_manifest_parser_keeps_distinct_case_filenames() -> None:
    """Non-colliding filenames with different casing remain deployable."""
    payload = {
        "manifest_version": mq.MANIFEST_VERSION,
        "version": VERSION,
        "files": [
            {"name": "Alpha.py", "sha256": "0" * 64, "size": 0},
            {"name": "beta.py", "sha256": "0" * 64, "size": 0},
        ],
    }
    manifest = mq._parse_manifest_payload(payload)
    assert [item.name for item in manifest.files] == ["Alpha.py", "beta.py"]


def test_corrupt_manifest_refuses_deployment(tmp_path: Path) -> None:
    """A corrupt ownership manifest is never silently replaced."""
    managed = mq.managed_directory_path(tmp_path)
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.READY
    manifest_path = managed / MANIFEST_FILENAME
    manifest_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(mq.QuirkDeploymentError, match="manifest_unreadable"):
        mq.deploy_package(tmp_path, _package())

    assert manifest_path.read_text(encoding="utf-8") == "{not json"
    assert list(managed.glob("*.py")) == []


def test_failed_deployment_restores_previous_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mid-deployment failure restores the previous files and manifest."""
    managed = mq.managed_directory_path(tmp_path)
    first = mq.deploy_package(
        tmp_path,
        _package(
            version="1.2.0",
            files={"rti_a.py": "v1-a", "rti_b.py": "v1-b"},
        ),
    )
    real_atomic_write = mq._atomic_write
    calls = 0

    def flaky_atomic_write(path: Path, data: bytes) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")
        real_atomic_write(path, data)

    monkeypatch.setattr(mq, "_atomic_write", flaky_atomic_write)

    with pytest.raises(mq.QuirkDeploymentError, match="quirk_deployment_failed"):
        mq.deploy_package(
            tmp_path,
            _package(
                version="1.3.0",
                files={"rti_a.py": "v2-a", "rti_c.py": "v2-c"},
            ),
        )

    assert (managed / "rti_a.py").read_text(encoding="utf-8") == "v1-a"
    assert (managed / "rti_b.py").read_text(encoding="utf-8") == "v1-b"
    assert not (managed / "rti_c.py").exists()
    assert mq.read_manifest(tmp_path) == first


def test_read_manifest_rejects_tampered_file(tmp_path: Path) -> None:
    """A managed file whose bytes changed is no longer reported as installed."""
    mq.deploy_package(tmp_path, _package())
    managed = mq.managed_directory_path(tmp_path)
    (managed / "rti_tek_sthzb.py").write_text("tampered", encoding="utf-8")

    assert mq.read_manifest(tmp_path) is None


def test_deploy_reports_invalid_directory(tmp_path: Path) -> None:
    """Deployment refuses to proceed when the managed path is a file."""
    managed = mq.managed_directory_path(tmp_path)
    managed.parent.mkdir(parents=True)
    managed.write_text("user file", encoding="utf-8")

    with pytest.raises(
        mq.QuirkDeploymentError, match="managed_directory_invalid"
    ):
        mq.deploy_package(tmp_path, _package())

    assert managed.read_text(encoding="utf-8") == "user file"


@pytest.mark.parametrize("crash_at", [1, 2, 3])
def test_interrupted_initial_deploy_recovers_and_retry_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    crash_at: int,
) -> None:
    """A first deployment interrupted by power loss leaves no stray files."""
    managed = mq.managed_directory_path(tmp_path)
    assert mq.ensure_managed_directory(tmp_path) is mq.DirectoryStatus.READY
    user_file = managed / "user_notes.txt"
    user_file.write_text("mine", encoding="utf-8")
    real_atomic_write = mq._atomic_write
    calls = 0

    def crashing_atomic_write(path: Path, data: bytes) -> None:
        nonlocal calls
        calls += 1
        if calls == crash_at:
            raise _SimulatedPowerLoss
        real_atomic_write(path, data)

    monkeypatch.setattr(mq, "_atomic_write", crashing_atomic_write)
    package = _package(
        files={"rti_a.py": "a\n", "rti_b.py": "b\n"}
    )

    with pytest.raises(_SimulatedPowerLoss):
        mq.deploy_package(tmp_path, package)

    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]

    # Reading after restart recovers the pre-deployment state.
    assert mq.read_manifest(tmp_path) is None
    assert list(managed.glob("*.py")) == []
    assert not (managed / MANIFEST_FILENAME).exists()
    assert not (managed / BACKUP_DIRNAME).exists()
    assert _transaction_residue(tmp_path) == []
    assert user_file.read_text(encoding="utf-8") == "mine"

    # Retrying the same deployment must not hit an unmanaged file conflict.
    deployed = mq.deploy_package(tmp_path, package)
    assert mq.read_manifest(tmp_path) == deployed
    assert (managed / "rti_a.py").read_text(encoding="utf-8") == "a\n"
    assert (managed / "rti_b.py").read_text(encoding="utf-8") == "b\n"
    assert not (managed / BACKUP_DIRNAME).exists()
    assert _transaction_residue(tmp_path) == []


@pytest.mark.parametrize("crash_at", [2, 3])
def test_interrupted_upgrade_recovers_previous_package_and_retry_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    crash_at: int,
) -> None:
    """A partial upgrade is rolled back to a valid package before retrying."""
    managed = mq.managed_directory_path(tmp_path)
    mq.deploy_package(
        tmp_path, _package(version="1.1.0", files={"rti_a.py": "v1-a"})
    )
    v12 = mq.deploy_package(
        tmp_path,
        _package(
            version="1.2.0",
            files={"rti_a.py": "v2-a", "rti_b.py": "v2-b"},
        ),
    )
    user_file = managed / "user_notes.txt"
    user_file.write_text("mine", encoding="utf-8")
    old_backup = mq.read_backup_manifest(tmp_path)
    assert old_backup is not None
    assert old_backup.version == "1.1.0"

    real_atomic_write = mq._atomic_write
    calls = 0

    def crashing_atomic_write(path: Path, data: bytes) -> None:
        nonlocal calls
        calls += 1
        if calls == crash_at:
            raise _SimulatedPowerLoss
        real_atomic_write(path, data)

    monkeypatch.setattr(mq, "_atomic_write", crashing_atomic_write)
    v13_package = _package(
        version="1.3.0",
        files={"rti_a.py": "v3-a", "rti_c.py": "v3-c"},
    )

    with pytest.raises(_SimulatedPowerLoss):
        mq.deploy_package(tmp_path, v13_package)

    assert _transaction_residue(tmp_path) == [mq._DEPLOY_JOURNAL_DIRNAME]
    assert (managed / "rti_a.py").read_text(encoding="utf-8") == "v3-a"

    # Restart recovery restores the complete previous package and backup.
    assert mq.read_manifest(tmp_path) == v12
    assert (managed / "rti_a.py").read_text(encoding="utf-8") == "v2-a"
    assert (managed / "rti_b.py").read_text(encoding="utf-8") == "v2-b"
    assert not (managed / "rti_c.py").exists()
    assert mq.read_backup_manifest(tmp_path) == old_backup
    assert _transaction_residue(tmp_path) == []
    assert user_file.read_text(encoding="utf-8") == "mine"

    upgraded = mq.deploy_package(tmp_path, v13_package)
    assert mq.read_manifest(tmp_path) == upgraded
    assert (managed / "rti_a.py").read_text(encoding="utf-8") == "v3-a"
    assert (managed / "rti_c.py").read_text(encoding="utf-8") == "v3-c"
    assert not (managed / "rti_b.py").exists()
    assert mq.read_backup_manifest(tmp_path) == v12
    assert user_file.read_text(encoding="utf-8") == "mine"
    assert _transaction_residue(tmp_path) == []
