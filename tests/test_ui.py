import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.config import ROOT_DIR


class TestSettingsPage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / "config.toml"
        example = (ROOT_DIR / "config.toml.example").read_text(encoding="utf-8")
        # The example dates get old one day, this test must not.
        for old, new in (("2027-04-01", "2090-04-01"), ("2027-06-01", "2090-06-01"), ("2027-10-01", "2090-10-01")):
            example = example.replace(old, new)
        self.config.write_text(example, encoding="utf-8")
        patcher = patch.dict(os.environ, {"WG_CONFIG_FILE": str(self.config)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def open(self) -> AppTest:
        page = AppTest.from_file(str(ROOT_DIR / "scripts" / "ui.py"), default_timeout=20).run()
        self.assertFalse(page.exception)
        return page

    def saved(self) -> dict:
        return tomllib.loads(self.config.read_text(encoding="utf-8"))

    @staticmethod
    def rent(page):
        return next(n for n in page.number_input if n.label.startswith("Max rent"))

    def test_first_edit_after_a_save_is_kept(self):
        page = self.open()
        for rent in (900, 800, 700):
            self.rent(page).set_value(rent).run()
            page.button[0].click().run()
            self.assertEqual(self.rent(page).value, rent)
            self.assertEqual(self.saved()["search"]["max_rent"], rent)

    def test_a_new_visit_shows_the_file_as_it_is_now(self):
        self.open()
        text = self.config.read_text(encoding="utf-8").replace("max_rent = 1000", "max_rent = 777")
        self.config.write_text(text, encoding="utf-8")
        self.assertEqual(self.rent(self.open()).value, 777)

    def test_saving_keeps_sections_the_page_does_not_know(self):
        self.open().button[0].click().run()
        self.assertIn("kleinanzeigen", self.saved())


class TestStreamlitSettings(unittest.TestCase):
    def test_only_this_computer_can_open_the_page(self):
        settings = tomllib.loads((ROOT_DIR / ".streamlit" / "config.toml").read_text())
        self.assertEqual(settings["server"]["address"], "127.0.0.1")
        self.assertFalse(settings["browser"]["gatherUsageStats"])


if __name__ == "__main__":
    unittest.main()
