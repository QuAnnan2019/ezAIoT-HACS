"""Release metadata, packaging rehearsal and placeholder documentation checks."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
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
        "https://github.com/RtiTek/ezAIoT-HACS",
        "@RtiTek",
        "QUIRK_RELEASE_REPOSITORY",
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
