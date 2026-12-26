"""Data types shared by every part of the agent."""
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Literal

NOT_STUDY = "Not study"
GENRES = ("AI/ML", "System Design", "Programming", "Data", "Career", "Other study", NOT_STUDY)


@dataclass(frozen=True)
class ImageRef:
    id: str
    name: str
    saved: datetime


@dataclass(frozen=True)
class ReadResult:
    image_id: str
    is_study: bool
    genre: str
    topic: str
    summary: str
    visible_source: str | None
    confidence: float


@dataclass(frozen=True)
class Topic:
    id: str
    title: str
    genre: str
    summary: str
    image_ids: list[str]


@dataclass(frozen=True)
class Prefs:
    start: date
    deadline: date
    days: set[int]  # Monday is 0
    start_time: time
    session_minutes: int
    hours_per_week: float


@dataclass(frozen=True)
class Resource:
    title: str
    url: str
    why: str


@dataclass(frozen=True)
class Step:
    topic_id: str
    outcome: str
    hours: float
    resources: list[Resource]


@dataclass(frozen=True)
class Session:
    topic_id: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Schedule:
    sessions: list[Session]
    unscheduled: list[str]  # topic IDs that did not fit


@dataclass(frozen=True)
class Item:
    key: str
    kind: Literal["event", "reminder"]
    title: str
    start: datetime
    end: datetime | None
    notes: str
