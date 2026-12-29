"""Release metadata, packaging rehearsal and placeholder documentation checks."""

from __future__ import annotations

import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "validate_release.py"
COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "node_modules",
)


def _copy_repo(tmp_path: Path) -> Path:
    target = tmp_path / "repo"
    shutil.copytree(ROOT, target, ignore=COPY_IGNORE)
    return target


def _load_validator() -> ModuleType:
    module_name = "validate_release_under_test"
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _write_png(path: Path, size: int) -> None:
    def chunk(marker: bytes, data: bytes) -> bytes:
        checksum = zlib.crc32(marker + data)
        return (
            struct.pack(">I", len(data))
            + marker
            + data
            + struct.pack(">I", checksum)
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    row = b"\x00" + b"\x00" * (size * 3)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(row * size))
        + chunk(b"IEND", b"")
    )


def _clear_other_placeholders(repo: Path) -> None:
    brand = repo / "custom_components" / "ezaiot" / "brand"
    for name, size in {
        "icon.png": 256,
        "icon@2x.png": 512,
        "dark_icon.png": 256,
        "dark_icon@2x.png": 512,
    }.items():
        _write_png(brand / name, size)

    model_path = (
        repo
        / "custom_components"
        / "ezaiot"
        / "frontend"
        / "panel-model.js"
    )
    model_path.write_text(
        model_path.read_text(encoding="utf-8").replace(
            "AMAZON_PLACEHOLDER_URL", "AMAZON_PRODUCT_URL"
        ),
        encoding="utf-8",
    )

    en_js_path = (
        repo
        / "custom_components"
        / "ezaiot"
        / "frontend"
        / "translations"
        / "en.js"
    )
    en_js_path.write_text(
        en_js_path.read_text(encoding="utf-8").replace(
            "(placeholder)", ""
        ),
        encoding="utf-8",
    )
    (repo / "LICENSE").write_text("Test license.\n", encoding="utf-8")


def _run_check_only(
    repo: Path, *, strict: bool
) -> subprocess.CompletedProcess[str]:
    args = [
        sys.executable,
        str(SCRIPT),
        "--root",
        str(repo),
        "--check-only",
    ]
    if strict:
        args.append("--strict")
    return subprocess.run(
        args,
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def test_release_validator_cli_passes_and_rehearses_package(
    tmp_path: Path,
) -> None:
    """The validator passes on a clean copy and leaves no zip in the tree."""
    repo = _copy_repo(tmp_path)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(repo)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Release validation passed: version 0.1.0" in result.stdout
    assert "WARN:" in result.stdout
    assert "Package rehearsal passed:" in result.stdout
    assert "temporary copy removed" in result.stdout
    assert list(repo.rglob("*.zip")) == []
    assert not (
        repo / "custom_components" / "ezaiot" / "__pycache__"
    ).exists()


def test_release_validator_check_only_and_strict_options(
    tmp_path: Path,
) -> None:
    """--check-only skips packaging and --strict rejects placeholders."""
    repo = _copy_repo(tmp_path)
    check_only = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--root",
            str(repo),
            "--check-only",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_only.returncode == 0, check_only.stderr
    assert "Package rehearsal skipped (--check-only)." in check_only.stdout

    manifest_path = (
        repo / "custom_components" / "ezaiot" / "manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documentation"] = "https://github.com/your-org/ezaiot-hacs"
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    strict = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--root",
            str(repo),
            "--strict",
            "--check-only",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert strict.returncode == 1
    assert "pre-release placeholder remains" in strict.stderr
    assert (
        "manifest.json documentation/issue_tracker/codeowners "
        "still use your-org placeholders"
    ) in strict.stderr


def test_release_validator_warns_for_demo_icon_and_temporary_device_rule(
    tmp_path: Path,
) -> None:
    """Current demo SVG and manufacturer rule are reported as placeholders."""
    repo = _copy_repo(tmp_path)
    result = _run_check_only(repo, strict=False)

    assert result.returncode == 0, result.stderr
    assert (
        "WARN: assets/icon.svg is still the provisional demo icon"
        in result.stdout
    )
    assert (
        "WARN: device_status.py still uses the provisional Rti-Tek "
        "manufacturer rule"
    ) in result.stdout
    assert "QUIRK_RELEASE_REPOSITORY" not in result.stdout


def test_quirk_release_repository_is_configured(tmp_path: Path) -> None:
    """The real Quirk repository is configured and no longer a placeholder."""
    const_text = (
        ROOT / "custom_components" / "ezaiot" / "const.py"
    ).read_text(encoding="utf-8")
    assert (
        'QUIRK_RELEASE_REPOSITORY: Final = "quannan2019/zigbee-quircks"'
        in const_text
    )

    repo = _copy_repo(tmp_path)
    result = _run_check_only(repo, strict=False)

    assert result.returncode == 0, result.stderr
    assert "QUIRK_RELEASE_REPOSITORY" not in result.stdout


def test_strict_keeps_demo_icon_and_temporary_device_rule_blocked(
    tmp_path: Path,
) -> None:
    """Each placeholder blocks strict independently after other cleanup."""
    repo = _copy_repo(tmp_path)
    _clear_other_placeholders(repo)

    strict = _run_check_only(repo, strict=True)
    assert strict.returncode == 1
    placeholder_errors = [
        line
        for line in strict.stderr.splitlines()
        if "pre-release placeholder remains:" in line
    ]
    assert placeholder_errors == [
        "ERROR: pre-release placeholder remains: assets/icon.svg is still "
        "the provisional demo icon",
        "ERROR: pre-release placeholder remains: device_status.py still "
        "uses the provisional Rti-Tek manufacturer rule",
    ]

    svg_path = repo / "assets" / "icon.svg"
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        "<title>ezAIoT</title><text>Rti-Tek</text></svg>\n",
        encoding="utf-8",
    )
    after_svg = _run_check_only(repo, strict=True)
    assert after_svg.returncode == 1
    assert "assets/icon.svg" not in after_svg.stderr

    device_status_path = (
        repo / "custom_components" / "ezaiot" / "device_status.py"
    )
    source = device_status_path.read_text(encoding="utf-8")
    start = source.index("def is_ezaiot_device(")
    end = source.index("\n\ndef build_panel_devices(", start)
    source = (
        source[:start]
        + "def _matches_provisional_manufacturer(value: str | None) -> bool:\n"
        + "    return value == PROVISIONAL_EZAIOT_MANUFACTURER\n\n\n"
        + "def is_ezaiot_device(manufacturer: str | None, model: str | None) -> bool:\n"
        + "    candidate = manufacturer\n"
        + "    return _matches_provisional_manufacturer(candidate)\n"
        + source[end:]
    )
    device_status_path.write_text(source, encoding="utf-8")

    after_wrapped_rule = _run_check_only(repo, strict=True)
    assert after_wrapped_rule.returncode == 1
    assert (
        "pre-release placeholder remains: device_status.py still uses the "
        "provisional Rti-Tek manufacturer rule"
    ) in after_wrapped_rule.stderr

    source = device_status_path.read_text(encoding="utf-8")
    old_constant = (
        'PROVISIONAL_EZAIOT_MANUFACTURER: Final = "Rti-Tek"'
    )
    assert old_constant in source
    source = source.replace(
        old_constant,
        'SUPPORTED_MODELS_BY_MANUFACTURER: Final = {\n'
        '    "Rti-Tek": frozenset({"STHZB"}),\n'
        "}",
    )
    source = source.replace(
        'PROVISIONAL_DEVICE_IDENTIFICATION_RULE: Final = '
        '"manufacturer_only"\n',
        "",
    )
    start = source.index("def _matches_provisional_manufacturer(")
    end = source.index("\ndef build_panel_devices(", start)
    source = source.replace(
        source[start:end],
        "def is_ezaiot_device(manufacturer: str | None, model: str | None) -> bool:\n"
        "    if manufacturer not in SUPPORTED_MODELS_BY_MANUFACTURER:\n"
        "        return False\n"
        "    return model in SUPPORTED_MODELS_BY_MANUFACTURER[manufacturer]\n",
    )
    device_status_path.write_text(source, encoding="utf-8")

    after_device = _run_check_only(repo, strict=True)
    assert after_device.returncode == 0, (
        after_device.stdout + after_device.stderr
    )
    assert "Release validation passed: version 0.1.0, 0 warning(s)." in (
        after_device.stdout
    )


def test_strict_rejects_missing_root_icon(tmp_path: Path) -> None:
    """Removing the provisional root icon cannot clear the release gate."""
    repo = _copy_repo(tmp_path)
    _clear_other_placeholders(repo)
    (repo / "assets" / "icon.svg").unlink()

    result = _run_check_only(repo, strict=True)

    assert result.returncode == 1
    assert "missing required release asset: assets/icon.svg" in result.stderr


def test_release_validator_reports_structural_errors(
    tmp_path: Path,
) -> None:
    """Broken versions, caches, links, assets and missing docs are errors."""
    repo = _copy_repo(tmp_path)
    manifest_path = (
        repo / "custom_components" / "ezaiot" / "manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = "9.9.9"
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    cache_dir = (
        repo / "custom_components" / "ezaiot" / "__pycache__"
    )
    cache_dir.mkdir()
    (cache_dir / "leak.pyc").write_bytes(b"cache")

    readme = repo / "README.md"
    readme.write_text(
        readme.read_text(encoding="utf-8")
        + "\n[Broken](docs/does-not-exist.md)\n",
        encoding="utf-8",
    )
    (repo / "custom_components" / "ezaiot" / "brand" / "icon.png").write_bytes(
        b"not-a-png"
    )
    (repo / "docs" / "i18n.md").unlink()

    validator = _load_validator()
    result = validator.validate_repository(repo)
    errors = "\n".join(result.errors)

    assert result.ok is False
    assert "version mismatch" in errors
    assert "forbidden directory in integration package" in errors
    assert "README links to missing file: docs/does-not-exist.md" in errors
    assert "brand/icon.png is not a valid PNG file" in errors
    assert "missing required file: docs/i18n.md" in errors


def test_release_checklist_documents_placeholders_and_steps() -> None:
    """The checklist lists pre-release placeholders and real-device steps."""
    checklist = (ROOT / "docs" / "release-checklist.md").read_text(
        encoding="utf-8"
    )
    for token in (
        "https://github.com/QuAnnan2019/ezAIoT-HACS",
        "@QuAnnan2019",
        "QUIRK_RELEASE_REPOSITORY",
        "quannan2019/zigbee-quircks",
        "ezaiot-managed-quirks.json",
        "UP-07",
        "(placeholder)",
        "Rti-Tek",
        "Amazon",
        "LICENSE",
        "索评",
        "成功页 08",
        "validate_release.py",
        "--strict",
        "Custom repositories",
        "configuration.yaml",
        "/config/zha_quirks/ezaiot/",
        "未执行",
    ):
        assert token in checklist


def test_readme_describes_release_candidate_install_and_limitations() -> None:
    """README covers HACS install, YAML, known gaps and local docs links."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for token in (
        "Release candidate (0.1.0)",
        "HACS",
        "custom repository",
        "2026.11",
        "Update entity",
        "quannan2019/zigbee-quircks",
        "ezaiot-managed-quirks.json",
        "UP-07",
        "configuration.yaml",
        "/config/zha_quirks/ezaiot/",
        "not implemented yet",
        "scripts/validate_release.py",
        "docs/release-checklist.md",
        "docs/i18n.md",
        "docs/accessibility-performance.md",
        "docs/quirk-release.md",
        "docs/diagnostics.md",
        "docs/quirk-self-report.md",
        "docs/api-status.md",
        "docs/PRD.md",
        "AGENTS.md",
    ):
        assert token in readme
