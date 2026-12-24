"""Start here: python start.py

The first start asks a few questions. After that it checks for new listings every
20 to 30 minutes until you press Ctrl+C.

  python start.py           set up if needed, then keep checking
  python start.py --setup   answer the questions again
  python start.py --once    check one time and stop
"""
import sys

if sys.version_info < (3, 11):
    sys.exit("This needs Python 3.11 or newer. You have " + sys.version.split()[0] + ". Get it at https://www.python.org")

import argparse
import contextlib
import random
import subprocess
import time
import tomllib
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    from dotenv import load_dotenv

    from src import checks, cities, setup
except ModuleNotFoundError as e:
    sys.exit(f"A package is missing ({e.name}). Install all with:\n  {sys.executable} -m pip install -r requirements.txt")

ROOT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = ROOT_DIR / "config.toml"
ENV_FILE = ROOT_DIR / ".env"

KLEINANZEIGEN_TERMS = (
    "Kleinanzeigen's terms forbid automated access without the site's consent.\n"
    "If you switch it on, that is your own decision, and the site may block you."
)

REASONS = {
    "price": "rent too high or not given",
    "district": "other district",
    "dates": "move-in day outside your dates",
    "end_date": "lease ends too early",
    "online": "landlord not online lately",
    "wg_size": "flat share too big",
    "wg_type": "other kind of flat share",
}


# ─── Asking ───────────────────────────────────────────────────────────────────

def ask(question: str, check):
    """Ask until `check` accepts. It returns (value, "") or (None, what is wrong)."""
    while True:
        value, problem = check(input(f"\n{question}\n> ").strip())
        if not problem:
            return value
        print(f"  {problem}")


def ask_yes_no(question: str, default: bool) -> bool:
    def check(text: str):
        answer = {"": default, "y": True, "yes": True, "j": True, "ja": True, "n": False, "no": False, "nein": False}
        value = answer.get(text.lower())
        return value, "" if value is not None else "Please answer y or n."
    return ask(f"{question} [{'Y/n' if default else 'y/N'}]", check)


def ask_city() -> tuple[str, str, str]:
    """Returns the name and the search addresses on WG-Gesucht and Kleinanzeigen ("" if unknown)."""
    def check(text: str):
        if city := cities.find_city(text):
            return (city.name, city.wg_url, city.kleinanzeigen_url), ""
        if name := cities.city_of_wg_url(text):
            return (name.replace("-", " "), text, cities.kleinanzeigen_url("", text)), ""
        if not text:
            return None, "Please type a city."
        return None, (
            "I do not know the address of that search. Open www.wg-gesucht.de, search in your city,\n"
            "  and paste the address of the result page here."
        )
    return ask(f"Which city? I know {', '.join(cities.names())}.\nFor any other city, paste the address of a WG-Gesucht search.", check)


def ask_kind() -> tuple[bool, bool]:
    kinds = {"1": (True, False), "2": (False, True), "3": (True, True)}
    return ask(
        "What are you looking for?\n  1  a room in a shared flat (WG)\n  2  a flat of your own\n  3  both",
        lambda text: (kinds.get(text), "" if text in kinds else "Please type 1, 2 or 3."),
    )


def ask_rent() -> int:
    def check(text: str):
        rent = checks.parse_rent(text)
        return rent, "" if rent else "Please type an amount in euros, for example 900."
    return ask("What is the highest rent per month, in euros?", check)


def ask_dates() -> tuple[date, date]:
    def check_first(text: str):
        day = checks.parse_day(text)
        return day, "" if day else "Please type a day like 01.04.2027."

    def check_last(text: str):
        day, problem = check_first(text)
        if not problem:
            problem = " ".join(checks.date_problems(first, day, day))
        return day, problem

    first = ask("From which day could you move in? For example 01.04.2027", check_first)
    return first, ask("And by which day at the latest?", check_last)


def ask_kleinanzeigen(url: str) -> tuple[bool, str]:
    if not ask_yes_no(f"Search Kleinanzeigen too?\n{KLEINANZEIGEN_TERMS}", default=False):
        return False, url
    if not url:
        def check(text: str):
            ok = cities.split_kleinanzeigen_url(text)
            return text, "" if ok else "That is not the address of a flat search in one city."
        url = ask("Open www.kleinanzeigen.de, search flats to rent (Mietwohnungen) in your city,\n"
                  "and paste the address of the result page here.", check)
    return True, url


def ask_search() -> setup.Search:
    city, wg_url, ka_url = ask_city()
    rooms, flats = ask_kind()
    rent = ask_rent()
    first, last = ask_dates()
    # The Kleinanzeigen reader only knows flats, so for a room the question makes no sense.
    use_ka, ka_url = ask_kleinanzeigen(ka_url) if flats else (False, ka_url)
    return setup.Search(city, wg_url, rooms, flats, rent, first, last, use_ka, ka_url)


def ask_telegram() -> tuple[str, int]:
    """Returns token and chat id. The token is never printed."""
    def check(text: str):
        if not checks.looks_like_token(text):
            return None, "A token looks like 123456789:ABC... with about 45 characters. Please copy all of it."
        try:
            return (text, setup.bot_name(text)), ""
        except setup.TelegramError as e:
            return None, str(e)

    token, name = ask(
        "Matches arrive in Telegram, from a bot of your own. To create it:\n"
        "  1. In Telegram, open the chat with @BotFather (https://t.me/BotFather)\n"
        "  2. Send /newbot and answer the two questions (any name; the second one must end in 'bot')\n"
        "  3. BotFather answers with a token. Paste it here.", check)

    print(f"\nThe token works. Now open https://t.me/{name} and press Start, or send any message.\nWaiting for it...")
    refused = set()
    while True:
        try:
            chat = setup.newest_chat(token)
            if not chat or chat.id in refused:
                time.sleep(1)
                continue
            if not ask_yes_no(f"I got a message from {chat.name}. Is that you?", default=True):
                refused.add(chat.id)
                print("Then please send the bot a message yourself. Waiting...")
                continue
            setup.send_test_message(token, chat.id)
            print("I sent you a test message.")
            return token, chat.id
        except setup.TelegramError as e:
            print(f"  {e} Trying again in 5 seconds...")
            time.sleep(5)


def telegram_ready() -> bool:
    env = setup.read_env(ENV_FILE)
    return all(env.get(name, "").strip(" .") for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))


def run_setup(everything: bool) -> None:
    """Ask for what is missing, or for everything."""
    if everything or not CONFIG_FILE.exists():
        setup.save_search(ask_search(), CONFIG_FILE)
        print("\nSaved in config.toml.")
    if not telegram_ready() or (everything and not ask_yes_no("Keep the Telegram bot you have now?", default=True)):
        token, chat_id = ask_telegram()
        setup.save_env({"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": str(chat_id)}, ENV_FILE)
        print("Saved in .env. Keep that file to yourself.")


# ─── Running ──────────────────────────────────────────────────────────────────

def ensure_browser() -> None:
    from src.browser import browser_problem

    problem = browser_problem()
    if problem == "missing":
        print("\nInstalling the browser that reads the pages (once, about 300 MB)...")
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=False)
        problem = browser_problem()
    if problem:
        hint = f"\nOn Linux this often helps: sudo {sys.executable} -m playwright install-deps chromium"
        sys.exit(f"The browser does not start:\n{problem[:600]}" + (hint if sys.platform == "linux" else ""))


def load_runner():
    """Import the bot. Only now, because it reads config.toml and .env while loading."""
    load_dotenv(ENV_FILE, override=True)
    try:
        from src import runner
    except (tomllib.TOMLDecodeError, KeyError, TypeError, AttributeError) as e:
        sys.exit(f"config.toml has a mistake: {type(e).__name__} {e}\nCompare it with config.toml.example, "
                 "or delete it and start again to answer the questions.")
    if problems := runner.settings_problems():
        sys.exit("\n".join(problems) + "\nTo change them: python start.py --setup")
    return runner


def check_sites(runner) -> list:
    """Check every chosen site once. Details go to a log file, one line per site to the screen."""
    from src.config import DATA_DIR, KLEINANZEIGEN_ENABLED, SEARCH_APARTMENTS

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [runner.run_wg_gesucht]
    if KLEINANZEIGEN_ENABLED and SEARCH_APARTMENTS:
        jobs.append(runner.run_kleinanzeigen)
    results = []
    with open(DATA_DIR / "last_check.log", "w", encoding="utf-8") as log:
        for job in jobs:
            with contextlib.redirect_stdout(log):
                result = job()
            results.append(result)
            print(f"{datetime.now():%H:%M}  {runner.summary(result)}", flush=True)
    return results


def show_preview(results: list) -> None:
    """What matches now, and why the others do not."""
    for result in results:
        if result.errors and not result.new_listings:
            continue
        print(f"\n{result.site}: {len(result.matches)} of {result.new_listings} listings match.")
        for listing in result.matches:
            print(f"  ✓ {listing.price_text:>8}  {listing.title[:60]}\n              {listing.url}")
        reasons = Counter(reason for _, why in result.rejected for reason in why)
        if reasons:
            print("  Why the others do not match (one listing can have several reasons):")
            for reason, count in reasons.most_common():
                example = next(listing for listing, why in result.rejected if reason in why)
                print(f"  ✗ {count:>3} x {REASONS.get(reason, reason)}, for example: {example.title[:45]} ({example.price_text or 'no price'})")


def keep_checking(runner) -> None:
    while True:
        pause = random.uniform(20, 30) * 60  # not on the minute, to be gentle with the sites
        print(f"       next check at about {datetime.now() + timedelta(seconds=pause):%H:%M}", flush=True)
        time.sleep(pause)
        try:
            check_sites(runner)
        except Exception as e:  # e.g. a full disk; the next check may work again
            print(f"{datetime.now():%H:%M}  problem: {type(e).__name__}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Finds rooms and flats and sends new matches to Telegram.")
    parser.add_argument("--setup", action="store_true", help="answer the questions again")
    parser.add_argument("--once", action="store_true", help="check one time and stop")
    options = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # an old Windows console cannot show every character

    first_time = options.setup or not CONFIG_FILE.exists() or not telegram_ready()
    had_search = CONFIG_FILE.exists()
    if first_time:
        print("Let's set up your search. It takes about five minutes.")
        run_setup(everything=options.setup)

    runner = load_runner()
    ensure_browser()
    if options.setup and had_search and ask_yes_no(
        "Look at listings again that the old settings rejected? You may get some matches a second time.", default=True
    ):
        from src.seen import SEEN_KLEINANZEIGEN_FILE, save_seen
        save_seen(set())
        save_seen(set(), SEEN_KLEINANZEIGEN_FILE)

    print("\nLooking for listings. New matches go to Telegram." + ("" if options.once else " Stop with Ctrl+C."))
    results = check_sites(runner)
    if first_time:
        show_preview(results)
        print("\nMore settings, such as districts, are in config.toml.")
    if options.once:
        sys.exit(1 if any(r.errors for r in results) else 0)
    keep_checking(runner)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Start again any time with: python start.py")
    except EOFError:
        sys.exit("\nThe setup needs a terminal to ask its questions. Run it there once: python start.py")
