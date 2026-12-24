#!/usr/bin/env python3
"""
Daily heartbeat — run via cron at 07:00 to confirm the bot is alive and summarise the last 24h.
"""
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# Install the crash reporter BEFORE importing src.config so a missing
# config.toml still triggers a Telegram alert.
from src.crash_alert import install_excepthook
install_excepthook("scripts/heartbeat.py")

from datetime import datetime
from src.stats import load_since
from src.browser import login_configured
from src.config import SESSION_FILE
from src.seen import SEEN_KLEINANZEIGEN_FILE, load_seen
import src.telegram as telegram


def _seen_count() -> int:
    try:
        return len(load_seen()) + len(load_seen(SEEN_KLEINANZEIGEN_FILE))
    except ValueError:
        return 0


def _session_age() -> str:
    if not SESSION_FILE.exists():
        return "missing"
    age_h = (datetime.now().timestamp() - SESSION_FILE.stat().st_mtime) / 3600
    if age_h < 1:
        return f"{int(age_h * 60)}m old"
    if age_h < 48:
        return f"{int(age_h)}h old"
    return f"{int(age_h / 24)}d old — may need refresh"


def build_report(runs: list[dict]) -> str:
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    head = f"📊 <b>Flat search, daily report</b>\n🕐 {now}\n\n"
    if not runs:
        return head + "⚠️ No runs in the last 24 hours. Is the bot still started?"

    lines = []
    for site in dict.fromkeys(r.get("site", "WG-Gesucht") for r in runs):
        own = [r for r in runs if r.get("site", "WG-Gesucht") == site]
        errors = [e for r in own for e in r["errors"]]
        lines += [
            site,
            f"  Runs:      {len(own)}",
            f"  Read:      {sum(r['scraped'] for r in own)} listings",
            f"  New:       {sum(r.get('new', 0) for r in own)}",
            f"  Matches:   {sum(r['matches'] for r in own)}",
            f"  AI calls:  {sum(r['ai_calls'] for r in own)}",
            f"  Errors:    {len(errors)}",
        ]
        lines += [f"    • {e[:200]}" for e in list(dict.fromkeys(errors))[:3]]
        lines.append("")
    lines.append(f"Seen total:  {_seen_count():,} listings")
    if login_configured():
        lines.append(f"Relogins:    {sum(1 for r in runs if r['relogged'])}")
        lines.append(f"Session:     {_session_age()}")

    report = head + f"<pre>{html.escape(chr(10).join(lines))}</pre>"
    if any(r["errors"] for r in runs):
        report += "\n\n<i>Some runs had errors, so listings may be missing.</i>"
    elif not any(r["matches"] for r in runs):
        report += "\n\n<i>No matches today. The filters may be too strict.</i>"
    return report


if __name__ == "__main__":
    telegram.send(build_report(load_since(hours=24)))
