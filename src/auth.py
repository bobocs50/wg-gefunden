"""WG-Gesucht login. Optional: without WGG_EMAIL and WGG_PASSWORD the bot reads the public search."""
import json
import os
import re

from playwright.sync_api import Page

from src.browser import SiteError, authenticated_page, fresh_page, login_configured, raise_if_blocked
from src.config import SESSION_FILE
from src.files import write_private

WGG_HOME = "https://www.wg-gesucht.de"


def _logged_in(page: Page) -> bool:
    """True only for something a logged-out or block page never has: the page knows a user id."""
    return bool(re.search(r"\buser_id\s*=\s*['\"]?[1-9]\d*", page.content()))


def _open_home(page: Page) -> None:
    response = page.goto(WGG_HOME, wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    if not page.locator("a[href*='wg-zimmer']").count():
        raise_if_blocked(page, response)


def _session_valid() -> bool:
    """Check whether the saved session is still authenticated."""
    with authenticated_page(headless=True) as page:
        _open_home(page)
        return _logged_in(page)


def _submit_login(page: Page, email: str, password: str) -> None:
    """The login window asks in two steps: e-mail, 'Weiter', then the password."""
    try:
        page.click("a.cmptxt_btn_yes", timeout=4000)  # cookie banner, covers the page
        page.wait_for_timeout(1000)
    except Exception:
        pass

    step = "the login window did not open"
    try:
        page.locator("a[data-auth_trigger_source='desktop_nav_login'], a:has-text('Mein Konto')").first.click(timeout=10000)
        page.wait_for_selector("#pre_session_email", state="visible", timeout=10000)
        step = "the e-mail address was not accepted"
        page.fill("#pre_session_email", email)
        page.locator("#pre_session_form button:has-text('Weiter')").first.click(timeout=10000)
        page.wait_for_selector("#login_password", state="visible", timeout=10000)
        step = "the password could not be entered"
        page.fill("#login_password", password, timeout=10000)
        page.locator("#login_form button[type='submit']").click(timeout=10000)
        page.wait_for_timeout(4000)
    except Exception:
        # Never print the browser's error: it can contain the text being typed.
        # `from None` also keeps it out of a traceback.
        raise SiteError(f"WG-Gesucht login failed: {step}") from None
    if page.locator("#login_two_factor_authentication_form").is_visible():
        raise SiteError("WG-Gesucht login failed: the site asks for a confirmation code, which the bot cannot enter")


def _do_login() -> None:
    """Log in and save the session. Raises SiteError on failure."""
    print("Logging in to WG-Gesucht...")
    with fresh_page(headless=True) as (page, context):
        _open_home(page)
        _submit_login(page, os.environ["WGG_EMAIL"], os.environ["WGG_PASSWORD"])
        _open_home(page)
        if not _logged_in(page):
            raise SiteError("WG-Gesucht login failed: wrong e-mail or password?")
        write_private(SESSION_FILE, json.dumps(context.storage_state()))
        print(f"Session saved: {SESSION_FILE}")


def ensure_session() -> bool:
    """Make sure the bot can read the search. Raises SiteError if a configured login fails.

    Returns True when a fresh login was needed. Without a login in .env there is nothing to do.
    """
    if not login_configured():
        print("No WG-Gesucht login in .env: reading the public search.")
        return False
    if SESSION_FILE.exists() and _session_valid():
        print("Session valid.")
        return False
    print("Session missing or expired, logging in again...")
    _do_login()
    return True
