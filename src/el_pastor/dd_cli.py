"""Adapter for the official DoorDash CLI (`dd-cli`).

See: https://github.com/doordash-oss/doordash-cli
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from el_pastor.config import UserConfig
from el_pastor.providers import build_item_instructions

DD_CLI_ENV = "EL_PASTOR_DD_CLI"
DD_CLI_RELEASES_URL = "https://github.com/doordash-oss/doordash-cli/releases"


@dataclass(frozen=True)
class CommandResult:
    """Result of invoking `dd-cli`."""

    args: list[str]
    returncode: int
    stdout: str
    stderr: str

    def parsed_json(self) -> Any:
        text = self.stdout.strip()
        if not text:
            return None
        return json.loads(text)


Runner = Callable[[Sequence[str]], CommandResult]


def find_dd_cli(explicit_bin: str | None = None) -> str | None:
    """Locate the `dd-cli` executable on PATH or via EL_PASTOR_DD_CLI."""
    candidate = explicit_bin or os.environ.get(DD_CLI_ENV)
    if candidate:
        return candidate if shutil.which(candidate) or os.path.isfile(candidate) else None
    return shutil.which("dd-cli")


def install_instructions() -> str:
    """Return concise installation instructions for the official DoorDash CLI."""
    return (
        "DoorDash CLI (`dd-cli`) was not found on your PATH.\n"
        f"Download the latest release from: {DD_CLI_RELEASES_URL}\n"
        "  1. Download `dd-cli-v<version>-linux-amd64.tar.gz` (or `darwin-arm64` on macOS)\n"
        "  2. Extract the archive and run `bash install.sh`\n"
        "  3. Authenticate with `el-pastor dd login` (runs `dd-cli login`)\n"
        "Note: `dd-cli` is currently in DoorDash private beta / waitlist."
    )


def _default_runner(args: Sequence[str]) -> CommandResult:
    proc = subprocess.run(
        list(args),
        capture_output=True,
        text=True,
        check=False,
    )
    return CommandResult(
        args=list(args),
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


class DoorDashCLIAdapter:
    """Deterministic wrapper around DoorDash's official `dd-cli` binary."""

    def __init__(
        self,
        binary: str | None = None,
        runner: Runner | None = None,
    ) -> None:
        self.binary = binary or find_dd_cli() or "dd-cli"
        self._runner = runner or _default_runner

    def is_available(self) -> bool:
        if self._runner is not _default_runner:
            return True
        return find_dd_cli(self.binary) is not None

    def run(self, subargs: Sequence[str]) -> CommandResult:
        return self._runner([self.binary, *subargs])

    def version(self) -> CommandResult:
        return self.run(["--version"])

    def list_addresses(self) -> CommandResult:
        return self.run(["address", "list", "--json-output"])

    def search_items(self, query: str) -> CommandResult:
        return self.run(["find-item-across-retailers", query, "--json-output"])

    def build_cart_command(self, config: UserConfig) -> list[str]:
        """Build the deterministic `dd-cli` command to add the configured burrito to cart."""
        instructions = build_item_instructions(config.burrito)
        cmd = [self.binary, "cart", "add-items", "--json-output"]
        if config.dd_store_id:
            cmd.extend(["--store-id", config.dd_store_id])
        if config.dd_item_id:
            cmd.extend(["--item-id", config.dd_item_id])
        cmd.extend(["--quantity", str(config.quantity)])
        cmd.extend(["--special-instructions", instructions])
        return cmd

    def build_order_commands(self, config: UserConfig) -> list[list[str]]:
        """Return the sequence of `dd-cli` commands for preparing this burrito order."""
        commands: list[list[str]] = []
        if not config.dd_store_id or not config.dd_item_id:
            query = f"{config.store_name} {config.burrito.protein} burrito".strip()
            commands.append(
                [self.binary, "find-item-across-retailers", query, "--json-output"]
            )
        commands.append(self.build_cart_command(config))
        return commands
