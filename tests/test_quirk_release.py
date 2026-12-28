"""Strict validation tests for independent Quirk Releases."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import warnings
import zipfile
import zlib
from typing import Any

import pytest

from custom_components.ezaiot import quirk_release as qr
from custom_components.ezaiot.const import (
    MAX_QUIRK_FILE_BYTES,
    MAX_QUIRK_FILES,
    RELEASE_MAX_MANIFEST_BYTES,
    RELEASE_MAX_PACKAGE_BYTES,
)

VERSION = "1.2.0"
DEFAULT_CONTENT = "QUIRK = 1\n"


def _file_entry(name: str, content: bytes) -> dict[str, object]:
    return {
        "name": name,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
    }


def _manifest_payload(
    files: dict[str, bytes] | None = None,
    *,
    version: str = VERSION,
) -> dict[str, Any]:
    files = files or {"rti_tek_sthzb.py": DEFAULT_CONTENT.encode()}
    first = sorted(files)[0]
    return {
        "manifest_version": 1,
        "version": version,
        "released_at": "2026-12-28T00:00:00Z",
        "notes": "Improves ezAIoT device support.",
        "files": [
            _file_entry(name, content)
            for name, content in sorted(files.items())
        ],
        "supported_devices": [
            {
                "manufacturer": "Rti-Tek",
                "model": "STHZB",
                "file": first,
            }
        ],
    }


def _manifest(files: dict[str, bytes] | None = None, version: str = VERSION):
    return qr.parse_release_manifest_payload(
        _manifest_payload(files, version=version),
        expected_version=version,
    )


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_valid_manifest_and_package_are_accepted() -> None:
    """A well-formed manifest and matching ZIP produce a QuirkPackage."""
    manifest = _manifest()
    assert manifest.version == VERSION
    assert manifest.released_at == "2026-12-28T00:00:00Z"
    assert manifest.notes == "Improves ezAIoT device support."
    assert [file.name for file in manifest.files] == ["rti_tek_sthzb.py"]
    assert manifest.supported_devices[0].manufacturer == "Rti-Tek"
    assert manifest.supported_devices[0].model == "STHZB"
    assert manifest.supported_devices[0].file == "rti_tek_sthzb.py"

    package = qr.validate_release_package(
        _zip_bytes({"rti_tek_sthzb.py": DEFAULT_CONTENT.encode()}),
        manifest,
    )
    assert package.version == VERSION
    assert package.files == {"rti_tek_sthzb.py": DEFAULT_CONTENT}


def test_release_asset_names_and_version_helpers() -> None:
    """Asset names and strict version ordering match the contract."""
    assert qr.release_asset_names("1.2.3") == (
        "ezaiot-quirks-manifest-v1.json",
        "ezaiot-zha-managed-quirks-v1.2.3.zip",
    )
    assert qr.is_newer_version("1.3.0", "1.2.9")
    assert not qr.is_newer_version("1.2.0", "1.2.0")
    assert not qr.is_newer_version("1.1.9", "1.2.0")
    assert qr.is_newer_version("1.0.0", None)
    assert qr.parse_version("2.10.3") == (2, 10, 3)
    for bad in ("1.2", "1.2.0-rc1", "01.2.3", "v1.2.3", 123, None):
        with pytest.raises(qr.QuirkReleaseError, match="invalid_release_version"):
            qr.parse_version(bad)
        with pytest.raises(qr.QuirkReleaseError):
            qr.release_asset_names(bad)  # type: ignore[arg-type]


def test_manifest_bytes_reject_invalid_encoding_json_and_size() -> None:
    """Manifest bytes must be small, UTF-8, strict JSON."""
    good = json.dumps(_manifest_payload()).encode("utf-8")
    assert qr.parse_release_manifest_bytes(good).version == VERSION

    cases = (
        (b"\xff\xfe", "manifest_invalid_utf8"),
        (b"{not json", "manifest_invalid_json"),
        (b'{"a":1,"a":2}', "manifest_invalid_json"),
        (b'{"a":NaN}', "manifest_invalid_json"),
        (b"x" * (RELEASE_MAX_MANIFEST_BYTES + 1), "manifest_too_large"),
        ("not-bytes", "manifest_invalid_bytes"),
    )
    for raw, code in cases:
        with pytest.raises(qr.QuirkReleaseError, match=code):
            qr.parse_release_manifest_bytes(raw)


def _mutate(mutator) -> dict[str, Any]:
    payload = _manifest_payload()
    mutator(payload)
    return payload


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (None, "manifest_not_object"),
        ([], "manifest_not_object"),
        (_mutate(lambda p: p.update(extra=True)), "manifest_unexpected_keys"),
        (_mutate(lambda p: p.pop("notes")), "manifest_unexpected_keys"),
        (
            _mutate(lambda p: p.update(manifest_version=True)),
            "manifest_unsupported_version",
        ),
        (
            _mutate(lambda p: p.update(manifest_version=2)),
            "manifest_unsupported_version",
        ),
        (_mutate(lambda p: p.update(version="1.2")), "manifest_invalid_version"),
        (
            _mutate(lambda p: p.update(version="1.2.0-rc1")),
            "manifest_invalid_version",
        ),
        (
            _mutate(lambda p: p.update(released_at="not-a-date")),
            "manifest_invalid_released_at",
        ),
        (
            _mutate(lambda p: p.update(released_at="2026-12-28T00:00:00")),
            "manifest_invalid_released_at",
        ),
        (
            _mutate(lambda p: p.update(released_at=123)),
            "manifest_invalid_released_at",
        ),
        (
            _mutate(lambda p: p.update(notes="x" * 1025)),
            "manifest_invalid_notes",
        ),
        (_mutate(lambda p: p.update(notes=123)), "manifest_invalid_notes"),
        (_mutate(lambda p: p.update(files=[])), "manifest_invalid_files"),
        (_mutate(lambda p: p.update(files="x")), "manifest_invalid_files"),
        (
            _mutate(
                lambda p: p.update(
                    files=[
                        {
                            "name": f"q_{i}.py",
                            "sha256": "0" * 64,
                            "size": 0,
                        }
                        for i in range(MAX_QUIRK_FILES + 1)
                    ]
                )
            ),
            "manifest_invalid_files",
        ),
            (
                _mutate(lambda p: p["files"].__setitem__(0, "x")),
                "manifest_invalid_file_entry",
            ),
        (
            _mutate(lambda p: p["files"][0].update(extra=True)),
            "manifest_unexpected_file_keys",
        ),
        (
            _mutate(lambda p: p["files"][0].update(name="../evil.py")),
            "manifest_invalid_filename",
        ),
        (
            _mutate(lambda p: p["files"][0].update(name="sub/evil.py")),
            "manifest_invalid_filename",
        ),
        (
            _mutate(lambda p: p["files"][0].update(name="evil.txt")),
            "manifest_invalid_filename",
        ),
        (
            _mutate(lambda p: p["files"][0].update(name=".hidden.py")),
            "manifest_invalid_filename",
        ),
        (
                _mutate(lambda p: p["files"][0].update(sha256="0" * 63)),
            "manifest_invalid_sha256",
        ),
        (
            _mutate(lambda p: p["files"][0].update(sha256="A" * 64)),
            "manifest_invalid_sha256",
        ),
        (
            _mutate(lambda p: p["files"][0].update(size=-1)),
            "manifest_invalid_size",
        ),
        (
            _mutate(lambda p: p["files"][0].update(size=True)),
            "manifest_invalid_size",
        ),
        (
            _mutate(
                lambda p: p["files"][0].update(size=MAX_QUIRK_FILE_BYTES + 1)
            ),
            "manifest_invalid_size",
        ),
        (
            _mutate(
                lambda p: p["files"].append(dict(p["files"][0]))
            ),
            "manifest_duplicate_file",
        ),
        (
            _mutate(lambda p: p.update(supported_devices=[])),
            "manifest_invalid_supported_devices",
        ),
        (
            _mutate(lambda p: p.update(supported_devices="x")),
            "manifest_invalid_supported_devices",
        ),
        (
            _mutate(lambda p: p["supported_devices"].__setitem__(0, "x")),
            "manifest_invalid_device_entry",
        ),
        (
            _mutate(lambda p: p["supported_devices"][0].update(extra=True)),
            "manifest_unexpected_device_keys",
        ),
        (
            _mutate(lambda p: p["supported_devices"][0].update(manufacturer="")),
            "manifest_invalid_manufacturer",
        ),
        (
            _mutate(lambda p: p["supported_devices"][0].update(manufacturer=1)),
            "manifest_invalid_manufacturer",
        ),
        (
            _mutate(lambda p: p["supported_devices"][0].update(model="")),
            "manifest_invalid_model",
        ),
        (
            _mutate(lambda p: p["supported_devices"][0].update(model=1)),
            "manifest_invalid_model",
        ),
        (
            _mutate(lambda p: p["supported_devices"][0].update(file="other.py")),
            "manifest_unknown_device_file",
        ),
        (
            _mutate(
                lambda p: p["supported_devices"].append(
                    dict(p["supported_devices"][0])
                )
            ),
            "manifest_duplicate_device",
        ),
    ],
)
def test_invalid_manifest_payloads_are_rejected(
    payload: object, code: str
) -> None:
    """Every schema and value violation has a safe rejection code."""
    with pytest.raises(qr.QuirkReleaseError, match=code):
        qr.parse_release_manifest_payload(payload)


def test_manifest_expected_version_must_match() -> None:
    """The tag version and manifest version must agree."""
    with pytest.raises(qr.QuirkReleaseError, match="manifest_version_mismatch"):
        qr.parse_release_manifest_payload(
            _manifest_payload(version="1.2.0"), expected_version="1.3.0"
        )
    with pytest.raises(qr.QuirkReleaseError, match="invalid_release_version"):
        qr.parse_release_manifest_payload(
            _manifest_payload(), expected_version="1.3"
        )


def test_package_rejects_bad_container_and_size() -> None:
    """Non-ZIP, empty, oversized and malformed containers are refused."""
    manifest = _manifest()
    for raw, code in (
        ("not-bytes", "package_invalid_zip"),
        (b"", "package_invalid_zip"),
        (b"not a zip", "package_invalid_zip"),
        (b"x" * (RELEASE_MAX_PACKAGE_BYTES + 1), "package_too_large"),
    ):
        with pytest.raises(qr.QuirkReleaseError, match=code):
            qr.validate_release_package(raw, manifest)


def test_package_requires_exact_matching_file_set() -> None:
    """Missing, extra and duplicated ZIP entries are refused."""
    manifest = _manifest()
    good = {"rti_tek_sthzb.py": DEFAULT_CONTENT.encode()}

    with pytest.raises(qr.QuirkReleaseError, match="package_files_mismatch"):
        qr.validate_release_package(
            _zip_bytes({**good, "extra.py": b"x"}), manifest
        )
    with pytest.raises(qr.QuirkReleaseError, match="package_files_mismatch"):
        qr.validate_release_package(
            _zip_bytes({"other.py": DEFAULT_CONTENT.encode()}), manifest
        )

    buffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("rti_tek_sthzb.py", DEFAULT_CONTENT.encode())
            archive.writestr("rti_tek_sthzb.py", DEFAULT_CONTENT.encode())
    with pytest.raises(qr.QuirkReleaseError, match="package_duplicate_entry"):
        qr.validate_release_package(buffer.getvalue(), manifest)


def test_package_rejects_directories_and_unsafe_names() -> None:
    """Directory entries and unsafe member names are refused."""
    manifest = _manifest()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("rti_tek_sthzb.py", DEFAULT_CONTENT.encode())
        archive.writestr("sub/", b"")
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
        qr.validate_release_package(buffer.getvalue(), manifest)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../rti_tek_sthzb.py", DEFAULT_CONTENT.encode())
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
        qr.validate_release_package(buffer.getvalue(), manifest)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("rti_tek_sthzb.py", DEFAULT_CONTENT.encode())
        archive.writestr("sub/evil.py", b"x")
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
        qr.validate_release_package(buffer.getvalue(), manifest)


def test_package_rejects_symlink_entry() -> None:
    """ZIP entries flagged as symbolic links are refused."""
    manifest = _manifest()
    buffer = io.BytesIO()
    info = zipfile.ZipInfo("rti_tek_sthzb.py")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(info, b"/etc/passwd")
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
        qr.validate_release_package(buffer.getvalue(), manifest)


def test_package_rejects_too_many_entries_and_oversized_member() -> None:
    """Entry count and uncompressed member size limits are enforced."""
    manifest = _manifest()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for index in range(MAX_QUIRK_FILES + 1):
            archive.writestr(f"q_{index}.py", b"x")
    with pytest.raises(qr.QuirkReleaseError, match="package_too_many_entries"):
        qr.validate_release_package(buffer.getvalue(), manifest)

    payload = _manifest_payload(
        {"rti_tek_sthzb.py": DEFAULT_CONTENT.encode()}
    )
    manifest = qr.parse_release_manifest_payload(payload)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "rti_tek_sthzb.py", b"x" * (MAX_QUIRK_FILE_BYTES + 1)
        )
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_size"):
        qr.validate_release_package(buffer.getvalue(), manifest)


def test_package_rejects_size_hash_and_utf8_mismatch() -> None:
    """Member contents must match declared size, checksum and UTF-8."""
    content = DEFAULT_CONTENT.encode()

    wrong_size = _manifest_payload()
    wrong_size["files"][0]["size"] = len(content) + 1
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_size"):
        qr.validate_release_package(
            _zip_bytes({"rti_tek_sthzb.py": content}),
            qr.parse_release_manifest_payload(wrong_size),
        )

    wrong_hash = _manifest_payload()
    wrong_hash["files"][0]["sha256"] = "0" * 64
    with pytest.raises(qr.QuirkReleaseError, match="package_checksum_mismatch"):
        qr.validate_release_package(
            _zip_bytes({"rti_tek_sthzb.py": content}),
            qr.parse_release_manifest_payload(wrong_hash),
        )

    raw = b"\xff\xfe"
    bad_utf8 = _manifest({"rti_tek_sthzb.py": raw})
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_utf8"):
        qr.validate_release_package(
            _zip_bytes({"rti_tek_sthzb.py": raw}), bad_utf8
        )


def test_package_reports_corrupt_member_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """A corrupt compressed stream is reported without leaking details."""
    manifest = _manifest()

    def fail_read(self: zipfile.ZipFile, name: object) -> bytes:
        raise zlib.error("corrupt stream")

    monkeypatch.setattr(zipfile.ZipFile, "read", fail_read)
    with pytest.raises(qr.QuirkReleaseError, match="package_read_error"):
        qr.validate_release_package(
            _zip_bytes({"rti_tek_sthzb.py": DEFAULT_CONTENT.encode()}),
            manifest,
        )
