"""Decides what is sent, and saves an id only when nothing can be lost any more.

A rejected listing is saved at once. A match is saved after Telegram took it, so
an outage or a crash means a second try on the next run, not a lost flat.
"""
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from src.ai import analyze
from src.config import AI_ENABLED, MAX_AI_CALLS_PER_RUN
from src.filters import run_checks
from src.listing import Listing
from src.scraper import scrape_details
from src.telegram import format_listing, format_listing_with_ai, send


@dataclass
class ProcessResult:
    new_listings: int = 0
    matches: list[Listing] = field(default_factory=list)
    rejected: list[tuple[Listing, list[str]]] = field(default_factory=list)  # with the reasons
    delivered: int = 0
    ai_calls: int = 0


def unseen(listings: Iterable[Listing], seen: set[str]) -> list[Listing]:
    """New listings, each id once."""
    return list({l.id: l for l in listings if l.id not in seen}.values())


def deliver(listing: Listing, message: str, result: ProcessResult, save: Callable[[Iterable[str]], None]) -> None:
    if send(message):
        save([listing.id])
        result.delivered += 1
    else:
        print(f"  not delivered, will be tried again: {listing.title}")


def process(
    listings: list[Listing], seen: set[str], save: Callable[[Iterable[str]], None], result: ProcessResult
) -> None:
    """Filter, analyse, and notify for a batch of crawled listings.

    Fills `result` as it goes, so a crash halfway still leaves true numbers.
    """
    new = unseen(listings, seen)
    result.new_listings = len(new)

    for listing in new:
        checks = run_checks(listing)
        print(f"\n  {listing.title}")
        for name, value, ok in checks:
            print(f"    {'✓' if ok else '✗'} {name:<10} {value}")

        failed = [name for name, _, ok in checks if not ok]
        if failed:
            result.rejected.append((listing, failed))
        else:
            result.matches.append(listing)
            print("    → MATCH")

    save([listing.id for listing, _ in result.rejected])
    print(f"\n{len(result.matches)} new matches out of {len(listings)} listings")

    ai_matches = result.matches[:MAX_AI_CALLS_PER_RUN] if AI_ENABLED else []
    # Without AI first: these need no waiting.
    for match in result.matches[len(ai_matches):]:
        deliver(match, format_listing(match), result, save)

    if ai_matches:
        print("\nScraping detail pages...")
        try:
            details = scrape_details([m.url for m in ai_matches])
        except Exception as e:
            print(f"  detail pages failed: {type(e).__name__}")
            details = {}

        print("Running AI analysis...")
        with ThreadPoolExecutor(max_workers=MAX_AI_CALLS_PER_RUN) as ex:
            futures = [(m, ex.submit(analyze, m, details.get(m.url, ""))) for m in ai_matches]
            for match, fut in futures:
                analysis = fut.result()
                result.ai_calls += 1
                if analysis:
                    print(
                        f"  {match.title}: match={analysis['recommendation_score']}/10"
                        f"  scam={analysis['scam_score']}/10  {analysis.get('scam_reason', '')}"
                    )
                message = format_listing_with_ai(match, analysis) if analysis else format_listing(match)
                deliver(match, message, result, save)
