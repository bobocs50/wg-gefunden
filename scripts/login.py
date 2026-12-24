"""Try the optional WG-Gesucht login by hand and save the session.
Afterwards the bot logs in again by itself when the session expires."""
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

load_dotenv()

from src import health
from src.auth import ensure_session
from src.browser import SiteError, login_configured


def main():
    if not login_configured():
        raise SystemExit("No login set. That is fine: the bot reads the public search. "
                         "To log in, put WGG_EMAIL and WGG_PASSWORD into .env first.")
    try:
        ensure_session()
    except SiteError as e:
        raise SystemExit(str(e))
    health.allow_login()
    print("Done.")


if __name__ == "__main__":
    main()
