"""Constants for the ezAIoT integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "ezaiot"
TITLE: Final = "ezAIoT"
INTEGRATION_VERSION: Final = "0.1.0"

DATA_ENTRIES: Final = "ezaiot_entries"
DATA_PANEL_STATIC_REGISTERED: Final = "ezaiot_panel_static_registered"
DATA_PANEL_REGISTERED: Final = "ezaiot_panel_registered"
DATA_WEBSOCKET_REGISTERED: Final = "ezaiot_websocket_registered"
DATA_QUIRK_SOURCE_STATUS: Final = "ezaiot_quirk_source_status"
DATA_RESTART_MANAGER: Final = "ezaiot_restart_manager"
DATA_RESTART_STATE: Final = "ezaiot_restart_state"

PANEL_URL_PATH: Final = "ezaiot"
PANEL_COMPONENT_NAME: Final = "ezaiot-panel"
PANEL_ICON: Final = "mdi:zigbee"
PANEL_MODULE_URL: Final = (
    f"/ezaiot-panel/ezaiot-panel.js?v={INTEGRATION_VERSION}"
)

MANAGED_QUIRK_DIRNAME: Final = "zha_quirks"
MANAGED_QUIRK_SUBDIRNAME: Final = "ezaiot"
MANIFEST_FILENAME: Final = ".ezaiot-manifest.json"
BACKUP_DIRNAME: Final = ".ezaiot-backup"
BACKUP_MANIFEST_FILENAME: Final = "manifest.json"
EXPECTED_QUIRK_PATH: Final = "/config/zha_quirks/ezaiot/"
MAX_QUIRK_FILES: Final = 32
MAX_QUIRK_FILE_BYTES: Final = 512 * 1024
SUPPORT_EMAIL: Final = "support@ezaiot.com"
