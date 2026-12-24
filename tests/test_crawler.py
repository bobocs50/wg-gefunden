import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from src import crawler
from src.browser import SiteError
from src.listing import Listing
from tests.browser_case import BrowserCase

URL = "https://www.wg-gesucht.de/1-zimmer-wohnungen-und-wohnungen-in-Hamburg.55.1+2.1.0.html"

OLD_LAYOUT = """
<div id="liste-details-ad-77">
  <h3 class="truncate_title"><a href="/wohnungen-in-Musterstadt.77.html">Alte Karte</a></h3>
  <div class="col-xs-11"><span>2-Zimmer-Wohnung | Musterstadt Nord | Beispielweg</span></div>
  <div class="col-xs-3"><b>700 €</b></div>
  <div class="col-xs-5 text-center">bis 31.03.2027</div>
  <div class="col-sm-12 flex_space_between"><span style="color: green">Online: 01.12.2026</span></div>
  <span data-filter-value="12"></span>
</div>"""


class TestReadPage(BrowserCase):
    def test_reads_every_field_of_todays_layout_and_drops_the_partner_advert(self):
        listings = crawler._read_page(self.open_sample("wg_gesucht.html"))
        self.assertEqual([l.id for l in listings], ["1000001", "1000002", "1000004", "1000005"])
        self.assertEqual(listings[0], Listing(
            id="1000001",
            title="Helle Wohnung <50 m² & Balkon",
            price_text="750 €",
            location="2-Zimmer-Wohnung | Musterstadt Nordviertel | Beispielweg 1",
            date_text="01.03.2027 - 30.09.2027",
            date_start="01.03.2027",
            date_end="30.09.2027",
            last_online=datetime.now().strftime("%d.%m.%Y") if datetime.now().hour else listings[0].last_online,
            url="https://www.wg-gesucht.de/wohnungen-in-Musterstadt-Nordviertel.1000001.html",
            wg_type_code="",
        ))
        self.assertEqual(listings[1].location, "1-Zimmer-Wohnung | Musterstadt | Beispielallee")
        self.assertEqual((listings[1].date_start, listings[1].date_end), ("15.03.2027", ""))
        self.assertEqual(listings[1].last_online, "03.12.2026")

    def test_pinned_card_gets_its_real_address(self):
        listings = crawler._read_page(self.open_sample("wg_gesucht.html"))
        self.assertEqual(listings[2].url, "https://www.wg-gesucht.de/wohnungen-in-Musterstadt-Ostviertel.1000004.html")

    def test_flat_share_size_is_read_from_the_card(self):
        self.assertTrue(crawler._read_page(self.open_sample("wg_gesucht.html"))[3].location.startswith("3er WG |"))

    def test_still_reads_the_old_layout(self):
        [listing] = crawler._read_page(self.open(OLD_LAYOUT))
        self.assertEqual((listing.title, listing.price_text, listing.wg_type_code), ("Alte Karte", "700 €", "12"))
        self.assertEqual((listing.date_start, listing.date_end), ("", "31.03.2027"))
        self.assertEqual(listing.last_online, "01.12.2026")

    def test_a_search_without_results_is_no_error(self):
        page = self.open('<div id="main_column"><h2>0 Angebote in allen Kategorien in Musterstadt</h2></div>')
        self.assertEqual(crawler._read_page(page), [])

    def test_no_cards_and_no_zero_is_an_error(self):
        with self.assertRaisesRegex(SiteError, "layout"):
            crawler._read_page(self.open('<div id="main_column"><h2>12 Angebote</h2></div>'))

    def test_captcha_page_is_an_error(self):
        with self.assertRaisesRegex(SiteError, "captcha"):
            crawler._read_page(self.open("<h1>Bitte löse das Captcha</h1>"))

    def test_http_error_is_an_error(self):
        with self.assertRaisesRegex(SiteError, "403"):
            crawler._read_page(self.open(""), MagicMock(status=403))

    def test_cards_that_cannot_be_read_are_an_error(self):
        with self.assertRaisesRegex(SiteError, "none could be read"):
            crawler._read_page(self.open('<a id="liste-details-ad-1" href="/x.1.html">Neu</a>'))


class TestAddresses(unittest.TestCase):
    def test_pages_are_numbered_0_1_2(self):
        self.assertEqual(
            [crawler._paginated_url(URL + "?rMax=9", i) for i in range(3)],
            [URL + "?rMax=9", URL.replace(".0.html", ".1.html?rMax=9"), URL.replace(".0.html", ".2.html?rMax=9")],
        )

    def test_filters_go_into_the_address(self):
        with patch.multiple(
            crawler, DEFAULT_MAX_RENT=700, SEARCH_CATEGORY_INDICES=[0, 1], SEARCH_WG=True, WG_SIZE_MAX=3,
            WG_FLATSHARE_TYPES=["2", "12"], FURNISHED_ONLY=True, PETS_ALLOWED=False,
            MOVE_IN_FROM="2027-02-01", MOVE_IN_TO="2027-04-01",
        ):
            query = parse_qs(urlparse(crawler._filtered_url(URL)).query)
        self.assertEqual(query["categories[]"], ["0", "1"])
        for name, value in {
            "city_id": "55", "rMax": "700", "dFr": "1801436400", "dTo": "1806530400",
            "fur": "1", "wgMxT": "2", "wgArt": "2,12",
        }.items():
            self.assertEqual(query[name], [value], name)
        self.assertNotIn("pet", query)

    def test_online_text(self):
        days_ago = lambda n: (datetime.now() - timedelta(days=n)).strftime("%d.%m.%Y")
        self.assertEqual(crawler._online_date("3 Tage"), days_ago(3))
        self.assertEqual(crawler._online_date("Online: 03.12.2026"), "03.12.2026")
        self.assertEqual(crawler._online_date("gerade eben"), "")


class TestCrawl(unittest.TestCase):
    def _crawl(self, pages):
        page = MagicMock(url=URL)

        @contextmanager
        def fake_page(headless=True):
            yield page

        with patch.object(crawler, "authenticated_page", fake_page), \
             patch.object(crawler, "_read_page", side_effect=pages):
            return crawler.crawl(max_pages=len(pages)), page

    def test_an_ad_on_two_pages_is_returned_once(self):
        a, b = MagicMock(id="1"), MagicMock(id="2")
        listings, page = self._crawl([[a], [a, b]])
        self.assertEqual(listings, [a, b])
        self.assertIn(".1.html", page.goto.call_args.args[0])

    def test_stops_when_the_site_repeats_its_last_page(self):
        a = MagicMock(id="1")
        _, page = self._crawl([[a], [a], [a]])
        self.assertEqual(page.goto.call_count, 2)

    def test_error_on_page_1_is_raised_and_on_page_2_keeps_page_1(self):
        a = MagicMock(id="1")
        self.assertEqual(self._crawl([[a], SiteError("x")])[0], [a])
        with self.assertRaises(SiteError):
            self._crawl([SiteError("x")])


if __name__ == "__main__":
    unittest.main()
