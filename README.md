# El Pastor

A silly, zero-AI CLI application for ordering your favorite **al pastor burrito** via **DoorDash** — with persistent preferences you can tweak on demand.

## Features

- **Persistent preferences** stored in `~/.config/el-pastor/config.json` (overridable via `EL_PASTOR_CONFIG` or `--config`).
- **On-demand updates** with friendly shorthands (`el-pastor set spice volcanic`, `el-pastor set guac true`, `el-pastor set store "Taqueria El Pastor"`).
- **Interactive setup wizard** (`el-pastor setup`) to dial in your exact burrito build.
- **Named presets** (`classic`, `volcanic`, `late-night`, `clean-bulk`, plus your own custom builds).
- **DoorDash handoff** that builds a direct store or search URL, formats a copy-pasteable special-instructions note, prints a taqueria-style receipt, and optionally opens DoorDash in your browser (`--open`) so you review and pay directly.
- **Zero AI integration & zero third-party runtime dependencies** (pure Python 3.11+ stdlib).

## Quickstart

Run directly without installing:

```bash
PYTHONPATH=src python3 -m el_pastor --help
```

Or install in editable mode:

```bash
pip install -e .
el-pastor --help
```

### Example commands

```bash
# Store your DoorDash account metadata / token locally (0600 permissions)
el-pastor auth login
el-pastor auth status

# Inspect your saved burrito & DoorDash preferences
el-pastor prefs

# Customize your burrito interactively
el-pastor setup

# Change any setting on demand
el-pastor set store "Taqueria Guadalajara"
el-pastor set url "https://www.doordash.com/store/taqueria-guadalajara-12345/"
el-pastor set spice volcanic
el-pastor set pineapple true
el-pastor set drink horchata

# Preview and prepare your DoorDash order
el-pastor order --dry-run

# Prepare your order, copy item instructions to clipboard, and open DoorDash
el-pastor order --copy --open

# Use a preset for tonight's craving
el-pastor preset list
el-pastor order --preset late-night --open

# Browserless ordering via the official DoorDash CLI (`dd-cli`)
el-pastor dd status
el-pastor dd login
el-pastor dd search
el-pastor set store_id 12345
el-pastor set item_id 98765
el-pastor order --via dd-cli --dry-run
el-pastor order --via dd-cli --submit
```

## Development

- Repository rules: [AGENTS.md](AGENTS.md)
- Delivery workflow: [docs/development/workflow.md](docs/development/workflow.md)
- Contributing guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- License: [MIT](LICENSE)

Run the local test suite:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
