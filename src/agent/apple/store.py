"""The only code that writes to macOS Reminders and Calendar.

It uses one list and one calendar, both named "Study Roadmap".
"""
import threading
from collections.abc import Iterable

import EventKit
from Foundation import NSDate, NSDateComponents

from ..models import Item

NAME = "Study Roadmap"
ANSWER_TIME = 120  # seconds to answer the macOS permission question


class StoreError(Exception):
    """Reminders or Calendar did not do what was asked."""


class AccessNotGranted(StoreError):
    pass


class AppleStore:
    """macOS Reminders and Calendar. Asks for access only when it is first needed."""

    def __init__(self, kit=EventKit):
        self._kit = kit
        self._store = kit.EKEventStore.alloc().init()
        self._lists = {}

    def prepare(self, kinds: Iterable[str]) -> None:
        """Gets access to every kind before making anything."""
        kinds = sorted(kinds)
        for kind in kinds:
            self._need_access(kind)
        for kind in kinds:
            self._lists[kind] = self._find_list(kind) or self._make_list(kind)

    def create(self, item: Item) -> str:
        start = NSDate.dateWithTimeIntervalSince1970_(item.start.timestamp())
        if item.kind == "event":
            new = self._kit.EKEvent.eventWithEventStore_(self._store)
            new.setStartDate_(start)
            new.setEndDate_(NSDate.dateWithTimeIntervalSince1970_(item.end.timestamp()))
        else:
            new = self._kit.EKReminder.reminderWithEventStore_(self._store)
            new.setDueDateComponents_(_components(item.start))
            new.addAlarm_(self._kit.EKAlarm.alarmWithAbsoluteDate_(start))
        new.setTitle_(item.title)
        new.setNotes_(item.notes)
        new.setCalendar_(self._lists[item.kind])
        if item.kind == "event":
            saved = self._store.saveEvent_span_commit_error_(new, self._kit.EKSpanThisEvent, True, None)
        else:
            saved = self._store.saveReminder_commit_error_(new, True, None)
        _check(saved, f"{item.title} couldn't be added.")
        # The first ID can change when iCloud syncs. The second one stays.
        return f"{new.calendarItemIdentifier()}|{new.calendarItemExternalIdentifier() or ''}"

    def delete(self, kind: str, item_id: str) -> bool:
        """False if it is gone, or was moved out of the Study Roadmap."""
        self._need_access(kind)
        first, _, second = item_id.partition("|")
        found = self._store.calendarItemWithIdentifier_(first)
        if found is None and second:
            matches = self._store.calendarItemsWithExternalIdentifier_(second) or []
            found = matches[0] if len(matches) == 1 else None
        if found is None or found.calendar() is None or found.calendar().title() != NAME:
            return False
        if kind == "event":
            removed = self._store.removeEvent_span_commit_error_(found, self._kit.EKSpanThisEvent, True, None)
        else:
            removed = self._store.removeReminder_commit_error_(found, True, None)
        _check(removed, "An item couldn't be removed.")
        return True

    def _entity(self, kind: str) -> int:
        return self._kit.EKEntityTypeEvent if kind == "event" else self._kit.EKEntityTypeReminder

    def _need_access(self, kind: str) -> None:
        status = self._kit.EKEventStore.authorizationStatusForEntityType_(self._entity(kind))
        if status == self._kit.EKAuthorizationStatusFullAccess:
            return
        answered, answer = threading.Event(), []

        def done(granted, error):
            answer.append(bool(granted))
            answered.set()

        if status == self._kit.EKAuthorizationStatusNotDetermined:
            if kind == "event":
                self._store.requestFullAccessToEventsWithCompletion_(done)
            else:
                self._store.requestFullAccessToRemindersWithCompletion_(done)
            answered.wait(ANSWER_TIME)
        if answer != [True]:
            app = "Calendars" if kind == "event" else "Reminders"
            raise AccessNotGranted(f"There is no access to {app}. Turn on full access for Terminal in "
                                   f"System Settings > Privacy & Security > {app}, then try again.")

    def _find_list(self, kind: str):
        return next((found for found in self._store.calendarsForEntityType_(self._entity(kind)) or []
                     if found.title() == NAME and found.allowsContentModifications()), None)

    def _make_list(self, kind: str):
        usual = (self._store.defaultCalendarForNewEvents() if kind == "event"
                 else self._store.defaultCalendarForNewReminders())
        source = usual.source() if usual else next(
            (s for s in self._store.sources() if s.sourceType() == self._kit.EKSourceTypeLocal), None)
        if source is None:
            raise StoreError(f"No account was found to hold the {NAME} {'calendar' if kind == 'event' else 'list'}.")
        new = self._kit.EKCalendar.calendarForEntityType_eventStore_(self._entity(kind), self._store)
        new.setTitle_(NAME)
        new.setSource_(source)
        _check(self._store.saveCalendar_commit_error_(new, True, None), f"{NAME} couldn't be created.")
        return new


def _check(outcome: tuple, message: str) -> None:
    ok, _ = outcome
    if not ok:
        raise StoreError(message)


def _components(when) -> NSDateComponents:
    parts = NSDateComponents.alloc().init()
    parts.setYear_(when.year)
    parts.setMonth_(when.month)
    parts.setDay_(when.day)
    parts.setHour_(when.hour)
    parts.setMinute_(when.minute)
    return parts
