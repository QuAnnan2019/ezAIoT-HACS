# ezAIoT for Home Assistant

ezAIoT is a HACS-distributed Home Assistant custom integration with a sidebar
panel. It guides ezAIoT ZHA users through managed Quirk files, the
`configuration.yaml` change, a Home Assistant restart, device
reconfiguration, independent Quirk updates, and technical support. The panel
is English-only in this release.

> **Release candidate (0.1.0).** The implementation, automated tests and
> local packaging rehearsal are in place, but this release has not yet been
> validated on a real Home Assistant instance, a physical device, a real
> browser or through a full live GitHub Release installation. The
> placeholders listed in the
> [release checklist](docs/release-checklist.md) must be replaced before a
> public release.

## What it does

- Guides setup through the states used by the sidebar panel: no paired
  devices yet, YAML configuration, Home Assistant restart, and device
  reconfiguration.
- Creates `/config/zha_quirks/ezaiot/` and releases managed Quirk files
  there. ezAIoT never edits `configuration.yaml`.
- Offers an administrator-only restart action and shows a waiting/reconnect
  view while Home Assistant restarts. A Quirk's self-report must match the
  installed managed version before the guide advances to device
  reconfiguration.
- Opens an in-panel device page for ready devices and deep-links to the
  native ZHA device page. It never deletes devices, entities or automations.
- Exposes a native Update entity, `ezAIoT Quirks`, for independently
  released Quirk packages. Installing an update validates and atomically
  deploys files, keeps one previous backup, and reports restart required.
- Provides a support center with email actions and an administrator-only,
  redacted diagnostics JSON download.
- Follows `hass.language` with an English fallback. This release ships only
  the English catalog.

## Requirements

- Home Assistant 2026.11 or newer (the minimum in `hacs.json` is
  `2026.11.0`)
- HACS with custom repository support
- Python 3.14 for development and tests (Home Assistant 2026.11.2 is pinned
  in `requirements_test.txt`)
- Node.js 22 or newer to syntax-check the panel modules and run their
  built-in tests (no npm dependencies)

## Install with HACS

1. In HACS open **Integrations**, use the three-dot menu to open
   **Custom repositories**, paste
   `https://github.com/QuAnnan2019/ezAIoT-HACS`, choose **Integration** as the
   category, and add it.
2. Search for **ezAIoT** in HACS, download it, and restart Home Assistant.
   HACS cannot execute integration setup, so the first installation must go
   through a restart.
3. Open **Settings > Devices & services > Add integration**, search for
   **ezAIoT**, and add it. The integration is single-instance; adding it
   again is rejected as already configured.
4. Open **ezAIoT** in the Home Assistant sidebar.

For local development, copy `custom_components/ezaiot` into
`<config>/custom_components/ezaiot` (without caches or temporary files),
restart Home Assistant, add the **ezAIoT** integration, and open **ezAIoT**
in the sidebar.

## ZHA configuration and managed Quirk files

The integration creates the managed directory `/config/zha_quirks/ezaiot/`
during setup and releases managed Quirk files there. Add this block to
`configuration.yaml`:

```yaml
zha:
  custom_quirks_path: /config/zha_quirks/ezaiot/
```

If a `zha:` section already exists, add only the
`custom_quirks_path` line under it. Do not add a second `zha:` key, use
two spaces for indentation, and do not use tabs. The panel checks while it
is open and continues to step 3 automatically after saving, or you can use
**Recheck**. The tutorial dialog in the panel walks through these steps.

Restart Home Assistant after saving so ZHA can load the Quirk files. On
uninstalling, the integration removes the panel and Update entity but does
not delete deployed Quirk files. To clean up completely, remove the
`custom_quirks_path` line from `configuration.yaml`, remove the
integration, restart Home Assistant, then manually delete
`/config/zha_quirks/ezaiot/`.

## Guided setup states

- **Scenario A (no ezAIoT devices):** copy the YAML block, open the
  four-step editor tutorial, or follow the Amazon placeholder link in a new
  tab. The link uses fixed UTM parameters and no device or user data.
- **Step 2:** add the ZHA configuration to `configuration.yaml`; the panel
  polls while open and advances automatically after the effective YAML is
  detected. The guide card contains the only **Recheck** button.
- **Step 3:** an administrator can restart Home Assistant (Core only; the
  host is not rebooted). Non-administrators see instructions instead of the
  action. The panel shows a waiting state while disconnected and resumes
  after reconnecting.
- **Step 4:** ready device cards open the device page, where **Reconfigure
  device** links to the ZHA device page. The page does not expose raw IEEE
  addresses, entity IDs or raw cluster attributes.
- **Success page 08 and review prompts** are not implemented yet; their
  rules are pending a product decision.

## Quirk release and Update entity

The Quirk release source is the configurable constant
`QUIRK_RELEASE_REPOSITORY` in `const.py`, using GitHub's
`owner/repository` form. The default is `quannan2019/zigbee-quircks`
(`https://github.com/quannan2019/zigbee-quircks`). Setting the constant to
an empty value explicitly disables the source and reports
`not_configured`.

The client reads the latest GitHub Release and downloads exactly one asset,
`ezaiot-zha-managed-quirks-v{version}.zip`. Release `tag_name`,
`published_at` and `body` provide the version, release time and notes (`body`
may be a string, `null` or omitted; `null`/omitted becomes an empty string,
and longer bodies are truncated to 1024 characters). GitHub's canonical
owner casing in the asset download URL is accepted; the tag and asset name
remain case-sensitive and exact. There is no separate manifest asset:
the ZIP contains a root-level `ezaiot-managed-quirks.json` catalog with
`schema_version` 1 and `quirks` entries (`file`, `manufacturer`, `model`),
plus 1 to 32 root-level `.py` files. One `.py` file may back multiple device
signatures, with up to 256 distinct `(manufacturer, model)` entries. Only
stored and deflated ZIP members are accepted. Validation enforces strict
UTF-8 and JSON, exact catalog keys, matching catalog and ZIP file sets, safe
and case-insensitively unique filenames, per-file and total uncompressed size
limits, bounded streaming decompression with declared-size and CRC checks,
and rejection of directories, symlinks, encrypted or duplicate entries, path
traversal and unexpected files. SHA-256 hashes and raw `.py` byte sizes are
computed from the downloaded ZIP and written to the local deployment
manifest `.ezaiot-manifest.json`; the catalog JSON is never deployed. The
v0.1.0 GitHub Release metadata, single-ZIP download and ZIP/catalog parsing
have been verified online; installing it through Home Assistant, restart
handling and real ZHA loading remain unverified.

The native **ezAIoT Quirks** Update entity supports
installing a validated release with progress, shows installed/latest
versions and release summary, and reports `restart_required`. It does not
auto-update. A background check runs every six hours. Installation validates
the package strictly, replaces files atomically, keeps one
backup, and restores the previous files on failure. There is no user-facing
rollback button. No package signature is present or verified: signature
verification (UP-07) is not implemented, and the signing policy is still
pending.

The Update entity exposes `restart_required`; the sidebar panel does not yet
show Update status or a restart-required prompt.

## Support center and diagnostics

Use **Email support** in the panel header to open the support page, write an
email, or copy the support address with feedback. The response-time copy
still contains `(placeholder)` and must be confirmed before release.

Administrators can download a timestamped, redacted diagnostics JSON file.
The report includes version and Quirk status information, managed file
names, hashed IEEE identifiers and endpoint/cluster summaries, while
excluding device names, raw IEEE addresses, entity IDs, tokens, raw cluster
attributes and private paths. Non-administrators cannot download it. See
the [diagnostics contract](docs/diagnostics.md) for the exact structure.

## Language and accessibility

The panel resolves `hass.language` (with locale fallback), normalizes tags
such as `en-GB` to `en`, and falls back to English for unsupported
languages or missing keys. Switching the language re-renders the panel.
Only the English catalog ships in this release. See
[internationalization](docs/i18n.md) for adding languages.

Accessibility and performance review findings, automated coverage and
unverified browser checks are recorded in
[accessibility and performance](docs/accessibility-performance.md).

## Current limitations and placeholders

- Real Home Assistant installation and restart, Raspberry Pi, physical device
  and browser validation remain pending (v0.1.0 GitHub metadata, asset
  download and ZIP/catalog parsing have been verified online).
- Brand PNGs and `assets/icon.svg` are provisional.
- Device identification currently uses the temporary manufacturer rule
  `Rti-Tek`; the Amazon link uses a placeholder URL; support response time
  contains `(placeholder)`.
- Signature verification (UP-07), success page 08, review prompts, persistent
  notifications, panel-side Update status hints, a LICENSE file, and
  screenshots/preview assets are not yet present.
- The complete replacement list, installation rehearsal, upgrade and
  rollback notes are in the [release checklist](docs/release-checklist.md).
  `python scripts/validate_release.py --strict` intentionally fails while
  documented placeholders remain.

## Development

| Path | Purpose |
|---|---|
| `custom_components/ezaiot/` | Integration code, WebSocket API, frontend modules, translations and brand assets |
| `custom_components/ezaiot/frontend/` | Build-free ES modules for the sidebar panel and i18n catalogs |
| `tests/` | Pytest tests, Home Assistant import smoke tests and `tests/js` Node tests |
| `scripts/validate_release.py` | Standard-library release validation and temporary zip packaging rehearsal |
| `docs/` | Product baseline, API contracts, i18n, accessibility and release checklist |
| `hacs.json` | HACS repository metadata |
| `.github/workflows/ci.yml` | Continuous integration checks |

Create a Python 3.14 virtual environment and install the test tools:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --requirement requirements_test.txt
```

On Windows use `.venv\Scripts\python.exe`. Run the checks that CI runs:

```bash
.venv/bin/python -m ruff check custom_components tests scripts
.venv/bin/python -m pytest
node --check custom_components/ezaiot/frontend/ezaiot-panel.js
node --check custom_components/ezaiot/frontend/panel-model.js
node --check custom_components/ezaiot/frontend/i18n.js
node --check custom_components/ezaiot/frontend/translations/en.js
node --test tests/js/i18n.test.mjs tests/js/panel-model.test.mjs tests/js/panel-runtime.test.mjs
python -m json.tool hacs.json
python -m json.tool custom_components/ezaiot/manifest.json
python -m json.tool custom_components/ezaiot/strings.json
python -m json.tool custom_components/ezaiot/translations/en.json
python scripts/validate_release.py
```

The release validator uses only the standard library and does not access the
network. It checks metadata and versions, backend/frontend translations,
brand PNG headers and sizes, integration tree cleanliness and README local
links, then assembles `custom_components/ezaiot` into a temporary zip and
removes it. `--check-only` skips the packaging rehearsal; `--strict` fails
while pre-release placeholders remain. It rejects bytecode caches inside
the integration tree, and `tests/conftest.py` disables bytecode writing
during pytest so test runs do not leave caches there.

## Documentation

- [Product requirements (v1.1)](docs/PRD.md)
- [Panel status and WebSocket API](docs/api-status.md)
- [Quirk release and Update entity contract](docs/quirk-release.md)
- [Quirk self-report reference](docs/quirk-self-report.md)
- [Support center and diagnostics](docs/diagnostics.md)
- [Internationalization and English catalog](docs/i18n.md)
- [Accessibility and performance](docs/accessibility-performance.md)
- [Release checklist and rehearsal](docs/release-checklist.md)
- [Development guide](AGENTS.md)
- [Release validator](scripts/validate_release.py)
