import unittest
from unittest.mock import MagicMock, patch

from src import cities, kleinanzeigen as ka
from src.browser import SiteError
from tests.browser_case import BrowserCase

OLD_LAYOUT = """
<article class="aditem" data-adid="77" data-href="/s-anzeige/alt/77-203-1">
  <div class="aditem-main--top--left"> 12345 Musterstadt </div>
  <div class="aditem-main--top--right">Heute, 10:00</div>
  <h2 class="text-module-begin"><a class="ellipsis" href="#">Alte Karte</a></h2>
  <p class="aditem-main--middle--price-shipping--price">700 €</p>
</article>"""


class TestReadPage(BrowserCase):
    def test_reads_todays_layout_and_drops_wanted_ads_and_other_things(self):
        listings = ka.read_page(self.open_sample("kleinanzeigen.html"))
        self.assertEqual([l.id for l in listings], ["2000001", "2000003"])
        first = listings[0]
        self.assertEqual(first.title, "Helle Wohnung <50 m² & Balkon")
        self.assertEqual(first.price_text, "750 €")
        self.assertEqual(first.location, "12345 Musterstadt Nordviertel")
        self.assertEqual(first.url, "https://www.kleinanzeigen.de/s-anzeige/helle-wohnung/2000001-203-9999")
        self.assertEqual(listings[1].price_text, "1.050 € VB")

    def test_still_reads_the_old_layout(self):
        [listing] = ka.read_page(self.open(OLD_LAYOUT))
        self.assertEqual(
            (listing.title, listing.price_text, listing.location, listing.date_text),
            ("Alte Karte", "700 €", "12345 Musterstadt", "Heute, 10:00"),
        )

    def test_no_results_is_no_error_even_with_an_advert_below(self):
        html = "<h1>Mietwohnungen<span>Es wurden keine Mietwohnungen in Musterstadt gefunden,</span></h1>"
        self.assertEqual(ka.read_page(self.open(html + OLD_LAYOUT)), [])

    def test_empty_block_and_unreadable_pages_are_errors(self):
        for html, status, message in (
            ("<h1>Mietwohnungen</h1>", 200, "layout"),
            ("<h1>Bitte Captcha lösen</h1>", 200, "captcha"),
            ("<p>IP-Bereich gesperrt</p>", 403, "403"),
            ('<article data-adid="1" data-href="/s-anzeige/x/1-203-1">Neu</article>', 200, "none could be read"),
        ):
            with self.subTest(message), self.assertRaisesRegex(SiteError, message):
                ka.read_page(self.open(html), MagicMock(status=status))


class TestSearch(unittest.TestCase):
    def test_city_comes_from_the_configured_address(self):
        with patch.object(ka, "DEFAULT_MAX_RENT", 900):
            url = ka.search_url(2, "https://www.kleinanzeigen.de/s-wohnung-mieten/koeln/c203l945")
        self.assertEqual(
            url,
            "https://www.kleinanzeigen.de/s-wohnung-mieten/koeln/sortierung:neuste/"
            "anzeige:angebote/preis::900/seite:2/c203l945",
        )

    def test_without_a_city_the_message_says_what_to_do(self):
        with self.assertRaisesRegex(SiteError, "config.toml"):
            ka.search_url(1, "")

    def test_page_2_fails_page_1_is_kept_and_no_id_comes_twice(self):
        a, b = MagicMock(id="1"), MagicMock(id="2")
        with patch.object(ka, "read_page", side_effect=[[a], [a, b], TimeoutError()]):
            self.assertEqual(ka.read_search(MagicMock(), 3), [a, b])
        with patch.object(ka, "read_page", side_effect=TimeoutError()), self.assertRaises(TimeoutError):
            ka.read_search(MagicMock(), 2)


class TestCities(unittest.TestCase):
    def test_find_city_however_it_is_written(self):
        for text, name in {"münchen ": "München", "Muenchen": "München", "frankfurt": "Frankfurt am Main"}.items():
            self.assertEqual(cities.find_city(text).name, name)
        self.assertIsNone(cities.find_city("Entenhausen"))

    def test_every_city_has_addresses_that_can_be_read_back(self):
        for name in cities.names():
            city = cities.find_city(name)
            self.assertEqual(cities.kleinanzeigen_url("", city.wg_url), city.kleinanzeigen_url)
            self.assertTrue(cities.split_kleinanzeigen_url(city.kleinanzeigen_url))

    def test_unknown_city_or_other_address(self):
        self.assertEqual(cities.kleinanzeigen_url("", "https://www.wg-gesucht.de/wg-zimmer-in-Entenhausen.9.0.1.0.html"), "")
        self.assertIsNone(cities.city_of_wg_url("https://example.org/wg-zimmer-in-Hamburg.55.0.1.0.html"))


class TestChecks(unittest.TestCase):
    def test_price(self):
        with patch.object(ka, "DEFAULT_MAX_RENT", 1000):
            for text, ok in {"750,00 €": True, "1.000 € VB": True, "1.001 €": False, "VB": True, "": True}.items():
                self.assertEqual(ka._price_ok(text), ok, text)

    def test_district(self):
        with patch.multiple(
            ka, PREFERRED_DISTRICTS=["nord"], DISTRICT_FALLBACK_CITY="",
            KLEINANZEIGEN_URL="https://www.kleinanzeigen.de/s-wohnung-mieten/muenchen/c203l6411",
        ):
            for place, ok in {
                "80331 München": True, "80331 München Nord": True, "80331 München Süd": False, "20095 Hamburg": False,
            }.items():
                self.assertEqual(ka._district_ok(place), ok, place)
            with patch.object(ka, "PREFERRED_DISTRICTS", []):
                self.assertTrue(ka._district_ok("80331 München Süd"))

    def test_offers_pass_wanted_ads_and_swaps_do_not(self):
        for title, ok in {
            "Nachmieter für 2-Zimmer-Wohnung gesucht": True,
            "Suche Nachmieter für 2-Zimmer-Wohnung": True,
            "2-Zimmer-Wohnung, kein Tausch": True,
            "Schöne Wohnung für Austauschstudenten": True,
            "Schöne 2-Zimmer-Wohnung": True,
            "Suche 2-Zimmer-Wohnung in Hamburg": False,
            "Wir suchen ein Zimmer": False,
            "Ruhiger Mieter sucht 2-Zimmer-Wohnung": False,
            "Wohnung dringend gesucht": False,
            "Gesuch: Mietwohnung": False,
            "Tausche 2 Zimmer gegen 3 Zimmer": False,
            "[TAUSCHWOHNUNG] 2 Zimmer": False,
            "Wohnungsswap - 3 Zimmer": False,
        }.items():
            self.assertEqual(ka._type_ok(title), ok, title)

    def test_end_date_counts_only_as_the_end_of_the_lease(self):
        with patch.object(ka, "STAY_UNTIL", "2027-03-01"):
            for text, ok in {
                "Besichtigung bis 30.11.2026 möglich. Unbefristet.": True,
                "Bewerbung bis 30.11.2026": True,
                "Befristet. Bitte melden bis 30.11.2026.": True,
                "Befristet zu vermieten, Besichtigung bis 30.11.2026": True,
                "Befristet ab 01.02.2027": True,
                "Befristet bis zum 30.06.2027": True,
                "Zwischenmiete vom 01.01.2027 bis 31.03.2027.": True,
                "Unbefristet, Renovierung bis 31.12.2026": True,
                "Befristet bis zum 31.12.2026": False,
                "Befristet bis 31.12.26": False,
                "Befristet bis 31. Dezember 2026": False,
                "Der Vertrag ist bis zum 31.12.2026 befristet.": False,
                "Zeitraum 01.10.2026 - 31.12.2026": False,
                "Mietende: 31.12.2026": False,
                "frei bis 31.12.2026": False,
                "": True,
            }.items():
                self.assertEqual(ka._end_date_ok(text), ok, text)

    def test_scam_words(self):
        for text, ok in {
            "Keine Vorauszahlung nötig, Besichtigung vor Ort": True,
            "ohne jede Vorauszahlung": True,
            "Bitte Vorauszahlung leisten": False,
            "Keine Besichtigung, Vorauszahlung nötig": False,
            "Keine Vorauszahlung. Zahlung per Western Union": False,
        }.items():
            self.assertEqual(ka._scam_words_ok(text), ok, text)


if __name__ == "__main__":
    unittest.main()
