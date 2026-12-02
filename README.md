```text
       __          ____             __
  ___ / /         / __ \____ ______/ /_____  _____
 / -_) /  ______ / /_/ / __ `/ ___/ __/ __ \/ ___/
 \__/_/  /_____// ____/ /_/ (__  ) /_/ /_/ / /
               /_/    \__,_/____/\__/\____/_/
        [ 100% TROMPO  |  HOT SALSA  |  EXTRA GUAC ]

                   .---.        ~  ~  ~
               .-~'     '~-.   ( HOT! )
             .'  .  *   .  *'.  ~  ~
            /  *  EL PASTOR   \   >>>  FOIL WRAPPED
           |  [=== INBOUND ===]|  >>>  & READY TO ROLL
            \  *  ~ TROMPO ~  /
             '._____________.'
```

# El Pastor

> [!NOTE]
> **DoorDash CLI Closed Beta Disclosure:** Browserless ordering (`el-pastor login`, `el-pastor dd ...`, `el-pastor order --via dd-cli`) is built on DoorDash's official [`dd-cli`](https://github.com/doordash-oss/doordash-cli), which is currently in **closed beta / waitlist-only**. Those commands will not authenticate or submit orders unless your DoorDash account has been approved via the [DoorDash CLI waitlist](https://forms.gle/gvCQZvu9C1EKA6aM6). Browser handoff mode (`el-pastor order --copy --open`) works for anyone without beta access.

**Because clicking through 14 DoorDash modals just to order the exact same al pastor burrito every Friday night is beneath you.**

`el-pastor` is a silly, fast CLI for remembering your exact burrito preferences and firing off your DoorDash order on demand. Pure, foil-wrapped pork-off-the-trompo energy straight from your terminal.

---

## Why?

- **Persistent burrito memory** stored in `~/.config/el-pastor/config.json` (overridable via `EL_PASTOR_CONFIG` or `--config`).
- **On-demand tweaks** with lazy shorthands (`el-pastor set spice volcanic`, `el-pastor set pineapple true`, `el-pastor set drink horchata`).
- **Built-in craving presets**: `classic`, `volcanic`, `late-night`, `clean-bulk` — plus save your own.
- **DoorDash first (default provider: `doordash` / `dd`)**:
  - **Browserless mode (`dd-cli`)** via DoorDash's official [`dd-cli`](https://github.com/doordash-oss/doordash-cli) (`el-pastor login`, `el-pastor order --via dd-cli`).
  - **Browser handoff mode** with validated DoorDash URLs, copy-pasteable special instructions, and a taqueria order ticket (`el-pastor order --copy --open`).
- **Zero third-party runtime dependencies** (pure Python 3.11+ stdlib).

---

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

### 1. Log in (defaults to DoorDash / `dd`)

```bash
# Uses the active provider (DoorDash via dd-cli)
el-pastor login

# Or store local account metadata (0600 permissions)
el-pastor login --local

# Manage providers
el-pastor provider list
el-pastor provider set dd
```

### 2. Dial in your dream burrito

```bash
# Interactive setup wizard
el-pastor setup

# Or tweak any setting on demand
el-pastor set store "Taqueria El Pastor"
el-pastor set spice volcanic
el-pastor set pineapple true
el-pastor set guac true
el-pastor set drink horchata

# Inspect your saved build
el-pastor prefs
```

### 3. Deploy the burrito

```bash
# Preview your taqueria ticket (dry run — zero money moved)
el-pastor order --dry-run

# Browserless via DoorDash's official dd-cli
el-pastor dd search
el-pastor set store_id 12345
el-pastor set item_id 98765
el-pastor order --via dd-cli --dry-run
el-pastor order --via dd-cli --submit

# Or browser handoff with clipboard instructions
el-pastor order --copy --open

# Feeling reckless? Use a preset
el-pastor preset list
el-pastor order --preset late-night --dry-run
```

---

## Development

- Repository rules: [AGENTS.md](AGENTS.md)
- Delivery workflow: [docs/development/workflow.md](docs/development/workflow.md)
- Contributing guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- License: [MIT](LICENSE)

Run the local test suite:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
