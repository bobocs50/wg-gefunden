"""Writes the settings of a new user and finds their Telegram chat.

Asks nothing and prints nothing: start.py does that, and a web page can use the
same functions. Must not import src.config, because config.toml may not exist yet.
"""
import json
import os
import re
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import tomli_w

from src.files import write_atomic, write_private

ROOT_DIR = Path(__file__).resolve().parent.parent


# ─── Files ────────────────────────────────────────────────────────────────────

@dataclass
class Search:
    city: str
    wg_url: str
    rooms: bool
    flats: bool
    max_rent: int
    move_in_from: date
    move_in_to: date
    kleinanzeigen: bool = False
    kleinanzeigen_url: str = ""


def save_search(search: Search, path: Path = ROOT_DIR / "config.toml") -> None:
    """Write the answers to config.toml. All other settings of an existing file stay."""
    is_new = not path.exists()
    source = ROOT_DIR / "config.toml.example" if is_new else path
    cfg = tomllib.loads(source.read_text(encoding="utf-8"))
    old_url = cfg["search"].get("url")
    cfg["search"].update(
        url=search.wg_url,
        max_rent=search.max_rent,
        move_in_from=search.move_in_from.isoformat(),
        move_in_to=search.move_in_to.isoformat(),
        search_wg=search.rooms,
        search_apartments=search.flats,
    )
    # Not asked: how long to stay. A short let is only dropped if it ends before the move-in.
    if is_new or date.fromisoformat(str(cfg["search"]["stay_until"])) < search.move_in_to:
        cfg["search"]["stay_until"] = search.move_in_to.isoformat()
    if is_new or old_url != search.wg_url:
        cfg["districts"].update(preferred=[], fallback_city="")  # the whole city
    if is_new:
        cfg["wg"].update(wg_size_max=0, flatshare_types=[])  # any flat share
        cfg["profile"]["context"] = f"\nLooking for a place to live in {search.city}.\n"
    cfg["kleinanzeigen"] = {
        **cfg.get("kleinanzeigen", {}), "enabled": search.kleinanzeigen, "url": search.kleinanzeigen_url,
    }
    write_atomic(path, tomli_w.dumps(cfg))


def read_env(path: Path = ROOT_DIR / ".env") -> dict[str, str]:
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if match := re.match(r"\s*(\w+)\s*=\s*(.*?)\s*$", line):
                values[match.group(1)] = match.group(2).strip("\"'")
    return values


def save_env(values: dict[str, str], path: Path = ROOT_DIR / ".env") -> None:
    """Set these names in .env, keep every other line, and let only this user read it."""
    source = path if path.exists() else ROOT_DIR / ".env.example"
    lines = source.read_text(encoding="utf-8").splitlines()
    for name, value in values.items():
        new_line = f"{name}={value}"
        for i, line in enumerate(lines):
            if re.match(rf"\s*{name}\s*=", line):
                lines[i] = new_line
                break
        else:
            lines.append(new_line)
    write_private(path, "\n".join(lines) + "\n")


# ─── Telegram ─────────────────────────────────────────────────────────────────

class TelegramError(Exception):
    """The text is for the user and never holds the token."""


@dataclass
class Chat:
    id: int
    name: str


def _call(token: str, method: str, **params) -> object:
    api = (os.getenv("TELEGRAM_API_URL") or "https://api.telegram.org").rstrip("/")
    request = urllib.request.Request(
        f"{api}/bot{urllib.parse.quote(token, safe=':')}/{method}",
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=params.get("timeout", 0) + 10) as response:
            return json.load(response)["result"]
    except urllib.error.HTTPError as e:
        text = {
            401: "Telegram does not know this token.",
            404: "Telegram does not know this token.",
            409: "Another program is reading this bot's messages. Stop it, or create a new bot.",
        }.get(e.code, f"Telegram answered with error {e.code}.")
        raise TelegramError(text) from None
    except Exception as e:
        # `from None`: the original error can contain the address with the token.
        raise TelegramError(f"Telegram could not be reached ({type(e).__name__}).") from None


def bot_name(token: str) -> str:
    """The bot's user name. Raises TelegramError if the token is wrong."""
    return _call(token, "getMe")["username"]


def newest_chat(token: str, wait_seconds: int = 20) -> Chat | None:
    """The person who wrote to the bot last. Waits up to `wait_seconds` for a message."""
    updates = _call(token, "getUpdates", timeout=wait_seconds, allowed_updates=["message"])
    for update in reversed(updates):
        chat = update.get("message", {}).get("chat", {})
        if chat.get("type") == "private":
            name = " ".join(filter(None, (chat.get("first_name"), chat.get("last_name"))))
            return Chat(chat["id"], name or chat.get("username") or "somebody without a name")
    return None


def send_test_message(token: str, chat_id: int) -> None:
    _call(token, "sendMessage", chat_id=chat_id, text="✅ Your flat search bot is connected. New matches arrive here.")
