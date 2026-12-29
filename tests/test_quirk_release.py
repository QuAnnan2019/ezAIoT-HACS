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
    RELEASE_CATALOG_NAME,
    RELEASE_MAX_CATALOG_BYTES,
    RELEASE_MAX_DEVICE_SIGNATURES,
    RELEASE_MAX_NOTES_LENGTH,
    RELEASE_MAX_PACKAGE_BYTES,
    RELEASE_MAX_UNCOMPRESSED_BYTES,
)

VERSION = "1.2.0"
RELEASED_AT = "2026-12-28T12:34:56Z"
NOTES = "Improves ezAIoT device support."
QUIRK_NAME = "rti_tek_sthzb.py"
QUIRK_CONTENT = b"QUIRK = 1\n"
REAL_QUIRK_NAMES = ("rti_tek_etrv_zb01.py", "rti_tek_sthzb.py")
REAL_CATALOG = {
    "schema_version": 1,
    "quirks": [
        {
            "file": "rti_tek_etrv_zb01.py",
            "manufacturer": "Rti-Tek",
            "model": "eTRV-ZB01",
        },
        {
            "file": "rti_tek_sthzb.py",
            "manufacturer": "Rti-Tek",
            "model": "STHZB",
        },
    ],
}


def _catalog_payload(
    files: dict[str, bytes] | None = None,
    *,
    quirks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if quirks is not None:
        return {"schema_version": 1, "quirks": quirks}
    files = files if files is not None else {QUIRK_NAME: QUIRK_CONTENT}
    entries = []
    for index, name in enumerate(sorted(files)):
        if name == "rti_tek_sthzb.py":
            model = "STHZB"
        elif name == "rti_tek_etrv_zb01.py":
            model = "eTRV-ZB01"
        else:
            model = f"MODEL-{index}"
        entries.append(
            {
                "file": name,
                "manufacturer": "Rti-Tek",
                "model": model,
            }
        )
    return {"schema_version": 1, "quirks": entries}


def _catalog_bytes(payload: object | None = None) -> bytes:
    if payload is None:
        payload = _catalog_payload()
    return json.dumps(payload).encode("utf-8")


def _zip_bytes(
    files: dict[str, bytes] | None = None,
    *,
    catalog: bytes | None = None,
    catalog_payload: object | None = None,
) -> bytes:
    files = files if files is not None else {QUIRK_NAME: QUIRK_CONTENT}
    if catalog is None:
        if catalog_payload is None:
            catalog_payload = _catalog_payload(files)
        catalog = _catalog_bytes(catalog_payload)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(RELEASE_CATALOG_NAME, catalog)
        for name, content in sorted(files.items()):
            archive.writestr(name, content)
    return buffer.getvalue()


def _parse(
    raw: object,
    *,
    version: object = VERSION,
    released_at: object = RELEASED_AT,
    notes: object = NOTES,
) -> qr.QuirkRelease:
    return qr.validate_release_package(
        raw,
        version=version,  # type: ignore[arg-type]
        released_at=released_at,  # type: ignore[arg-type]
        notes=notes,  # type: ignore[arg-type]
    )


def test_valid_package_builds_manifest_and_package() -> None:
    """A valid single ZIP builds a manifest and a .py-only package."""
    release = _parse(
        _zip_bytes(catalog_payload=_catalog_payload()),
    )

    assert release.version == VERSION
    assert release.manifest.version == VERSION
    assert release.manifest.released_at == RELEASED_AT
    assert release.manifest.notes == NOTES
    assert release.manifest.files == (
        qr.ReleaseFile(
            name=QUIRK_NAME,
            sha256=hashlib.sha256(QUIRK_CONTENT).hexdigest(),
            size=len(QUIRK_CONTENT),
        ),
    )
    assert release.manifest.supported_devices == (
        qr.SupportedDevice(
            manufacturer="Rti-Tek",
            model="STHZB",
            file=QUIRK_NAME,
        ),
    )
    assert release.package.version == VERSION
    assert release.package.files == {QUIRK_NAME: QUIRK_CONTENT.decode("utf-8")}
    assert RELEASE_CATALOG_NAME not in release.package.files


def test_valid_v0_1_0_structure_with_two_quirks() -> None:
    """The real v0.1.0 two-file plus catalog layout is accepted."""
    files = {
        "rti_tek_etrv_zb01.py": b"ETRV = 1\n",
        "rti_tek_sthzb.py": b"STHZB = 1\n",
    }
    release = _parse(_zip_bytes(files, catalog_payload=REAL_CATALOG))

    assert [item.name for item in release.manifest.files] == list(
        REAL_QUIRK_NAMES
    )
    assert [
        (item.sha256, item.size) for item in release.manifest.files
    ] == [
        (
            hashlib.sha256(files[name]).hexdigest(),
            len(files[name]),
        )
        for name in REAL_QUIRK_NAMES
    ]
    assert [
        (device.manufacturer, device.model, device.file)
        for device in release.manifest.supported_devices
    ] == [
        ("Rti-Tek", "eTRV-ZB01", "rti_tek_etrv_zb01.py"),
        ("Rti-Tek", "STHZB", "rti_tek_sthzb.py"),
    ]
    assert sorted(release.package.files) == list(REAL_QUIRK_NAMES)


def test_release_asset_name_and_version_helpers() -> None:
    """Asset naming and strict version ordering match the contract."""
    assert qr.release_asset_name("1.2.3") == (
        "ezaiot-zha-managed-quirks-v1.2.3.zip"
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
            qr.release_asset_name(bad)  # type: ignore[arg-type]


def test_release_timestamp_and_notes_rules() -> None:
    """Timestamps need a timezone; notes allow empty and truncate safely."""
    assert qr.validate_release_timestamp(RELEASED_AT) == RELEASED_AT
    assert qr.validate_release_timestamp("2026-12-28T12:34:56+08:00") == (
        "2026-12-28T12:34:56+08:00"
    )
    for bad in (
        "",
        "   ",
        "not-a-date",
        "2026-12-28T12:34:56",
        123,
        "x" * 65,
    ):
        with pytest.raises(
            qr.QuirkReleaseError, match="release_invalid_published_at"
        ):
            qr.validate_release_timestamp(bad)

    assert qr.normalize_release_notes(None) == ""
    assert qr.normalize_release_notes("") == ""
    long_notes = "x" * (RELEASE_MAX_NOTES_LENGTH + 10)
    assert qr.normalize_release_notes(long_notes) == (
        long_notes[:RELEASE_MAX_NOTES_LENGTH]
    )
    with pytest.raises(qr.QuirkReleaseError, match="release_invalid_notes"):
        qr.normalize_release_notes(123)


def test_catalog_bytes_reject_invalid_encoding_json_and_size() -> None:
    """Catalog bytes must be small, strict UTF-8 and strict JSON."""
    good = _catalog_bytes()
    assert qr.parse_release_catalog_bytes(good)[0].file == QUIRK_NAME

    cases = (
        ("not-bytes", "catalog_invalid_bytes"),
        (b"\xff\xfe", "catalog_invalid_utf8"),
        (b"{not json", "catalog_invalid_json"),
        (
            b'{"schema_version":1,"schema_version":1,"quirks":[]}',
            "catalog_invalid_json",
        ),
        (b'{"schema_version":NaN,"quirks":[]}', "catalog_invalid_json"),
        (
            b'{"schema_version":Infinity,"quirks":[]}',
            "catalog_invalid_json",
        ),
        (b"\xef\xbb\xbf" + good, "catalog_invalid_json"),
        (b"x" * (RELEASE_MAX_CATALOG_BYTES + 1), "catalog_too_large"),
    )
    for raw, code in cases:
        with pytest.raises(qr.QuirkReleaseError, match=code):
            qr.parse_release_catalog_bytes(raw)


def _mutate(mutator: Any) -> dict[str, Any]:
    payload = _catalog_payload()
    mutator(payload)
    return payload


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (None, "catalog_not_object"),
        ([], "catalog_not_object"),
        (_mutate(lambda p: p.update(extra=True)), "catalog_unexpected_keys"),
        (_mutate(lambda p: p.pop("quirks")), "catalog_unexpected_keys"),
        (
            _mutate(lambda p: p.update(schema_version=True)),
            "catalog_unsupported_version",
        ),
        (
            _mutate(lambda p: p.update(schema_version=2)),
            "catalog_unsupported_version",
        ),
        (
            _mutate(lambda p: p.update(schema_version="1")),
            "catalog_unsupported_version",
        ),
        (
            _mutate(lambda p: p.update(schema_version=1.0)),
            "catalog_unsupported_version",
        ),
        (_mutate(lambda p: p.update(quirks=[])), "catalog_invalid_quirks"),
        (_mutate(lambda p: p.update(quirks="x")), "catalog_invalid_quirks"),
        (
            _mutate(
                lambda p: p.update(
                    quirks=[
                        {
                            "file": f"q_{i}.py",
                            "manufacturer": "Rti-Tek",
                            "model": f"M-{i}",
                        }
                        for i in range(RELEASE_MAX_DEVICE_SIGNATURES + 1)
                    ]
                )
            ),
            "catalog_invalid_quirks",
        ),
        (
            _mutate(lambda p: p["quirks"].__setitem__(0, "x")),
            "catalog_invalid_quirk_entry",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(extra=True)),
            "catalog_unexpected_quirk_keys",
        ),
        (
            _mutate(lambda p: p["quirks"][0].pop("model")),
            "catalog_unexpected_quirk_keys",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(file="../evil.py")),
            "catalog_invalid_filename",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(file="sub/evil.py")),
            "catalog_invalid_filename",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(file="evil.txt")),
            "catalog_invalid_filename",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(file=".hidden.py")),
            "catalog_invalid_filename",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(file=123)),
            "catalog_invalid_filename",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(manufacturer="")),
            "catalog_invalid_manufacturer",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(manufacturer="   ")),
            "catalog_invalid_manufacturer",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(manufacturer=1)),
            "catalog_invalid_manufacturer",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(manufacturer="x" * 65)),
            "catalog_invalid_manufacturer",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(model="")),
            "catalog_invalid_model",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(model="   ")),
            "catalog_invalid_model",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(model=1)),
            "catalog_invalid_model",
        ),
        (
            _mutate(lambda p: p["quirks"][0].update(model="x" * 129)),
            "catalog_invalid_model",
        ),
        (
            _mutate(
                lambda p: p["quirks"].append(dict(p["quirks"][0]))
            ),
            "catalog_duplicate_device",
        ),
        (
            _mutate(
                lambda p: p["quirks"].append(
                    {
                        "file": "RTI_TEK_STHZB.py",
                        "manufacturer": "Rti-Tek",
                        "model": "OTHER",
                    }
                )
            ),
            "catalog_duplicate_file",
        ),
        (
            _mutate(
                lambda p: p["quirks"].append(
                    {
                        "file": "other.py",
                        "manufacturer": "Rti-Tek",
                        "model": "STHZB",
                    }
                )
            ),
            "catalog_duplicate_device",
        ),
    ],
)
def test_invalid_catalog_payloads_are_rejected(
    payload: object, code: str
) -> None:
    """Every catalog schema and value violation has a safe code."""
    with pytest.raises(qr.QuirkReleaseError, match=code):
        qr.parse_release_catalog_payload(payload)


def test_catalog_file_set_must_match_zip_python_files() -> None:
    """Catalog entries and ZIP .py files must be exactly the same set."""
    with pytest.raises(qr.QuirkReleaseError, match="catalog_files_mismatch"):
        _parse(
            _zip_bytes(
                {QUIRK_NAME: QUIRK_CONTENT},
                catalog_payload=_catalog_payload(
                    {"other.py": b"x"}
                ),
            )
        )
    with pytest.raises(qr.QuirkReleaseError, match="catalog_files_mismatch"):
        _parse(
            _zip_bytes(
                {QUIRK_NAME: QUIRK_CONTENT, "extra.py": b"x"},
                catalog_payload=_catalog_payload(
                    {QUIRK_NAME: QUIRK_CONTENT}
                ),
            )
        )


def test_same_file_can_support_multiple_device_signatures() -> None:
    """One .py file may back several distinct manufacturer/model pairs."""
    quirks = [
        {"file": QUIRK_NAME, "manufacturer": "Rti-Tek", "model": "STHZB"},
        {
            "file": QUIRK_NAME,
            "manufacturer": "Rti-Tek",
            "model": "STHZB-ALT",
        },
    ]
    release = _parse(
        _zip_bytes(
            {QUIRK_NAME: QUIRK_CONTENT},
            catalog_payload=_catalog_payload(quirks=quirks),
        )
    )

    assert [
        (device.manufacturer, device.model, device.file)
        for device in release.manifest.supported_devices
    ] == [
        ("Rti-Tek", "STHZB", QUIRK_NAME),
        ("Rti-Tek", "STHZB-ALT", QUIRK_NAME),
    ]
    assert [item.name for item in release.manifest.files] == [QUIRK_NAME]
    assert release.package.files == {QUIRK_NAME: QUIRK_CONTENT.decode("utf-8")}


def test_catalog_accepts_maximum_device_signatures() -> None:
    """The dedicated device signature limit is inclusive at 256 entries."""
    quirks = [
        {
            "file": QUIRK_NAME,
            "manufacturer": "Rti-Tek",
            "model": f"MODEL-{index}",
        }
        for index in range(RELEASE_MAX_DEVICE_SIGNATURES)
    ]
    release = _parse(
        _zip_bytes(
            {QUIRK_NAME: QUIRK_CONTENT},
            catalog_payload=_catalog_payload(quirks=quirks),
        )
    )

    assert len(release.manifest.supported_devices) == (
        RELEASE_MAX_DEVICE_SIGNATURES
    )


def test_package_rejects_bad_container_and_size() -> None:
    """Non-ZIP, empty, oversized and malformed containers are refused."""
    for raw, code in (
        ("not-bytes", "package_invalid_zip"),
        (b"", "package_invalid_zip"),
        (b"not a zip", "package_invalid_zip"),
        (
            b"x" * (RELEASE_MAX_PACKAGE_BYTES + 1),
            "package_too_large",
        ),
    ):
        with pytest.raises(qr.QuirkReleaseError, match=code):
            _parse(raw)


def test_package_limits_and_catalog_presence() -> None:
    """32 .py plus catalog passes; 33, missing catalog/files fail."""
    files_32 = {f"q_{i}.py": b"x" for i in range(MAX_QUIRK_FILES)}
    release_32 = _parse(_zip_bytes(files_32))
    assert len(release_32.package.files) == MAX_QUIRK_FILES
    assert RELEASE_CATALOG_NAME not in release_32.package.files

    files_33 = {f"q_{i}.py": b"x" for i in range(MAX_QUIRK_FILES + 1)}
    with pytest.raises(qr.QuirkReleaseError, match="package_too_many_entries"):
        _parse(_zip_bytes(files_33))

    with pytest.raises(qr.QuirkReleaseError, match="package_missing_files"):
        _parse(_zip_bytes({}, catalog_payload=_catalog_payload()))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(QUIRK_NAME, QUIRK_CONTENT)
    with pytest.raises(qr.QuirkReleaseError, match="package_missing_catalog"):
        _parse(buffer.getvalue())


def test_package_enforces_individual_and_total_uncompressed_limits() -> None:
    """Single-file, catalog and total decompressed limits are enforced."""
    oversized_py = {QUIRK_NAME: b"x" * (MAX_QUIRK_FILE_BYTES + 1)}
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_size"):
        _parse(_zip_bytes(oversized_py))

    oversized_catalog = b"{" + b" " * (RELEASE_MAX_CATALOG_BYTES) + b"}"
    with pytest.raises(qr.QuirkReleaseError, match="catalog_too_large"):
        _parse(_zip_bytes(catalog=oversized_catalog))

    per_file = MAX_QUIRK_FILE_BYTES
    many_files = {
        f"q_{i}.py": b"x" * per_file
        for i in range(RELEASE_MAX_UNCOMPRESSED_BYTES // per_file + 1)
    }
    assert len(many_files) <= MAX_QUIRK_FILES
    assert len(many_files) * per_file > RELEASE_MAX_UNCOMPRESSED_BYTES
    with pytest.raises(
        qr.QuirkReleaseError, match="package_uncompressed_too_large"
    ):
        _parse(_zip_bytes(many_files))


def _zip_raw(
    items: list[tuple[object, bytes]],
    *,
    compression: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as archive:
        for name, content in items:
            archive.writestr(name, content)
    return buffer.getvalue()


def _patch_central_entry(
    raw: bytes,
    filename: str,
    *,
    file_size: int | None = None,
    crc: int | None = None,
) -> bytes:
    data = bytearray(raw)
    eocd = data.rfind(b"PK\x05\x06")
    assert eocd >= 0
    cd_size = int.from_bytes(data[eocd + 12 : eocd + 16], "little")
    cd_offset = int.from_bytes(data[eocd + 16 : eocd + 20], "little")
    target = filename.encode("utf-8")
    position = cd_offset
    end = cd_offset + cd_size
    while position < end:
        assert data[position : position + 4] == b"PK\x01\x02"
        name_len = int.from_bytes(
            data[position + 28 : position + 30], "little"
        )
        extra_len = int.from_bytes(
            data[position + 30 : position + 32], "little"
        )
        comment_len = int.from_bytes(
            data[position + 32 : position + 34], "little"
        )
        name = bytes(data[position + 46 : position + 46 + name_len])
        if name == target:
            if crc is not None:
                data[position + 16 : position + 20] = crc.to_bytes(4, "little")
            if file_size is not None:
                data[position + 24 : position + 28] = file_size.to_bytes(
                    4, "little"
                )
            return bytes(data)
        position += 46 + name_len + extra_len + comment_len
    raise AssertionError(f"central entry not found: {filename}")


def _set_encrypted_flag(data: bytes) -> bytes:
    raw = bytearray(data)
    start = 0
    while True:
        index = raw.find(b"PK\x03\x04", start)
        if index < 0:
            break
        flags = int.from_bytes(raw[index + 6 : index + 8], "little") | 0x1
        raw[index + 6 : index + 8] = flags.to_bytes(2, "little")
        start = index + 4
    start = 0
    while True:
        index = raw.find(b"PK\x01\x02", start)
        if index < 0:
            break
        flags = int.from_bytes(raw[index + 8 : index + 10], "little") | 0x1
        raw[index + 8 : index + 10] = flags.to_bytes(2, "little")
        start = index + 4
    return bytes(raw)


def test_package_rejects_directories_symlinks_and_encryption() -> None:
    """Directory, symlink and encrypted entries are refused."""
    catalog = _catalog_bytes()

    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
        _parse(
            _zip_raw(
                [
                    (RELEASE_CATALOG_NAME, catalog),
                    (QUIRK_NAME, QUIRK_CONTENT),
                    ("sub/", b""),
                ]
            )
        )

    link = zipfile.ZipInfo(QUIRK_NAME)
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
        _parse(
            _zip_raw(
                [
                    (RELEASE_CATALOG_NAME, catalog),
                    (link, b"/etc/passwd"),
                ]
            )
        )

    with pytest.raises(qr.QuirkReleaseError, match="package_encrypted_entry"):
        _parse(_set_encrypted_flag(_zip_bytes()))


@pytest.mark.parametrize(
    "compression", (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
)
def test_package_accepts_stored_and_deflated_compression(
    compression: int,
) -> None:
    """Only the explicitly allowed ZIP compression methods are accepted."""
    raw = _zip_raw(
        [
            (RELEASE_CATALOG_NAME, _catalog_bytes()),
            (QUIRK_NAME, QUIRK_CONTENT),
        ],
        compression=compression,
    )
    release = _parse(raw)
    assert release.package.files == {QUIRK_NAME: QUIRK_CONTENT.decode("utf-8")}


@pytest.mark.parametrize(
    "compression", (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA)
)
def test_package_rejects_unsupported_compression(compression: int) -> None:
    """Unsupported compression methods are rejected before reading."""
    raw = _zip_raw(
        [
            (RELEASE_CATALOG_NAME, _catalog_bytes()),
            (QUIRK_NAME, QUIRK_CONTENT),
        ],
        compression=compression,
    )
    with pytest.raises(
        qr.QuirkReleaseError, match="package_unsupported_compression"
    ):
        _parse(raw)


def test_package_rejects_forged_small_central_directory_size() -> None:
    """A forged small central size/CRC cannot hide larger decompressed data."""
    hidden = b"A" * (MAX_QUIRK_FILE_BYTES + 4096)
    forged = _patch_central_entry(
        _zip_bytes({QUIRK_NAME: hidden}),
        QUIRK_NAME,
        file_size=10,
        crc=zlib.crc32(hidden[:10]),
    )
    with pytest.raises(qr.QuirkReleaseError) as exc_info:
        _parse(forged)
    assert exc_info.value.code in {
        "package_invalid_size",
        "package_read_error",
    }

    actual = QUIRK_CONTENT
    forged = _patch_central_entry(
        _zip_bytes({QUIRK_NAME: actual}),
        QUIRK_NAME,
        file_size=4,
        crc=zlib.crc32(actual),
    )
    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_size"):
        _parse(forged)


def test_package_rejects_crc_mismatch() -> None:
    """CRC verification still rejects a same-size tampered payload."""
    forged = _patch_central_entry(_zip_bytes(), QUIRK_NAME, crc=0)
    with pytest.raises(qr.QuirkReleaseError, match="package_read_error"):
        _parse(forged)


def test_package_rejects_duplicate_entries_and_unsafe_names() -> None:
    """Duplicate members, path traversal and non-root names are refused."""
    catalog = _catalog_bytes()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        duplicate = _zip_raw(
            [
                (RELEASE_CATALOG_NAME, catalog),
                (QUIRK_NAME, QUIRK_CONTENT),
                (QUIRK_NAME, QUIRK_CONTENT),
            ]
        )
        duplicate_catalog = _zip_raw(
            [
                (RELEASE_CATALOG_NAME, catalog),
                (RELEASE_CATALOG_NAME, catalog),
                (QUIRK_NAME, QUIRK_CONTENT),
            ]
        )
    for raw in (duplicate, duplicate_catalog):
        with pytest.raises(qr.QuirkReleaseError, match="package_duplicate_entry"):
            _parse(raw)

    casefold_duplicate = _zip_raw(
        [
            (RELEASE_CATALOG_NAME, catalog),
            ("Foo.py", b"x"),
            ("foo.py", b"y"),
        ]
    )
    with pytest.raises(qr.QuirkReleaseError, match="package_duplicate_entry"):
        _parse(casefold_duplicate)

    for bad_name in (
        "../evil.py",
        "sub/evil.py",
        "sub/ezaiot-managed-quirks.json",
        "readme.txt",
        "/evil.py",
        "..\\evil.py",
    ):
        with pytest.raises(qr.QuirkReleaseError, match="package_invalid_entry"):
            _parse(
                _zip_raw(
                    [
                        (RELEASE_CATALOG_NAME, catalog),
                        (bad_name, b"x"),
                    ]
                )
            )


def test_package_rejects_invalid_utf8_and_read_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Catalog and Quirk files must be UTF-8 and corrupt reads are mapped."""
    with pytest.raises(qr.QuirkReleaseError, match="catalog_invalid_utf8"):
        _parse(_zip_bytes(catalog=b"\xff\xfe"))

    with pytest.raises(qr.QuirkReleaseError, match="package_invalid_utf8"):
        _parse(_zip_bytes({QUIRK_NAME: b"\xff\xfe"}))

    def fail_read(self: zipfile.ZipExtFile, n: int = -1) -> bytes:
        raise zlib.error("corrupt stream")

    monkeypatch.setattr(zipfile.ZipExtFile, "read", fail_read)
    with pytest.raises(qr.QuirkReleaseError, match="package_read_error"):
        _parse(_zip_bytes())


def test_package_metadata_arguments_are_validated_and_truncated() -> None:
    """Version, timestamp and notes arguments follow the metadata rules."""
    raw = _zip_bytes()
    with pytest.raises(qr.QuirkReleaseError, match="invalid_release_version"):
        _parse(raw, version="1.2")
    with pytest.raises(
        qr.QuirkReleaseError, match="release_invalid_published_at"
    ):
        _parse(raw, released_at="2026-12-28T12:34:56")
    with pytest.raises(qr.QuirkReleaseError, match="release_invalid_notes"):
        _parse(raw, notes=123)

    long_notes = "n" * (RELEASE_MAX_NOTES_LENGTH + 5)
    release = _parse(raw, notes=long_notes)
    assert release.notes == long_notes[:RELEASE_MAX_NOTES_LENGTH]
    assert _parse(raw, notes="").notes == ""
    assert _parse(raw, notes=None).notes == ""
