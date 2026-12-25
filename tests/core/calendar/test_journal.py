import json
import threading
import time

import pytest

from agent.calendar import journal as journal_module
from agent.calendar.journal import JournalDamaged, undo, write_items
from agent.calendar.store import StoreError
from tests.core.calendar.samples import A, B, R, item, keys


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


def test_refuses_more_than_150(store, journal):
    many = [item(f"n{n}") for n in range(151)]
    with pytest.raises(ValueError, match="150"):
        write_items(many, keys(*many), store, journal)
    assert store.items == {}
    assert len(write_items(many, keys(*many[:150]), store, journal)) == 150
    with pytest.raises(ValueError):  # not in a second click either
        write_items(many, {many[150].key}, store, journal)


def test_failure_half_way_can_be_undone_or_finished(store, journal):
    store.fail_create = {"B"}
    with pytest.raises(StoreError):
        write_items([A, B], keys(A, B), store, journal)
    store.fail_create = set()
    assert write_items([A, B], keys(A, B), store, journal) == [B.key]
    assert undo(store, journal) == 2 and store.items == {}


def test_item_that_cannot_be_recorded_is_taken_back(store, journal, monkeypatch):
    real, calls = journal_module._save, []

    def save(path, entries):
        calls.append(1)
        if len(calls) > 1:  # the first save only checks that recording works
            raise OSError("disk full")
        real(path, entries)
    monkeypatch.setattr(journal_module, "_save", save)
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
