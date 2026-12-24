"""One check of one site: read, filter, send, save, record.

Used by main.py, scripts/kleinanzeigen_scan.py and start.py. Nothing in here asks
the user anything.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from src import ai, health, kleinanzeigen
from src.auth import ensure_session
from src.browser import SiteError
from src.checks import date_problems
from src.config import (
    AI_ENABLED,
    CRAWL_MAX_PAGES,
    HEADLESS,
    MAX_AI_CALLS_PER_RUN,
    MOVE_IN_FROM,
    MOVE_IN_TO,
    STAY_UNTIL,
)
from src.crawler import crawl
from src.listing import Listing
from src.pipeline import ProcessResult, deliver, process, unseen
from src.seen import SEEN_KLEINANZEIGEN_FILE, add_seen, load_seen
from src.stats import record_run
from src.telegram import format_listing, format_listing_with_ai, send

WG_GESUCHT = "WG-Gesucht"
KLEINANZEIGEN = "Kleinanzeigen"


@dataclass
class RunResult(ProcessResult):
    """What one check found, plus what went wrong."""
    site: str = ""
    read: int = 0
    relogged: bool = False
    errors: list[str] = field(default_factory=list)


def settings_problems() -> list[str]:
    """Settings with which no listing can ever match."""
    try:
        dates = [date.fromisoformat(d) for d in (MOVE_IN_FROM, MOVE_IN_TO, STAY_UNTIL)]
    except (TypeError, ValueError):
        return ['The dates in config.toml must look like "2027-03-01", with quotes.']
    return date_problems(*dates)


def _check(site: str, work: Callable[[RunResult], None]) -> RunResult:
    """Run `work`. A failure becomes one error, one message and a record, never a silent zero."""
    result = RunResult(site=site)
    broken = None
    try:
        problems = settings_problems()
        if problems:
            raise SiteError(" ".join(problems))
        work(result)
    except SiteError as e:
        broken = str(e)
    except Exception as e:
        first_line = (str(e).strip().splitlines() or [""])[0]
        broken = f"{type(e).__name__}: {first_line[:200]}"
    if broken:
        print(f"ERROR {site}: {broken}")
        result.errors.append(broken)
    lost = len(result.matches) - result.delivered
    if lost > 0 and not broken:
        result.errors.append(f"{lost} matches not delivered by Telegram, next run tries again")

    record_run(
        site=site,
        listings_scraped=result.read,
        new_listings=result.new_listings,
        matches=len(result.matches),
        relogged=result.relogged,
        errors=result.errors,
        ai_calls=result.ai_calls,
    )
    health.report(site, broken, send)
    return result


def _login() -> bool:
    """The optional login. After a failure it pauses for hours, so the account is not locked."""
    if health.login_paused():
        raise SiteError("WG-Gesucht login failed; next try after a pause, or now with: python scripts/login.py")
    try:
        relogged = ensure_session()
    except SiteError:
        health.pause_login()
        raise
    health.allow_login()
    return relogged


def run_wg_gesucht() -> RunResult:
    def work(result: RunResult) -> None:
        result.relogged = _login()
        listings = crawl(max_pages=CRAWL_MAX_PAGES, headless=HEADLESS)
        result.read = len(listings)
        process(listings, load_seen(), add_seen, result)

    return _check(WG_GESUCHT, work)


def run_kleinanzeigen() -> RunResult:
    def save(ids) -> None:
        add_seen(ids, SEEN_KLEINANZEIGEN_FILE)

    def reject(result: RunResult, listing: Listing, reasons: list[str]) -> None:
        print(f"  ✗ {', '.join(reasons):<12} {listing.title[:60]}")
        result.rejected.append((listing, reasons))
        save([listing.id])

    def work(result: RunResult) -> None:
        with kleinanzeigen.open_pages() as (search_page, detail_page):
            listings = kleinanzeigen.read_search(search_page)
            result.read = len(listings)
            new = unseen(listings, load_seen(SEEN_KLEINANZEIGEN_FILE))
            result.new_listings = len(new)

            for listing in new:
                if reasons := kleinanzeigen.card_problems(listing):
                    reject(result, listing, reasons)
                    continue
                try:
                    detail = kleinanzeigen.read_detail(detail_page, listing.url)
                except Exception as e:
                    print(f"  detail page failed: {type(e).__name__}")
                    detail = ""
                if reasons := kleinanzeigen.detail_problems(detail):
                    reject(result, listing, reasons)
                    continue

                analysis = None
                if AI_ENABLED and result.ai_calls < MAX_AI_CALLS_PER_RUN:
                    analysis = ai.analyze(listing, detail)
                    result.ai_calls += 1
                if analysis and (analysis["scam_score"] > 3 or analysis["recommendation_score"] < 4):
                    reject(result, listing, ["AI score"])
                    continue

                print(f"  → MATCH      {listing.title[:60]}")
                result.matches.append(listing)
                message = format_listing_with_ai(listing, analysis) if analysis else format_listing(listing)
                deliver(listing, message, result, save)

    return _check(KLEINANZEIGEN, work)


def summary(result: RunResult) -> str:
    """One line for the screen."""
    if result.errors:
        return f"{result.site}: problem: {result.errors[0]}"
    found = f"{len(result.matches)} new match{'' if len(result.matches) == 1 else 'es'}"
    return f"{result.site}: {result.read} listings read, {result.new_listings} new, {found}"
