# ezAIoT Integration Development Guide

## Purpose

This repository contains the `ezaiot` Home Assistant custom integration,
distributed through HACS, and its sidebar panel. The approved product
requirements live in [docs/PRD.md](docs/PRD.md) (v1.1). Implement what the PRD
specifies; do not change product behaviour without updating the PRD first.

## Repository layout

- `custom_components/ezaiot/`: Python integration, WebSocket API, frontend
  panel module, translations and brand assets.
- `tests/`: pytest unit tests plus import smoke tests against the pinned
  Home Assistant package; `tests/js/` holds Node tests for pure panel
  helpers and rendering.
- `docs/`: tracked project documentation. `docs/PRD.md` is the product
  baseline; other design notes belong here too.
- `scripts/`: standalone release validation and temporary packaging rehearsal.
- `assets/`: repository level brand assets.

## Boundaries

- Write only inside the managed Quirk directory
  (`/config/zha_quirks/ezaiot/`) and never edit `configuration.yaml`.
- Mutating actions (restart, Quirk install, diagnostics export) are
  administrator-only and must be re-checked on the server side.
- Do not read or expose device names, raw IEEE addresses, entity IDs, tokens
  or raw cluster attributes in diagnostics or logs.
- Keep `custom_components/ezaiot/__init__.py` free of import-time side
  effects: Quirk files will import the integration package's
  `quirk_runtime` module during ZHA setup.
- `quirk_runtime.py` must stay standard-library only and must never raise
  when called from a Quirk module.
- Do not add dependencies unless the PRD requires them.

## Toolchain

- Target runtime: Home Assistant 2026.11 or newer, Python 3.14.
- Test tools: `pytest`, `ruff` and `homeassistant==2026.11.2` pinned in
  `requirements_test.txt`.
- `pytest-homeassistant-custom-component` is intentionally not used: its
  latest release pins Home Assistant 2026.10.4, which does not match the
  target runtime.
- Node.js 22+ syntax-checks the panel JavaScript and runs its built-in tests
  for the pure panel helpers (no npm dependencies).

## Verified development commands

Create the environment (Linux/macOS; on Windows use
`.venv\Scripts\python.exe`):

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --requirement requirements_test.txt
```

Run the checks that CI runs:

```bash
.venv/bin/python -m ruff check custom_components tests scripts
.venv/bin/python -m pytest
node --check custom_components/ezaiot/frontend/ezaiot-panel.js
node --check custom_components/ezaiot/frontend/panel-model.js
node --check custom_components/ezaiot/frontend/i18n.js
node --check custom_components/ezaiot/frontend/translations/en.js
node --test tests/js/i18n.test.mjs tests/js/panel-model.test.mjs tests/js/panel-runtime.test.mjs
```

Validate the JSON files:

```bash
python -m json.tool hacs.json
python -m json.tool custom_components/ezaiot/manifest.json
python -m json.tool custom_components/ezaiot/strings.json
python -m json.tool custom_components/ezaiot/translations/en.json
```

Validate the release metadata and rehearse packaging in a temporary directory:

```bash
python scripts/validate_release.py
```

The validator exits non-zero on errors and never writes release artifacts into
the repository. Run it with `--strict` after replacing the pre-release
placeholders listed in [docs/release-checklist.md](docs/release-checklist.md).

## Testing rules

- Business rules (state machine, YAML checks, Quirk release validation,
  deployment guards) must be testable without a running Home Assistant.
- Every functional change ships with the tests that prove its acceptance
  criteria from the PRD. Report what was actually executed.
- Do not mark a step complete while real-device validation required by the
  PRD is still unverified; record it as an open item instead.

## Commit rules

- Use a concise English subject of at most 70 characters; no trailing period.
- If a body is needed, leave one blank line, write it in Chinese and keep
  every line at 70 characters or fewer.
- One commit solves one logical problem and contains only the declarations,
  implementation, wiring and tests needed for it.
- Never commit `.venv`, caches, generated files, secrets or local scratch
  files. Stage files explicitly and inspect `git diff --cached` before
  committing.
- Do not push without a completed code review and human confirmation.
