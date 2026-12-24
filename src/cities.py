"""Search addresses for the biggest cities, and how to read them from any address.

The numbers are the sites' own ids. Any other city works with a pasted address.
"""
import re
from dataclasses import dataclass

# name: (WG-Gesucht name, WG-Gesucht id, Kleinanzeigen name, Kleinanzeigen id)
_CITIES = {
    "Berlin": ("Berlin", 8, "berlin", 3331),
    "Düsseldorf": ("Duesseldorf", 30, "duesseldorf", 2068),
    "Frankfurt am Main": ("Frankfurt-am-Main", 41, "frankfurt-am-main", 4292),
    "Hamburg": ("Hamburg", 55, "hamburg", 9409),
    "Hannover": ("Hannover", 57, "hannover", 3155),
    "Köln": ("Koeln", 73, "koeln", 945),
    "Leipzig": ("Leipzig", 77, "leipzig", 4233),
    "München": ("Muenchen", 90, "muenchen", 6411),
    "Stuttgart": ("Stuttgart", 124, "stuttgart", 9280),
}
_ALIASES = {"frankfurt": "Frankfurt am Main", "munich": "München", "cologne": "Köln", "hanover": "Hannover"}

_WG_URL = re.compile(r"^https://www\.wg-gesucht\.de/(?:en/|es/)?[\w+-]+-in-([\w-]+)\.(\d+)\.[\d+]+\.\d\.\d+\.html")
_KA_URL = re.compile(r"^https://www\.kleinanzeigen\.de/s-wohnung-mieten/([a-z0-9-]+)/(?:\S*/)?(?:k0)?c203l(\d+)")


@dataclass(frozen=True)
class City:
    name: str
    wg_url: str
    kleinanzeigen_url: str  # "" when unknown


def names() -> list[str]:
    return list(_CITIES)


def fold(text: str) -> str:
    """'München ' → 'muenchen', so names compare equal however they are written."""
    text = text.lower().strip()
    for umlaut, plain in {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "-": " "}.items():
        text = text.replace(umlaut, plain)
    return " ".join(text.split())


def find_city(name: str) -> City | None:
    wanted = fold(name)
    wanted = fold(_ALIASES.get(wanted, wanted))
    for known, (wg_name, wg_id, ka_name, ka_id) in _CITIES.items():
        if fold(known) == wanted:
            return City(
                known,
                f"https://www.wg-gesucht.de/1-zimmer-wohnungen-und-wohnungen-und-haeuser-in-{wg_name}.{wg_id}.1+2+3.1.0.html",
                f"https://www.kleinanzeigen.de/s-wohnung-mieten/{ka_name}/c203l{ka_id}",
            )
    return None


def city_of_wg_url(url: str) -> str | None:
    """'…-in-Frankfurt-am-Main.41.0.1.0.html' → 'Frankfurt-am-Main', None if it is no city search."""
    match = _WG_URL.match(url.strip())
    return match.group(1) if match else None


def split_kleinanzeigen_url(url: str) -> tuple[str, str] | None:
    """'…/s-wohnung-mieten/hamburg/c203l9409' → ('hamburg', '9409'), None if it is no city search."""
    match = _KA_URL.match(url.strip())
    return (match.group(1), match.group(2)) if match else None


def kleinanzeigen_url(configured: str, wg_url: str) -> str:
    """The configured address, or the one for the city of the WG-Gesucht search ("" if unknown)."""
    if configured.strip():
        return configured.strip()
    city = find_city(city_of_wg_url(wg_url) or "")
    return city.kleinanzeigen_url if city else ""
