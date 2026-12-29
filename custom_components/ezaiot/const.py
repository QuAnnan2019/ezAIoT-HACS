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
DATA_QUIRK_UPDATE_SERVICE: Final = "ezaiot_quirk_update_service"
DATA_QUIRK_UPDATE_UNSUB: Final = "ezaiot_quirk_update_unsub"

PLATFORMS: Final = ["update"]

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

# Independent Quirk Release source repository in GitHub owner/repository form.
# An empty value explicitly disables the source and reports it as
# not_configured; the default points to the managed Quirk release repository.
QUIRK_RELEASE_REPOSITORY: Final = "quannan2019/zigbee-quircks"

# A Release contains one ZIP asset with this prefix; the catalog lives inside
# the ZIP alongside the root-level Python Quirk files.
RELEASE_PACKAGE_PREFIX: Final = "ezaiot-zha-managed-quirks-v"
RELEASE_CATALOG_NAME: Final = "ezaiot-managed-quirks.json"
RELEASE_CATALOG_SCHEMA_VERSION: Final = 1
RELEASE_MAX_CATALOG_BYTES: Final = 64 * 1024
RELEASE_MAX_PACKAGE_BYTES: Final = 2 * 1024 * 1024
# ZIP entry and decompressed-size limits include the embedded catalog.
RELEASE_MAX_PACKAGE_ENTRIES: Final = MAX_QUIRK_FILES + 1
RELEASE_MAX_UNCOMPRESSED_BYTES: Final = 8 * 1024 * 1024
RELEASE_MAX_METADATA_BYTES: Final = 256 * 1024
# GitHub Release body is truncated to this many Unicode code points before it
# is stored in ReleaseManifest.notes; the Update entity further bounds the
# summary it displays.
RELEASE_MAX_NOTES_LENGTH: Final = 1024
# Maximum number of catalog device signatures (manufacturer/model pairs). A
# single Python Quirk file may serve more than one signature; the file count
# itself stays bounded by MAX_QUIRK_FILES.
RELEASE_MAX_DEVICE_SIGNATURES: Final = 256
RELEASE_MAX_ASSETS: Final = 64
RELEASE_REQUEST_TIMEOUT_SECONDS: Final = 30
QUIRK_UPDATE_CHECK_INTERVAL_HOURS: Final = 6
