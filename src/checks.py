"""Checks on what the user typed. No input, no output, so any front end can use them."""
import re
from datetime import date


def date_problems(move_in_from: date, move_in_to: date, stay_until: date, today: date | None = None) -> list[str]:
    today = today or date.today()
    problems = []
    if move_in_from > move_in_to:
        problems.append("Move-in from must be ≤ move-in to.")
    if move_in_to > stay_until:
        problems.append("Move-in to must be ≤ stay until.")
    if move_in_to < today:
        problems.append(f"Move-in to ({move_in_to:%d.%m.%Y}) is in the past, so nothing can match. Choose new dates.")
    return problems


def parse_day(text: str) -> date | None:
    """'1.4.2027', '01.04.27' or '2027-04-01' → date, None if it is no real day."""
    text = text.strip()
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})", text)
    try:
        if match:
            day, month, year = (int(part) for part in match.groups())
            return date(year + 2000 if year < 100 else year, month, day)
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_rent(text: str) -> int | None:
    """'900', '900 €' or '1.200 Euro' → whole euros, None if it is no sensible rent."""
    match = re.fullmatch(r"\s*(\d{1,2}[.,]?\d{3}|\d{2,4})(?:[.,]00?)?\s*(?:€|eur|euro)?\s*", text, re.IGNORECASE)
    rent = int(re.sub(r"\D", "", match.group(1))) if match else 0
    return rent if 50 <= rent <= 20000 else None


def looks_like_token(text: str) -> bool:
    return bool(re.fullmatch(r"\d{5,}:[\w-]{30,}", text.strip()))
