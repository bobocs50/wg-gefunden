"""Checks on what the user typed. No input, no output, so any front end can use them."""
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
