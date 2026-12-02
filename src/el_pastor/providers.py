"""Ordering provider adapters (starting with DoorDash)."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlparse

from el_pastor.config import BurritoPreferences, UserConfig


@dataclass(frozen=True)
class OrderPlan:
    """A prepared, reviewable order ready for browser handoff."""

    provider: str
    store_name: str
    checkout_url: str
    item_title: str
    quantity: int
    side_drink: str
    item_instructions: str
    delivery_address: str
    delivery_instructions: str
    vibe: str
    account_email: str = ""
    auth_mode: str = "browser_session"


def build_item_title(burrito: BurritoPreferences) -> str:
    """Build a concise human-readable title for the burrito."""
    size_label = burrito.size.replace("_", " ").title()
    protein_label = burrito.protein.strip().title()
    vessel = "Burrito Bowl" if burrito.tortilla == "bowl" else "Burrito"
    return f"{size_label} {protein_label} {vessel}"


def build_item_instructions(burrito: BurritoPreferences) -> str:
    """Format burrito preferences into a concise DoorDash special-instructions string."""
    parts: list[str] = []
    if burrito.tortilla != "bowl":
        parts.append(f"Tortilla: {burrito.tortilla.replace('_', ' ')}")
    else:
        parts.append("Format: bowl (no tortilla)")

    parts.append(
        f"Rice: {burrito.rice.replace('_', ' ')}"
        if burrito.rice != "none"
        else "No rice"
    )
    parts.append(
        f"Beans: {burrito.beans.replace('_', ' ')}"
        if burrito.beans != "none"
        else "No beans"
    )
    if burrito.salsa != "none":
        parts.append(f"Salsa: {burrito.salsa} ({burrito.spice_level} heat)")
    else:
        parts.append("No salsa")

    included: list[str] = []
    excluded: list[str] = []
    toggle_labels = [
        ("cheese", "cheese"),
        ("guacamole", "guac"),
        ("sour_cream", "sour cream"),
        ("cilantro", "cilantro"),
        ("onions", "onions"),
        ("grilled_pineapple", "grilled pineapple"),
    ]
    for attr, label in toggle_labels:
        if getattr(burrito, attr):
            included.append(label)
        else:
            excluded.append(label)

    if included:
        parts.append("With: " + ", ".join(included))
    if excluded:
        parts.append("NO: " + ", ".join(excluded))
    if burrito.extra_meat:
        parts.append("EXTRA MEAT")
    if burrito.toasted and burrito.tortilla != "bowl":
        parts.append("Toasted/grilled outside")
    if burrito.extras:
        parts.append("Extras: " + ", ".join(burrito.extras))
    if burrito.special_notes.strip():
        parts.append("Note: " + burrito.special_notes.strip())

    return " | ".join(parts)


def compute_vibe(burrito: BurritoPreferences) -> str:
    """Deterministic taqueria vibe check based on your burrito build."""
    if burrito.spice_level == "volcanic":
        return "Certified Fire Hazard"
    if burrito.grilled_pineapple and burrito.protein.lower() == "al pastor":
        if burrito.extra_meat:
            return "Trompo Royalty (Double Cut)"
        return "Authentic Trompo Purist"
    if burrito.tortilla == "bowl":
        return "Macro-Conscious Taqueria Regular"
    if burrito.guacamole and burrito.toasted:
        return "Golden Foil Classic"
    return "Solid Neighborhood Order"


class DoorDashProvider:
    """Prepares a DoorDash store or search URL with saved burrito preferences."""

    name = "doordash"
    allowed_hosts = ("doordash.com", "www.doordash.com")

    def build_url(self, config: UserConfig) -> str:
        raw_url = config.store_url.strip()
        if raw_url:
            parsed = urlparse(raw_url)
            if parsed.scheme != "https" or parsed.hostname not in self.allowed_hosts:
                raise ValueError(
                    "DoorDash store_url must be an https://doordash.com or "
                    "https://www.doordash.com URL."
                )
            return raw_url

        query = f"{config.store_name} {config.burrito.protein} burrito".strip()
        encoded = quote(query, safe="")
        return f"https://www.doordash.com/search/store/{encoded}/"

    def prepare_order(
        self,
        config: UserConfig,
        account_email: str = "",
        auth_mode: str = "browser_session",
    ) -> OrderPlan:
        return OrderPlan(
            provider=self.name,
            store_name=config.store_name,
            checkout_url=self.build_url(config),
            item_title=build_item_title(config.burrito),
            quantity=config.quantity,
            side_drink=config.side_drink,
            item_instructions=build_item_instructions(config.burrito),
            delivery_address=config.delivery_address,
            delivery_instructions=config.delivery_instructions,
            vibe=compute_vibe(config.burrito),
            account_email=account_email,
            auth_mode=auth_mode,
        )


PROVIDERS: dict[str, DoorDashProvider] = {
    "doordash": DoorDashProvider(),
}


def get_provider(name: str) -> DoorDashProvider:
    key = name.strip().lower()
    if key not in PROVIDERS:
        available = ", ".join(sorted(PROVIDERS))
        raise ValueError(f"Unsupported provider {name!r}. Available: {available}")
    return PROVIDERS[key]
