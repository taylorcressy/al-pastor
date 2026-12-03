#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"

VENV_DIR="${AL_PASTOR_VENV_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/al-pastor/venv}"
BIN_DIR="${AL_PASTOR_BIN_DIR:-$HOME/.local/bin}"
BIN_PATH="$BIN_DIR/al-pastor"

EDITABLE=0
UNINSTALL=0

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Install al-pastor into an isolated virtual environment (PEP 668 / Gentoo safe)
and symlink the CLI into \$HOME/.local/bin.

Options:
  -e, --editable    Install in editable mode (for local development)
  --uninstall       Remove the virtual environment and symlink
  -h, --help        Show this help message

Environment overrides:
  AL_PASTOR_VENV_DIR  Target venv directory (default: $VENV_DIR)
  AL_PASTOR_BIN_DIR   Target bin directory  (default: $BIN_DIR)
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -e|--editable)
            EDITABLE=1
            shift
            ;;
        --uninstall)
            UNINSTALL=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

if [[ "$UNINSTALL" -eq 1 ]]; then
    if [[ -L "$BIN_PATH" || -e "$BIN_PATH" ]]; then
        rm -f "$BIN_PATH"
        echo "Removed $BIN_PATH"
    fi
    if [[ -d "$VENV_DIR" ]]; then
        rm -rf "$VENV_DIR"
        echo "Removed $VENV_DIR"
    fi
    echo "al-pastor uninstalled."
    exit 0
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required (>= 3.11)." >&2
    exit 1
fi

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || {
    echo "Error: Python 3.11+ is required (found $(python3 --version))." >&2
    exit 1
}

if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating virtual environment at $VENV_DIR..."
    mkdir -p "$(dirname "$VENV_DIR")"
    python3 -m venv "$VENV_DIR"
fi

if [[ "$EDITABLE" -eq 1 ]]; then
    echo "Installing al-pastor (editable) from $REPO_ROOT..."
    "$VENV_DIR/bin/pip" install --upgrade -e "$REPO_ROOT"
else
    echo "Installing al-pastor from $REPO_ROOT..."
    "$VENV_DIR/bin/pip" install --upgrade "$REPO_ROOT"
fi

mkdir -p "$BIN_DIR"
ln -sf "$VENV_DIR/bin/al-pastor" "$BIN_PATH"

echo "Installed al-pastor -> $BIN_PATH"

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
        echo ""
        echo "Note: $BIN_DIR is not in your PATH. Add this to your shell profile:"
        echo "  export PATH=\"$BIN_DIR:\$PATH\""
        ;;
esac
