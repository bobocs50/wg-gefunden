"""Remembers whether a site works, so the user hears once when it breaks and once when it is back."""
import html
import json
import time
from collections.abc import Callable

from src.config import DATA_DIR
from src.files import write_atomic

HEALTH_FILE = DATA_DIR / "health.json"
LOGIN_PAUSE_SECONDS = 6 * 3600  # many failed logins in a row can lock the account
_LOGIN = "login_failed_at"


def _load() -> dict:
    try:
        return json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _update(key: str, value: object) -> None:
    write_atomic(HEALTH_FILE, json.dumps({**_load(), key: value}, indent=2))


def report(site: str, error: str | None, send: Callable[[str], bool]) -> None:
    """Send one message on the change to broken and one on the change back.

    The change is only saved when the message arrived, else the next run tries again.
    """
    was_broken = _load().get(site, False)
    if error and not was_broken:
        text = (
            f"⚠️ <b>{html.escape(site)} does not work right now</b>\n\n{html.escape(error[:500])}\n\n"
            "You get no listings from there until it works again. The bot keeps trying and tells you then."
        )
    elif was_broken and not error:
        text = f"✅ <b>{html.escape(site)} works again</b>"
    else:
        return
    if send(text):
        _update(site, bool(error))


def login_paused() -> bool:
    return time.time() - (_load().get(_LOGIN) or 0) < LOGIN_PAUSE_SECONDS


def pause_login() -> None:
    _update(_LOGIN, time.time())


def allow_login() -> None:
    if _load().get(_LOGIN):
        _update(_LOGIN, None)
