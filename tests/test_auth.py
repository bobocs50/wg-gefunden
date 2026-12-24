import contextlib
import io
import os
import stat
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import login as login_script
from src import auth, health
from src.browser import SiteError, login_configured
from tests.browser_case import BrowserCase

LOGIN = {"WGG_EMAIL": "erika@example.org", "WGG_PASSWORD": "invented-secret"}

# The site's login window of December 2026, cut down: e-mail first, then the password.
WINDOW = """
<a href="#" data-auth_trigger_source="desktop_nav_login"
   onclick="document.getElementById('pre_session_form').hidden = false">Mein Konto</a>
<form id="pre_session_form" hidden onsubmit="this.hidden = true;
      document.getElementById('login_form').hidden = false; return false">
  <input id="pre_session_email"><button>Weiter</button><button type="button">Weiter mit Google</button>
</form>
<form id="login_form" hidden onsubmit="document.title = pre_session_email.value + '|' + login_password.value; return false">
  <input id="login_password" type="password" %s><button type="submit">Einloggen</button>
</form>
"""


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class TestLoginWindow(BrowserCase):
    def setUp(self):
        real_open = self.open

        def open_without_waiting(html):
            page = real_open(html)
            page.wait_for_timeout = lambda ms: None
            click = page.click
            page.click = lambda selector, timeout: click(selector, timeout=1)
            return page

        self.open = open_without_waiting

    def test_two_steps(self):
        page = self.open(WINDOW % "")
        auth._submit_login(page, "erika@example.org", "invented-secret")
        self.assertEqual(page.title(), "erika@example.org|invented-secret")

    def test_password_never_reaches_the_log_or_the_error(self):
        page = self.open(WINDOW % "disabled")
        fill = page.fill
        page.fill = lambda selector, value, **kw: fill(selector, value, timeout=300)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SiteError) as caught:
            auth._submit_login(page, "erika@example.org", "invented-secret")
        self.assertNotIn("invented-secret", out.getvalue() + str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)

    def test_logged_in_needs_a_sign_that_only_users_see(self):
        for html, expected in {
            "<script>var user_id = '4711';</script>": True,
            "<script>var user_id = '';</script>": False,
            "<h1>Captcha</h1>": False,
        }.items():
            self.assertEqual(auth._logged_in(self.open(html)), expected, html)


class TestEnsureSession(unittest.TestCase):
    def test_without_a_login_nothing_is_opened(self):
        for value in ("", "..."):
            with patch.dict(os.environ, {"WGG_EMAIL": value, "WGG_PASSWORD": value}), \
                 patch.object(auth, "_do_login") as do_login, quiet():
                self.assertFalse(login_configured())
                self.assertFalse(auth.ensure_session())
            do_login.assert_not_called()

    def test_saved_session_is_private(self):
        page, context = MagicMock(), MagicMock()
        context.storage_state.return_value = {"cookies": []}

        @contextmanager
        def fake_page(headless):
            yield page, context

        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "data" / "session.json"
            with patch.dict(os.environ, LOGIN), patch.object(auth, "SESSION_FILE", session), \
                 patch.object(auth, "fresh_page", fake_page), patch.object(auth, "_open_home"), \
                 patch.object(auth, "_submit_login"), quiet():
                with patch.object(auth, "_logged_in", return_value=False), self.assertRaises(SiteError):
                    auth.ensure_session()
                self.assertFalse(session.exists())
                with patch.object(auth, "_logged_in", return_value=True):
                    self.assertTrue(auth.ensure_session())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(session.stat().st_mode), 0o600)


class TestLoginScript(unittest.TestCase):
    def test_a_failed_login_does_not_say_done(self):
        out = io.StringIO()
        with patch.dict(os.environ, LOGIN), contextlib.redirect_stdout(out), \
             patch.object(login_script, "ensure_session", side_effect=SiteError("refused")), \
             self.assertRaises(SystemExit) as caught:
            login_script.main()
        self.assertEqual(caught.exception.code, "refused")
        self.assertNotIn("Done", out.getvalue())


class TestHealth(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(health, "HEALTH_FILE", Path(folder.name) / "health.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_message_when_it_breaks_and_one_when_it_works(self):
        send = MagicMock(return_value=True)
        for error in (None, "blocked <b>", "blocked", "blocked", None, None):
            health.report("WG-Gesucht", error, send)
        self.assertEqual(send.call_count, 2)
        self.assertIn("blocked &lt;b&gt;", send.call_args_list[0].args[0])
        self.assertIn("works again", send.call_args_list[1].args[0])

    def test_an_undelivered_message_is_tried_again(self):
        send = MagicMock(side_effect=[False, True])
        for _ in range(3):
            health.report("WG-Gesucht", "blocked", send)
        self.assertEqual(send.call_count, 2)

    def test_login_pause(self):
        self.assertFalse(health.login_paused())
        health.pause_login()
        self.assertTrue(health.login_paused())
        health.allow_login()
        self.assertFalse(health.login_paused())


if __name__ == "__main__":
    unittest.main()
