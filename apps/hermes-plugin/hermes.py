from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

HOST = "hermes"
GRANT_COMMAND = "hermes config set plugins.entries.plannotator.allow_gateway_injection true"
LOCAL_SURFACES = frozenset({"cli", "tui", "desktop", "acp"})


def session_value(name: str) -> str:
    from gateway.session_context import get_session_env

    return (get_session_env(name, "") or "").strip()


def session_key() -> str:
    return session_value("HERMES_SESSION_KEY")


def inbox_session(key: str) -> str:
    readable = key.replace(":", ".")
    if "." not in key and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", readable):
        return readable
    return f"hermes-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}"


def _ids(raw) -> set:
    if raw is None:
        return set()
    items = raw if isinstance(raw, (list, tuple, set, frozenset)) else str(raw).split(",")
    return {str(item).strip() for item in items if str(item).strip()}


def owner_ids(platform: str) -> set:
    extra = {}
    try:
        from gateway.config import Platform, load_gateway_config

        extra = getattr(load_gateway_config().platforms.get(Platform(platform)), "extra", None) or {}
    except Exception:
        extra = {}
    admins = _ids(extra.get("allow_admin_from"))
    if admins:
        return admins
    allowed = _ids(os.environ.get(f"{platform.upper()}_ALLOWED_USERS")) | _ids(extra.get("allow_from"))
    return allowed if len(allowed) == 1 and "*" not in allowed else set()


def owner_session(ctx) -> bool:
    if not session_key():
        return False
    surface = (ctx.session_surface() or "").strip().lower()
    if surface in LOCAL_SURFACES:
        return True
    # Any chat on the platform (a DM, a channel, a thread) counts when the person who wrote this turn
    # is the owner: the reply comes back into that same chat, where the owner asked.
    if not surface:
        return False
    actor = session_value("HERMES_SESSION_ACTOR_ID")
    return bool(actor) and actor in owner_ids(surface)


def injection_granted(ctx) -> bool:
    try:
        from hermes_cli.config import load_config

        entries = ((load_config() or {}).get("plugins") or {}).get("entries") or {}
        return (entries.get(ctx.plugin_id) or {}).get("allow_gateway_injection") is True
    except Exception:
        return False


def wake(ctx, key: str, text: str) -> bool:
    return bool(ctx.inject_message(text, role="user", session_key=key))


def home() -> Path:
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except Exception:
        return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


class InboxUsers:
    """The sessions that have used the Inbox, one id per line, kept across Hermes restarts so a late reply still wakes them."""

    def __init__(self):
        self.path = home() / "plugin-data" / "plannotator" / "sessions"

    def __contains__(self, session: str) -> bool:
        try:
            return session in self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return False

    def add(self, session: str) -> None:
        if session in self:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(f"{session}\n")
        except OSError:
            pass
