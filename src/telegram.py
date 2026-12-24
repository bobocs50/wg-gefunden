import html
import json
import os
import re
import time
import urllib.error
import urllib.request

from src.listing import Listing

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
API_URL = (os.getenv("TELEGRAM_API_URL") or "https://api.telegram.org").rstrip("/")

_MAX_CHARS = 4096  # Telegram's limit for one message


def _post(payload: dict) -> int:
    """POST one message. Returns the HTTP status, or 0 when Telegram was not reached.

    Never prints the exception text: it can contain the address with the token.
    """
    try:
        req = urllib.request.Request(
            f"{API_URL}/bot{BOT_TOKEN}/sendMessage",
            data=json.dumps({"chat_id": CHAT_ID, "disable_web_page_preview": True, **payload}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10):
            return 200
    except urllib.error.HTTPError as e:
        print(f"Telegram error {e.code}: {e.read().decode(errors='replace')}")
        return e.code
    except Exception as e:
        print(f"Telegram error: {type(e).__name__}")
        return 0


def _send_once(text: str) -> bool:
    status = _post({"text": text, "parse_mode": "HTML"})
    if status == 400:
        # Telegram refuses this text for good (e.g. too long). Better a plain
        # message than none, and better than the same refusal on every run.
        plain = html.unescape(re.sub(r"</?[a-z][^>]*>", "", text))
        status = _post({"text": plain[:_MAX_CHARS]})
    return status == 200


def send(text: str) -> bool:
    if not BOT_TOKEN or not CHAT_ID:
        print("WARNING: Telegram not configured — skipping notification")
        return False
    if _send_once(text):
        return True
    print("WARNING: Telegram send failed — retrying in 3s...")
    time.sleep(3)
    if _send_once(text):
        return True
    print("WARNING: Telegram send failed after retry — message not delivered")
    return False


def _esc(value: object) -> str:
    """Escape text from outside, so Telegram shows it instead of reading it as HTML."""
    return html.escape(str(value))


def _listing_header(listing: Listing) -> str:
    return f"🏠 <b>{_esc(listing.title)}</b>"


def _link(listing: Listing) -> str:
    return f"🔗 <a href=\"{_esc(listing.url)}\">{_esc(listing.url)}</a>"


def format_listing(listing: Listing) -> str:
    lines = [_listing_header(listing), f"💶 {_esc(listing.price_text or '?')}"]
    if listing.location:
        lines.append(f"📍 {_esc(listing.location)}")
    if listing.date_text:
        lines.append(f"📅 {_esc(listing.date_text)}")
    lines.append(_link(listing))
    return "\n".join(lines)


def format_listing_with_ai(listing: Listing, analysis: dict) -> str:
    match = _esc(analysis.get("recommendation_score", "?"))
    scam = _esc(analysis.get("scam_score", "?"))
    scam_reason = _esc(analysis.get("scam_reason", ""))

    pros = "\n".join(f"✅ {_esc(p)}" for p in analysis.get("pros", [])[:3]) or "✅ —"
    cons = "\n".join(f"⚠️ {_esc(c)}" for c in analysis.get("cons", [])[:3]) or "⚠️ —"
    summary = _esc(analysis.get("summary", ""))

    location_parts = [p.strip() for p in listing.location.split("|")]
    location_short = " · ".join(location_parts[1:]) if len(location_parts) > 1 else listing.location
    date = f"  ·  📅 {_esc(listing.date_text)}" if listing.date_text else ""

    scam_line = f"<i>{scam_reason}</i>\n" if scam_reason else ""
    summary_line = f"\n💬 <i>{summary}</i>\n" if summary else ""

    return (
        f"{_listing_header(listing)}\n"
        f"💶 {_esc(listing.price_text or '?')}{date}\n"
        f"📍 {_esc(location_short)}\n"
        f"\n"
        f"⭐ Match: <b>{match}/10</b>  ·  🚨 Scam: <b>{scam}/10</b>\n"
        f"{scam_line}"
        f"\n"
        f"{pros}\n"
        f"\n"
        f"{cons}\n"
        f"{summary_line}"
        f"\n"
        f"{_link(listing)}"
    )
