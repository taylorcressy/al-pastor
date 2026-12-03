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
            /  *  AL PASTOR   \   >>>  FOIL WRAPPED
           |  [=== INBOUND ===]|  >>>  & READY TO ROLL
            \  *  ~ TROMPO ~  /
             '._____________.'
```

# Al Pastor

> [!NOTE]
> **DoorDash CLI Closed Beta Disclosure:** Browserless ordering (`al-pastor login`, `al-pastor dd ...`, `al-pastor order --via dd-cli`) is built on DoorDash's official [`dd-cli`](https://github.com/doordash-oss/doordash-cli), which is currently in **closed beta / waitlist-only**. Those commands will not authenticate or submit orders unless your DoorDash account has been approved via the [DoorDash CLI waitlist](https://forms.gle/gvCQZvu9C1EKA6aM6). Browser handoff mode (`al-pastor order --copy --open`) works for anyone without beta access.

**Because clicking through 14 DoorDash modals just to order the exact same al pastor burrito every Friday night is beneath you.**

`al-pastor` is a silly, fast CLI for remembering your exact burrito preferences and firing off your DoorDash order on demand. Pure, foil-wrapped pork-off-the-trompo energy straight from your terminal.

---

## Why?

- **Persistent burrito memory** stored in `~/.config/al-pastor/config.json` (overridable via `AL_PASTOR_CONFIG` or `--config`).
- **On-demand tweaks** with lazy shorthands (`al-pastor set spice volcanic`, `al-pastor set pineapple true`, `al-pastor set drink horchata`).
- **Built-in craving presets**: `classic`, `volcanic`, `late-night`, `clean-bulk` — plus save your own.
- **DoorDash first (default provider: `doordash` / `dd`)**:
  - **Browserless mode (`dd-cli`)** via DoorDash's official [`dd-cli`](https://github.com/doordash-oss/doordash-cli) (`al-pastor login`, `al-pastor order --via dd-cli`).
  - **Browser handoff mode** with validated DoorDash URLs, copy-pasteable special instructions, and a taqueria order ticket (`al-pastor order --copy --open`).
- **Zero third-party runtime dependencies** (pure Python 3.11+ stdlib).

---

## Quickstart

Install into an isolated virtual environment (safe on Gentoo / PEP 668 distros) and link `~/.local/bin/al-pastor`:

```bash
./scripts/install.sh
# Or for local development (editable install):
./scripts/install.sh --editable
# To uninstall:
./scripts/install.sh --uninstall
```

Or run directly without installing:

```bash
PYTHONPATH=src python3 -m al_pastor --help
```

Or install with `pipx`:

```bash
pipx install .
al-pastor --help
```

### 1. Log in (defaults to DoorDash / `dd`)

```bash
# Uses the active provider (DoorDash via dd-cli)
al-pastor login

# Or store local account metadata (0600 permissions)
al-pastor login --local

# Manage providers
al-pastor provider list
al-pastor provider set dd
```

### 2. Dial in your dream burrito

```bash
# Interactive setup wizard
al-pastor setup

# Or tweak any setting on demand
al-pastor set store "Taqueria Al Pastor"
al-pastor set spice volcanic
al-pastor set pineapple true
al-pastor set guac true
al-pastor set drink horchata

# Inspect your saved build
al-pastor prefs
```

### 3. Deploy the burrito

```bash
# Preview your taqueria ticket (dry run — zero money moved)
al-pastor order --dry-run

# Browserless via DoorDash's official dd-cli
al-pastor dd search
al-pastor set store_id 12345
al-pastor set item_id 98765
al-pastor order --via dd-cli --dry-run
al-pastor order --via dd-cli --submit

# Or browser handoff with clipboard instructions
al-pastor order --copy --open

# Feeling reckless? Use a preset
al-pastor preset list
al-pastor order --preset late-night --dry-run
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
