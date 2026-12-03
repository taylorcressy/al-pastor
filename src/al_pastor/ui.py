"""Terminal rendering, ASCII burrito art, and clipboard helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from al_pastor.config import UserConfig
from al_pastor.providers import OrderPlan

HELP_ART = r"""
         __          ____             __
  ____ _/ /         / __ \____ ______/ /_____  _____
 / __ `/ /  ______ / /_/ / __ `/ ___/ __/ __ \/ ___/
/ /_/ / /  /_____// ____/ /_/ (__  ) /_/ /_/ / /
\__,_/_/         /_/    \__,_/____/\__/\____/_/
        [ 100% TROMPO  |  HOT SALSA  |  EXTRA GUAC ]
"""

LOGIN_SUCCESS_ART = r"""
    .--------------------------------------.
    |  *  TAQUERIA VIP PASS ACTIVATED!  *  |
    |      [===]  (o_o)  \o/               |
    |    You are cleared for Al Pastor.    |
    '--------------------------------------'
"""

ORDER_SUCCESS_ART = r"""
           .---.        ~  ~  ~
       .-~'     '~-.   ( HOT! )
     .'  .  *   .  *'.  ~  ~
    /  *  AL PASTOR   \   >>>  FOIL WRAPPED
   |  [=== INBOUND ===]|  >>>  & READY TO ROLL
    \  *  ~ TROMPO ~  /
     '._____________.'
"""

BURRITO_ART = ORDER_SUCCESS_ART


def _use_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


def style(text: str, code: str) -> str:
    if not _use_color():
        return text
    return f"\033[{code}m{text}\033[0m"


def bold(text: str) -> str:
    return style(text, "1")


def green(text: str) -> str:
    return style(text, "32")


def hyperlink(url: str, label: str | None = None) -> str:
    """Render a clickable OSC 8 terminal hyperlink (underlined cyan on TTYs)."""
    text = label or url
    if not _use_color():
        return text
    styled = f"\033[4;36m{text}\033[0m"
    return f"\033]8;;{url}\033\\{styled}\033]8;;\033\\"


def yellow(text: str) -> str:
    return style(text, "33")


def cyan(text: str) -> str:
    return style(text, "36")


def dim(text: str) -> str:
    return style(text, "2")


def format_receipt(plan: OrderPlan, dry_run: bool = False) -> str:
    """Render a taqueria-style order ticket for the terminal."""
    account_line = (
        f"{plan.account_email} ({plan.auth_mode})"
        if plan.account_email
        else dim("(not configured — run `al-pastor auth login`)")
    )
    lines = [
        yellow(BURRITO_ART.strip("\n")),
        bold("=" * 56),
        bold("  TAQUERIA ORDER TICKET" + (" [DRY RUN]" if dry_run else "")),
        bold("=" * 56),
        f"  Provider : {cyan(plan.provider.upper())}",
        f"  Account  : {account_line}",
        f"  Store    : {bold(plan.store_name)}",
        f"  Item     : {plan.quantity}x {bold(plan.item_title)}",
        f"  Drink    : {plan.side_drink.replace('_', ' ').title()}",
        f"  Vibe     : {green(plan.vibe)}",
        "-" * 56,
        bold("  Special Instructions (paste into DoorDash):"),
        f"  {plan.item_instructions}",
        "-" * 56,
    ]
    if plan.delivery_address:
        lines.append(f"  Address  : {plan.delivery_address}")
    if plan.delivery_instructions:
        lines.append(f"  Drop-off : {plan.delivery_instructions}")
    lines.extend(
        [
            bold("  DoorDash Handoff URL:"),
            f"  {cyan(plan.checkout_url)}",
            bold("=" * 56),
            dim("  Review and confirm payment directly in DoorDash."),
        ]
    )
    return "\n".join(lines)


def format_preferences(config: UserConfig, config_path: str) -> str:
    """Render current saved preferences in a readable table."""
    b = config.burrito
    yes_no = lambda flag: green("yes") if flag else dim("no")
    lines = [
        bold("Al Pastor — Saved Preferences"),
        dim(f"Config: {config_path}"),
        "",
        bold("[Ordering]"),
        f"  provider              : {config.provider}",
        f"  store_name (store)    : {config.store_name}",
        f"  store_url (url)       : {config.store_url or dim('(search by store_name)')}",
        f"  dd_store_id (store_id): {config.dd_store_id or dim('(not set)')}",
        f"  dd_item_id (item_id)  : {config.dd_item_id or dim('(not set)')}",
        f"  quantity (qty)        : {config.quantity}",
        f"  side_drink (drink)    : {config.side_drink}",
        f"  delivery_address      : {config.delivery_address or dim('(not set)')}",
        f"  delivery_instructions : {config.delivery_instructions or dim('(none)')}",
        "",
        bold("[Burrito Build]"),
        f"  protein               : {b.protein}",
        f"  size                  : {b.size}",
        f"  tortilla              : {b.tortilla}",
        f"  rice                  : {b.rice}",
        f"  beans                 : {b.beans}",
        f"  salsa                 : {b.salsa}",
        f"  spice_level (spice)   : {b.spice_level}",
        f"  cheese                : {yes_no(b.cheese)}",
        f"  guacamole (guac)      : {yes_no(b.guacamole)}",
        f"  sour_cream (crema)    : {yes_no(b.sour_cream)}",
        f"  cilantro              : {yes_no(b.cilantro)}",
        f"  onions                : {yes_no(b.onions)}",
        f"  grilled_pineapple     : {yes_no(b.grilled_pineapple)}",
        f"  extra_meat            : {yes_no(b.extra_meat)}",
        f"  toasted               : {yes_no(b.toasted)}",
        f"  extras                : {', '.join(b.extras) if b.extras else dim('(none)')}",
        f"  special_notes (notes) : {b.special_notes or dim('(none)')}",
    ]
    return "\n".join(lines)


def copy_to_clipboard(text: str) -> bool:
    """Best-effort copy to system clipboard without external Python packages."""
    candidates = [
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
        ["pbcopy"],
    ]
    for cmd in candidates:
        if shutil.which(cmd[0]):
            try:
                subprocess.run(
                    cmd,
                    input=text.encode("utf-8"),
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except subprocess.SubprocessError:
                return False
    return False
