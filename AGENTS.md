# Repository Guidelines

## Project Structure

Aqara LANLink is a Home Assistant (HA) integration in `custom_components/aqara_lanlink/`.
Start with `config_flow.py` for setup, `hub/` for LAN communication, and `device/`
for the catalogue and entity descriptors. Platform modules such as `sensor.py`
sit at the integration root alongside `brand/` assets. Keep `strings.json` and
`translations/en.json` identical.

Tests live in `tests/`, with shared fixtures in `tests/conftest.py`. Look up
model strings in [the catalogue](docs/catalogue/index.md).

## Local Development and Test Commands

No build step is required. Symlink or mount the integration directory at
`<config>/custom_components/aqara_lanlink/` in a development HA instance.
Restart HA and add Aqara LANLink under **Settings > Devices & Services**.

From the repository root, create separate environments for the minimum and
latest HA versions tested in CI. Run both suites before submitting changes.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements_test.txt
.venv/bin/python -m pytest -q

python3.14 -m venv .venv-latest
.venv-latest/bin/python -m pip install -r requirements_test_latest.txt
.venv-latest/bin/python -m pytest -q
```

## Coding Style and Device Overrides

Use four-space indentation, type hints, `snake_case` for functions and modules,
`PascalCase` for classes, and `UPPER_CASE` for constants. Match nearby code
because the repository has no configured Python formatter or linter.
CI validates the integration with Hassfest and HACS.

Edit `device/models/<package>/overrides.py` for trait corrections. Leave generated
`data.json` and the `__init__.py` shim untouched. In `OVERRIDES`, map each wire
path (e.g. `5.160.33001`) to a complete `TraitSpec` or to `None` to suppress it.
See [the overrides reference](docs/overrides.md).

## Testing Guidelines

Use pytest with `pytest-homeassistant-custom-component`. Name files `test_*.py`
and functions `test_*`. To run one file, use
`.venv/bin/python -m pytest -q tests/test_config_flow.py`.
CI sets no minimum coverage percentage.

Keep tests offline. Use `mock_setup_entry` to skip hub setup and
`no_lan_discovery` to disable network discovery.

For each changed model, add assertions in `tests/device/models/<package>/test_<package>.py`
for corrected or suppressed traits. Use a module-local autouse fixture to call
the relevant catalogue or registry layer's `reset_for_tests()` before and after
each test.

## Commits and Pull Requests

Use short imperative subjects, such as `Add user override file loader`.
Explain what changed, why, and how you tested it in the PR.

For new models or missing traits, open or find a **New Device Support** issue
first and link it with `Closes #123`. For uncatalogued models, wait for a
maintainer to merge the generated data before adding overrides.
Use the [device PR template](.github/PULL_REQUEST_TEMPLATE/new-device.md)
to list model strings, firmware, region, hardware checks, and untested traits.
