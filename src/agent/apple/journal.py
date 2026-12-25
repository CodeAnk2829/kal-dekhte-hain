"""Adds approved items and takes them back, keeping a record of what was added."""
import json
import os
import threading
from pathlib import Path

from ..models import Item
from .store import AccessNotGranted, StoreError

MAX_ITEMS = 150

_one_at_a_time = threading.Lock()  # so a double click can't add everything twice


class JournalDamaged(StoreError):
    """The record of added items can't be read, so nothing is added or removed."""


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


def added_count(journal: Path) -> int:
    return len(_load(journal))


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
