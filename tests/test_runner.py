import contextlib
import io
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import main
from scripts import heartbeat, kleinanzeigen_scan
from src import health, kleinanzeigen, pipeline, runner, seen, stats
from src.browser import SiteError
from src.listing import Listing


def listing(id="1", title="Nice flat", price="750 €", **kw) -> Listing:
    values = dict(
        id=id, title=title, price_text=price, location="Hamburg | Winterhude", date_text="", date_start="",
        date_end="", last_online="", url=f"https://www.wg-gesucht.de/{id}.html", wg_type_code="",
    )
    return Listing(**{**values, **kw})


class RunnerCase(unittest.TestCase):
    """Runs a whole check with a made-up site and a made-up Telegram."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"  # does not exist yet, as in a fresh clone
        self.send = MagicMock(return_value=True)
        self.crawl = MagicMock(return_value=[])
        for target, name, value in (
            (seen, "SEEN_IDS_FILE", self.data / "seen_ids.json"),
            (runner, "SEEN_KLEINANZEIGEN_FILE", self.data / "seen_kleinanzeigen.json"),
            (stats, "STATS_FILE", self.data / "stats.json"),
            (health, "HEALTH_FILE", self.data / "health.json"),
            (runner, "send", self.send),
            (pipeline, "send", self.send),
            (runner, "crawl", self.crawl),
            (runner, "settings_problems", lambda: []),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        out = contextlib.redirect_stdout(io.StringIO())
        out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)


class TestWgGesucht(RunnerCase):
    def test_match_is_sent_once_and_recorded(self):
        self.crawl.return_value = [listing("1"), listing("1"), listing("2", price="9.000 €")]
        result = runner.run_wg_gesucht()
        self.assertEqual((result.read, result.new_listings, len(result.matches), result.errors), (3, 2, 1, []))
        self.assertEqual([(l.id, why) for l, why in result.rejected], [("2", ["price"])])
        runner.run_wg_gesucht()
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual([r["matches"] for r in stats.load_since()], [1, 0])

    def test_match_survives_a_telegram_outage(self):
        self.crawl.return_value = [listing("1"), listing("2", price="9.000 €")]
        self.send.return_value = False
        self.assertIn("not delivered", runner.run_wg_gesucht().errors[0])
        self.assertEqual(seen.load_seen(), {"2"})  # the rejected one is saved at once
        self.send.return_value = True
        self.assertEqual(runner.run_wg_gesucht().delivered, 1)
        self.assertEqual(seen.load_seen(), {"1", "2"})

    def test_match_survives_a_crash_before_sending(self):
        self.crawl.return_value = [listing("1")]
        with patch.object(pipeline, "format_listing", side_effect=RuntimeError("boom")):
            self.assertIn("boom", runner.run_wg_gesucht().errors[0])
        self.assertEqual(seen.load_seen(), set())

    def test_broken_detail_pages_still_send_the_basic_alert(self):
        self.crawl.return_value = [listing("1")]
        with patch.object(pipeline, "AI_ENABLED", True), patch.object(pipeline, "analyze", return_value=None), \
             patch.object(pipeline, "scrape_details", side_effect=RuntimeError("no browser")):
            self.assertEqual(runner.run_wg_gesucht().delivered, 1)

    def test_a_block_is_an_error_told_once_and_not_retried_at_once(self):
        self.crawl.side_effect = SiteError("the site shows a captcha or block page")
        for _ in range(3):
            self.assertIn("captcha", runner.run_wg_gesucht().errors[0])
        self.assertEqual(self.crawl.call_count, 3)
        self.assertEqual(self.send.call_count, 1)
        self.assertTrue(all(r["errors"] for r in stats.load_since()))
        self.crawl.side_effect = None
        self.assertEqual(runner.run_wg_gesucht().errors, [])
        self.assertIn("works again", self.send.call_args.args[0])
        self.assertEqual(self.send.call_count, 2)

    def test_a_failed_login_stops_the_run_and_pauses_the_next_tries(self):
        with patch.object(runner, "ensure_session", side_effect=SiteError("WG-Gesucht login failed: x")) as login:
            for _ in range(3):
                self.assertIn("login failed", runner.run_wg_gesucht().errors[0])
        self.assertEqual(login.call_count, 1)
        self.assertEqual(self.send.call_count, 1)
        self.crawl.assert_not_called()

    def test_zero_results_are_no_error(self):
        self.assertEqual(runner.run_wg_gesucht().errors, [])
        self.send.assert_not_called()


class TestKleinanzeigen(RunnerCase):
    def setUp(self):
        super().setUp()

        @contextmanager
        def fake_pages():
            yield MagicMock(), MagicMock()

        self.search = MagicMock()
        self.detail = MagicMock(return_value="")
        patcher = patch.multiple(
            kleinanzeigen, open_pages=fake_pages, read_search=self.search, read_detail=self.detail,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def saved(self):
        return seen.load_seen(self.data / "seen_kleinanzeigen.json")

    def test_first_run_without_a_data_folder(self):
        self.search.return_value = [listing("1"), listing("2", title="Tausche Wohnung")]
        self.assertEqual(runner.run_kleinanzeigen().delivered, 1)
        self.assertEqual(self.saved(), {"1", "2"})
        self.assertEqual(runner.run_kleinanzeigen().new_listings, 0)
        self.assertEqual([r["site"] for r in stats.load_since()], ["Kleinanzeigen"] * 2)

    def test_match_survives_a_telegram_outage(self):
        self.search.return_value = [listing("1")]
        self.send.return_value = False
        runner.run_kleinanzeigen()
        self.assertEqual(self.saved(), set())

    def test_detail_page_can_reject(self):
        self.search.return_value = [listing("1")]
        self.detail.return_value = "Zahlung per Western Union"
        self.assertEqual(runner.run_kleinanzeigen().rejected[0][1], ["scam words"])

    def test_ai_limits_are_unchanged(self):
        for scam, match, sent in ((3, 4, 1), (4, 9, 0), (1, 3, 0)):
            self.search.return_value = [listing(f"{scam}{match}")]
            with patch.object(runner, "AI_ENABLED", True), patch.object(
                runner.ai, "analyze", return_value={"scam_score": scam, "recommendation_score": match}
            ):
                self.assertEqual(runner.run_kleinanzeigen().delivered, sent, (scam, match))

    def test_a_block_is_told_once(self):
        self.search.side_effect = SiteError("blocked")
        for _ in range(3):
            self.assertEqual(runner.run_kleinanzeigen().errors, ["blocked"])
        self.assertEqual(self.send.call_count, 1)


class TestSettings(unittest.TestCase):
    def test_dates_in_the_past_are_refused_without_opening_the_site(self):
        with patch.multiple(runner, MOVE_IN_FROM="2020-01-01", MOVE_IN_TO="2020-02-01", STAY_UNTIL="2020-03-01"):
            self.assertIn("in the past", runner.settings_problems()[0])
            with patch.object(runner, "crawl") as crawl, patch.object(runner, "send", return_value=True), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertIn("in the past", runner.run_wg_gesucht().errors[0])
            crawl.assert_not_called()

    def test_a_date_without_quotes_or_in_german_gets_a_hint(self):
        with patch.object(runner, "MOVE_IN_TO", "01.09.2027"):
            self.assertIn("2027-03-01", runner.settings_problems()[0])


class TestEntryPoints(unittest.TestCase):
    def test_main_ends_with_an_error_code_when_the_run_failed(self):
        env = {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "y"}
        for errors, code in ((["blocked"], 1), ([], None)):
            result = runner.RunResult(site="WG-Gesucht", errors=errors)
            with patch.dict(os.environ, env), patch.object(main, "run_wg_gesucht", return_value=result), \
                 contextlib.redirect_stdout(io.StringIO()):
                if code:
                    with self.assertRaises(SystemExit) as caught:
                        main.main()
                    self.assertEqual(caught.exception.code, code)
                else:
                    main.main()

    def test_main_refuses_the_placeholders_of_the_readme(self):
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "...", "TELEGRAM_CHAT_ID": "..."}), \
             contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            main.main()

    def test_kleinanzeigen_runs_only_when_switched_on(self):
        for enabled in (True, False):
            with patch.object(kleinanzeigen_scan, "KLEINANZEIGEN_ENABLED", enabled), \
                 patch.object(kleinanzeigen_scan, "run_kleinanzeigen", return_value=runner.RunResult()) as run, \
                 contextlib.redirect_stdout(io.StringIO()):
                kleinanzeigen_scan.main()
            self.assertEqual(run.called, enabled)


class TestHeartbeat(unittest.TestCase):
    def run_of(self, site="WG-Gesucht", errors=(), matches=0):
        return {"site": site, "scraped": 5, "new": 1, "matches": matches, "relogged": False,
                "errors": list(errors), "ai_calls": 0}

    def test_shows_both_sites_and_escapes_errors(self):
        text = heartbeat.build_report([self.run_of(errors=['<div id="x">']), self.run_of("Kleinanzeigen")])
        self.assertIn("WG-Gesucht", text)
        self.assertIn("Kleinanzeigen", text)
        self.assertNotIn("<div", text)
        self.assertNotIn("too strict", text)

    def test_filters_are_only_blamed_when_all_runs_worked(self):
        self.assertIn("too strict", heartbeat.build_report([self.run_of()]))
        self.assertNotIn("too strict", heartbeat.build_report([self.run_of(matches=1)]))

    def test_records_from_before_this_version_still_count(self):
        old = self.run_of()
        del old["site"]
        self.assertIn("WG-Gesucht", heartbeat.build_report([old]))

    def test_no_runs(self):
        self.assertIn("No runs", heartbeat.build_report([]))


if __name__ == "__main__":
    unittest.main()
