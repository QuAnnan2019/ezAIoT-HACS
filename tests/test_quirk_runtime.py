"""Tests for the in-memory Quirk self-report registry."""

from __future__ import annotations

from types import ModuleType

IEEE = "00:11:22:33:44:55:66:77"
SOURCE = "/config/zha_quirks/ezaiot/rti_tek_sthzb.py"


def test_report_and_snapshot(quirk_runtime: ModuleType) -> None:
    """A valid report is stored and returned by snapshot."""
    quirk_runtime.clear()
    assert quirk_runtime.report_applied(IEEE, "1.2.0", SOURCE) is True
    snapshot = quirk_runtime.snapshot()
    record = snapshot[IEEE]
    assert record.ieee == IEEE
    assert record.version == "1.2.0"
    assert record.source_file == SOURCE
    assert record.reported_at > 0


def test_report_strips_whitespace(quirk_runtime: ModuleType) -> None:
    """Surrounding whitespace is removed from reported values."""
    quirk_runtime.clear()
    assert quirk_runtime.report_applied(f"  {IEEE}  ", " 1.2.0 ", f" {SOURCE} ") is True
    record = quirk_runtime.snapshot()[IEEE]
    assert record.version == "1.2.0"
    assert record.source_file == SOURCE


def test_repeat_report_overwrites(quirk_runtime: ModuleType) -> None:
    """The latest report for a device replaces the previous one."""
    quirk_runtime.clear()
    assert quirk_runtime.report_applied(IEEE, "1.2.0", SOURCE) is True
    first = quirk_runtime.snapshot()[IEEE]
    assert quirk_runtime.report_applied(IEEE, "1.3.0", SOURCE) is True
    second = quirk_runtime.snapshot()[IEEE]
    assert second.version == "1.3.0"
    assert second.reported_at >= first.reported_at


def test_invalid_input_is_ignored_without_raising(quirk_runtime: ModuleType) -> None:
    """Reporting must never raise on malformed Quirk input."""
    quirk_runtime.clear()
    cases = (
        (None, "1.2.0", SOURCE),
        (IEEE, None, SOURCE),
        (IEEE, "1.2.0", None),
        ("", "1.2.0", SOURCE),
        ("   ", "1.2.0", SOURCE),
        (IEEE, "", SOURCE),
        (IEEE, "1.2.0", "   "),
        (123, "1.2.0", SOURCE),
        ("x" * 129, "1.2.0", SOURCE),
        (IEEE, "1" * 65, SOURCE),
        (IEEE, "1.2.0", "y" * 513),
    )
    for ieee, version, source in cases:
        assert quirk_runtime.report_applied(ieee, version, source) is False
    assert quirk_runtime.snapshot() == {}


def test_snapshot_returns_a_copy(quirk_runtime: ModuleType) -> None:
    """Mutating the returned snapshot does not change the registry."""
    quirk_runtime.clear()
    assert quirk_runtime.report_applied(IEEE, "1.2.0", SOURCE) is True
    snapshot = quirk_runtime.snapshot()
    snapshot.clear()
    assert IEEE in quirk_runtime.snapshot()


def test_clear_removes_all_reports(quirk_runtime: ModuleType) -> None:
    """clear() empties the registry."""
    quirk_runtime.clear()
    quirk_runtime.report_applied(IEEE, "1.2.0", SOURCE)
    quirk_runtime.clear()
    assert quirk_runtime.snapshot() == {}
