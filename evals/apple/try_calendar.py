"""Adds one real reminder and one real event, waits for you to look, then removes them.

Run it from the Terminal app: uv run python -m evals.apple.try_calendar
"""
from datetime import datetime, timedelta

from evals.paths import RUNS
from kal_agent.apple.items import make_items
from kal_agent.apple.journal import undo, write_items
from kal_agent.apple.store import NAME, AppleStore, StoreError
from kal_agent.models import Resource, Schedule, Session, Step, Topic

JOURNAL = RUNS / "try-calendar.json"


def main() -> None:
    start = (datetime.now() + timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0)
    items = make_items(
        [Topic("t1", "Test from Kal Dekhte Hain", "Other study", "", [])],
        [Step("t1", "Check that this shows up.", 1, [Resource("Example", "https://example.com/", "Only a test.")])],
        Schedule([Session("t1", start, start + timedelta(hours=1))], []))
    print(f"This adds one event and one reminder for tomorrow evening to {NAME}, then removes them.")
    input("Press Return to go ahead, or Control-C to stop. ")
    try:
        try:
            print(f"Added {len(write_items(items, {item.key for item in items}, AppleStore(), JOURNAL))} items.")
            input("Look in Calendar and Reminders, then press Return to remove them. ")
        finally:
            print(f"Removed {undo(AppleStore(), JOURNAL)} items. The empty {NAME} calendar and list stay.")
    except StoreError as error:
        print(f"Problem: {error}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
