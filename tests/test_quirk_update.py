"""Tests for Quirk release checks, installation state and tracking."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.ezaiot import managed_quirks as mq
from custom_components.ezaiot import quirk_update
from custom_components.ezaiot.const import (
    DATA_QUIRK_UPDATE_UNSUB,
    DOMAIN,
)
from custom_components.ezaiot.quirk_release import (
    QuirkRelease,
    parse_release_manifest_bytes,
    validate_release_package,
)
from custom_components.ezaiot.quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
)
from custom_components.ezaiot.quirk_update import (
    CHECK_INTERVAL,
    QuirkUpdateError,
    QuirkUpdateService,
    async_start_update_tracking,
    async_stop_update_tracking,
)

QUIRK_NAME = "rti_tek_sthzb.py"
TOKEN_A = "a" * 64
TOKEN_B = "b" * 64


class FakeHass:
    """Minimal Home Assistant double with a real config directory."""

    def __init__(self, config_dir: Path) -> None:
        self.config = SimpleNamespace(config_dir=str(config_dir))
        self.data: dict[str, Any] = {}

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


class FakeStore:
    """In-memory replacement for Home Assistant's private Store."""

    def __init__(
        self,
        data: object = None,
        *,
        load_error: Exception | None = None,
        save_error: Exception | None = None,
    ) -> None:
        self.data = data
        self.load_error = load_error
        self.save_error = save_error
        self.saved: list[object] = []

    async def async_load(self) -> object:
        if self.load_error is not None:
            raise self.load_error
        return self.data

    async def async_save(self, data: object) -> None:
        if self.save_error is not None:
            raise self.save_error
        self.saved.append(data)
        self.data = data


class SequenceLoader:
    """Return queued source results or raise queued exceptions."""

    def __init__(self, *items: object) -> None:
        self.items = list(items)
        self.calls: list[object] = []

    async def __call__(self, hass: object) -> QuirkSourceResult:
        self.calls.append(hass)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]


def _package(version: str, files: dict[str, str]) -> mq.QuirkPackage:
    return mq.QuirkPackage(version=version, files=files)


def _release(
    version: str = "1.3.0",
    *,
    notes: str = "Fixes a device issue.",
    files: dict[str, str] | None = None,
) -> QuirkRelease:
    files = files or {QUIRK_NAME: f"QUIRK = '{version}'\n"}
    manifest_payload = {
        "manifest_version": 1,
        "version": version,
        "released_at": "2026-12-28T00:00:00Z",
        "notes": notes,
        "files": [
            {
                "name": name,
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "size": len(content.encode("utf-8")),
            }
            for name, content in sorted(files.items())
        ],
        "supported_devices": [
            {
                "manufacturer": "Rti-Tek",
                "model": "STHZB",
                "file": sorted(files)[0],
            }
        ],
    }
    manifest = parse_release_manifest_bytes(
        json.dumps(manifest_payload).encode("utf-8"),
        expected_version=version,
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content.encode("utf-8"))
    package = validate_release_package(buffer.getvalue(), manifest)
    return QuirkRelease(version=version, manifest=manifest, package=package)


def _ok(release: QuirkRelease) -> QuirkSourceResult:
    return QuirkSourceResult(
        status=QuirkSourceStatus.OK,
        package=release.package,
        release=release,
    )


def _deploy_base(config_dir: Path, version: str = "1.2.0") -> mq.ManagedManifest:
    return mq.deploy_package(
        config_dir,
        _package(version, {QUIRK_NAME: f"base {version}\n"}),
    )


async def _never_called(hass: object) -> QuirkSourceResult:
    raise AssertionError("source must not be loaded during initialize")


def test_initialize_reads_manifest_and_clears_restart_required(
    tmp_path: Path,
) -> None:
    """A new process records the installed version and clears restart need."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        store = FakeStore(
            {
                "restart_required": True,
                "pending_version": "1.2.0",
                "process_token": TOKEN_A,
            }
        )
        service = QuirkUpdateService(
            hass,
            source_loader=_never_called,
            store=store,
            process_token=TOKEN_B,
        )

        await service.async_initialize()

        assert service.installed_version == "1.2.0"
        assert service.latest_release_version is None
        assert service.available_version is None
        assert service.latest_version == "1.2.0"
        assert service.release_summary is None
        assert service.restart_required is False
        assert service.in_progress is False
        assert service.source_status is QuirkSourceStatus.NOT_CONFIGURED
        assert service.last_error is None
        assert store.saved == [
            {"restart_required": False, "pending_version": None}
        ]

    asyncio.run(scenario())


def test_initialize_keeps_restart_required_on_same_process_resetup(
    tmp_path: Path,
) -> None:
    """Unloading and setting up again in the same process keeps the marker."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        store = FakeStore(
            {
                "restart_required": True,
                "pending_version": "1.2.0",
                "process_token": TOKEN_A,
            }
        )
        for _ in range(2):
            service = QuirkUpdateService(
                hass,
                source_loader=_never_called,
                store=store,
                process_token=TOKEN_A,
            )
            await service.async_initialize()
            assert service.restart_required is True

        assert store.saved == []
        assert store.data == {
            "restart_required": True,
            "pending_version": "1.2.0",
            "process_token": TOKEN_A,
        }

    asyncio.run(scenario())


@pytest.mark.parametrize("stored_token", [None, "invalid"])
def test_initialize_keeps_restart_without_process_evidence(
    tmp_path: Path, stored_token: object
) -> None:
    """Missing or invalid evidence is preserved and seeded for a later boot."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        stored: dict[str, object] = {
            "restart_required": True,
            "pending_version": "1.2.0",
        }
        if stored_token is not None:
            stored["process_token"] = stored_token
        store = FakeStore(stored)
        service = QuirkUpdateService(
            hass,
            source_loader=_never_called,
            store=store,
            process_token=TOKEN_A,
        )

        await service.async_initialize()

        assert service.restart_required is True
        assert store.saved == [
            {
                "restart_required": True,
                "pending_version": "1.2.0",
                "process_token": TOKEN_A,
            }
        ]

        restarted = QuirkUpdateService(
            hass,
            source_loader=_never_called,
            store=store,
            process_token=TOKEN_B,
        )
        await restarted.async_initialize()
        assert restarted.restart_required is False

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("stored", "load_error"),
    (
        (None, None),
        ([], None),
        ("invalid", None),
        ({"restart_required": "yes"}, None),
        (None, RuntimeError("storage broken")),
    ),
)
def test_initialize_tolerates_missing_or_broken_state(
    tmp_path: Path, stored: object, load_error: Exception | None
) -> None:
    """Missing manifests and unusable stores never block setup."""

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        store = FakeStore(stored, load_error=load_error)
        service = QuirkUpdateService(
            hass, source_loader=_never_called, store=store
        )

        await service.async_initialize()

        assert service.installed_version is None
        assert service.latest_version is None
        assert service.restart_required is False
        assert store.saved == []

    asyncio.run(scenario())


def test_initialize_restart_clear_save_failure_keeps_marker(
    tmp_path: Path,
) -> None:
    """A failed clear write preserves the marker in memory and storage."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        store = FakeStore(
            {
                "restart_required": True,
                "pending_version": "1.2.0",
                "process_token": TOKEN_A,
            },
            save_error=RuntimeError("disk full"),
        )
        service = QuirkUpdateService(
            hass,
            source_loader=_never_called,
            store=store,
            process_token=TOKEN_B,
        )

        await service.async_initialize()

        assert service.installed_version == "1.2.0"
        assert service.restart_required is True
        assert store.saved == []

        store.save_error = None
        retry = QuirkUpdateService(
            hass,
            source_loader=_never_called,
            store=store,
            process_token=TOKEN_B,
        )
        await retry.async_initialize()
        assert retry.restart_required is False
        assert store.data == {
            "restart_required": False,
            "pending_version": None,
        }

    asyncio.run(scenario())


def test_initialize_token_seed_failure_keeps_marker(tmp_path: Path) -> None:
    """Legacy evidence cannot be recorded when the store write fails."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        store = FakeStore(
            {"restart_required": True, "pending_version": "1.2.0"},
            save_error=RuntimeError("disk full"),
        )
        service = QuirkUpdateService(
            FakeHass(tmp_path),
            source_loader=_never_called,
            store=store,
            process_token=TOKEN_A,
        )

        await service.async_initialize()

        assert service.restart_required is True
        assert store.saved == []

    asyncio.run(scenario())


def test_check_reports_newer_release_and_package_only_result(
    tmp_path: Path,
) -> None:
    """Checks publish verified releases and tolerate package-only results."""
    _deploy_base(tmp_path)
    release = _release("1.3.0", notes="  Fixes a device issue.  ")

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        loader = SequenceLoader(
            _ok(release),
            QuirkSourceResult(
                status=QuirkSourceStatus.OK,
                package=_package("1.4.0", {QUIRK_NAME: "new\n"}),
            ),
        )
        service = QuirkUpdateService(
            hass, source_loader=loader, store=FakeStore()
        )
        await service.async_initialize()

        await service.async_check()

        assert service.latest_release_version == "1.3.0"
        assert service.available_version == "1.3.0"
        assert service.latest_version == "1.3.0"
        assert service.release_summary == "Fixes a device issue."
        assert service.source_status is QuirkSourceStatus.OK
        assert service.last_error is None

        await service.async_check()

        assert service.latest_release_version == "1.4.0"
        assert service.available_version == "1.4.0"
        assert service.release_summary is None
        assert service.source_status is QuirkSourceStatus.OK
        assert loader.calls == [hass, hass]

    asyncio.run(scenario())


def test_check_without_installed_package_offers_latest(tmp_path: Path) -> None:
    """A checked release is offered when no managed package is installed."""
    release = _release("1.3.0")

    async def scenario() -> None:
        service = QuirkUpdateService(
            FakeHass(tmp_path),
            source_loader=SequenceLoader(_ok(release)),
            store=FakeStore(),
        )
        await service.async_initialize()
        await service.async_check()

        assert service.installed_version is None
        assert service.available_version == "1.3.0"
        assert service.latest_version == "1.3.0"

    asyncio.run(scenario())


def test_check_compares_versions_and_bounds_release_notes(
    tmp_path: Path,
) -> None:
    """Equal or older releases offer no update and summaries stay bounded."""
    _deploy_base(tmp_path, "1.2.0")
    equal = _release("1.2.0", notes="Already installed")
    older = _release("1.1.9", notes="Older")
    long_notes = "x" * 400
    newer = _release("1.3.0", notes=long_notes)
    blank_notes = _release("1.4.0", notes="  \n  ")

    async def scenario() -> None:
        loader = SequenceLoader(
            _ok(equal), _ok(older), _ok(newer), _ok(blank_notes)
        )
        service = QuirkUpdateService(
            FakeHass(tmp_path), source_loader=loader, store=FakeStore()
        )
        await service.async_initialize()

        await service.async_check()
        assert service.latest_release_version == "1.2.0"
        assert service.available_version is None
        assert service.latest_version == "1.2.0"
        assert service.release_summary is None

        await service.async_check()
        assert service.latest_release_version == "1.1.9"
        assert service.available_version is None
        assert service.latest_version == "1.2.0"
        assert service.release_summary is None

        await service.async_check()
        assert service.latest_release_version == "1.3.0"
        assert service.available_version == "1.3.0"
        assert service.release_summary == "x" * 255
        assert len(service.release_summary or "") == 255

        await service.async_check()
        assert service.available_version == "1.4.0"
        assert service.release_summary is None

    asyncio.run(scenario())


def test_check_not_configured_clears_previous_release(tmp_path: Path) -> None:
    """An unconfigured source removes any previously checked update."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        loader = SequenceLoader(
            _ok(_release("1.3.0")),
            QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED),
        )
        service = QuirkUpdateService(
            FakeHass(tmp_path), source_loader=loader, store=FakeStore()
        )
        await service.async_initialize()
        await service.async_check()
        assert service.available_version == "1.3.0"

        await service.async_check()

        assert service.source_status is QuirkSourceStatus.NOT_CONFIGURED
        assert service.latest_release_version is None
        assert service.available_version is None
        assert service.latest_version == "1.2.0"
        assert service.release_summary is None
        assert service.last_error is None

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "failed_result",
    (
        QuirkSourceResult(status=QuirkSourceStatus.ERROR),
        RuntimeError("network secret"),
        object(),
        QuirkSourceResult(status=QuirkSourceStatus.OK),
        QuirkSourceResult(
            status=QuirkSourceStatus.OK,
            package=_package("bad", {QUIRK_NAME: "broken\n"}),
        ),
        QuirkSourceResult(
            status=QuirkSourceStatus.OK,
            package=_package("1.4.0", {QUIRK_NAME: "mismatch\n"}),
            release=_release("1.5.0"),
        ),
        QuirkSourceResult(
            status=QuirkSourceStatus.OK,
            package=_release("1.4.0").package,
            release=object(),  # type: ignore[arg-type]
        ),
    ),
)
def test_check_failure_preserves_last_release(
    tmp_path: Path, failed_result: object
) -> None:
    """Failed checks record an error without discarding a known update."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        loader = SequenceLoader(_ok(_release("1.3.0")), failed_result)
        service = QuirkUpdateService(
            FakeHass(tmp_path), source_loader=loader, store=FakeStore()
        )
        await service.async_initialize()
        await service.async_check()

        await service.async_check()

        assert service.source_status is QuirkSourceStatus.ERROR
        assert service.last_error in {
            "source_error",
            "invalid_source_result",
        }
        assert service.latest_release_version == "1.3.0"
        assert service.available_version == "1.3.0"
        assert service.latest_version == "1.3.0"
        assert service.installed_version == "1.2.0"

    asyncio.run(scenario())


def test_install_deploys_checked_release_and_marks_restart(
    tmp_path: Path,
) -> None:
    """Installing swaps managed files, retains a backup and awaits restart."""
    _deploy_base(tmp_path, "1.2.0")
    release = _release(
        "1.3.0",
        files={
            "rti_new.py": "new\n",
            QUIRK_NAME: "updated\n",
        },
    )

    async def scenario() -> None:
        hass = FakeHass(tmp_path)
        store = FakeStore()
        service = QuirkUpdateService(
            hass,
            source_loader=SequenceLoader(_ok(release)),
            store=store,
            process_token=TOKEN_A,
        )
        await service.async_initialize()
        await service.async_check()
        transitions: list[bool] = []
        remove = service.add_listener(
            lambda: transitions.append(service.in_progress)
        )

        with pytest.raises(QuirkUpdateError) as wrong_version:
            await service.async_install("9.9.9")
        assert wrong_version.value.code == "invalid_install_version"
        assert transitions == []
        assert store.saved == []
        assert service.installed_version == "1.2.0"

        installed = await service.async_install("1.3.0")

        assert installed == "1.3.0"
        assert transitions == [True, False]
        assert service.installed_version == "1.3.0"
        assert service.latest_release_version == "1.3.0"
        assert service.available_version is None
        assert service.latest_version == "1.3.0"
        assert service.release_summary is None
        assert service.restart_required is True
        assert service.in_progress is False
        assert service.source_status is QuirkSourceStatus.OK
        assert service.last_error is None
        assert store.saved == [
            {
                "restart_required": True,
                "pending_version": "1.3.0",
                "process_token": TOKEN_A,
            }
        ]
        active = mq.read_manifest(tmp_path)
        assert active is not None
        assert active.version == "1.3.0"
        managed = mq.managed_directory_path(tmp_path)
        assert (managed / "rti_new.py").read_text(encoding="utf-8") == "new\n"
        assert (managed / QUIRK_NAME).read_text(encoding="utf-8") == "updated\n"
        backup = mq.read_backup_manifest(tmp_path)
        assert backup is not None
        assert backup.version == "1.2.0"

        with pytest.raises(QuirkUpdateError) as no_update:
            await service.async_install()
        assert no_update.value.code == "no_update_available"
        assert transitions == [True, False]
        remove()

    asyncio.run(scenario())


def test_install_without_newer_release_is_rejected(tmp_path: Path) -> None:
    """Nothing is deployed when no checked newer release exists."""
    _deploy_base(tmp_path)

    async def scenario() -> None:
        store = FakeStore()
        service = QuirkUpdateService(
            FakeHass(tmp_path),
            source_loader=SequenceLoader(
                _ok(_release("1.2.0")),
            ),
            store=store,
        )
        await service.async_initialize()

        with pytest.raises(QuirkUpdateError) as before_check:
            await service.async_install()
        assert before_check.value.code == "no_update_available"

        await service.async_check()
        with pytest.raises(QuirkUpdateError) as same_version:
            await service.async_install()
        assert same_version.value.code == "no_update_available"
        assert store.saved == []
        assert service.in_progress is False
        assert mq.read_manifest(tmp_path) is not None
        assert mq.read_manifest(tmp_path).version == "1.2.0"  # type: ignore[union-attr]

    asyncio.run(scenario())


def test_install_deployment_failure_preserves_state(tmp_path: Path) -> None:
    """A refused deployment leaves files, versions and checks intact."""
    _deploy_base(tmp_path)
    managed = mq.managed_directory_path(tmp_path)
    (managed / "rti_new.py").write_text("user file", encoding="utf-8")
    release = _release(
        "1.3.0",
        files={"rti_new.py": "new\n", QUIRK_NAME: "updated\n"},
    )

    async def scenario() -> None:
        store = FakeStore()
        service = QuirkUpdateService(
            FakeHass(tmp_path),
            source_loader=SequenceLoader(_ok(release)),
            store=store,
        )
        await service.async_initialize()
        await service.async_check()
        transitions: list[bool] = []
        service.add_listener(lambda: transitions.append(service.in_progress))

        with pytest.raises(QuirkUpdateError) as exc_info:
            await service.async_install()

        assert exc_info.value.code == "quirk_install_failed"
        assert transitions == [True, False]
        assert service.installed_version == "1.2.0"
        assert service.available_version == "1.3.0"
        assert service.restart_required is False
        assert service.in_progress is False
        assert service.last_error == "install_failed"
        assert store.saved == []
        assert (managed / "rti_new.py").read_text(encoding="utf-8") == "user file"
        assert (managed / QUIRK_NAME).read_text(encoding="utf-8") == "base 1.2.0\n"
        assert mq.read_backup_manifest(tmp_path) is None

    asyncio.run(scenario())


def test_install_store_failure_rolls_back_files(tmp_path: Path) -> None:
    """If restart state cannot be persisted, deployed files are rolled back."""
    _deploy_base(tmp_path)
    managed = mq.managed_directory_path(tmp_path)
    release = _release(
        "1.3.0",
        files={"rti_new.py": "new\n", QUIRK_NAME: "updated\n"},
    )

    async def scenario() -> None:
        store = FakeStore()
        service = QuirkUpdateService(
            FakeHass(tmp_path),
            source_loader=SequenceLoader(_ok(release)),
            store=store,
        )
        await service.async_initialize()
        await service.async_check()
        store.save_error = RuntimeError("disk full")

        with pytest.raises(QuirkUpdateError) as exc_info:
            await service.async_install()

        assert exc_info.value.code == "quirk_update_state_unavailable"
        assert service.installed_version == "1.2.0"
        assert service.available_version == "1.3.0"
        assert service.latest_version == "1.3.0"
        assert service.restart_required is False
        assert service.in_progress is False
        assert service.last_error == "state_unavailable"
        assert store.saved == []
        active = mq.read_manifest(tmp_path)
        assert active is not None
        assert active.version == "1.2.0"
        assert (managed / QUIRK_NAME).read_text(encoding="utf-8") == "base 1.2.0\n"
        assert (managed / "rti_new.py").exists() is False
        swapped = mq.read_backup_manifest(tmp_path)
        assert swapped is not None
        assert swapped.version == "1.3.0"

    asyncio.run(scenario())


def test_install_reports_deployed_version_when_rollback_also_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed recovery exposes the real on-disk version and restart need."""
    _deploy_base(tmp_path)
    release = _release("1.3.0")

    def fail_rollback(config_dir: Path) -> mq.ManagedManifest:
        raise mq.QuirkDeploymentError("quirk_rollback_failed")

    async def scenario() -> None:
        store = FakeStore()
        service = QuirkUpdateService(
            FakeHass(tmp_path),
            source_loader=SequenceLoader(_ok(release)),
            store=store,
        )
        await service.async_initialize()
        await service.async_check()
        store.save_error = RuntimeError("disk full")
        monkeypatch.setattr(quirk_update, "rollback_package", fail_rollback)

        with pytest.raises(QuirkUpdateError) as exc_info:
            await service.async_install()

        assert exc_info.value.code == "quirk_update_state_unavailable"
        assert service.installed_version == "1.3.0"
        assert service.available_version is None
        assert service.latest_version == "1.3.0"
        assert service.restart_required is True
        assert service.in_progress is False
        assert service.last_error == "state_unavailable"
        active = mq.read_manifest(tmp_path)
        assert active is not None
        assert active.version == "1.3.0"

    asyncio.run(scenario())


def test_concurrent_install_deploys_only_once(tmp_path: Path) -> None:
    """A second install request waits and then finds nothing left to install."""
    _deploy_base(tmp_path)
    release = _release("1.3.0")

    class GatedHass(FakeHass):
        def __init__(self, config_dir: Path) -> None:
            super().__init__(config_dir)
            self.started = asyncio.Event()
            self.release_gate = asyncio.Event()
            self.deploy_calls = 0

        async def async_add_executor_job(
            self, func: Any, *args: Any
        ) -> Any:
            if getattr(func, "__name__", "") == "deploy_package":
                self.deploy_calls += 1
                self.started.set()
                await self.release_gate.wait()
            return func(*args)

    async def scenario() -> None:
        hass = GatedHass(tmp_path)
        store = FakeStore()
        service = QuirkUpdateService(
            hass,
            source_loader=SequenceLoader(_ok(release)),
            store=store,
        )
        await service.async_initialize()
        await service.async_check()

        first = asyncio.create_task(service.async_install())
        await asyncio.wait_for(hass.started.wait(), timeout=2)
        second = asyncio.create_task(service.async_install())
        await asyncio.sleep(0)
        assert not second.done()
        assert service.in_progress is True
        hass.release_gate.set()

        assert await first == "1.3.0"
        with pytest.raises(QuirkUpdateError) as exc_info:
            await second

        assert exc_info.value.code == "no_update_available"
        assert hass.deploy_calls == 1
        assert len(store.saved) == 1
        assert service.installed_version == "1.3.0"
        assert service.in_progress is False

    asyncio.run(scenario())


def test_listeners_are_isolated_and_removable(tmp_path: Path) -> None:
    """Listener failures are contained and removal is idempotent."""
    loader = SequenceLoader(
        QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED),
        QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED),
    )

    async def scenario() -> None:
        service = QuirkUpdateService(
            FakeHass(tmp_path), source_loader=loader, store=FakeStore()
        )
        await service.async_initialize()
        good_calls: list[QuirkSourceStatus] = []

        def bad_listener() -> None:
            raise RuntimeError("listener failed")

        def good_listener() -> None:
            good_calls.append(service.source_status)

        remove_bad = service.add_listener(bad_listener)
        remove_good = service.add_listener(good_listener)

        await service.async_check()
        assert good_calls == [QuirkSourceStatus.NOT_CONFIGURED]

        remove_good()
        remove_good()
        await service.async_check()
        assert good_calls == [QuirkSourceStatus.NOT_CONFIGURED]

        remove_bad()

    asyncio.run(scenario())


class TrackingHass:
    """Minimal hass double for scheduling tests."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.tasks: list[tuple[Any, str]] = []

    def async_create_background_task(self, coro: Any, name: str) -> None:
        self.tasks.append((coro, name))


class FakeEntry:
    """Entry double capturing background tasks."""

    def __init__(self) -> None:
        self.tasks: list[tuple[Any, str]] = []

    def async_create_background_task(
        self, hass: object, coro: Any, name: str
    ) -> None:
        self.tasks.append((coro, name))


class FakeTrackingService:
    """Service double counting checks."""

    def __init__(self) -> None:
        self.checks = 0

    async def async_check(self) -> None:
        self.checks += 1


def test_tracking_runs_initial_check_and_six_hour_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Setup schedules an immediate check and a six-hour periodic check."""
    registrations: list[tuple[object, Any, timedelta, str]] = []
    unsub_calls: list[str] = []

    def fake_track(
        hass: object, action: Any, interval: timedelta, *, name: str
    ) -> Any:
        registrations.append((hass, action, interval, name))

        def unsub() -> None:
            unsub_calls.append(name)

        return unsub

    monkeypatch.setattr(
        quirk_update, "async_track_time_interval", fake_track
    )

    async def scenario() -> None:
        hass = TrackingHass()
        entry = FakeEntry()
        service = FakeTrackingService()

        async_start_update_tracking(hass, entry, service)  # type: ignore[arg-type]

        assert len(registrations) == 1
        registered_hass, action, interval, name = registrations[0]
        assert registered_hass is hass
        assert interval == CHECK_INTERVAL == timedelta(hours=6)
        assert name == "ezaiot quirk release check"
        assert callable(hass.data[DOMAIN][DATA_QUIRK_UPDATE_UNSUB])
        assert len(entry.tasks) == 1
        coro, task_name = entry.tasks.pop(0)
        assert task_name == "ezaiot initial quirk release check"
        assert service.checks == 0

        await coro
        assert service.checks == 1

        await action(datetime(2026, 12, 28, tzinfo=UTC))
        assert service.checks == 2

        async_stop_update_tracking(hass)  # type: ignore[arg-type]
        assert unsub_calls == [name]
        assert DATA_QUIRK_UPDATE_UNSUB not in hass.data[DOMAIN]
        async_stop_update_tracking(hass)  # type: ignore[arg-type]
        assert unsub_calls == [name]

    asyncio.run(scenario())


def test_tracking_replaces_previous_unsub_when_started_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Repeated setup cancels the old interval before storing a new one."""
    unsub_calls: list[int] = []
    count = 0

    def fake_track(*args: object, **kwargs: object) -> Any:
        nonlocal count
        count += 1
        identifier = count

        def unsub() -> None:
            unsub_calls.append(identifier)

        return unsub

    monkeypatch.setattr(
        quirk_update, "async_track_time_interval", fake_track
    )

    async def scenario() -> None:
        hass = TrackingHass()
        entry = FakeEntry()
        service = FakeTrackingService()

        async_start_update_tracking(hass, entry, service)  # type: ignore[arg-type]
        first_unsub = hass.data[DOMAIN][DATA_QUIRK_UPDATE_UNSUB]
        await entry.tasks.pop(0)[0]

        async_start_update_tracking(hass, entry, service)  # type: ignore[arg-type]

        assert unsub_calls == [1]
        assert hass.data[DOMAIN][DATA_QUIRK_UPDATE_UNSUB] is not first_unsub
        await entry.tasks.pop(0)[0]
        assert service.checks == 2

        async_stop_update_tracking(hass)  # type: ignore[arg-type]
        assert unsub_calls == [1, 2]

    asyncio.run(scenario())


def test_tracking_falls_back_to_hass_background_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Entries without the helper still get the initial check scheduled."""
    monkeypatch.setattr(
        quirk_update,
        "async_track_time_interval",
        lambda *args, **kwargs: lambda: None,
    )

    async def scenario() -> None:
        hass = TrackingHass()
        entry = SimpleNamespace()
        service = FakeTrackingService()

        async_start_update_tracking(hass, entry, service)  # type: ignore[arg-type]

        assert len(hass.tasks) == 1
        coro, name = hass.tasks.pop(0)
        assert name == "ezaiot initial quirk release check"
        await coro
        assert service.checks == 1
        async_stop_update_tracking(hass)  # type: ignore[arg-type]
        async_stop_update_tracking(SimpleNamespace(data={}))  # type: ignore[arg-type]

    asyncio.run(scenario())
