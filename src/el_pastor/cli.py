"""Command-line interface for el-pastor."""

from __future__ import annotations

import argparse
import copy
import getpass
import json
import shlex
import subprocess
import sys
import webbrowser
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from el_pastor import __version__
from el_pastor.auth import (
    VALID_AUTH_MODES,
    DoorDashCredentials,
    clear_credentials,
    load_credentials,
    mask_secret,
    resolve_credentials_path,
    save_credentials,
)
from el_pastor.config import (
    CHOICE_VALIDATORS,
    VALID_PROVIDERS,
    UserConfig,
    apply_preset,
    load_config,
    resolve_config_path,
    save_config,
    set_preference,
)
from el_pastor.dd_cli import (
    DoorDashCLIAdapter,
    find_dd_cli,
    install_instructions,
)
from el_pastor.providers import get_provider
from el_pastor.ui import (
    HELP_ART,
    LOGIN_SUCCESS_ART,
    bold,
    copy_to_clipboard,
    cyan,
    dim,
    format_preferences,
    format_receipt,
    green,
    yellow,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="el-pastor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            HELP_ART.strip("\n")
            + "\n\nA silly, zero-AI CLI for ordering your favorite El Pastor burrito."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"el-pastor {__version__}"
    )
    parser.add_argument(
        "--config",
        dest="config_path",
        default=None,
        help="Path to config JSON file (default: ~/.config/el-pastor/config.json).",
    )
    parser.add_argument(
        "--credentials",
        dest="credentials_path",
        default=None,
        help="Path to credentials JSON file (default: ~/.config/el-pastor/credentials.json).",
    )

    sub = parser.add_subparsers(dest="command")

    # login (default provider shortcut)
    p_login = sub.add_parser(
        "login",
        help="Log in to your active ordering provider (default: DoorDash / dd).",
    )
    p_login.add_argument(
        "--headless",
        action="store_true",
        help="Use headless login flow (`dd-cli login --start`).",
    )
    p_login.add_argument(
        "--local",
        action="store_true",
        help="Store local account/token metadata instead of invoking `dd-cli login`.",
    )
    p_login.add_argument("--email", default=None, help="Account email (with --local).")
    p_login.add_argument(
        "--mode",
        choices=VALID_AUTH_MODES,
        default=None,
        help="Local auth mode (with --local).",
    )
    p_login.add_argument(
        "--browser-profile",
        default=None,
        help="Browser profile hint (with --local).",
    )
    p_login.add_argument("--token", default=None, help="Optional token (with --local).")

    # provider
    p_provider = sub.add_parser(
        "provider",
        aliases=["providers"],
        help="List or set the active ordering provider (default: doordash / dd).",
    )
    prov_sub = p_provider.add_subparsers(dest="provider_action", required=True)
    prov_sub.add_parser("list", help="List available ordering providers.")
    p_prov_set = prov_sub.add_parser(
        "set", help="Set the active ordering provider (e.g., `doordash` or `dd`)."
    )
    p_prov_set.add_argument("name", help="Provider name (doordash / dd).")

    # order
    p_order = sub.add_parser(
        "order",
        help="Prepare your El Pastor burrito order for DoorDash.",
    )
    p_order.add_argument(
        "--open",
        action="store_true",
        help="Open the DoorDash URL in your default web browser.",
    )
    p_order.add_argument(
        "--copy",
        action="store_true",
        help="Copy the formatted item instructions to your clipboard.",
    )
    p_order.add_argument(
        "--preset",
        default=None,
        help="Temporarily use a named burrito preset for this order.",
    )
    p_order.add_argument(
        "--qty",
        type=int,
        default=None,
        help="Override burrito quantity for this order.",
    )
    p_order.add_argument(
        "--store",
        default=None,
        help="Override store name for this order.",
    )
    p_order.add_argument(
        "--url",
        default=None,
        help="Override DoorDash store URL for this order.",
    )
    p_order.add_argument(
        "--via",
        choices=("browser", "dd-cli"),
        default="browser",
        help="Ordering transport: 'browser' (URL handoff) or 'dd-cli' (official DoorDash CLI).",
    )
    p_order.add_argument(
        "--submit",
        action="store_true",
        help="With --via dd-cli, add to cart via dd-cli after explicit interactive confirmation.",
    )
    p_order.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview the order without recording it in local order history.",
    )
    p_order.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output the prepared order plan as JSON.",
    )

    # prefs
    p_prefs = sub.add_parser(
        "prefs",
        aliases=["show", "status"],
        help="Show your current saved burrito and DoorDash preferences.",
    )
    p_prefs.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output preferences as JSON.",
    )

    # set
    p_set = sub.add_parser(
        "set",
        help="Update a saved preference on demand (e.g., `el-pastor set spice volcanic`).",
    )
    p_set.add_argument("key", help="Preference key or shorthand (e.g., salsa, guac, store).")
    p_set.add_argument("value", nargs="+", help="New value for the preference.")

    # setup
    sub.add_parser(
        "setup",
        aliases=["wizard"],
        help="Interactive walkthrough to configure your burrito and DoorDash store.",
    )

    # preset
    p_preset = sub.add_parser(
        "preset",
        aliases=["presets"],
        help="List, apply, save, or delete named burrito presets.",
    )
    preset_sub = p_preset.add_subparsers(dest="preset_action", required=True)
    preset_sub.add_parser("list", help="List available burrito presets.")

    p_preset_apply = preset_sub.add_parser(
        "apply", help="Apply a preset to your saved burrito preferences."
    )
    p_preset_apply.add_argument("name", help="Preset name.")

    p_preset_save = preset_sub.add_parser(
        "save", help="Save your current burrito preferences as a named preset."
    )
    p_preset_save.add_argument("name", help="Preset name.")

    p_preset_del = preset_sub.add_parser("delete", help="Delete a named preset.")
    p_preset_del.add_argument("name", help="Preset name.")

    # history
    p_hist = sub.add_parser(
        "history",
        help="Show your local prepared burrito order history.",
    )
    p_hist.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum number of recent orders to show (default: 10).",
    )

    # auth
    p_auth = sub.add_parser(
        "auth",
        help="Manage stored DoorDash credentials (0600 local storage).",
    )
    auth_sub = p_auth.add_subparsers(dest="auth_action", required=True)
    p_auth_login = auth_sub.add_parser(
        "login",
        help="Store DoorDash account email and optional session/API token.",
    )
    p_auth_login.add_argument("--email", default=None, help="DoorDash account email.")
    p_auth_login.add_argument(
        "--mode",
        choices=VALID_AUTH_MODES,
        default=None,
        help="Auth mode (default: browser_session).",
    )
    p_auth_login.add_argument(
        "--browser-profile",
        default=None,
        help="Optional browser profile name for DoorDash checkout.",
    )
    p_auth_login.add_argument(
        "--token",
        default=None,
        help="Optional API/session token (if omitted in api_token mode, prompts securely).",
    )
    auth_sub.add_parser("status", help="Show stored DoorDash credential status.")
    auth_sub.add_parser("logout", help="Remove stored DoorDash credentials.")

    # dd (official DoorDash CLI integration)
    p_dd = sub.add_parser(
        "dd",
        help="Interact with the official DoorDash CLI (dd-cli) without a browser.",
    )
    dd_sub = p_dd.add_subparsers(dest="dd_action", required=True)
    dd_sub.add_parser("status", help="Check whether dd-cli is installed and ready.")
    p_dd_login = dd_sub.add_parser(
        "login",
        help="Authenticate with DoorDash via `dd-cli login`.",
    )
    p_dd_login.add_argument(
        "--headless",
        action="store_true",
        help="Use `dd-cli login --start` for remote/headless terminals.",
    )
    dd_sub.add_parser("addresses", help="List saved DoorDash delivery addresses via dd-cli.")
    p_dd_search = dd_sub.add_parser(
        "search",
        help="Search DoorDash for your saved burrito/taqueria via dd-cli.",
    )
    p_dd_search.add_argument(
        "query",
        nargs="*",
        help="Optional search query (defaults to your saved store + protein + burrito).",
    )
    dd_sub.add_parser(
        "plan",
        help="Print the exact dd-cli commands for your current saved burrito preferences.",
    )

    # reset
    p_reset = sub.add_parser(
        "reset",
        help="Reset all preferences back to El Pastor defaults.",
    )
    p_reset.add_argument(
        "--yes",
        action="store_true",
        help="Confirm reset without prompting.",
    )

    return parser


def _cmd_order(
    args: argparse.Namespace,
    config: UserConfig,
    path: Path,
    creds_path: Path,
) -> int:
    working = copy.deepcopy(config)
    if args.preset:
        apply_preset(working, args.preset)
    if args.qty is not None:
        if args.qty < 1:
            raise ValueError("Quantity must be at least 1.")
        working.quantity = args.qty
    if args.store is not None:
        working.store_name = args.store
    if args.url is not None:
        working.store_url = args.url

    creds = load_credentials(creds_path)
    provider = get_provider(working.provider)
    plan = provider.prepare_order(
        working,
        account_email=creds.email,
        auth_mode=creds.auth_mode,
    )

    if not args.dry_run:
        config.order_history.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "provider": plan.provider,
                "store_name": plan.store_name,
                "item_title": plan.item_title,
                "quantity": plan.quantity,
                "side_drink": plan.side_drink,
                "checkout_url": plan.checkout_url,
            }
        )
        save_config(config, path)

    if args.as_json:
        print(json.dumps(asdict(plan), indent=2))
    else:
        print(format_receipt(plan, dry_run=args.dry_run))

    if args.copy:
        if copy_to_clipboard(plan.item_instructions):
            print(green("Copied special instructions to clipboard."))
        else:
            print(
                yellow(
                    "Could not copy to clipboard (no wl-copy/xclip/xsel/pbcopy found)."
                ),
                file=sys.stderr,
            )

    if args.via == "dd-cli":
        adapter = DoorDashCLIAdapter()
        commands = adapter.build_order_commands(working)
        if not args.as_json:
            print(bold("\nDoorDash CLI (`dd-cli`) Execution Plan:"))
            for cmd in commands:
                print(f"  $ {cyan(shlex.join(cmd))}")
        if args.submit:
            if not adapter.is_available():
                print(yellow("\n" + install_instructions()), file=sys.stderr)
                return 2
            reply = input(
                "\nType 'ORDER' to execute the dd-cli cart command above: "
            ).strip()
            if reply != "ORDER":
                print("Cancelled. No dd-cli command was executed.")
                return 0
            cart_cmd = adapter.build_cart_command(working)
            result = adapter.run(cart_cmd[1:])
            if result.stdout:
                print(result.stdout.rstrip())
            if result.stderr:
                print(result.stderr.rstrip(), file=sys.stderr)
            return result.returncode

    if args.open:
        opened = webbrowser.open(plan.checkout_url)
        if opened:
            print(cyan("Opened DoorDash in your browser. Enjoy your burrito!"))
        else:
            print(
                yellow("Could not launch browser automatically. Open the URL above."),
                file=sys.stderr,
            )

    return 0


def _cmd_prefs(args: argparse.Namespace, config: UserConfig, path: Path) -> int:
    if args.as_json:
        print(json.dumps(asdict(config), indent=2))
    else:
        print(format_preferences(config, str(path)))
    return 0


def _cmd_set(args: argparse.Namespace, config: UserConfig, path: Path) -> int:
    raw_value = " ".join(args.value)
    canonical, new_val = set_preference(config, args.key, raw_value)
    save_config(config, path)
    print(f"{green('Updated')} {bold(canonical)} = {new_val!r}")
    return 0


def _prompt(label: str, current: object, choices: tuple[str, ...] | None = None) -> str:
    hint = f" ({'/'.join(choices)})" if choices else ""
    reply = input(f"  {label}{hint} [{current}]: ").strip()
    return reply


def _cmd_setup(config: UserConfig, path: Path) -> int:
    print(bold("El Pastor — Interactive Burrito Setup"))
    print(dim("Press Enter to keep the current value shown in brackets.\n"))

    prompts: list[tuple[str, str, object]] = [
        ("store_name", "Favorite taqueria name", config.store_name),
        (
            "store_url",
            "Direct DoorDash store URL (optional)",
            config.store_url or "",
        ),
        ("quantity", "Default quantity", config.quantity),
        ("side_drink", "Side drink", config.side_drink),
        ("burrito.protein", "Protein", config.burrito.protein),
        ("burrito.size", "Burrito size", config.burrito.size),
        ("burrito.tortilla", "Tortilla / bowl", config.burrito.tortilla),
        ("burrito.rice", "Rice", config.burrito.rice),
        ("burrito.beans", "Beans", config.burrito.beans),
        ("burrito.salsa", "Salsa", config.burrito.salsa),
        ("burrito.spice_level", "Spice level", config.burrito.spice_level),
        ("burrito.cheese", "Cheese (true/false)", config.burrito.cheese),
        ("burrito.guacamole", "Guacamole (true/false)", config.burrito.guacamole),
        ("burrito.sour_cream", "Sour cream (true/false)", config.burrito.sour_cream),
        ("burrito.cilantro", "Cilantro (true/false)", config.burrito.cilantro),
        ("burrito.onions", "Onions (true/false)", config.burrito.onions),
        (
            "burrito.grilled_pineapple",
            "Grilled pineapple (true/false)",
            config.burrito.grilled_pineapple,
        ),
        ("burrito.extra_meat", "Extra meat (true/false)", config.burrito.extra_meat),
        ("burrito.toasted", "Toasted outside (true/false)", config.burrito.toasted),
        (
            "burrito.extras",
            "Extras (comma-separated, or 'none')",
            ", ".join(config.burrito.extras) if config.burrito.extras else "none",
        ),
        ("burrito.special_notes", "Special item notes", config.burrito.special_notes),
        (
            "delivery_instructions",
            "Delivery drop-off instructions",
            config.delivery_instructions,
        ),
    ]

    for key, label, current in prompts:
        choices = CHOICE_VALIDATORS.get(key)
        while True:
            reply = _prompt(label, current, choices)
            if not reply:
                break
            try:
                set_preference(config, key, reply)
                break
            except (KeyError, ValueError) as exc:
                print(yellow(f"  ! {exc}"))

    save_config(config, path)
    print(f"\n{green('Saved preferences to')} {path}")
    return 0


def _cmd_preset(args: argparse.Namespace, config: UserConfig, path: Path) -> int:
    action = args.preset_action
    if action == "list":
        print(bold("Available Burrito Presets:"))
        for name in sorted(config.presets):
            p = config.presets[name]
            print(
                f"  - {bold(name)}: {p.get('size', 'super')} {p.get('protein', 'al pastor')} "
                f"({p.get('salsa', 'roja')} / {p.get('spice_level', 'medium')})"
            )
        return 0

    if action == "apply":
        apply_preset(config, args.name)
        save_config(config, path)
        print(f"{green('Applied preset')} {bold(args.name)} to your saved preferences.")
        return 0

    if action == "save":
        name = args.name.strip().lower()
        config.presets[name] = asdict(config.burrito)
        save_config(config, path)
        print(f"{green('Saved current burrito as preset')} {bold(name)}.")
        return 0

    if action == "delete":
        name = args.name.strip().lower()
        if name not in config.presets:
            raise KeyError(f"Unknown preset {args.name!r}.")
        del config.presets[name]
        save_config(config, path)
        print(f"{green('Deleted preset')} {bold(name)}.")
        return 0

    return 1


def _cmd_history(args: argparse.Namespace, config: UserConfig) -> int:
    if not config.order_history:
        print(dim("No burrito orders prepared yet. Run `el-pastor order`!"))
        return 0
    recent = config.order_history[-args.limit :]
    print(bold(f"Recent El Pastor Orders (showing {len(recent)}):"))
    for entry in reversed(recent):
        print(
            f"  {dim(entry.get('timestamp', ''))}  "
            f"{entry.get('quantity', 1)}x {bold(entry.get('item_title', ''))} "
            f"@ {entry.get('store_name', '')} ({entry.get('provider', 'doordash')})"
        )
    return 0


def _cmd_auth(args: argparse.Namespace, creds_path: Path) -> int:
    action = args.auth_action
    if action == "status":
        creds = load_credentials(creds_path)
        print(bold("DoorDash Credentials Status"))
        print(dim(f"File: {creds_path}"))
        if not creds.is_configured:
            print(yellow("  Not configured. Run `el-pastor auth login` to save your DoorDash account."))
            return 0
        print(f"  Account         : {bold(creds.email or '(none)')}")
        print(f"  Auth mode       : {creds.auth_mode}")
        print(f"  Token           : {mask_secret(creds.session_token)}")
        if creds.browser_profile:
            print(f"  Browser profile : {creds.browser_profile}")
        if creds.updated_at:
            print(f"  Updated         : {creds.updated_at}")
        return 0

    if action == "logout":
        removed = clear_credentials(creds_path)
        if removed:
            print(f"{green('Removed stored DoorDash credentials from')} {creds_path}")
        else:
            print(dim("No stored DoorDash credentials found."))
        return 0

    if action == "login":
        existing = load_credentials(creds_path)
        email = args.email
        if email is None:
            reply = input(f"  DoorDash account email [{existing.email}]: ").strip()
            email = reply or existing.email
        mode = args.mode
        if mode is None:
            reply = input(
                f"  Auth mode ({'/'.join(VALID_AUTH_MODES)}) [{existing.auth_mode}]: "
            ).strip()
            mode = reply or existing.auth_mode
        if mode not in VALID_AUTH_MODES:
            raise ValueError(
                f"Invalid auth mode {mode!r}. Choose one of: {', '.join(VALID_AUTH_MODES)}"
            )
        browser_profile = args.browser_profile
        if browser_profile is None and mode == "browser_session":
            reply = input(
                f"  Browser profile hint (optional) [{existing.browser_profile}]: "
            ).strip()
            browser_profile = reply or existing.browser_profile
        token = args.token
        if token is None and mode == "api_token":
            entered = getpass.getpass("  DoorDash token (input hidden): ").strip()
            token = entered or existing.session_token

        creds = DoorDashCredentials(
            email=email or "",
            auth_mode=mode,
            session_token=token or "",
            browser_profile=browser_profile or "",
        )
        save_credentials(creds, creds_path)
        print(green(LOGIN_SUCCESS_ART.strip("\n")))
        print(f"{green('Saved DoorDash credentials (0600) to')} {creds_path}")
        return 0

    return 1


def _cmd_dd(args: argparse.Namespace, config: UserConfig) -> int:
    action = args.dd_action
    adapter = DoorDashCLIAdapter()

    if action == "plan":
        commands = adapter.build_order_commands(config)
        print(bold("DoorDash CLI (`dd-cli`) Command Plan:"))
        for cmd in commands:
            print(f"  $ {cyan(shlex.join(cmd))}")
        return 0

    if action == "status":
        found = find_dd_cli()
        if not found:
            print(yellow(install_instructions()))
            return 1
        ver = adapter.version()
        print(f"{green('Found dd-cli')}: {found}")
        if ver.stdout.strip():
            print(f"  Version: {ver.stdout.strip()}")
        return 0

    if not adapter.is_available():
        print(yellow(install_instructions()), file=sys.stderr)
        return 2

    if action == "login":
        cmd = [adapter.binary, "login"]
        if args.headless:
            cmd.append("--start")
        proc = subprocess.run(cmd, check=False)
        if proc.returncode == 0:
            print(green(LOGIN_SUCCESS_ART.strip("\n")))
        return proc.returncode

    if action == "addresses":
        res = adapter.list_addresses()
        if res.stdout:
            print(res.stdout.rstrip())
        if res.stderr:
            print(res.stderr.rstrip(), file=sys.stderr)
        return res.returncode

    if action == "search":
        query = (
            " ".join(args.query).strip()
            if args.query
            else f"{config.store_name} {config.burrito.protein} burrito".strip()
        )
        res = adapter.search_items(query)
        if res.stdout:
            print(res.stdout.rstrip())
        if res.stderr:
            print(res.stderr.rstrip(), file=sys.stderr)
        return res.returncode

    return 1


def _cmd_login(
    args: argparse.Namespace,
    config: UserConfig,
    creds_path: Path,
) -> int:
    if args.local:
        local_args = argparse.Namespace(
            auth_action="login",
            email=args.email,
            mode=args.mode,
            browser_profile=args.browser_profile,
            token=args.token,
        )
        return _cmd_auth(local_args, creds_path)

    if config.provider == "doordash":
        adapter = DoorDashCLIAdapter()
        if not adapter.is_available():
            print(yellow(install_instructions()), file=sys.stderr)
            print(
                dim(
                    "\nTip: You can also save local DoorDash account metadata with "
                    "`el-pastor login --local`."
                ),
                file=sys.stderr,
            )
            return 2
        cmd = [adapter.binary, "login"]
        if args.headless:
            cmd.append("--start")
        proc = subprocess.run(cmd, check=False)
        if proc.returncode == 0:
            print(green(LOGIN_SUCCESS_ART.strip("\n")))
        return proc.returncode

    raise ValueError(f"Unsupported provider {config.provider!r}.")


def _cmd_provider(args: argparse.Namespace, config: UserConfig, path: Path) -> int:
    if args.provider_action == "list":
        print(bold("Available Ordering Providers:"))
        for prov in VALID_PROVIDERS:
            marker = green(" * (active)") if prov == config.provider else ""
            alias_hint = " [alias: dd]" if prov == "doordash" else ""
            print(f"  - {bold(prov)}{alias_hint}{marker}")
        return 0

    if args.provider_action == "set":
        canonical, new_val = set_preference(config, "provider", args.name)
        save_config(config, path)
        print(f"{green('Active provider set:')} {bold(canonical)} = {new_val!r}")
        return 0

    return 1


def _cmd_reset(args: argparse.Namespace, path: Path) -> int:
    if not args.yes:
        reply = input("Reset all el-pastor preferences to defaults? [y/N]: ").strip().lower()
        if reply not in ("y", "yes"):
            print("Cancelled.")
            return 0
    save_config(UserConfig(), path)
    print(f"{green('Reset preferences to defaults at')} {path}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    path = resolve_config_path(args.config_path)
    creds_path = resolve_credentials_path(args.credentials_path)

    try:
        if args.command == "auth":
            return _cmd_auth(args, creds_path)
        config = load_config(path)
        if args.command == "login":
            return _cmd_login(args, config, creds_path)
        if args.command in ("provider", "providers"):
            return _cmd_provider(args, config, path)
        if args.command == "order":
            return _cmd_order(args, config, path, creds_path)
        if args.command in ("prefs", "show", "status"):
            return _cmd_prefs(args, config, path)
        if args.command == "set":
            return _cmd_set(args, config, path)
        if args.command in ("setup", "wizard"):
            return _cmd_setup(config, path)
        if args.command in ("preset", "presets"):
            return _cmd_preset(args, config, path)
        if args.command == "history":
            return _cmd_history(args, config)
        if args.command == "dd":
            return _cmd_dd(args, config)
        if args.command == "reset":
            return _cmd_reset(args, path)
    except (KeyError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    return 0
