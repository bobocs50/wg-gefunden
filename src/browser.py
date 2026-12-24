import os
import re
from contextlib import contextmanager
from typing import Generator

from playwright.sync_api import sync_playwright, BrowserContext, Page, Response

from src.config import SESSION_FILE

_LAUNCH_ARGS = ["--no-sandbox", "--disable-setuid-sandbox"]


def browser_problem() -> str:
    """'' when the browser starts, 'missing' when it is not installed, else what went wrong."""
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True, args=_LAUNCH_ARGS).close()
        return ""
    except Exception as e:
        return "missing" if "Executable doesn't exist" in str(e) else str(e)


class SiteError(Exception):
    """A site did not show what the bot needs: blocked, login refused or new layout.

    The text is written for the user and goes into the Telegram message.
    """


_BLOCK_WORDS = re.compile(
    r"captcha|just a moment|access denied|zugriff (?:wurde )?verweigert|are you (?:a )?human"
    r"|kein roboter|not a robot|ungewöhnliche aktivität|unusual traffic|ip-(?:bereich|adresse).{0,40}gesperrt",
    re.IGNORECASE,
)


def raise_if_blocked(page: Page, response: Response | None) -> None:
    """Raise SiteError when the site answered with an error, captcha or block page.

    Call it only on a page without listings: normal pages can hold these words too.
    """
    status = response.status if response else 200
    if status >= 400:
        raise SiteError(f"the site refused the page (HTTP {status}), probably a block")
    visible = page.title() + "\n" + page.locator("body").inner_text()[:5000]
    if _BLOCK_WORDS.search(visible) or page.locator("iframe[src*='captcha']:visible").count():
        raise SiteError("the site shows a captcha or block page")


def login_configured() -> bool:
    """True when .env holds a WG-Gesucht login. The "..." of the README is no login."""
    return all(os.getenv(name, "").strip(" .") for name in ("WGG_EMAIL", "WGG_PASSWORD"))


@contextmanager
def authenticated_page(headless: bool = True) -> Generator[Page, None, None]:
    """Yields a Page: logged in with the saved session if a login is configured, else logged out."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, args=_LAUNCH_ARGS)
        try:
            if login_configured() and SESSION_FILE.exists():
                context = browser.new_context(storage_state=str(SESSION_FILE))
            else:
                context = browser.new_context()
            page = context.new_page()
            page.set_viewport_size({"width": 1280, "height": 900})
            yield page
        finally:
            browser.close()


@contextmanager
def fresh_page(headless: bool = True) -> Generator[tuple[Page, BrowserContext], None, None]:
    """Context manager that yields (Page, BrowserContext) with no session loaded.

    The BrowserContext is exposed so callers can persist the session after login
    via context.storage_state().
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, args=_LAUNCH_ARGS)
        try:
            context = browser.new_context()
            page = context.new_page()
            page.set_viewport_size({"width": 1280, "height": 900})
            yield page, context
        finally:
            browser.close()
