"""Persistent configuration and burrito preference management."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_ENV = "EL_PASTOR_CONFIG"

VALID_SIZES = ("regular", "super", "monster")
VALID_TORTILLAS = ("flour", "whole_wheat", "spinach", "corn", "bowl")
VALID_RICE = ("spanish", "cilantro_lime", "white", "none")
VALID_BEANS = ("pinto", "black", "refried", "none")
VALID_SALSAS = ("verde", "roja", "habanero", "pico", "none")
VALID_SPICE = ("mild", "medium", "hot", "volcanic")
VALID_DRINKS = (
    "horchata",
    "jamaica",
    "jarritos_tamarind",
    "jarritos_mandarin",
    "mexican_coke",
    "water",
    "none",
)
VALID_PROVIDERS = ("doordash",)

BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "classic": {
        "protein": "al pastor",
        "size": "super",
        "tortilla": "flour",
        "rice": "spanish",
        "beans": "pinto",
        "salsa": "roja",
        "spice_level": "medium",
        "cheese": True,
        "guacamole": True,
        "sour_cream": True,
        "cilantro": True,
        "onions": True,
        "grilled_pineapple": True,
        "extra_meat": False,
        "toasted": True,
        "extras": ["lime wedges"],
        "special_notes": "",
    },
    "volcanic": {
        "protein": "al pastor",
        "size": "monster",
        "tortilla": "flour",
        "rice": "spanish",
        "beans": "black",
        "salsa": "habanero",
        "spice_level": "volcanic",
        "cheese": True,
        "guacamole": True,
        "sour_cream": False,
        "cilantro": True,
        "onions": True,
        "grilled_pineapple": True,
        "extra_meat": True,
        "toasted": True,
        "extras": ["pickled jalapenos", "grilled onions", "extra hot sauce"],
        "special_notes": "Make it hurt a little.",
    },
    "late-night": {
        "protein": "al pastor",
        "size": "monster",
        "tortilla": "flour",
        "rice": "spanish",
        "beans": "refried",
        "salsa": "verde",
        "spice_level": "hot",
        "cheese": True,
        "guacamole": True,
        "sour_cream": True,
        "cilantro": True,
        "onions": True,
        "grilled_pineapple": True,
        "extra_meat": True,
        "toasted": True,
        "extras": ["french fries inside", "extra napkins"],
        "special_notes": "Double wrap the foil please.",
    },
    "clean-bulk": {
        "protein": "al pastor",
        "size": "super",
        "tortilla": "bowl",
        "rice": "cilantro_lime",
        "beans": "black",
        "salsa": "pico",
        "spice_level": "medium",
        "cheese": False,
        "guacamole": True,
        "sour_cream": False,
        "cilantro": True,
        "onions": True,
        "grilled_pineapple": True,
        "extra_meat": True,
        "toasted": False,
        "extras": ["lime wedges"],
        "special_notes": "Extra protein, light rice.",
    },
}


@dataclass
class BurritoPreferences:
    """Everything that makes an El Pastor burrito yours."""

    protein: str = "al pastor"
    size: str = "super"
    tortilla: str = "flour"
    rice: str = "spanish"
    beans: str = "pinto"
    salsa: str = "roja"
    spice_level: str = "medium"
    cheese: bool = True
    guacamole: bool = True
    sour_cream: bool = True
    cilantro: bool = True
    onions: bool = True
    grilled_pineapple: bool = True
    extra_meat: bool = False
    toasted: bool = True
    extras: list[str] = field(default_factory=lambda: ["lime wedges"])
    special_notes: str = ""


@dataclass
class UserConfig:
    """Top-level persistent configuration for el-pastor."""

    provider: str = "doordash"
    store_name: str = "Taqueria El Pastor"
    store_url: str = ""
    dd_store_id: str = ""
    dd_item_id: str = ""
    delivery_address: str = ""
    delivery_instructions: str = "Leave at door, extra napkins please."
    quantity: int = 1
    side_drink: str = "horchata"
    burrito: BurritoPreferences = field(default_factory=BurritoPreferences)
    presets: dict[str, dict[str, Any]] = field(
        default_factory=lambda: copy.deepcopy(BUILTIN_PRESETS)
    )
    order_history: list[dict[str, Any]] = field(default_factory=list)


# Friendly shorthand aliases for `el-pastor set <key> <value>`
KEY_ALIASES: dict[str, str] = {
    "store": "store_name",
    "url": "store_url",
    "store_id": "dd_store_id",
    "item_id": "dd_item_id",
    "address": "delivery_address",
    "instructions": "delivery_instructions",
    "qty": "quantity",
    "drink": "side_drink",
    "protein": "burrito.protein",
    "size": "burrito.size",
    "tortilla": "burrito.tortilla",
    "rice": "burrito.rice",
    "beans": "burrito.beans",
    "salsa": "burrito.salsa",
    "spice": "burrito.spice_level",
    "spice_level": "burrito.spice_level",
    "cheese": "burrito.cheese",
    "guac": "burrito.guacamole",
    "guacamole": "burrito.guacamole",
    "crema": "burrito.sour_cream",
    "sour_cream": "burrito.sour_cream",
    "cilantro": "burrito.cilantro",
    "onions": "burrito.onions",
    "pineapple": "burrito.grilled_pineapple",
    "grilled_pineapple": "burrito.grilled_pineapple",
    "extra_meat": "burrito.extra_meat",
    "toasted": "burrito.toasted",
    "extras": "burrito.extras",
    "notes": "burrito.special_notes",
    "special_notes": "burrito.special_notes",
}

CHOICE_VALIDATORS: dict[str, tuple[str, ...]] = {
    "provider": VALID_PROVIDERS,
    "side_drink": VALID_DRINKS,
    "burrito.size": VALID_SIZES,
    "burrito.tortilla": VALID_TORTILLAS,
    "burrito.rice": VALID_RICE,
    "burrito.beans": VALID_BEANS,
    "burrito.salsa": VALID_SALSAS,
    "burrito.spice_level": VALID_SPICE,
}


def resolve_config_path(explicit_path: str | None = None) -> Path:
    """Resolve the path to the persistent config file."""
    if explicit_path:
        return Path(explicit_path).expanduser()
    env_path = os.environ.get(DEFAULT_CONFIG_ENV)
    if env_path:
        return Path(env_path).expanduser()
    xdg_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_home).expanduser() if xdg_home else Path.home() / ".config"
    return base / "el-pastor" / "config.json"


def _parse_bool(raw: str) -> bool:
    normalized = raw.strip().lower()
    if normalized in ("1", "true", "yes", "y", "on"):
        return True
    if normalized in ("0", "false", "no", "n", "off"):
        return False
    raise ValueError(f"Expected boolean (true/false, yes/no), got {raw!r}")


def _parse_list(raw: str) -> list[str]:
    if not raw.strip() or raw.strip().lower() == "none":
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def load_config(path: Path) -> UserConfig:
    """Load config from disk, returning defaults if the file does not exist yet."""
    if not path.exists():
        return UserConfig()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Config file {path} contains invalid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"Config file {path} must contain a JSON object.")

    default_cfg = UserConfig()
    burrito_raw = data.get("burrito", {})
    if not isinstance(burrito_raw, dict):
        burrito_raw = {}

    burrito_defaults = asdict(default_cfg.burrito)
    burrito_merged = {
        k: burrito_raw.get(k, v) for k, v in burrito_defaults.items()
    }
    burrito = BurritoPreferences(**burrito_merged)

    presets = copy.deepcopy(BUILTIN_PRESETS)
    if isinstance(data.get("presets"), dict):
        presets.update(data["presets"])

    history = data.get("order_history", [])
    if not isinstance(history, list):
        history = []

    return UserConfig(
        provider=str(data.get("provider", default_cfg.provider)),
        store_name=str(data.get("store_name", default_cfg.store_name)),
        store_url=str(data.get("store_url", default_cfg.store_url)),
        dd_store_id=str(data.get("dd_store_id", default_cfg.dd_store_id)),
        dd_item_id=str(data.get("dd_item_id", default_cfg.dd_item_id)),
        delivery_address=str(
            data.get("delivery_address", default_cfg.delivery_address)
        ),
        delivery_instructions=str(
            data.get("delivery_instructions", default_cfg.delivery_instructions)
        ),
        quantity=int(data.get("quantity", default_cfg.quantity)),
        side_drink=str(data.get("side_drink", default_cfg.side_drink)),
        burrito=burrito,
        presets=presets,
        order_history=history,
    )


def save_config(config: UserConfig, path: Path) -> None:
    """Persist config atomically to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(asdict(config), indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(path)


def canonicalize_key(key: str) -> str:
    """Map a user-supplied key or shorthand alias to its canonical config path."""
    cleaned = key.strip().lower().replace("-", "_")
    return KEY_ALIASES.get(cleaned, cleaned)


def set_preference(config: UserConfig, key: str, raw_value: str) -> tuple[str, Any]:
    """Update a single preference on UserConfig and return (canonical_key, new_value)."""
    canonical = canonicalize_key(key)

    if canonical.startswith("burrito."):
        attr = canonical.split(".", 1)[1]
        if not hasattr(config.burrito, attr):
            raise KeyError(f"Unknown burrito preference: {key!r}")
        current = getattr(config.burrito, attr)
        new_val = _coerce_value(canonical, current, raw_value)
        setattr(config.burrito, attr, new_val)
        return canonical, new_val

    if canonical in ("presets", "order_history"):
        raise ValueError(
            f"Use the dedicated subcommands to manage {canonical!r}."
        )

    if not hasattr(config, canonical):
        raise KeyError(f"Unknown preference: {key!r}")

    current = getattr(config, canonical)
    new_val = _coerce_value(canonical, current, raw_value)
    if canonical == "quantity" and new_val < 1:
        raise ValueError("Quantity must be at least 1.")
    setattr(config, canonical, new_val)
    return canonical, new_val


def _coerce_value(canonical: str, current: Any, raw_value: str) -> Any:
    if isinstance(current, bool):
        return _parse_bool(raw_value)
    if isinstance(current, int):
        try:
            return int(raw_value)
        except ValueError as exc:
            raise ValueError(
                f"Expected an integer for {canonical}, got {raw_value!r}"
            ) from exc
    if isinstance(current, list):
        return _parse_list(raw_value)

    value = raw_value.strip()
    if canonical in CHOICE_VALIDATORS:
        normalized = value.lower().replace("-", "_").replace(" ", "_")
        if canonical == "provider" and normalized == "dd":
            normalized = "doordash"
        allowed = CHOICE_VALIDATORS[canonical]
        if normalized not in allowed:
            raise ValueError(
                f"Invalid value {raw_value!r} for {canonical}. "
                f"Choose one of: {', '.join(allowed)}"
            )
        return normalized
    return value


def apply_preset(config: UserConfig, preset_name: str) -> BurritoPreferences:
    """Apply a named preset to config.burrito and return the updated preferences."""
    name = preset_name.strip().lower()
    if name not in config.presets:
        available = ", ".join(sorted(config.presets))
        raise KeyError(f"Unknown preset {preset_name!r}. Available: {available}")
    preset_data = config.presets[name]
    defaults = asdict(BurritoPreferences())
    merged = {k: preset_data.get(k, v) for k, v in defaults.items()}
    config.burrito = BurritoPreferences(**merged)
    return config.burrito
