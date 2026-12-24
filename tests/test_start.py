import contextlib
import io
import os
import stat
import tempfile
import tomllib
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import start
from src import checks, setup
from src.runner import RunResult
from tests.fake_telegram import TOKEN, FakeTelegram, message
from tests.test_runner import listing


class TestParsers(unittest.TestCase):
    def test_day(self):
        for text in ("1.4.2027", "01.04.27", "2027-04-01", " 01.04.2027 "):
            self.assertEqual(checks.parse_day(text), date(2027, 4, 1), text)
        for text in ("", "31.02.2027", "April", "01.04."):
            self.assertIsNone(checks.parse_day(text), text)

    def test_rent(self):
        for text, rent in {"900": 900, "900 €": 900, "1.200 Euro": 1200, "1200,00": 1200, "1,200": 1200}.items():
            self.assertEqual(checks.parse_rent(text), rent, text)
        for text in ("", "viel", "0", "-5", "9", "99999"):
            self.assertIsNone(checks.parse_rent(text), text)


class StartCase(unittest.TestCase):
    """Answers the questions in a throwaway folder, with a made-up Telegram."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / "config.toml"
        self.env = Path(folder.name) / ".env"
        self.telegram = FakeTelegram()
        self.addCleanup(self.telegram.close)
        for patcher in (
            patch.multiple(start, CONFIG_FILE=self.config, ENV_FILE=self.env),
            patch.dict(os.environ, {"TELEGRAM_API_URL": self.telegram.url}),
            patch.object(start.time, "sleep"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def answer(self, *answers, run):
        """Calls `run` and returns what was on the screen. Every answer must be used."""
        out = io.StringIO()
        with patch("builtins.input", side_effect=lambda q: (print(q), next(left))[1]), \
             contextlib.redirect_stdout(out):
            left = iter(answers)
            run()
        self.assertEqual(list(left), [])
        return out.getvalue()


class TestSetup(StartCase):
    def test_first_setup_with_wrong_answers_in_between(self):
        self.telegram.updates = [[], [message(7, "Gruppe", "group")], [message(8, "Fremde")],
                                 [message(8, "Fremde"), message(9, "Erika")]]
        screen = self.answer(
            "Entenhausen", "köln",
            "5", "3",
            "viel", "1.200 €",
            "morgen", "01.04.2090",
            "01.03.2090", "01.06.2090",
            "vielleicht", "ja",
            "falsch", TOKEN[:-1] + "y", TOKEN,
            "n", "y",
            run=lambda: start.run_setup(everything=False),
        )
        cfg = tomllib.loads(self.config.read_text(encoding="utf-8"))
        self.assertIn("in-Koeln.73.", cfg["search"]["url"])
        self.assertEqual(
            {k: cfg["search"][k] for k in ("max_rent", "move_in_from", "move_in_to", "stay_until",
                                           "search_wg", "search_apartments")},
            {"max_rent": 1200, "move_in_from": "2090-04-01", "move_in_to": "2090-06-01",
             "stay_until": "2090-06-01", "search_wg": True, "search_apartments": True},
        )
        self.assertEqual(cfg["districts"]["preferred"], [])
        self.assertEqual((cfg["wg"]["wg_size_max"], cfg["wg"]["flatshare_types"]), (0, []))
        self.assertEqual(cfg["kleinanzeigen"],
                         {"enabled": True, "url": "https://www.kleinanzeigen.de/s-wohnung-mieten/koeln/c203l945"})

        env = setup.read_env(self.env)
        self.assertEqual((env["TELEGRAM_BOT_TOKEN"], env["TELEGRAM_CHAT_ID"]), (TOKEN, "9"))
        self.assertEqual([m["chat_id"] for m in self.telegram.sent], [9])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)

        self.assertNotIn(TOKEN, screen)
        for text in ("forbid automated access", "does not know this token", "@BotFather", "I got a message from Erika"):
            self.assertIn(text, screen)

    def test_a_room_search_does_not_ask_about_kleinanzeigen(self):
        search = []
        self.answer("Hamburg", "1", "600", "01.04.2090", "01.05.2090", run=lambda: search.append(start.ask_search()))
        self.assertFalse(search[0].kleinanzeigen)

    def test_any_other_city_works_with_pasted_addresses(self):
        search = []
        self.answer(
            "https://www.wg-gesucht.de/wg-zimmer-in-Bad-Beispiel.999.0.1.0.html", "2", "600", "01.04.2090",
            "01.05.2090", "y", "https://example.org", "https://www.kleinanzeigen.de/s-wohnung-mieten/bad-beispiel/c203l1",
            run=lambda: search.append(start.ask_search()),
        )
        self.assertEqual(search[0].city, "Bad Beispiel")
        self.assertTrue(search[0].kleinanzeigen_url.endswith("c203l1"))

    def test_a_move_in_day_in_the_past_is_refused_at_once(self):
        screen = self.answer("01.01.2020", "01.02.2020", "01.02.2090", run=start.ask_dates)
        self.assertIn("in the past", screen)

    def test_setup_again_keeps_other_settings_and_the_bot(self):
        self.env.write_text(f"WGG_EMAIL=erika@example.org\nTELEGRAM_BOT_TOKEN={TOKEN}\nTELEGRAM_CHAT_ID=9\n")
        example = (start.ROOT_DIR / "config.toml.example").read_text(encoding="utf-8")
        self.config.write_text(example.replace("max_pages = 1", "max_pages = 4"), encoding="utf-8")
        self.answer("Hamburg", "2", "800", "01.04.2090", "01.05.2090", "n", "", run=lambda: start.run_setup(True))
        cfg = tomllib.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual((cfg["search"]["max_pages"], cfg["search"]["max_rent"]), (4, 800))
        self.assertIn("winterhude", cfg["districts"]["preferred"])  # same city
        self.assertIn("WGG_EMAIL=erika@example.org", self.env.read_text())

    def test_save_env_replaces_one_line_and_keeps_the_rest(self):
        self.env.write_text("# note\nOPENAI_API_KEY=k\nTELEGRAM_CHAT_ID=1\n")
        setup.save_env({"TELEGRAM_CHAT_ID": "2", "NEW": "3"}, self.env)
        self.assertEqual(self.env.read_text(), "# note\nOPENAI_API_KEY=k\nTELEGRAM_CHAT_ID=2\nNEW=3\n")

    def test_telegram_errors_never_hold_the_token(self):
        with patch.dict(os.environ, {"TELEGRAM_API_URL": "http://127.0.0.1:9"}), \
             self.assertRaises(setup.TelegramError) as caught:
            setup.bot_name(TOKEN)
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)


class TestRunning(StartCase):
    def run_main(self, *argv, result=None):
        result = result or RunResult(
            site="WG-Gesucht", read=3, new_listings=3, matches=[listing("1", "Passt gut")],
            rejected=[(listing("2", "Zu teuer", "2.000 €"), ["price"]), (listing("3", "Teuer weit weg"), ["price", "dates"])],
        )
        runner = MagicMock()
        runner.run_wg_gesucht.return_value = result
        runner.summary = __import__("src.runner").runner.summary
        with patch.object(start, "load_runner", return_value=runner), patch.object(start, "ensure_browser"):
            return self.answer(run=lambda: start.main(list(argv))), runner

    def configured(self):
        self.config.write_text("")
        self.env.write_text(f"TELEGRAM_BOT_TOKEN={TOKEN}\nTELEGRAM_CHAT_ID=9\n")

    def test_later_runs_start_without_questions(self):
        self.configured()
        start.time.sleep.side_effect = [None, KeyboardInterrupt]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            self.run_main()
        for call in start.time.sleep.call_args_list:
            self.assertTrue(20 * 60 <= call.args[0] <= 30 * 60)

    def test_once_ends_with_an_error_code_when_a_site_is_broken(self):
        self.configured()
        for errors, code in (([], 0), (["blocked"], 1)):
            with self.assertRaises(SystemExit) as caught:
                self.run_main("--once", result=RunResult(site="WG-Gesucht", errors=errors))
            self.assertEqual(caught.exception.code, code)

    def test_preview_says_what_matches_and_why_the_rest_does_not(self):
        result = RunResult(
            site="WG-Gesucht", new_listings=3, matches=[listing("1", "Passt gut")],
            rejected=[(listing("2", "Zu teuer", "2.000 €"), ["price"]), (listing("3", "Beides"), ["price", "dates"])],
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            start.show_preview([result])
        for text in ("1 of 3 listings match", "Passt gut", "2 x rent too high", "1 x move-in day outside", "Zu teuer (2.000 €)"):
            self.assertIn(text, out.getvalue())


if __name__ == "__main__":
    unittest.main()
