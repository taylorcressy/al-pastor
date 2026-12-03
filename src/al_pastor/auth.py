"""Secure local credential storage for ordering providers (starting with DoorDash)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_CREDENTIALS_ENV = "AL_PASTOR_CREDENTIALS"
VALID_AUTH_MODES = ("browser_session", "api_token")


@dataclass
class DoorDashCredentials:
    """Stored DoorDash account metadata and optional token."""

    email: str = ""
    auth_mode: str = "browser_session"
    session_token: str = ""
    browser_profile: str = ""
    updated_at: str = ""

    @property
    def is_configured(self) -> bool:
        return bool(self.email.strip() or self.session_token.strip())


def resolve_credentials_path(explicit_path: str | None = None) -> Path:
    """Resolve the path to the local credentials file."""
    if explicit_path:
        return Path(explicit_path).expanduser()
    env_path = os.environ.get(DEFAULT_CREDENTIALS_ENV)
    if env_path:
        return Path(env_path).expanduser()
    xdg_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_home).expanduser() if xdg_home else Path.home() / ".config"
    return base / "al-pastor" / "credentials.json"


def mask_secret(secret: str) -> str:
    """Return a redacted representation of a secret token."""
    if not secret:
        return "(none)"
    if len(secret) <= 6:
        return "*" * len(secret)
    return f"{secret[:3]}...{secret[-3:]}"


def load_credentials(path: Path) -> DoorDashCredentials:
    """Load stored DoorDash credentials, returning an empty record if absent."""
    if not path.exists():
        return DoorDashCredentials()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Credentials file {path} contains invalid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"Credentials file {path} must contain a JSON object.")

    dd = data.get("doordash", {})
    if not isinstance(dd, dict):
        dd = {}

    return DoorDashCredentials(
        email=str(dd.get("email", "")),
        auth_mode=str(dd.get("auth_mode", "browser_session")),
        session_token=str(dd.get("session_token", "")),
        browser_profile=str(dd.get("browser_profile", "")),
        updated_at=str(dd.get("updated_at", "")),
    )


def save_credentials(creds: DoorDashCredentials, path: Path) -> None:
    """Persist credentials atomically with owner-only (0600) permissions."""
    if creds.auth_mode not in VALID_AUTH_MODES:
        raise ValueError(
            f"Invalid auth_mode {creds.auth_mode!r}. "
            f"Choose one of: {', '.join(VALID_AUTH_MODES)}"
        )

    creds.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass

    payload = json.dumps({"doordash": asdict(creds)}, indent=2) + "\n"
    tmp_path = path.with_suffix(".json.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    os.chmod(tmp_path, 0o600)
    tmp_path.replace(path)


def clear_credentials(path: Path) -> bool:
    """Delete stored credentials if present. Returns True if a file was removed."""
    if path.exists():
        path.unlink()
        return True
    return False
