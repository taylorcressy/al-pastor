"""Command-line interface for al-pastor."""

from __future__ import annotations

import argparse
import copy
import getpass
import json
import os
import select
import shlex
import subprocess
import sys
import webbrowser
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from al_pastor import __version__
from al_pastor.auth import (
    VALID_AUTH_MODES,
    DoorDashCredentials,
    clear_credentials,
    load_credentials,
    mask_secret,
    resolve_credentials_path,
    save_credentials,
)
from al_pastor.config import (
    CHOICE_VALIDATORS,
    VALID_PROVIDERS,
    UserConfig,
    apply_preset,
    load_config,
    resolve_config_path,
    save_config,
    set_preference,
)
from al_pastor.dd_cli import (
    DoorDashCLIAdapter,
    find_dd_cli,
    install_instructions,
    is_keychain_unavailable,
    parse_search_stores,
)
from al_pastor.oauth_callback import (
    OAuthCallbackServer,
    extract_authorize_url,
    parse_callback_target,
)
from al_pastor.providers import get_provider
from al_pastor.ui import (
    HELP_ART,
    LOGIN_SUCCESS_ART,
    bold,
    copy_to_clipboard,
    cyan,
    dim,
    format_preferences,
    format_receipt,
    green,
    hyperlink,
    yellow,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="al-pastor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            HELP_ART.strip("\n")
            + "\n\nA silly CLI for ordering your favorite Al Pastor burrito."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"al-pastor {__version__}"
    )
    parser.add_argument(
        "--config",
        dest="config_path",
        default=None,
        help="Path to config JSON file (default: ~/.config/al-pastor/config.json).",
    )
    parser.add_argument(
        "--credentials",
        dest="credentials_path",
        default=None,
        help="Path to credentials JSON file (default: ~/.config/al-pastor/credentials.json).",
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
        help="Print a sign-in link (`dd-cli login --start`) instead of launching a browser.",
    )
    p_login.add_argument(
        "--finish",
        default=None,
        metavar="URL_OR_CODE",
        help="Complete a headless login with the redirect URL or code (`dd-cli login --finish`).",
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

    # search (guided interactive restaurant + burrito picker)
    p_search = sub.add_parser(
        "search",
        help="Find nearby al pastor spots, pick one, and build your burrito.",
    )
    p_search.add_argument(
        "query",
        nargs="*",
        help="Search query (default: 'al pastor burrito').",
    )
    p_search.add_argument(
        "--limit",
        type=int,
        default=8,
        help="Maximum number of restaurants to show (default: 8).",
    )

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
        help="Prepare your Al Pastor burrito order for DoorDash.",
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
        help="Update a saved preference on demand (e.g., `al-pastor set spice volcanic`).",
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
    p_dd_login.add_argument(
        "--finish",
        default=None,
        metavar="URL_OR_CODE",
        help="Complete a headless login with the redirect URL or code (`dd-cli login --finish`).",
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
        help="Reset all preferences back to Al Pastor defaults.",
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
        adapter = DoorDashCLIAdapter(access_token=_load_dd_access_token(creds_path))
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
        if not _has_graphical_browser():
            print(
                yellow(
                    "No graphical browser session detected. Open the DoorDash URL above in your browser."
                ),
                file=sys.stderr,
            )
        else:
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
    print(bold("Al Pastor — Interactive Burrito Setup"))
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


def _prompt_burrito_preferences(config: UserConfig) -> None:
    """Interactively prompt for burrito preferences; pressing Enter keeps current values."""
    prompts: list[tuple[str, str, object]] = [
        ("burrito.size", "Burrito size", config.burrito.size),
        ("burrito.tortilla", "Tortilla / bowl", config.burrito.tortilla),
        ("burrito.protein", "Protein", config.burrito.protein),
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
        ("side_drink", "Side drink", config.side_drink),
        ("burrito.special_notes", "Special notes", config.burrito.special_notes),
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


def _cmd_search(
    args: argparse.Namespace,
    config: UserConfig,
    path: Path,
    creds_path: Path,
) -> int:
    adapter = DoorDashCLIAdapter(access_token=_load_dd_access_token(creds_path))
    if not adapter.is_available():
        print(yellow(install_instructions()), file=sys.stderr)
        return 2

    query = " ".join(args.query).strip() if args.query else "al pastor burrito"
    page_size = max(1, args.limit)

    address_id, address_label = adapter.default_address()
    if address_label:
        print(dim(f'Searching near your address "{address_label}"...'))
    else:
        print(dim(f"Searching DoorDash for '{query}'..."))

    def _fetch_stores(limit: int) -> tuple[int, list[dict[str, str]]]:
        res = adapter.search_restaurants(query, address_id=address_id, limit=limit)
        if res.returncode != 0:
            if res.returncode == 3:
                print(
                    yellow(
                        "You're not signed in to DoorDash yet. Run `al-pastor login` first."
                    ),
                    file=sys.stderr,
                )
                return res.returncode, []
            err_msg = (res.stderr or res.stdout).strip()
            if err_msg:
                print(err_msg, file=sys.stderr)
            return res.returncode, []
        try:
            payload = res.parsed_json()
        except json.JSONDecodeError:
            payload = None
        return 0, parse_search_stores(payload)

    rc, stores = _fetch_stores(page_size)
    if rc != 0:
        return rc
    if not stores:
        print(yellow(f"No restaurants found for '{query}'. Try a broader search!"))
        return 0

    page = 0
    exhausted = len(stores) < page_size
    chosen: dict[str, str] | None = None

    while chosen is None:
        start = page * page_size
        end = min(start + page_size, len(stores))
        page_stores = stores[start:end]

        header = (
            f"Restaurants serving al pastor near you (page {page + 1}):"
            if page > 0
            else "Restaurants serving al pastor near you:"
        )
        print(f"\n{bold(header)}")
        for offset, store in enumerate(page_stores, start=1):
            idx = start + offset
            meta_parts: list[str] = []
            if store["rating"]:
                meta_parts.append(f"{store['rating']}★")
            if store["delivery_time"]:
                meta_parts.append(store["delivery_time"])
            meta = f"  {dim('(' + ' · '.join(meta_parts) + ')')}" if meta_parts else ""
            print(f"  {cyan(str(idx))}. {bold(store['name'])}{meta}")

        nav_hints: list[str] = [f"{start + 1}-{end}"]
        if not exhausted or end < len(stores):
            nav_hints.append("'next' for more")
        if page > 0:
            nav_hints.append("'prev' to go back")
        nav_hints.append("'q' to exit")

        while True:
            try:
                reply = input(f"\nPick a restaurant ({', '.join(nav_hints)}): ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nExited without saving.")
                return 0
            low = reply.lower()
            if not reply or low in ("q", "quit", "exit"):
                print("Exited without saving.")
                return 0
            if low in ("next", "n"):
                next_start = (page + 1) * page_size
                if next_start >= len(stores):
                    if exhausted:
                        print(yellow("  No more restaurants to show."))
                        continue
                    print(dim("Loading more restaurants..."))
                    rc, more = _fetch_stores(len(stores) + page_size)
                    if rc != 0:
                        return rc
                    if len(more) <= len(stores):
                        exhausted = True
                        print(yellow("  No more restaurants to show."))
                        continue
                    stores = more
                    if len(stores) < next_start + page_size:
                        exhausted = True
                page += 1
                break
            if low in ("prev", "p", "back"):
                if page == 0:
                    print(yellow("  Already on the first page."))
                    continue
                page -= 1
                break
            if reply.isdigit():
                num = int(reply)
                if 1 <= num <= len(stores):
                    chosen = stores[num - 1]
                    break
            print(yellow(f"  Please enter a number ({start + 1}-{end}), 'next', or 'q' to exit."))

    working = copy.deepcopy(config)
    working.store_name = chosen["name"]
    if chosen["store_id"]:
        working.dd_store_id = chosen["store_id"]
    working.store_url = ""

    print(f"\n{green('Selected:')} {bold(working.store_name)}")
    print(bold("\nNow let's customize your burrito") + dim(" (press Enter to keep current):"))
    try:
        _prompt_burrito_preferences(working)
    except (EOFError, KeyboardInterrupt):
        print("\nExited without saving.")
        return 0

    print(f"\n{bold('Your Al Pastor Order Setup:')}")
    print(f"  Restaurant : {bold(working.store_name)}")
    print(
        f"  Burrito    : {working.burrito.size} {working.burrito.protein} "
        f"({working.burrito.tortilla}, {working.burrito.salsa} salsa, {working.burrito.spice_level})"
    )
    print(f"  Drink      : {working.side_drink}")

    try:
        confirm = input("\nSave these preferences? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\nExited without saving.")
        return 0

    if confirm in ("", "y", "yes"):
        save_config(working, path)
        print(
            f"{green('Saved!')} Run {cyan('al-pastor order --via dd-cli --submit')} "
            "anytime to order your burrito."
        )
        try:
            order_now = input("\nOrder this burrito right now? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0
        if order_now in ("y", "yes"):
            order_args = argparse.Namespace(
                preset=None,
                store=None,
                quantity=None,
                spice=None,
                salsa=None,
                drink=None,
                via="dd-cli",
                submit=True,
                open=False,
                copy=False,
                dry_run=False,
                as_json=False,
            )
            return _cmd_order(order_args, working, path, creds_path)
    else:
        print("Exited without saving.")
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
        print(dim("No burrito orders prepared yet. Run `al-pastor order`!"))
        return 0
    recent = config.order_history[-args.limit :]
    print(bold(f"Recent Al Pastor Orders (showing {len(recent)}):"))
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
            print(yellow("  Not configured. Run `al-pastor auth login` to save your DoorDash account."))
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


_TERMINAL_BROWSERS = frozenset({"lynx", "w3m", "elinks", "links", "links2"})


def _has_graphical_browser() -> bool:
    """Return True if a graphical browser can likely be launched without hijacking the terminal."""
    if sys.platform in ("darwin", "win32"):
        return True
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return True
    browser_env = os.environ.get("BROWSER", "").strip()
    if browser_env:
        first_cmd = Path(browser_env.split(os.pathsep)[0]).name.lower()
        return first_cmd not in _TERMINAL_BROWSERS
    return False


def _load_dd_access_token(creds_path: Path) -> str | None:
    """Return a stored DoorDash access token from local credentials if present."""
    try:
        creds = load_credentials(creds_path)
    except ValueError:
        return None
    token = creds.session_token.strip()
    return token or None


def _format_expiry(expires_at: str) -> str:
    """Format an ISO-8601 UTC timestamp into a friendly local date/time string."""
    if not expires_at:
        return ""
    try:
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return expires_at
    hour = dt.strftime("%I").lstrip("0") or "12"
    return f"{dt.strftime('%b')} {dt.day}, {dt.year} at {hour}:{dt.strftime('%M %p')}"


def _finish_dd_export_token(
    adapter: DoorDashCLIAdapter,
    finish: str,
    creds_path: Path,
) -> int:
    """Complete `dd-cli export-token --finish` and save the token to local 0600 credentials."""
    proc = subprocess.run(
        [adapter.binary, "--json-output", "export-token", "--finish", finish],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)
        return proc.returncode

    raw = proc.stdout.strip()
    access_token = ""
    expires_at = ""
    if raw:
        try:
            payload = json.loads(raw)
            if isinstance(payload, dict):
                access_token = str(payload.get("access_token") or "").strip()
                expires_at = str(payload.get("expires_at") or "").strip()
        except json.JSONDecodeError:
            access_token = raw.splitlines()[-1].strip()

    if not access_token:
        print(
            yellow("DoorDash sign-in succeeded but no access token was returned."),
            file=sys.stderr,
        )
        return 1

    try:
        existing = load_credentials(creds_path)
    except ValueError:
        existing = DoorDashCredentials()

    creds = DoorDashCredentials(
        email=existing.email,
        auth_mode="api_token",
        session_token=access_token,
        browser_profile=existing.browser_profile,
    )
    save_credentials(creds, creds_path)
    print(green(LOGIN_SUCCESS_ART.strip("\n")))
    friendly_expiry = _format_expiry(expires_at)
    if friendly_expiry:
        print(f"{green('Logged in until')} {bold(friendly_expiry)}")
    else:
        print(green("Logged in!"))
    print(dim("Run `al-pastor search` to get started!"))
    return 0


def _wait_for_callback_or_paste(
    callback_port: int,
    callback_path: str,
) -> str:
    """Listen on localhost for the OAuth redirect while also accepting a pasted URL."""
    server = OAuthCallbackServer(port=callback_port, path=callback_path)
    listening = server.start()
    try:
        if not listening:
            try:
                return input(
                    "\nPaste the redirect URL or code (or press Enter to finish later with "
                    "`al-pastor login --finish '<url>'`): "
                ).strip()
            except (EOFError, KeyboardInterrupt):
                return ""

        print(cyan("\nWaiting for approval..."))
        print(
            dim("(Or paste the redirect link here if you signed in on another device): "),
            end="",
            flush=True,
        )
        try:
            while not server.event.is_set():
                try:
                    ready, _, _ = select.select([sys.stdin], [], [], 0.25)
                except (OSError, ValueError):
                    server.event.wait(timeout=0.25)
                    continue
                if ready:
                    line = sys.stdin.readline()
                    return line.strip()
        except KeyboardInterrupt:
            print()
            return ""

        print(green("\nApproved!"))
        return server.received_url
    finally:
        server.stop()


def _run_dd_login(
    adapter: DoorDashCLIAdapter,
    *,
    creds_path: Path,
    headless: bool = False,
    finish: str | None = None,
) -> int:
    """Run `dd-cli login`, falling back to headless `--start` and `export-token` when needed."""
    if finish:
        proc = subprocess.run(
            [adapter.binary, "login", "--finish", finish],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            if proc.stdout:
                print(proc.stdout.rstrip())
            if proc.stderr:
                print(proc.stderr.rstrip(), file=sys.stderr)
            print(green(LOGIN_SUCCESS_ART.strip("\n")))
            print(dim("Run `al-pastor search` to get started!"))
            return 0
        if is_keychain_unavailable(proc.stdout, proc.stderr):
            return _finish_dd_export_token(adapter, finish, creds_path)
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)
        return proc.returncode

    use_headless = headless or not _has_graphical_browser()
    if not use_headless:
        proc = subprocess.run([adapter.binary, "login"], check=False)
        if proc.returncode == 0:
            print(green(LOGIN_SUCCESS_ART.strip("\n")))
            print(dim("Run `al-pastor search` to get started!"))
        return proc.returncode

    used_export_token = False
    proc = subprocess.run(
        [adapter.binary, "login", "--start"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 and is_keychain_unavailable(proc.stdout, proc.stderr):
        used_export_token = True
        proc = subprocess.run(
            [adapter.binary, "export-token", "--start"],
            capture_output=True,
            text=True,
            check=False,
        )

    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)
        return proc.returncode

    combined_output = f"{proc.stdout}\n{proc.stderr}"
    auth_url = extract_authorize_url(combined_output)
    if auth_url:
        print(f"\n{bold('Open this link to sign in to DoorDash:')}\n  {hyperlink(auth_url)}")
    else:
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)

    if sys.stdin.isatty():
        cb_port, cb_path = parse_callback_target(combined_output)
        pasted = _wait_for_callback_or_paste(cb_port, cb_path)
        if pasted:
            if used_export_token:
                return _finish_dd_export_token(adapter, pasted, creds_path)
            return _run_dd_login(adapter, creds_path=creds_path, finish=pasted)
        print(dim("When ready, finish with: al-pastor login --finish '<url>'"))

    return 0


def _cmd_dd(args: argparse.Namespace, config: UserConfig, creds_path: Path) -> int:
    action = args.dd_action
    adapter = DoorDashCLIAdapter(access_token=_load_dd_access_token(creds_path))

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
        return _run_dd_login(
            adapter,
            creds_path=creds_path,
            headless=args.headless,
            finish=args.finish,
        )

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
        adapter = DoorDashCLIAdapter(access_token=_load_dd_access_token(creds_path))
        if not adapter.is_available():
            print(yellow(install_instructions()), file=sys.stderr)
            print(
                dim(
                    "\nTip: You can also save local DoorDash account metadata with "
                    "`al-pastor login --local`."
                ),
                file=sys.stderr,
            )
            return 2
        return _run_dd_login(
            adapter,
            creds_path=creds_path,
            headless=args.headless,
            finish=args.finish,
        )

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
        reply = input("Reset all al-pastor preferences to defaults? [y/N]: ").strip().lower()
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
        if args.command == "search":
            return _cmd_search(args, config, path, creds_path)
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
            return _cmd_dd(args, config, creds_path)
        if args.command == "reset":
            return _cmd_reset(args, path)
    except (KeyError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    return 0
