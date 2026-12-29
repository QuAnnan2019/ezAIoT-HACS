#!/usr/bin/env python3
"""Validate ezAIoT release metadata and rehearse packaging."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
CONST_VERSION_RE = re.compile(
    r'^INTEGRATION_VERSION: Final = "([^"]+)"$', re.MULTILINE
)
QUIRK_REPO_RE = re.compile(
    r'^QUIRK_RELEASE_REPOSITORY: Final = "([^"]*)"$', re.MULTILINE
)
CODEOWNER_RE = re.compile(
    r"^@[A-Za-z0-9][A-Za-z0-9-]{0,38}(?:/[A-Za-z0-9._-]+)?$"
)
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
MIN_HOME_ASSISTANT = (2026, 11, 0)

REQUIRED_ROOT_FILES = (
    "hacs.json",
    "README.md",
    "AGENTS.md",
    "pyproject.toml",
    "requirements_test.txt",
    ".github/workflows/ci.yml",
    "scripts/validate_release.py",
    "docs/PRD.md",
    "docs/release-checklist.md",
    "docs/i18n.md",
    "docs/accessibility-performance.md",
    "docs/api-status.md",
    "docs/quirk-release.md",
    "docs/diagnostics.md",
    "docs/quirk-self-report.md",
)

REQUIRED_INTEGRATION_FILES = (
    "__init__.py",
    "config_flow.py",
    "const.py",
    "device_status.py",
    "diagnostics.py",
    "managed_quirks.py",
    "manifest.json",
    "panel.py",
    "panel_status.py",
    "quirk_lifecycle.py",
    "quirk_release.py",
    "quirk_release_client.py",
    "quirk_runtime.py",
    "quirk_source.py",
    "quirk_update.py",
    "restart_manager.py",
    "state_machine.py",
    "strings.json",
    "translations/en.json",
    "update.py",
    "websocket.py",
    "yaml_status.py",
    "frontend/ezaiot-panel.js",
    "frontend/panel-model.js",
    "frontend/i18n.js",
    "frontend/translations/en.js",
    "brand/icon.png",
    "brand/icon@2x.png",
    "brand/dark_icon.png",
    "brand/dark_icon@2x.png",
)

FORBIDDEN_NAMES = frozenset(
    {
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".DS_Store",
        "Thumbs.db",
        "node_modules",
        "tests",
    }
)
FORBIDDEN_SUFFIXES = frozenset(
    {".pyc", ".pyo", ".tmp", ".bak", ".swp", ".log", ".zip"}
)

PROVISIONAL_BRAND_SHA256 = {
    "icon.png": (
        "8a52466fa425c4df9fbeacccb4598f289e56404f4bd3fb5c4fccaac106c3032f"
    ),
    "dark_icon.png": (
        "8a52466fa425c4df9fbeacccb4598f289e56404f4bd3fb5c4fccaac106c3032f"
    ),
    "icon@2x.png": (
        "c79daebf4d68829e9c7340a4c8fc1a795c9365549fc07d6f0cfbc9ada31e999e"
    ),
    "dark_icon@2x.png": (
        "c79daebf4d68829e9c7340a4c8fc1a795c9365549fc07d6f0cfbc9ada31e999e"
    ),
}

PROVISIONAL_ROOT_ICON_SHA256 = (
    "ae35e8bd72895e7a0d80876758ce17c05c892d9326f5e8df4b66b372399603e1"
)
PROVISIONAL_DEVICE_MANUFACTURER = "Rti-Tek"


@dataclass
class ValidationResult:
    """Collected validation findings for one repository tree."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    placeholders: list[str] = field(default_factory=list)
    version: str | None = None

    @property
    def ok(self) -> bool:
        """Return whether no blocking validation errors were found."""
        return not self.errors


@dataclass(frozen=True, slots=True)
class PackageResult:
    """Summary of a temporary release zip rehearsal."""

    file_count: int
    zip_bytes: int
    zip_sha256: str


def _add_placeholder(result: ValidationResult, message: str) -> None:
    result.placeholders.append(message)
    result.warnings.append(message)


def _resolve_string_constant(
    node: ast.expr, constants: dict[str, str]
) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    constants: dict[str, str] = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
            value = statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
            value = statement.value
        else:
            continue
        resolved = _resolve_string_constant(value, constants)
        if resolved is None:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                constants[target.id] = resolved
    return constants


def _is_provisional_manufacturer_comparison(
    node: ast.expr, constants: dict[str, str]
) -> bool:
    if (
        not isinstance(node, ast.Compare)
        or len(node.ops) != 1
        or not isinstance(node.ops[0], ast.Eq)
    ):
        return False
    left, right = node.left, node.comparators[0]
    return (
        isinstance(left, ast.Name)
        and left.id == "manufacturer"
        and _resolve_string_constant(right, constants)
        == PROVISIONAL_DEVICE_MANUFACTURER
    ) or (
        isinstance(right, ast.Name)
        and right.id == "manufacturer"
        and _resolve_string_constant(left, constants)
        == PROVISIONAL_DEVICE_MANUFACTURER
    )


def _uses_provisional_manufacturer_rule(source: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    constants = _module_string_constants(tree)
    for statement in tree.body:
        if not isinstance(
            statement, (ast.FunctionDef, ast.AsyncFunctionDef)
        ) or statement.name != "is_ezaiot_device":
            continue
        for node in statement.body:
            if isinstance(node, ast.Return) and node.value is not None:
                if _is_provisional_manufacturer_comparison(
                    node.value, constants
                ):
                    return True
    return False


def _load_json(
    root: Path, relative: str, result: ValidationResult
) -> dict[str, Any] | None:
    path = root / relative
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        result.errors.append(f"invalid JSON in {relative}: {exc}")
        return None
    if not isinstance(data, dict):
        result.errors.append(f"{relative} must contain a JSON object")
        return None
    return data


def _parse_semver(value: object) -> tuple[int, int, int] | None:
    if not isinstance(value, str) or not VERSION_RE.fullmatch(value):
        return None
    major, minor, patch = (int(part) for part in value.split("."))
    return (major, minor, patch)


def _is_github_https_url(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    parsed = urlparse(value)
    return (
        parsed.scheme == "https"
        and parsed.netloc in {"github.com", "www.github.com"}
        and bool(parsed.path.strip("/"))
    )


def _validate_png(
    path: Path,
    expected_size: int,
    label: str,
    result: ValidationResult,
) -> None:
    if not path.is_file():
        result.errors.append(f"missing brand asset: {label}")
        return
    data = path.read_bytes()
    if len(data) < 33 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        result.errors.append(f"{label} is not a valid PNG file")
        return
    if data[12:16] != b"IHDR":
        result.errors.append(f"{label} has no PNG IHDR header")
        return
    width, height = struct.unpack(">II", data[16:24])
    if (width, height) != (expected_size, expected_size):
        result.errors.append(
            f"{label} must be {expected_size}x{expected_size}, "
            f"got {width}x{height}"
        )
    if not data.endswith(b"IEND\xaeB`\x82"):
        result.errors.append(f"{label} is truncated (missing IEND chunk)")


def _validate_manifest(
    root: Path, result: ValidationResult
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    hacs = _load_json(root, "hacs.json", result)
    manifest = _load_json(
        root, "custom_components/ezaiot/manifest.json", result
    )

    if hacs is not None:
        if hacs.get("name") != "ezAIoT":
            result.errors.append('hacs.json name must be "ezAIoT"')
        if hacs.get("render_readme") is not True:
            result.errors.append("hacs.json render_readme must be true")
        parsed_min = _parse_semver(hacs.get("homeassistant"))
        if parsed_min is None:
            result.errors.append(
                "hacs.json homeassistant must be a version like 2026.11.0"
            )
        elif parsed_min < MIN_HOME_ASSISTANT:
            result.errors.append(
                "hacs.json homeassistant must be at least 2026.11.0"
            )

    if manifest is None:
        return hacs, None

    expected_fields: dict[str, Any] = {
        "domain": "ezaiot",
        "name": "ezAIoT",
        "config_flow": True,
        "dependencies": ["panel_custom", "websocket_api"],
        "iot_class": "local_polling",
        "requirements": [],
    }
    for key, expected in expected_fields.items():
        if manifest.get(key) != expected:
            result.errors.append(
                f"manifest.json {key} must be {expected!r}"
            )

    for url_key in ("documentation", "issue_tracker"):
        if not _is_github_https_url(manifest.get(url_key)):
            result.errors.append(
                f"manifest.json {url_key} must be a valid GitHub https URL"
            )

    codeowners = manifest.get("codeowners")
    if not isinstance(codeowners, list) or not codeowners:
        result.errors.append(
            "manifest.json codeowners must be a non-empty list"
        )
    else:
        for owner in codeowners:
            if not isinstance(owner, str) or not CODEOWNER_RE.fullmatch(owner):
                result.errors.append(
                    f"manifest.json codeowner has invalid format: {owner!r}"
                )

    version = manifest.get("version")
    if _parse_semver(version) is None:
        result.errors.append("manifest.json version must use x.y.z")
    else:
        result.version = str(version)

    if hacs is not None and hacs.get("name") != manifest.get("name"):
        result.errors.append(
            "hacs.json name must match manifest.json name"
        )

    placeholder_parts = [
        str(manifest.get("documentation", "")),
        str(manifest.get("issue_tracker", "")),
        str(codeowners),
    ]
    if any("your-org" in part for part in placeholder_parts):
        _add_placeholder(
            result,
            "manifest.json documentation/issue_tracker/codeowners "
            "still use your-org placeholders",
        )
    return hacs, manifest


def _validate_versions_and_source(
    root: Path, result: ValidationResult
) -> None:
    const_path = root / "custom_components/ezaiot/const.py"
    const_version: str | None = None
    if const_path.is_file():
        text = const_path.read_text(encoding="utf-8")
        match = CONST_VERSION_RE.search(text)
        if match is None:
            result.errors.append(
                "const.py is missing INTEGRATION_VERSION"
            )
        else:
            const_version = match.group(1)
            if result.version is not None and const_version != result.version:
                result.errors.append(
                    "version mismatch: manifest.json="
                    f"{result.version}, const.py={const_version}"
                )

        quirk_match = QUIRK_REPO_RE.search(text)
        if quirk_match is None:
            result.errors.append(
                "const.py is missing QUIRK_RELEASE_REPOSITORY"
            )
        else:
            repository = quirk_match.group(1).strip()
            if not repository:
                _add_placeholder(
                    result,
                    "QUIRK_RELEASE_REPOSITORY is empty in const.py",
                )
            elif not GITHUB_REPO_RE.fullmatch(repository):
                result.errors.append(
                    "QUIRK_RELEASE_REPOSITORY must use owner/repository"
                )

    pyproject_path = root / "pyproject.toml"
    if pyproject_path.is_file():
        try:
            pyproject = tomllib.loads(
                pyproject_path.read_text(encoding="utf-8")
            )
        except (OSError, tomllib.TOMLDecodeError) as exc:
            result.errors.append(f"invalid pyproject.toml: {exc}")
        else:
            project = pyproject.get("project", {})
            project_version = (
                project.get("version")
                if isinstance(project, dict)
                else None
            )
            if (
                result.version is not None
                and project_version != result.version
            ):
                result.errors.append(
                    "version mismatch: manifest.json="
                    f"{result.version}, pyproject.toml={project_version}"
                )


def _validate_translations(
    root: Path, result: ValidationResult
) -> None:
    strings = _load_json(
        root, "custom_components/ezaiot/strings.json", result
    )
    english = _load_json(
        root, "custom_components/ezaiot/translations/en.json", result
    )
    if strings is not None and english is not None:
        if strings != english:
            result.errors.append(
                "strings.json and translations/en.json differ"
            )
        for parts in (
            ("config", "flow_title"),
            ("config", "step", "user", "title"),
            ("config", "step", "user", "description"),
            ("config", "abort", "already_configured"),
        ):
            value: Any = strings
            for part in parts:
                value = value.get(part) if isinstance(value, dict) else None
            if not isinstance(value, str) or not value.strip():
                result.errors.append(
                    "strings.json missing translation: " + ".".join(parts)
                )

    backend_translations = (
        root / "custom_components/ezaiot/translations"
    )
    if backend_translations.is_dir():
        unexpected = sorted(
            path.name
            for path in backend_translations.iterdir()
            if path.name != "en.json"
        )
        if unexpected:
            result.errors.append(
                "backend translations should contain only en.json: "
                + ", ".join(unexpected)
            )

    frontend_translations = (
        root / "custom_components/ezaiot/frontend/translations"
    )
    if frontend_translations.is_dir():
        unexpected_frontend = sorted(
            path.name
            for path in frontend_translations.iterdir()
            if path.name != "en.js"
        )
        if unexpected_frontend:
            result.errors.append(
                "frontend translations should contain only en.js: "
                + ", ".join(unexpected_frontend)
            )
        en_js = frontend_translations / "en.js"
        if en_js.is_file():
            en_text = en_js.read_text(encoding="utf-8")
            if not en_text.strip():
                result.errors.append(
                    "frontend/translations/en.js is empty"
                )
            if "(placeholder)" in en_text:
                _add_placeholder(
                    result,
                    "support response time copy still contains (placeholder)",
                )


def _validate_brand_and_frontend(
    root: Path, result: ValidationResult
) -> None:
    brand_dir = root / "custom_components/ezaiot/brand"
    expected_sizes = {
        "icon.png": 256,
        "icon@2x.png": 512,
        "dark_icon.png": 256,
        "dark_icon@2x.png": 512,
    }
    for name, size in expected_sizes.items():
        path = brand_dir / name
        _validate_png(path, size, f"brand/{name}", result)
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest == PROVISIONAL_BRAND_SHA256.get(name):
                _add_placeholder(
                    result,
                    f"brand/{name} is still a provisional icon",
                )

    model_path = (
        root / "custom_components/ezaiot/frontend/panel-model.js"
    )
    if model_path.is_file():
        model_text = model_path.read_text(encoding="utf-8")
        if "AMAZON_PLACEHOLDER_URL" in model_text:
            _add_placeholder(
                result,
                "Amazon link still uses the placeholder fallback URL",
            )


def _validate_provisional_placeholders(
    root: Path, result: ValidationResult
) -> None:
    icon_path = root / "assets/icon.svg"
    if icon_path.is_file():
        icon_bytes = icon_path.read_bytes().replace(b"\r\n", b"\n").strip()
        if hashlib.sha256(icon_bytes).hexdigest() == PROVISIONAL_ROOT_ICON_SHA256:
            _add_placeholder(
                result,
                "assets/icon.svg is still the provisional demo icon",
            )

    device_status_path = (
        root / "custom_components/ezaiot/device_status.py"
    )
    if device_status_path.is_file():
        source = device_status_path.read_text(encoding="utf-8")
        if _uses_provisional_manufacturer_rule(source):
            _add_placeholder(
                result,
                "device_status.py still uses the provisional Rti-Tek "
                "manufacturer rule",
            )


def _validate_integration_tree(
    root: Path, result: ValidationResult
) -> None:
    integration_dir = root / "custom_components/ezaiot"
    if not integration_dir.is_dir():
        result.errors.append(
            "missing integration directory: custom_components/ezaiot"
        )
        return

    for dirpath, dirnames, filenames in os.walk(integration_dir):
        for dirname in list(dirnames):
            if dirname in FORBIDDEN_NAMES:
                relative = (
                    (Path(dirpath) / dirname).relative_to(root).as_posix()
                )
                result.errors.append(
                    "forbidden directory in integration package: "
                    + relative
                )
                dirnames.remove(dirname)
        for filename in filenames:
            path = Path(dirpath) / filename
            relative = path.relative_to(root).as_posix()
            if (
                filename in FORBIDDEN_NAMES
                or path.suffix.lower() in FORBIDDEN_SUFFIXES
                or filename.startswith("test_")
                or filename.endswith("_test.py")
            ):
                result.errors.append(
                    f"forbidden file in integration package: {relative}"
                )


def _validate_readme_links(root: Path, result: ValidationResult) -> None:
    readme = root / "README.md"
    if not readme.is_file():
        return
    text = readme.read_text(encoding="utf-8")
    for raw_target in MARKDOWN_LINK_RE.findall(text):
        target = raw_target.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        if not target or target.startswith("#"):
            continue
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
            continue
        path_part = target.split("#", 1)[0].split("?", 1)[0]
        if not path_part:
            continue
        candidate = (root / path_part).resolve()
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            result.errors.append(
                f"README link escapes repository: {target}"
            )
            continue
        if not candidate.exists():
            result.errors.append(
                f"README links to missing file: {target}"
            )


def validate_repository(root: Path = DEFAULT_ROOT) -> ValidationResult:
    """Validate release metadata, assets, docs and integration contents."""
    result = ValidationResult()

    for relative in REQUIRED_ROOT_FILES:
        if not (root / relative).is_file():
            result.errors.append(f"missing required file: {relative}")
    for relative in REQUIRED_INTEGRATION_FILES:
        if not (
            root / "custom_components" / "ezaiot" / relative
        ).is_file():
            result.errors.append(
                "missing required integration file: "
                "custom_components/ezaiot/" + relative
            )

    _validate_manifest(root, result)
    _validate_versions_and_source(root, result)
    _validate_translations(root, result)
    _validate_brand_and_frontend(root, result)
    _validate_provisional_placeholders(root, result)
    _validate_integration_tree(root, result)
    _validate_readme_links(root, result)

    license_files = ("LICENSE", "LICENSE.md", "LICENSE.txt")
    if not any((root / name).is_file() for name in license_files):
        _add_placeholder(
            result,
            "LICENSE file is missing; confirm license before public release",
        )
    return result


def rehearse_package(root: Path, version: str) -> PackageResult:
    """Assemble the integration in a temporary zip and verify its contents."""
    integration_dir = root / "custom_components" / "ezaiot"
    with tempfile.TemporaryDirectory(prefix="ezaiot-release-") as tmp:
        temp_root = Path(tmp)
        staging = temp_root / "custom_components" / "ezaiot"
        shutil.copytree(
            integration_dir,
            staging,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        files = sorted(path for path in staging.rglob("*") if path.is_file())
        zip_path = temp_root / f"ezaiot-{version}.zip"
        with zipfile.ZipFile(
            zip_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for file_path in files:
                archive.write(
                    file_path,
                    file_path.relative_to(temp_root).as_posix(),
                )

        with zipfile.ZipFile(zip_path) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                raise ValueError(f"zip CRC check failed for {bad_member}")
            names = set(archive.namelist())

        expected_names = {
            f"custom_components/ezaiot/{relative}"
            for relative in REQUIRED_INTEGRATION_FILES
        }
        missing = sorted(expected_names - names)
        if missing:
            raise ValueError(
                "packaged zip missing files: " + ", ".join(missing)
            )
        for name in sorted(names):
            if (
                "__pycache__" in name
                or name.endswith(".pyc")
                or name.endswith(".pyo")
            ):
                raise ValueError(f"packaged zip includes cache file: {name}")

        data = zip_path.read_bytes()
        return PackageResult(
            file_count=len(files),
            zip_bytes=len(data),
            zip_sha256=hashlib.sha256(data).hexdigest(),
        )


def run(
    root: Path = DEFAULT_ROOT,
    *,
    strict: bool = False,
    check_only: bool = False,
) -> int:
    """Run validation, print a report and optionally rehearse packaging."""
    result = validate_repository(root)
    if strict and result.placeholders:
        result.errors.extend(
            f"pre-release placeholder remains: {item}"
            for item in result.placeholders
        )
        warnings = [
            warning
            for warning in result.warnings
            if warning not in result.placeholders
        ]
    else:
        warnings = result.warnings

    for warning in warnings:
        print(f"WARN: {warning}")
    for error in result.errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if result.errors:
        print(
            f"Release validation failed with {len(result.errors)} error(s).",
            file=sys.stderr,
        )
        return 1

    assert result.version is not None
    print(
        f"Release validation passed: version {result.version}, "
        f"{len(result.warnings)} warning(s)."
    )
    if check_only:
        print("Package rehearsal skipped (--check-only).")
        return 0

    try:
        package = rehearse_package(root, result.version)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(f"ERROR: package rehearsal failed: {exc}", file=sys.stderr)
        return 1
    print(
        "Package rehearsal passed: "
        f"{package.file_count} files, {package.zip_bytes} bytes zip, "
        f"sha256 {package.zip_sha256} (temporary copy removed)."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and run the release validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_ROOT,
        help="repository root (default: project root)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail while documented pre-release placeholders remain",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="skip the temporary zip packaging rehearsal",
    )
    args = parser.parse_args(argv)
    return run(args.root.resolve(), strict=args.strict, check_only=args.check_only)


if __name__ == "__main__":
    raise SystemExit(main())
