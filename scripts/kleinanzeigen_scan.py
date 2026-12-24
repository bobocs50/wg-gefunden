"""One check of Kleinanzeigen, for cron. Needs [kleinanzeigen] enabled = true in config.toml."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

# Wire the crash reporter BEFORE any src.config import so a missing
# config.toml (or any other import-time failure) alerts Telegram instead
# of dying silently in the log.
from src.crash_alert import install_excepthook
install_excepthook("scripts/kleinanzeigen_scan.py")

from src.config import KLEINANZEIGEN_ENABLED
from src.runner import run_kleinanzeigen, summary


def main() -> None:
    if not KLEINANZEIGEN_ENABLED:
        print("Kleinanzeigen is switched off: [kleinanzeigen] enabled = false in config.toml")
        return
    result = run_kleinanzeigen()
    print("\n" + summary(result))
    if result.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
