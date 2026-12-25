"""No test here opens the real Reminders or Calendar.

The stand-in for EventKit only knows functions that really exist.
"""
import EventKit
import pytest

from agent.calendar.journal import undo, write_items
from agent.calendar.store import AccessNotGranted, StoreError
from local_app.platforms.macos.calendar import AppleStore
from tests.core.calendar.samples import A, R, keys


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
