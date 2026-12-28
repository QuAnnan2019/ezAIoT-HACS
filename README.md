# ezAIoT Home Assistant Integration (HACS App)

ezAIoT is a Home Assistant custom integration distributed through HACS. It
will guide users through releasing ezAIoT ZHA Quirks, configuring
`configuration.yaml`, restarting Home Assistant and reconfiguring devices
from a sidebar panel, with independent Quirk updates and a support entry.

> **Status: early development (M1 backend in progress).** Config flow,
> managed Quirk directory/deployment, effective YAML checks, the guide state
> machine and read-only status/recheck WebSocket commands are implemented.
> The sidebar panel UI, restart flow, Quirk update channel and diagnostics
> are not implemented yet. Do not use this in production.

## Requirements

- Home Assistant 2026.11 or newer
- Python 3.14 for development
- Node.js (only to syntax-check the panel JavaScript)

## Repository layout

| Path | Purpose |
|---|---|
| `custom_components/ezaiot/` | Integration code, WebSocket API, frontend panel and translations |
| `tests/` | Pytest unit tests and Home Assistant import smoke tests |
| `docs/PRD.md` | Approved product requirements (v1.1) |
| `docs/api-status.md` | Panel status WebSocket contract |
| `hacs.json` | HACS repository metadata |
| `.github/workflows/ci.yml` | Continuous integration checks |

## Local development

Create a Python 3.14 virtual environment and install the test tools:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --requirement requirements_test.txt
```

On Windows use `.venv\Scripts\python.exe` instead of
`.venv/bin/python`.

`requirements_test.txt` pins Home Assistant 2026.11.2 so the import smoke
tests run against the target runtime. `pytest-homeassistant-custom-component`
is not used because its latest release still pins Home Assistant 2026.10.4.

Run the checks:

```bash
.venv/bin/python -m ruff check custom_components tests
.venv/bin/python -m pytest
node --check custom_components/ezaiot/frontend/ezaiot-panel.js
```

## Local installation for testing

HACS distribution is not available yet. To try the skeleton locally, copy
`custom_components/ezaiot` to `<config>/custom_components/ezaiot`, restart
Home Assistant, add the **ezAIoT** integration under **Settings > Devices &
services**, then open **ezAIoT** in the sidebar.

## Documentation

- [Product requirements](docs/PRD.md)
- [Panel status API](docs/api-status.md)
- [Development guide](AGENTS.md)
