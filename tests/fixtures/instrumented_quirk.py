"""Fixture Quirk used to verify the self-report instrumentation pattern.

This is a minimal stand-in for a real Quirk device class; it is not loaded
by a running Home Assistant and does not implement zigpy quirks behavior.
"""

from __future__ import annotations

EZAIOT_QUIRK_VERSION = "1.2.0"


def _report_applied(device) -> None:
    try:
        from custom_components.ezaiot.quirk_runtime import report_applied

        report_applied(
            ieee=str(device.ieee),
            version=EZAIOT_QUIRK_VERSION,
            source_file=__file__,
        )
    except Exception:
        pass


class ReportingQuirkDevice:
    """Stand-in device class that reports when instantiated."""

    def __init__(self, ieee: str) -> None:
        self.ieee = ieee
        _report_applied(self)
