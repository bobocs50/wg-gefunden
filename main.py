"""One check of WG-Gesucht, for cron. The easy way for everybody else is start.py."""
import os
import sys

from dotenv import load_dotenv

load_dotenv()

# Wire the last-resort crash reporter BEFORE any src.config import.
# A missing config.toml (or any other import-time failure) still notifies
# Telegram instead of dying silently in the cron log.
from src.crash_alert import install_excepthook
install_excepthook("main.py")

from src.config import AI_ENABLED
from src.runner import run_wg_gesucht, summary


def _validate_env() -> None:
    needed = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    if AI_ENABLED:
        needed.append("OPENAI_API_KEY")
    missing = [name for name in needed if not os.getenv(name, "").strip(" .")]
    if missing:
        print("ERROR: Missing in .env: " + ", ".join(missing))
        print("Run python start.py to set up the bot, or copy .env.example to .env and fill it in.")
        sys.exit(1)


def main() -> None:
    _validate_env()
    result = run_wg_gesucht()
    print("\n" + summary(result))
    if result.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
