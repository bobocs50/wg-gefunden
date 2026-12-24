"""Reads Kleinanzeigen result and detail pages and checks what they say.

Only this module knows the site. Sending and saving happen in src/runner.py.
"""
import re
from contextlib import contextmanager
from datetime import datetime
from typing import Generator

from playwright.sync_api import Page, sync_playwright

from src.browser import SiteError, raise_if_blocked
from src.cities import fold, split_kleinanzeigen_url
from src.config import (
    DEFAULT_MAX_RENT,
    DISTRICT_FALLBACK_CITY,
    HEADLESS,
    KLEINANZEIGEN_URL,
    MAX_DETAIL_CHARS,
    PREFERRED_DISTRICTS,
    STAY_UNTIL,
)
from src.filters import parse_price
from src.listing import Listing

BASE_URL = "https://www.kleinanzeigen.de"
MAX_PAGES = 2
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)

# The card has almost no speaking class names. So: the title is the link in the
# heading, the price a line of its own with a euro sign, the place the first
# text above the heading. The second choice is the layout before December 2026.
_READ_CARDS = r"""
cards => cards.map(card => {
  const text = el => el ? el.textContent.replace(/\s+/g, " ").trim() : "";
  const find = selector => card.querySelector(selector);
  const title = find("h3 a") || find("a.ellipsis, h2 a, .text-module-begin a");
  const lines = [...card.querySelectorAll("p")].map(text);
  const place = [...card.querySelectorAll("span")].find(el =>
    text(el) && title && el.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING);
  return {
    id: card.dataset.adid || "",
    href: card.dataset.href || title?.getAttribute("href") || "",
    title: text(title),
    price: text(find(".aditem-main--middle--price-shipping--price"))
      || lines.find(line => /^(?:[\d.,]+ ?€(?: VB)?|VB|Zu verschenken)/.test(line)) || "",
    location: text(find(".aditem-main--top--left")) || text(place),
    date: text(find(".aditem-main--top--right")),
    wanted: lines.some(line => /^Gesuch(?: ·|$)/.test(line)),
  };
})
"""


# ─── Pages ────────────────────────────────────────────────────────────────────

def search_url(page_num: int, base: str = KLEINANZEIGEN_URL) -> str:
    """Newest offers first, up to the highest rent, in the city of the configured address."""
    city = split_kleinanzeigen_url(base)
    if not city:
        raise SiteError(
            "no Kleinanzeigen city set. Put the address of a flat search in your city "
            "into config.toml under [kleinanzeigen] url"
        )
    page_part = f"seite:{page_num}/" if page_num > 1 else ""
    return (
        f"{BASE_URL}/s-wohnung-mieten/{city[0]}/sortierung:neuste/anzeige:angebote/"
        f"preis::{DEFAULT_MAX_RENT}/{page_part}c203l{city[1]}"
    )


@contextmanager
def open_pages() -> Generator[tuple[Page, Page], None, None]:
    """Yields two pages of one browser: for the result list and for details."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS, args=["--no-sandbox", "--disable-setuid-sandbox"])
        try:
            context = browser.new_context(
                user_agent=_UA,
                viewport={"width": 1280, "height": 900},
                locale="de-DE",
                extra_http_headers={"Accept-Language": "de-DE,de;q=0.9"},
            )
            yield context.new_page(), context.new_page()
        finally:
            browser.close()


def read_page(page: Page, response=None) -> list[Listing]:
    """All flat offers on the open result page. [] only when the site says there are none."""
    # With no results the site shows adverts from elsewhere, so this comes first.
    headline = page.locator("h1")
    if headline.count() and re.search(r"Es wurden (?:leider )?keine .*gefunden", headline.first.inner_text(), re.S):
        return []

    cards = page.locator("article[data-adid]").evaluate_all(_READ_CARDS)
    if not cards:
        raise_if_blocked(page, response)
        raise SiteError("no listings found on the page, its layout has probably changed")

    # 203 is "flats to rent": drops promoted bikes and other things.
    flats = [c for c in cards if c["id"] and "-203-" in c["href"]]
    if not any(c["title"] and c["location"] and c["price"] for c in flats):
        raise SiteError(f"{len(cards)} listings on the page, but none could be read; its layout has probably changed")
    return [
        Listing(
            id=c["id"],
            title=c["title"],
            price_text=c["price"],
            location=c["location"],
            date_text=c["date"],
            date_start="",
            date_end="",
            last_online="",
            url=BASE_URL + c["href"] if c["href"].startswith("/") else c["href"],
            wg_type_code="",
        )
        for c in flats
        if c["title"] and not c["wanted"]
    ]


def read_search(page: Page, max_pages: int = MAX_PAGES) -> list[Listing]:
    """Raises on page 1. A later page that fails ends the reading and keeps what is there."""
    found: dict[str, Listing] = {}  # by id: promoted ads are on every page
    for number in range(1, max_pages + 1):
        try:
            response = page.goto(search_url(number), wait_until="domcontentloaded", timeout=30000)
            listings = read_page(page, response)
        except Exception as e:
            if number == 1:
                raise
            print(f"  page {number}: {type(e).__name__}, keeping the pages before it")
            break
        print(f"  page {number}: {len(listings)} listings")
        if not listings:
            break
        for listing in listings:
            found.setdefault(listing.id, listing)
    return list(found.values())


def read_detail(page: Page, url: str) -> str:
    """Facts and description of one ad."""
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    parts = []
    for selector in ("#viewad-details", "#viewad-description-text"):
        el = page.locator(selector).first
        if el.count():
            parts.append(el.inner_text(timeout=5000).strip())
    return "\n\n".join(p for p in parts if p)[:MAX_DETAIL_CHARS]


# ─── Checks ───────────────────────────────────────────────────────────────────

def _price_ok(price_text: str) -> bool:
    """An unknown price passes, because many ads only say VB."""
    price = parse_price(price_text)
    return price is None or price <= DEFAULT_MAX_RENT


def _district_ok(location: str) -> bool:
    """A wanted district, or only the city itself ('20095 Hamburg'). No districts set: all pass."""
    if not PREFERRED_DISTRICTS:
        return True
    place = location.lower()
    if any(d in place for d in PREFERRED_DISTRICTS):
        return True
    without_postcode = fold(re.sub(r"^\s*\d{5}\s*", "", place))
    city = split_kleinanzeigen_url(KLEINANZEIGEN_URL)
    return without_postcode in {fold(city[0]) if city else "", fold(DISTRICT_FALLBACK_CITY)} - {""}


_SWAP = re.compile(r"(?<!aus)(?<!ausge)tausch|swap", re.IGNORECASE)
_NO_SWAP = re.compile(r"\bkein(?:e|en)?\s+(?:wohnungs)?tausch", re.IGNORECASE)
_OFFER = re.compile(r"(?:nach|unter|zwischen)mieter|mitbewohner", re.IGNORECASE)
_WANTED = re.compile(
    r"^\W*(?:(?:ich|wir)\s+)?(?:suche|suchen)\b|\bsucht\b|\bgesuch\b"
    r"|(?:wohnung|zimmer|apartment|appartement|bleibe|unterkunft)\s+(?:\w+\s+)?gesucht",
    re.IGNORECASE,
)


def _type_ok(title: str) -> bool:
    """False for flat swaps and wanted ads. 'Nachmieter gesucht' is an offer."""
    if _SWAP.search(_NO_SWAP.sub("", title)):
        return False
    return bool(_OFFER.search(title)) or not _WANTED.search(title)


_MONTHS = ["januar", "februar", "märz", "april", "mai", "juni", "juli",
           "august", "september", "oktober", "november", "dezember"]
_DATE = r"(\d{1,2})\.\s*(?:(\d{1,2})\.|(" + "|".join(_MONTHS) + r"))\s*(\d{4}|\d{2})(?!\d)"
_TERM_WORDS = re.compile(
    r"\bbefristet|\bbefristung|\bmietende|\bmietzeit|\bmietdauer|\bzeitraum|\b(?:zwischen|unter)miete"
    r"|\bfrei bis|\bverfügbar bis|\bavailable until|\bende:?\s+\d",
    re.IGNORECASE,
)
_OTHER_DEADLINE = re.compile(r"besichtig|bewerb|meld|anfrag|kontakt|termin", re.IGNORECASE)
_END = re.compile(r"(?:\bbis(?:\s+(?:zum|einschließlich))?|\buntil|[-–]|\b(?:miet)?ende:?)\s*" + _DATE, re.IGNORECASE)


def _end_date_ok(detail_text: str) -> bool:
    """False if the ad says that the lease ends before STAY_UNTIL.

    Only dates in a sentence with a word such as 'befristet' count, so a last
    viewing day is not taken for the end of the lease. When unsure, it passes.
    """
    stay_until = datetime.strptime(STAY_UNTIL, "%Y-%m-%d")
    # A full stop ends a sentence, but not the one in "31. Dezember".
    for sentence in re.split(r"\n\s*\n|(?<!\d)[.!?;]\s|(?<=\d{4})\.\s", detail_text):
        if not _TERM_WORDS.search(sentence) or _OTHER_DEADLINE.search(sentence):
            continue
        for day, month, month_name, year in _END.findall(sentence):
            number = int(month) if month else _MONTHS.index(month_name.lower()) + 1
            try:
                end = datetime(int(year) + (2000 if len(year) == 2 else 0), number, int(day))
            except ValueError:
                continue
            if end < stay_until:
                return False
    return True


_SCAM = re.compile(
    r"whatsapp only|nur whatsapp|contact via whatsapp|western union|moneygram"
    r"|vorauszahlung|advance payment|upfront payment|wire transfer",
    re.IGNORECASE,
)
_NEGATED = re.compile(r"\b(?:kein\w*|ohne|niemals|nie|no|not|never|without)\s+(?:\w+\s+){0,2}$", re.IGNORECASE)


def _scam_words_ok(detail_text: str) -> bool:
    """False if the ad asks for payment in advance and the like. 'Keine Vorauszahlung' passes."""
    return all(_NEGATED.search(detail_text[:m.start()]) for m in _SCAM.finditer(detail_text))


def card_problems(listing: Listing) -> list[str]:
    """What the result list already rules out. Empty: worth a look at the detail page."""
    checks = {
        "price": _price_ok(listing.price_text),
        "district": _district_ok(listing.location),
        "wanted ad or swap": _type_ok(listing.title),
    }
    return [name for name, ok in checks.items() if not ok]


def detail_problems(detail_text: str) -> list[str]:
    checks = {"end_date": _end_date_ok(detail_text), "scam words": _scam_words_ok(detail_text)}
    return [name for name, ok in checks.items() if not ok]
