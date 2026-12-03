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

from al_pastor.config import UserConfig
from al_pastor.providers import build_item_instructions

DD_CLI_ENV = "AL_PASTOR_DD_CLI"
DD_CLI_TOKEN_ENV = "DD_CLI_ACCESS_TOKEN"
DD_CLI_RELEASES_URL = "https://github.com/doordash-oss/doordash-cli/releases"
DEFAULT_SEARCH_INTENT = (
    "Summary: Help the user find a nearby restaurant serving al pastor burritos.\n"
    'user prompt/purpose: "Find a restaurant that serves al pastor"'
)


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
    """Locate the `dd-cli` executable on PATH or via AL_PASTOR_DD_CLI."""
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
        "  3. Authenticate with `al-pastor dd login` (runs `dd-cli login`)\n"
        "Note: `dd-cli` is currently in DoorDash private beta / waitlist."
    )


def is_keychain_unavailable(stdout: str, stderr: str) -> bool:
    """Return True if dd-cli output indicates the OS keychain is unavailable."""
    combined = f"{stdout}\n{stderr}".lower()
    return "keychain unavailable" in combined or "keychain_unavailable" in combined


def _default_runner(
    args: Sequence[str],
    *,
    env: dict[str, str] | None = None,
) -> CommandResult:
    proc = subprocess.run(
        list(args),
        capture_output=True,
        text=True,
        check=False,
        env=env,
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
        access_token: str | None = None,
    ) -> None:
        self.binary = binary or find_dd_cli() or "dd-cli"
        self.access_token = access_token or ""
        self._custom_runner = runner is not None
        self._runner = runner or self._run_subprocess

    def _run_subprocess(self, args: Sequence[str]) -> CommandResult:
        env: dict[str, str] | None = None
        if self.access_token and not os.environ.get(DD_CLI_TOKEN_ENV):
            env = {**os.environ, DD_CLI_TOKEN_ENV: self.access_token}
        return _default_runner(args, env=env)

    def is_available(self) -> bool:
        if self._custom_runner:
            return True
        return find_dd_cli(self.binary) is not None

    def run(self, subargs: Sequence[str]) -> CommandResult:
        return self._runner([self.binary, *subargs])

    def version(self) -> CommandResult:
        return self.run(["--version"])

    def list_addresses(self) -> CommandResult:
        return self.run(["address", "list", "--json-output"])

    def default_address(self) -> tuple[str | None, str | None]:
        """Return (address_id, printable_address) for the default saved DoorDash address."""
        res = self.run(
            ["--json-output", "address", "list", "--intent", DEFAULT_SEARCH_INTENT]
        )
        if res.returncode != 0:
            return None, None
        try:
            data = res.parsed_json()
        except json.JSONDecodeError:
            return None, None
        addresses = data.get("addresses", []) if isinstance(data, dict) else []
        if not isinstance(addresses, list):
            return None, None

        def _extract(entry: dict[str, Any]) -> tuple[str, str]:
            addr_id = str(entry.get("address_id") or "").strip()
            display = str(
                entry.get("printable_address")
                or entry.get("formatted_address")
                or entry.get("address")
                or entry.get("street")
                or entry.get("shortname")
                or entry.get("label")
                or ""
            ).strip()
            return addr_id, display

        for entry in addresses:
            if isinstance(entry, dict) and entry.get("is_default") and entry.get("address_id"):
                return _extract(entry)
        for entry in addresses:
            if isinstance(entry, dict) and entry.get("address_id"):
                return _extract(entry)
        return None, None

    def default_address_id(self) -> str | None:
        """Return the consumer's default saved DoorDash address_id, if available."""
        addr_id, _ = self.default_address()
        return addr_id

    def search_restaurants(
        self,
        query: str,
        *,
        address_id: str | None = None,
        limit: int = 8,
    ) -> CommandResult:
        """Search nearby DoorDash restaurants via `dd-cli --json-output search`."""
        cmd = [
            "--json-output",
            "search",
            "--query",
            query,
            "--limit",
            str(limit),
            "--intent",
            DEFAULT_SEARCH_INTENT,
        ]
        if address_id:
            cmd.extend(["--address-id", address_id])
        return self.run(cmd)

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


def parse_search_stores(payload: Any) -> list[dict[str, str]]:
    """Normalize restaurant entries from `dd-cli --json-output search`."""
    raw_stores: Any = []
    if isinstance(payload, dict):
        raw_stores = payload.get("stores") or payload.get("results") or []
    elif isinstance(payload, list):
        raw_stores = payload

    if not isinstance(raw_stores, list):
        return []

    stores: list[dict[str, str]] = []
    for item in raw_stores:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("store_name") or "").strip()
        store_id = str(item.get("store_id") or item.get("id") or "").strip()
        if not name:
            continue
        rating_val = item.get("average_rating") or item.get("rating")
        rating = f"{rating_val}" if rating_val not in (None, "") else ""
        eta = str(
            item.get("delivery_time")
            or item.get("eta")
            or item.get("delivery_time_range")
            or ""
        ).strip()
        stores.append(
            {
                "store_id": store_id,
                "name": name,
                "rating": rating,
                "delivery_time": eta,
            }
        )
    return stores
