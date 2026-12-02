"""Command-line interface for el-pastor."""

from __future__ import annotations

import argparse
import copy
import json
import sys
import webbrowser
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from el_pastor import __version__
from el_pastor.config import (
    CHOICE_VALIDATORS,
    UserConfig,
    apply_preset,
    load_config,
    resolve_config_path,
    save_config,
    set_preference,
)
from el_pastor.providers import get_provider
from el_pastor.ui import (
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
        description="A silly, zero-AI CLI for ordering your favorite El Pastor burrito via DoorDash.",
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

    sub = parser.add_subparsers(dest="command")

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


def _cmd_order(args: argparse.Namespace, config: UserConfig, path: Path) -> int:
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

    provider = get_provider(working.provider)
    plan = provider.prepare_order(working)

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

    try:
        config = load_config(path)
        if args.command == "order":
            return _cmd_order(args, config, path)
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
        if args.command == "reset":
            return _cmd_reset(args, path)
    except (KeyError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    return 0
