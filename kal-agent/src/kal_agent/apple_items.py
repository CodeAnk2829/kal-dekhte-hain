"""Adds approved items to Reminders and Calendar, and takes them back.

The only code that writes there. It uses one list and one calendar, both named
"Study Roadmap", and removes only items it recorded adding.
"""
import hashlib
import json
import os
import threading
from collections.abc import Iterable
from pathlib import Path

import EventKit
from Foundation import NSDate, NSDateComponents

from .models import Item, Schedule, Step, Topic

NAME = "Study Roadmap"
MAX_ITEMS = 60
ANSWER_TIME = 120  # seconds to answer the macOS permission question

_one_at_a_time = threading.Lock()  # so a double click can't add everything twice


class StoreError(Exception):
    """Reminders or Calendar did not do what was asked."""


class AccessNotGranted(StoreError):
    pass


class JournalDamaged(StoreError):
    """The record of added items can't be read, so nothing is added or removed."""


def make_items(topics: list[Topic], steps: list[Step], schedule: Schedule) -> list[Item]:
    """An event for each session, and a reminder at the end of each topic."""
    titles = {topic.id: topic.title for topic in topics}
    notes = {step.topic_id: _notes(step) for step in steps}
    items, finish = [], {}
    for session in schedule.sessions:
        title = titles[session.topic_id]
        items.append(Item(_key("event", title, session.start), "event", f"Study: {title}",
                          session.start, session.end, notes[session.topic_id]))
        finish[session.topic_id] = session.end
    for topic_id, end in finish.items():
        title = titles[topic_id]
        items.append(Item(_key("reminder", title, end), "reminder", f"Finish: {title}", end, None, notes[topic_id]))
    return items


def write_items(items: list[Item], approved_keys: set[str], store, journal: Path) -> list[str]:
    """Adds the approved items not added before, and returns their keys. Use one journal for each run."""
    if approved_keys - {item.key for item in items}:
        raise ValueError("The approval doesn't match the items shown, so nothing was added.")
    with _one_at_a_time:
        entries = _load(journal)
        added = {entry["key"] for entry in entries}
        new = [item for item in items if item.key in approved_keys - added]
        if len(entries) + len(new) > MAX_ITEMS:
            raise ValueError(f"At most {MAX_ITEMS} items can be added in one run. Pick fewer.")
        if not new:
            return []
        store.prepare({item.kind for item in new})
        _save(journal, entries)  # fails here, before anything is added, if it can't be written
        for item in new:
            item_id = store.create(item)
            entries.append({"key": item.key, "kind": item.kind, "id": item_id})
            try:
                _save(journal, entries)
            except OSError as error:
                store.delete(item.kind, item_id)
                raise StoreError("An item couldn't be recorded, so it was taken back.") from error
        return [item.key for item in new]


def undo(store, journal: Path) -> int:
    """Removes everything in the journal and returns how many were still there."""
    with _one_at_a_time:
        entries, failed, removed = _load(journal), [], 0
        while entries:
            entry = entries.pop()
            try:
                removed += store.delete(entry["kind"], entry["id"])
            except AccessNotGranted:
                raise
            except StoreError:
                failed.append(entry)
            _save(journal, entries + failed)
        if failed:
            raise StoreError(f"{removed} removed, but {len(failed)} could not be. Try undo again.")
        return removed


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


def _notes(step: Step) -> str:
    links = [f"{resource.title}\n{resource.url}\n{resource.why}" for resource in step.resources]
    return "\n\n".join([f"Goal: {step.outcome}", *links])


def _key(kind: str, title: str, start) -> str:
    return hashlib.sha256(json.dumps([kind, title, start.isoformat()]).encode()).hexdigest()[:16]


def _load(journal: Path) -> list[dict]:
    try:
        entries = json.loads(journal.read_text())
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        entries = None
    if not isinstance(entries, list) or not all(
            isinstance(entry, dict) and {"key", "kind", "id"} <= entry.keys() for entry in entries):
        raise JournalDamaged(f"The record of added items can't be read, so nothing was changed: {journal}")
    return entries


def _save(journal: Path, entries: list[dict]) -> None:
    journal.parent.mkdir(parents=True, exist_ok=True)
    draft = journal.with_suffix(".tmp")
    draft.write_text(json.dumps(entries, indent=2))
    os.replace(draft, journal)
