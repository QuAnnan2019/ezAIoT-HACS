"""Validate repository metadata and static integration assets."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION_DIR = ROOT / "custom_components" / "ezaiot"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_hacs_metadata() -> None:
    """Check the HACS repository metadata."""
    hacs = _load_json(ROOT / "hacs.json")
    assert hacs["name"] == "ezAIoT"
    assert hacs["render_readme"] is True
    assert hacs["homeassistant"] == "2026.11.0"


def test_manifest_metadata() -> None:
    """Check the integration manifest required by Home Assistant and HACS."""
    manifest = _load_json(INTEGRATION_DIR / "manifest.json")
    assert manifest["domain"] == "ezaiot"
    assert manifest["name"] == "ezAIoT"
    assert manifest["config_flow"] is True
    assert manifest["dependencies"] == ["panel_custom", "websocket_api"]
    assert manifest["iot_class"] == "local_polling"
    assert manifest["requirements"] == []
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["documentation"].startswith("https://github.com/")
    assert manifest["issue_tracker"].startswith("https://github.com/")
    assert manifest["issue_tracker"].endswith("/issues")
    assert isinstance(manifest["codeowners"], list)
    assert manifest["codeowners"]
    for owner in manifest["codeowners"]:
        assert re.fullmatch(
            r"@[A-Za-z0-9-]+(?:/[A-Za-z0-9._-]+)?", owner
        )


def test_brand_icons_are_valid_pngs() -> None:
    """Brand placeholders are valid PNG files with the agreed sizes."""
    brand = INTEGRATION_DIR / "brand"
    expected_sizes = {
        "icon.png": 256,
        "icon@2x.png": 512,
        "dark_icon.png": 256,
        "dark_icon@2x.png": 512,
    }
    for name, size in expected_sizes.items():
        data = (brand / name).read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        assert len(data) > 32
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (size, size)


def test_integration_version_stays_in_sync() -> None:
    """Keep the manifest version and integration constant identical."""
    manifest = _load_json(INTEGRATION_DIR / "manifest.json")
    source = (INTEGRATION_DIR / "const.py").read_text(encoding="utf-8")
    match = re.search(
        r'^INTEGRATION_VERSION: Final = "([^"]+)"$', source, re.MULTILINE
    )
    assert match is not None
    assert match.group(1) == manifest["version"]


def test_translations_match_strings() -> None:
    """English translations mirror the source strings file."""
    strings = _load_json(INTEGRATION_DIR / "strings.json")
    english = _load_json(INTEGRATION_DIR / "translations" / "en.json")
    assert strings == english
    assert strings["config"]["abort"]["already_configured"]


def test_panel_module_entrypoint() -> None:
    """The panel script defines the custom element and status command."""
    source = (INTEGRATION_DIR / "frontend" / "ezaiot-panel.js").read_text(
        encoding="utf-8"
    )
    model = (INTEGRATION_DIR / "frontend" / "panel-model.js").read_text(
        encoding="utf-8"
    )
    assert 'customElements.define("ezaiot-panel"' in source
    assert 'from "./panel-model.js"' in source
    assert "ezaiot/status" in model
