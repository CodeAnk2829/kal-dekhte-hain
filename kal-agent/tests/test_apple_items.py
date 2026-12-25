"""No test here opens the real Reminders or Calendar."""
import json
import threading
import time
from datetime import datetime

import EventKit
import pytest

from kal_agent.apple_items import (AccessNotGranted, AppleStore, JournalDamaged, StoreError, make_items,
                                   undo, write_items)
from kal_agent.models import Item, Resource, Schedule, Session, Step, Topic


def item(name, kind="event", hour=19):
    start = datetime(2027, 1, 4, hour)
    return Item(f"key-{name}", kind, name, start, start.replace(hour=hour + 1) if kind == "event" else None, "notes")


A, B, R = item("A"), item("B"), item("R", "reminder")


class FakeStore:
    def __init__(self):
        self.items, self.prepared, self.fail_create, self.fail_delete = {}, [], set(), set()

    titles = property(lambda self: list(self.items.values()))

    def prepare(self, kinds):
        self.prepared.append(set(kinds))

    def create(self, new):
        if new.title in self.fail_create:
            raise StoreError("could not save")
        self.items[f"id-{new.title}"] = new.title
        return f"id-{new.title}"

    def delete(self, kind, item_id):
        if item_id in self.fail_delete:
            raise StoreError("could not remove")
        return self.items.pop(item_id, None) is not None


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def journal(tmp_path):
    return tmp_path / "run" / "added.json"


def keys(*items):
    return {i.key for i in items}


# Making the items

TOPICS = [Topic("t1", "Hash rings", "System Design", "s", []), Topic("t2", "Caching", "System Design", "s", [])]
STEPS = [Step("t1", "Build a ring.", 2, [Resource("Guide", "https://site.example/a", "Clear.")]),
         Step("t2", "Explain it.", 1, [])]
SCHEDULE = Schedule([Session("t1", datetime(2027, 1, 4, 19), datetime(2027, 1, 4, 20)),
                     Session("t1", datetime(2027, 1, 6, 19), datetime(2027, 1, 6, 20))], ["t2"])


def test_one_event_a_session_and_one_reminder_a_topic():
    items = make_items(TOPICS, STEPS, SCHEDULE)
    assert [(i.kind, i.start.day, i.start.hour) for i in items] == [("event", 4, 19), ("event", 6, 19), ("reminder", 6, 20)]
    assert all("Hash rings" in i.title for i in items)
    assert items[0].end == datetime(2027, 1, 4, 20) and items[2].end is None
    for text in ("Build a ring.", "Guide", "https://site.example/a", "Clear."):
        assert text in items[0].notes and text in items[2].notes


def test_keys_are_different_and_do_not_change():
    first, again = make_items(TOPICS, STEPS, SCHEDULE), make_items(TOPICS, STEPS, SCHEDULE)
    assert len(keys(*first)) == 3 and [i.key for i in first] == [i.key for i in again]


def test_key_follows_the_topic_not_its_number():
    """t1 is a different topic in the next run."""
    renamed = [Topic("t1", "Something else", "Data", "s", [])]
    assert not keys(*make_items(renamed, STEPS, SCHEDULE)) & keys(*make_items(TOPICS, STEPS, SCHEDULE))


# Adding

def test_writes_only_approved(store, journal):
    assert write_items([A, B], {A.key}, store, journal) == [A.key]
    assert store.titles == ["A"]


def test_nothing_approved_does_not_even_ask_for_access(store, journal):
    assert write_items([A, B], set(), store, journal) == []
    assert store.prepared == [] and store.items == {}


def test_asks_only_for_what_is_needed(store, journal):
    write_items([A, R], {A.key}, store, journal)
    assert store.prepared == [{"event"}]


def test_unknown_approval_adds_nothing(store, journal):
    with pytest.raises(ValueError):
        write_items([A], {A.key, "made-up"}, store, journal)
    assert store.items == {}


def test_second_click_adds_nothing(store, journal):
    for _ in range(2):
        write_items([A], {A.key}, store, journal)
    assert len(store.items) == 1


def test_second_click_while_the_first_is_still_adding(store, journal):
    create, made, adding = store.create, [], threading.Event()

    def slow_create(new):
        made.append(new.title)
        adding.set()
        time.sleep(0.1)
        return create(new)
    store.create = slow_create
    first = threading.Thread(target=write_items, args=([A], {A.key}, store, journal))
    first.start()
    adding.wait(5)
    assert write_items([A], {A.key}, store, journal) == []
    first.join()
    assert made == ["A"]


def test_refuses_more_than_60(store, journal):
    many = [item(f"n{n}") for n in range(61)]
    with pytest.raises(ValueError, match="60"):
        write_items(many, keys(*many), store, journal)
    assert store.items == {}
    assert len(write_items(many, keys(*many[:60]), store, journal)) == 60
    with pytest.raises(ValueError):  # not in a second click either
        write_items(many, {many[60].key}, store, journal)


def test_failure_half_way_can_be_undone_or_finished(store, journal):
    store.fail_create = {"B"}
    with pytest.raises(StoreError):
        write_items([A, B], keys(A, B), store, journal)
    store.fail_create = set()
    assert write_items([A, B], keys(A, B), store, journal) == [B.key]
    assert undo(store, journal) == 2 and store.items == {}


def test_item_that_cannot_be_recorded_is_taken_back(store, journal, monkeypatch):
    from kal_agent import apple_items
    real, calls = apple_items._save, []

    def save(path, entries):
        calls.append(1)
        if len(calls) > 1:  # the first save only checks that recording works
            raise OSError("disk full")
        real(path, entries)
    monkeypatch.setattr(apple_items, "_save", save)
    with pytest.raises(StoreError):
        write_items([A], {A.key}, store, journal)
    assert store.items == {}


@pytest.mark.parametrize("content", ["not json", "{}", '[{"key": "x"}]', '["x"]'])
def test_damaged_record_adds_and_removes_nothing(store, journal, content):
    journal.parent.mkdir()
    journal.write_text(content)
    store.items["id-A"] = "A"
    with pytest.raises(JournalDamaged):
        write_items([B], {B.key}, store, journal)
    with pytest.raises(JournalDamaged):
        undo(store, journal)
    assert store.titles == ["A"]


# Undo

def test_undo_leaves_other_items(store, journal):
    store.items["dentist"] = "Dentist"
    write_items([A, R], keys(A, R), store, journal)
    assert undo(store, journal) == 2 and store.titles == ["Dentist"]


def test_undo_when_user_already_deleted_it(store, journal):
    write_items([A, B], keys(A, B), store, journal)
    store.items.pop("id-A")
    assert undo(store, journal) == 1


def test_undo_twice_and_undo_nothing(store, journal):
    assert undo(store, journal) == 0
    write_items([A], {A.key}, store, journal)
    assert (undo(store, journal), undo(store, journal)) == (1, 0)


def test_can_add_again_after_undo(store, journal):
    write_items([A], {A.key}, store, journal)
    undo(store, journal)
    assert write_items([A], {A.key}, store, journal) == [A.key]


def test_undo_removes_the_rest_when_one_fails(store, journal):
    write_items([A, B, R], keys(A, B, R), store, journal)
    store.fail_delete = {"id-B"}
    with pytest.raises(StoreError, match="1"):
        undo(store, journal)
    assert store.titles == ["B"] and [e["id"] for e in json.loads(journal.read_text())] == ["id-B"]
    store.fail_delete = set()
    assert undo(store, journal) == 1


# The macOS side, with a stand-in for EventKit that only knows its real functions

class Thing:
    real = None

    def __init__(self, **values):
        self.__dict__["values"] = values

    def __getattr__(self, name):
        assert hasattr(getattr(EventKit, self.real), name), f"{self.real} has no {name}"
        if name.startswith("set") and name.endswith("_"):
            field = name[3].lower() + name[4:-1]
            return lambda value: self.values.__setitem__(field, value)
        return lambda: self.values.get(name)


class Calendar(Thing):
    real = "EKCalendar"


class Event(Thing):
    real = "EKEvent"


class Reminder(Thing):
    real = "EKReminder"

    def addAlarm_(self, alarm):
        self.values["alarm"] = alarm


class FakeEventStore:
    def __init__(self, status, grant, save_works):
        self.status, self.grant, self.save_works = status, grant, save_works
        self.calendars, self.items, self.asked = {0: [], 1: []}, {}, []

    def _ask(self, kind, done):
        self.asked.append(kind)
        self.status[kind] = 3 if self.grant else 2
        done(self.grant, None)

    def requestFullAccessToEventsWithCompletion_(self, done):
        self._ask(0, done)

    def requestFullAccessToRemindersWithCompletion_(self, done):
        self._ask(1, done)

    def calendarsForEntityType_(self, kind):
        return self.calendars[kind]

    def defaultCalendarForNewEvents(self):
        return Calendar(source="iCloud")

    def defaultCalendarForNewReminders(self):
        return Calendar(source="iCloud")

    def sources(self):
        return []

    def saveCalendar_commit_error_(self, calendar, commit, error):
        calendar.values["allowsContentModifications"] = True
        self.calendars[calendar.values["kind"]].append(calendar)
        return True, None

    def _save(self, thing):
        if not self.save_works:
            return False, "problem"
        n = len(self.items) + 1
        thing.values |= {"calendarItemIdentifier": f"local{n}", "calendarItemExternalIdentifier": f"cloud{n}"}
        self.items[f"local{n}"] = thing
        return True, None

    def saveEvent_span_commit_error_(self, event, span, commit, error):
        assert commit
        return self._save(event)

    def saveReminder_commit_error_(self, reminder, commit, error):
        assert commit
        return self._save(reminder)

    def calendarItemWithIdentifier_(self, item_id):
        return self.items.get(item_id)

    def calendarItemsWithExternalIdentifier_(self, item_id):
        return [i for i in self.items.values() if i.values["calendarItemExternalIdentifier"] == item_id]

    def _remove(self, thing):
        self.items = {k: v for k, v in self.items.items() if v is not thing}
        return True, None

    def removeEvent_span_commit_error_(self, event, span, commit, error):
        return self._remove(event)

    def removeReminder_commit_error_(self, reminder, commit, error):
        return self._remove(reminder)


class FakeKit:
    """Looks like the EventKit module."""
    EKEntityTypeEvent, EKEntityTypeReminder = EventKit.EKEntityTypeEvent, EventKit.EKEntityTypeReminder
    EKAuthorizationStatusFullAccess = EventKit.EKAuthorizationStatusFullAccess
    EKAuthorizationStatusNotDetermined = EventKit.EKAuthorizationStatusNotDetermined
    EKSourceTypeLocal, EKSpanThisEvent = EventKit.EKSourceTypeLocal, EventKit.EKSpanThisEvent

    def __init__(self, status=0, grant=True, save_works=True):
        self.status = {0: status, 1: status}
        self.db = db = FakeEventStore(self.status, grant, save_works)

        class Store:
            alloc = staticmethod(lambda: Store)
            init = staticmethod(lambda: db)
            authorizationStatusForEntityType_ = staticmethod(self.status.get)
        self.EKEventStore = Store
        self.EKCalendar = type("C", (), {"calendarForEntityType_eventStore_": staticmethod(lambda kind, s: Calendar(kind=kind))})
        self.EKEvent = type("E", (), {"eventWithEventStore_": staticmethod(lambda s: Event())})
        self.EKReminder = type("R", (), {"reminderWithEventStore_": staticmethod(lambda s: Reminder())})
        self.EKAlarm = EventKit.EKAlarm


def test_every_store_function_really_exists():
    used = [name for name in vars(FakeEventStore) if not name.startswith("_")]
    assert [name for name in used if not hasattr(EventKit.EKEventStore, name)] == []
    for owner, name in [("EKCalendar", "calendarForEntityType_eventStore_"), ("EKEvent", "eventWithEventStore_"),
                        ("EKReminder", "reminderWithEventStore_"), ("EKReminder", "addAlarm_"),
                        ("EKEventStore", "authorizationStatusForEntityType_")]:
        assert hasattr(getattr(EventKit, owner), name)


def test_adds_an_event_and_a_reminder_to_our_own_lists():
    kit = FakeKit()
    store = AppleStore(kit)
    store.prepare({"event", "reminder"})
    store.create(A), store.create(R)
    event, reminder = (thing.values for thing in kit.db.items.values())
    assert event["calendar"].title() == reminder["calendar"].title() == "Study Roadmap"
    assert event["title"] == "A" and event["notes"] == "notes"
    assert event["startDate"].timeIntervalSince1970() == A.start.timestamp()
    assert event["endDate"].timeIntervalSince1970() == A.end.timestamp()
    due = reminder["dueDateComponents"]
    assert (due.year(), due.month(), due.day(), due.hour(), due.minute()) == (2027, 1, 4, 19, 0)
    assert reminder["alarm"].absoluteDate().timeIntervalSince1970() == R.start.timestamp()


def test_uses_the_same_calendar_next_time():
    kit = FakeKit()
    for _ in range(2):
        AppleStore(kit).prepare({"event"})
    assert len(kit.db.calendars[0]) == 1 and kit.db.calendars[1] == [] and kit.db.asked == [0]


def test_leaves_other_calendars_alone():
    kit = FakeKit()
    kit.db.calendars[0].append(Calendar(title="Work", allowsContentModifications=True))
    store = AppleStore(kit)
    store.prepare({"event"})
    store.create(A)
    assert next(iter(kit.db.items.values())).calendar().title() == "Study Roadmap"


@pytest.mark.parametrize("kit", [FakeKit(grant=False), FakeKit(status=2), FakeKit(status=4)])
def test_no_access(kit):
    with pytest.raises(AccessNotGranted, match="System Settings"):
        AppleStore(kit).prepare({"event"})
    assert kit.db.calendars[0] == []


def test_failed_save_is_reported():
    store = AppleStore(FakeKit(save_works=False))
    store.prepare({"event"})
    with pytest.raises(StoreError):
        store.create(A)


def test_deletes_by_id_and_says_if_it_was_there():
    kit = FakeKit()
    store = AppleStore(kit)
    store.prepare({"event", "reminder"})
    ids = [store.create(A), store.create(R)]
    assert store.delete("event", ids[0]) and store.delete("reminder", ids[1]) and kit.db.items == {}
    assert store.delete("event", ids[0]) is False


def test_finds_an_item_whose_id_changed_after_icloud_sync():
    kit = FakeKit()
    store = AppleStore(kit)
    store.prepare({"event"})
    saved = store.create(A)
    kit.db.items = {"new-id": kit.db.items.popitem()[1]}
    assert store.delete("event", saved) and kit.db.items == {}


def test_never_deletes_outside_our_own_calendar():
    kit = FakeKit()
    store = AppleStore(kit)
    store.prepare({"event"})
    saved = store.create(A)
    next(iter(kit.db.items.values())).setCalendar_(Calendar(title="Work"))
    assert store.delete("event", saved) is False and len(kit.db.items) == 1


def test_undo_after_restarting_the_app(journal):
    kit = FakeKit()
    write_items([A, R], keys(A, R), AppleStore(kit), journal)
    assert undo(AppleStore(kit), journal) == 2 and kit.db.items == {}
