"""Base class for tests that open a page in a real headless browser."""
import unittest
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

SAMPLES = Path(__file__).resolve().parent / "samples"


class BrowserCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.addClassCleanup(cls._playwright.stop)
        try:
            cls.browser = cls._playwright.chromium.launch()
        except Error as e:
            raise unittest.SkipTest("needs: python3 -m playwright install chromium") from e
        cls.addClassCleanup(cls.browser.close)

    def open(self, html: str):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_content(html)
        return page

    def open_sample(self, name: str):
        return self.open((SAMPLES / name).read_text(encoding="utf-8"))
