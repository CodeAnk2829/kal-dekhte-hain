"""What a calendar must be able to do. Each app brings its own."""
from collections.abc import Iterable
from typing import Protocol

from ..models import Item


class StoreError(Exception):
    """Reminders or Calendar did not do what was asked."""


class AccessNotGranted(StoreError):
    pass


class Store(Protocol):
    def prepare(self, kinds: Iterable[str]) -> None:
        """Gets access to every kind before making anything."""

    def create(self, item: Item) -> str:
        """Adds one item and returns an ID that can remove it."""

    def delete(self, kind: str, item_id: str) -> bool:
        """False if it was already gone."""
