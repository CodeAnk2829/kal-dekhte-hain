"""Turns study hours into dated sessions. Plain arithmetic, no model involved.

Times are the Mac's local time. The user's existing calendar is not read, so a
session can land on top of something else.
"""
from datetime import date, datetime, timedelta

from ..models import Prefs, Schedule, Session, Step

SHORTEST, LONGEST = 15, 480  # minutes in one session
LONGEST_PLAN = timedelta(days=2 * 366)


def build_schedule(steps: list[Step], prefs: Prefs, now: datetime) -> Schedule:
    """At most one session a day. Raises ValueError if the settings can't work.

    A topic that can't be finished by the deadline is left out, and so are all
    topics after it, because later topics may depend on earlier ones.
    """
    check_prefs(prefs)
    weekly_limit = round(prefs.hours_per_week * 60)
    studied: dict[date, int] = {}  # minutes in each week, by its Monday
    sessions: list[Session] = []
    day = prefs.start

    for position, step in enumerate(steps):
        remaining = round(step.hours * 60)
        planned: list[Session] = []
        while remaining > 0 and day <= prefs.deadline:
            start = datetime.combine(day, prefs.start_time)
            monday = day - timedelta(days=day.weekday())
            room = min(prefs.session_minutes, weekly_limit - studied.get(monday, 0))
            if day.weekday() in prefs.days and start >= now and room >= SHORTEST:
                length = max(SHORTEST, min(room, remaining))
                planned.append(Session(step.topic_id, start, start + timedelta(minutes=length)))
                studied[monday] = studied.get(monday, 0) + length
                remaining -= length
            day += timedelta(days=1)
        if remaining > 0:
            return Schedule(sessions, [later.topic_id for later in steps[position:]])
        sessions += planned
    return Schedule(sessions, [])


def check_prefs(prefs: Prefs) -> None:
    """Raises ValueError, with a message for the user, if the settings can't work."""
    if not prefs.days or not prefs.days <= set(range(7)):
        raise ValueError("Pick at least one study day.")
    if not SHORTEST <= prefs.session_minutes <= LONGEST:
        raise ValueError(f"A session must be {SHORTEST} to {LONGEST} minutes long.")
    if not SHORTEST / 60 <= prefs.hours_per_week <= 7 * 24:
        raise ValueError("Hours a week must be between 0.25 and 168.")
    if prefs.deadline < prefs.start:
        raise ValueError("The deadline is before the start date.")
    if prefs.deadline - prefs.start > LONGEST_PLAN:
        raise ValueError("The deadline must be within two years of the start date.")
