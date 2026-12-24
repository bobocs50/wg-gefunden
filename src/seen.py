import json
from collections.abc import Iterable
from pathlib import Path

from src.config import DATA_DIR, SEEN_IDS_FILE
from src.files import write_atomic

SEEN_KLEINANZEIGEN_FILE = DATA_DIR / "seen_kleinanzeigen.json"


def load_seen(path: Path | None = None) -> set[str]:
    path = path or SEEN_IDS_FILE
    if not path.exists():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8")))


def save_seen(ids: set[str], path: Path | None = None) -> None:
    write_atomic(path or SEEN_IDS_FILE, json.dumps(sorted(ids), indent=2))


def add_seen(ids: Iterable[str], path: Path | None = None) -> None:
    """Add ids to the file. Reads it again first, so ids saved meanwhile are kept."""
    ids = set(ids)
    if ids:
        save_seen(load_seen(path) | ids, path)
