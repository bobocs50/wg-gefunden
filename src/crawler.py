"""Reads the WG-Gesucht result pages."""
import re
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urlencode, parse_qs, urlunparse

from playwright.sync_api import Page

from src.browser import SiteError, authenticated_page, raise_if_blocked
from src.config import (
    BASE_URL,
    SEARCH_URL,
    MOVE_IN_FROM,
    MOVE_IN_TO,
    DEFAULT_MAX_RENT,
    SEARCH_CATEGORY_INDICES,
    SEARCH_WG,
    WG_SIZE_MAX,
    WG_FLATSHARE_TYPES,
    FURNISHED_ONLY,
    PETS_ALLOWED,
    CRAWL_MAX_PAGES,
    HEADLESS,
)
from src.listing import Listing

_CARDS = "[id^='liste-details-ad-']"

# Reads all cards in one go. First the layout of December 2026 (the card is a
# link), then the older one (a <div> with the link inside).
_READ_CARDS = r"""
cards => cards.map(card => {
  const text = el => {
    if (!el) return "";
    const copy = el.cloneNode(true);
    copy.querySelectorAll(".material-symbols-outlined, .sr-only").forEach(icon => icon.remove());
    return copy.textContent.replace(/\s+/g, " ").trim();
  };
  const find = selector => card.querySelector(selector);
  const partner = card.hasAttribute("data-campaign_partner");

  if (find(".card-offer-title-text")) {
    let kind = "", place = [], street = "";
    const details = find("[id$='-details'] > span");
    for (const node of details ? details.childNodes : []) {
      const icon = node.querySelector?.(".material-symbols-outlined")?.textContent.trim();
      const value = node.nodeType === Node.TEXT_NODE
        ? node.textContent.replace(/\s+/g, " ").trim() : text(node);
      if (!value) continue;
      if (icon === "location_on") street = value;
      else if (icon === "map" || !icon) place.push(value);
      else kind = value;
    }
    return {
      card_id: card.id, partner,
      title: text(find(".card-offer-title-text")),
      // A pinned advert has a search address in href and the real one here.
      href: card.getAttribute("data-new_tab_url") || card.getAttribute("href") || "",
      price: text(find("[id$='-price'] .card-main-text")),
      location: [kind, place.join(" "), street].filter(Boolean).join(" | "),
      dates: text(find("[id$='-dates']")),
      online: text(find(".card-offer-online-status")),
      wg_type: "",
    };
  }
  const link = find("h2.truncate_title a, h3.truncate_title a");
  return {
    card_id: card.id, partner,
    title: text(link),
    href: link?.getAttribute("href") || "",
    price: text(find(".col-xs-3 b")),
    location: text(find(".col-xs-11 span")),
    dates: text(find(".col-xs-5.text-center")),
    online: text(find(".col-sm-12.flex_space_between span[style*='color']")),
    wg_type: find("[data-filter-value]")?.getAttribute("data-filter-value") || "",
  };
})
"""


def _iso_to_unix(iso_date: str) -> int:
    """YYYY-MM-DD → Unix timestamp at midnight Germany local time (CET/CEST)."""
    dt = datetime.strptime(iso_date, "%Y-%m-%d")
    offset = 2 if 3 < dt.month < 10 else 1  # CEST Apr–Sep, CET Oct–Mar
    return int(dt.replace(tzinfo=timezone(timedelta(hours=offset))).timestamp())


def _paginated_url(base_url: str, page_index: int) -> str:
    """The site counts its pages 0, 1, 2 in the last number before .html."""
    return re.sub(r"\.\d+\.html", f".{page_index}.html", base_url)


def _filtered_url(search_url: str) -> str:
    """Put rent, dates and room filters into the search address.

    These are the fields of the site's own filter form, so no clicking is needed.
    """
    parsed = urlparse(_paginated_url(search_url, 0))
    params = parse_qs(parsed.query, keep_blank_values=True)
    params.update({
        "offer_filter": ["1"],
        "sort_order": ["0"],
        "noDeact": ["1"],
        "categories[]": [str(i) for i in SEARCH_CATEGORY_INDICES],
        "rMax": [str(DEFAULT_MAX_RENT)],
        "dFr": [str(_iso_to_unix(MOVE_IN_FROM))],
        "dTo": [str(_iso_to_unix(MOVE_IN_TO))],
    })
    city = re.search(r"\.(\d+)\.[\d+]+\.\d\.\d+\.html", parsed.path)
    if city:
        params["city_id"] = [city.group(1)]
    if FURNISHED_ONLY:
        params["fur"] = ["1"]
    if PETS_ALLOWED:
        params["pet"] = ["1"]
    if SEARCH_WG and WG_SIZE_MAX > 1:
        params["wgMxT"] = [str(min(WG_SIZE_MAX - 1, 8))]  # flatmates, so a 3er WG is 2
    if SEARCH_WG and WG_FLATSHARE_TYPES:
        params["wgArt"] = [",".join(WG_FLATSHARE_TYPES)]
    return urlunparse(parsed._replace(query=urlencode(params, doseq=True)))


def _online_date(text: str) -> str:
    """'39 Min.', '2 Std.', '3 Tage' or '03.12.2026' → 'DD.MM.YYYY', '' if unknown."""
    if date := re.search(r"\d{2}\.\d{2}\.\d{4}", text):
        return date.group()
    ago = re.search(r"(\d+)\s*(Min|Std|Stunde|Tag|Woche)", text)
    if not ago:
        return ""
    unit = {"Min": "minutes", "Std": "hours", "Stunde": "hours", "Tag": "days", "Woche": "weeks"}
    return (datetime.now() - timedelta(**{unit[ago.group(2)]: int(ago.group(1))})).strftime("%d.%m.%Y")


def _to_listing(card: dict) -> Listing | None:
    """Returns None for adverts of partner sites and for cards without a title or link."""
    id_match = re.search(r"\d+$", card["card_id"])
    url = BASE_URL + card["href"] if card["href"].startswith("/") else card["href"]
    if card["partner"] or not id_match or not card["title"] or "wg-gesucht.de" not in url:
        return None

    dates = re.findall(r"\d{2}\.\d{2}\.\d{4}", card["dates"])
    if card["dates"].lower().startswith("bis"):
        dates.insert(0, "")
    return Listing(
        id=id_match.group(),
        title=card["title"],
        price_text=card["price"],
        location=card["location"],
        date_text=card["dates"],
        date_start=dates[0] if dates else "",
        date_end=dates[1] if len(dates) > 1 else "",
        last_online=_online_date(card["online"]),
        url=url,
        wg_type_code=card["wg_type"],
    )


def _read_page(page: Page, response=None) -> list[Listing]:
    """All listings on the open result page.

    Returns [] only when the site itself says there are none, or when all cards
    are partner adverts. Raises SiteError for a block page or an unknown layout.
    """
    cards = page.locator(_CARDS).evaluate_all(_READ_CARDS)
    if not cards:
        raise_if_blocked(page, response)
        headline = page.locator("#main_column h2")
        if headline.count() and re.match(r"\s*0\s", headline.first.inner_text()):
            return []
        raise SiteError("no listings found on the page, its layout has probably changed")

    listings = [listing for card in cards if (listing := _to_listing(card))]
    own = [card for card in cards if not card["partner"]]
    if own and not any(l.price_text and l.location for l in listings):
        raise SiteError(f"{len(own)} listings on the page, but none could be read; its layout has probably changed")
    return listings


def crawl(max_pages: int = CRAWL_MAX_PAGES, headless: bool = HEADLESS) -> list[Listing]:
    found: dict[str, Listing] = {}  # by id: an ad can slide to page 2 while we read

    with authenticated_page(headless=headless) as page:
        url = _filtered_url(SEARCH_URL)
        for i in range(max_pages):
            response = page.goto(url if i == 0 else _paginated_url(url, i), wait_until="domcontentloaded")
            if i == 0:
                url = page.url  # the site redirects to the address of the chosen category
                print(f"Filters applied — {url}")
            try:
                listings = _read_page(page, response)
            except SiteError as e:
                if i == 0:
                    raise
                print(f"  page {i + 1}: {e}")  # after the last page; keep what we have
                break
            print(f"  page {i + 1}: {len(listings)} listings")
            if all(listing.id in found for listing in listings):
                break  # past the last page the site shows the last one again
            for listing in listings:
                found.setdefault(listing.id, listing)

    return list(found.values())
