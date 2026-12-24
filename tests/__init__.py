"""Test setup: example config, a throwaway data folder, no real tokens.

Runs before any test module, so a fresh clone needs no config.toml or .env,
and a developer's real .env can never be used by a test.
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_DATA = tempfile.mkdtemp(prefix="wg-tests-")
atexit.register(shutil.rmtree, _DATA, ignore_errors=True)

os.environ["WG_CONFIG_FILE"] = str(_ROOT / "config.toml.example")
os.environ["DATA_DIR"] = _DATA
os.environ["TELEGRAM_API_URL"] = "http://127.0.0.1:9"  # nothing listens here
# Empty, not deleted: load_dotenv() leaves variables alone that already exist.
for _name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "OPENAI_API_KEY", "WGG_EMAIL", "WGG_PASSWORD"):
    os.environ[_name] = ""
