"""What was read from each screenshot, kept on this computer so it can be found later.

Everything is in one SQLite file, with a copy of each image as it was sent, because
access to the user's folder ends after reading. Deleting the file forgets it all.
"""
import json
import os
import sqlite3
from array import array
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from ..models import NOT_STUDY, ReadResult, Resource

TABLE = """create table if not exists shots (
    id text primary key, saved text not null,
    genre text not null, topic text not null, summary text not null, source text, confidence real not null,
    text text not null, jpeg blob not null,
    goal text not null default '', resources text not null default '[]',
    run text not null default '', first text, last text, sessions integer not null default 0,
    embedded text, vector blob)"""
# What was added to the calendar. Older versions kept only the first and last session, in the table above.
TIMES = """create table if not exists times (
    shot text not null, run text not null, kind text not null, start text not null, finish text)"""
RESULT = "id, genre, topic, summary, source, confidence"


class LibraryError(Exception):
    pass


@dataclass(frozen=True, order=True)
class StudyTime:
    """A study session in the calendar, or the reminder to finish a topic."""
    start: datetime
    end: datetime | None  # a reminder has none, and neither has a session saved by an older version
    kind: Literal["event", "reminder"] = "event"


@dataclass(frozen=True)
class SavedShot:
    result: ReadResult
    saved: datetime
    text: str  # read on this computer, and never sent when searching
    goal: str  # from the last roadmap it was in, if any
    resources: list[Resource]
    times: list[StudyTime]  # what was added to the calendar, in order
    sessions: int
    vector: array | None  # None until its present topic and summary have been embedded

    @property
    def study(self) -> list[StudyTime]:
        """Its study sessions, without the reminder."""
        return [time for time in self.times if time.kind == "event"]


class Library:
    def __init__(self, file: Path):
        self._file = file

    def add(self, result: ReadResult, saved: datetime, text: str, jpeg: bytes) -> None:
        with self._open() as db:
            db.execute(f"insert or replace into shots ({RESULT}, saved, text, jpeg) values (?,?,?,?,?,?,?,?,?)",
                       (result.image_id, result.genre, result.topic, result.summary, result.visible_source,
                        result.confidence, saved.isoformat(), text, jpeg))

    def results(self, ids: Iterable[str]) -> dict[str, ReadResult]:
        """What was read before, for those of the images that are here."""
        with self._open() as db:
            rows = [db.execute(f"select {RESULT} from shots where id = ?", (i,)).fetchone() for i in ids]
        return {row[0]: _result(row) for row in rows if row}

    def correct(self, results: Iterable[ReadResult]) -> None:
        """Keeps the topics and categories the user has checked."""
        with self._open() as db:
            db.executemany("update shots set genre = ?, topic = ?, confidence = ? where id = ?",
                           [(r.genre, r.topic, r.confidence, r.image_id) for r in results])

    def set_plan(self, ids: Iterable[str], goal: str, resources: list[Resource]) -> None:
        links = json.dumps([asdict(resource) for resource in resources], ensure_ascii=False)
        with self._open() as db:
            db.executemany("update shots set goal = ?, resources = ? where id = ?", [(goal, links, i) for i in ids])

    def set_times(self, ids: Iterable[str], run: str, times: Iterable[StudyTime]) -> None:
        """What this run added to the calendar for these screenshots."""
        rows = [(run, time.kind, time.start.isoformat(), time.end and time.end.isoformat()) for time in times]
        with self._open() as db:
            for i in ids:
                db.execute("delete from times where shot = ? and run = ?", (i, run))
                db.executemany("insert into times (shot, run, kind, start, finish) values (?,?,?,?,?)",
                               [(i, *row) for row in rows])

    def clear_times(self, run: str) -> None:
        """After undo."""
        with self._open() as db:
            db.execute("delete from times where run = ?", (run,))
            db.execute("update shots set run = '', first = null, last = null, sessions = 0 where run = ?", (run,))

    def set_vectors(self, vectors: dict[str, tuple[str, list[float]]]) -> None:
        """For each ID, the text that was embedded and its vector."""
        with self._open() as db:
            db.executemany("update shots set embedded = ?, vector = ? where id = ?",
                           [(text, array("f", vector).tobytes(), i) for i, (text, vector) in vectors.items()])

    def all(self) -> list[SavedShot]:
        """Newest first."""
        with self._open() as db:
            rows = db.execute(f"""select {RESULT}, saved, text, goal, resources, first, last, sessions, embedded, vector
                                  from shots order by saved desc, id""").fetchall()
            added = db.execute("select shot, start, finish, kind from times").fetchall()
        times: dict[str, set[StudyTime]] = {}
        for shot, start, end, kind in added:
            time = StudyTime(datetime.fromisoformat(start), end and datetime.fromisoformat(end), kind)
            times.setdefault(shot, set()).add(time)
        return [_shot(row, sorted(times.get(row[0], ()), key=lambda time: time.start)) for row in rows]

    def jpeg(self, image_id: str) -> bytes | None:
        with self._open() as db:
            row = db.execute("select jpeg from shots where id = ?", (image_id,)).fetchone()
        return row[0] if row else None

    def count(self) -> int:
        with self._open() as db:
            return db.execute("select count(*) from shots").fetchone()[0]

    def forget(self, image_id: str) -> None:
        with self._open() as db:
            db.execute("delete from shots where id = ?", (image_id,))
            db.execute("delete from times where shot = ?", (image_id,))

    @contextmanager
    def _open(self):
        """One change, or none of it if anything goes wrong."""
        db = None
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(self._file, os.O_CREAT | os.O_RDWR, 0o600))  # only this user can read it
            db = sqlite3.connect(self._file)
            db.execute("pragma secure_delete = on")  # a forgotten image leaves nothing behind in the file
            db.execute(TABLE)
            db.execute(TIMES)
            with db:
                yield db
        except (OSError, sqlite3.Error, ValueError, TypeError) as error:
            raise LibraryError(f"The saved screenshots can't be read or changed: {self._file}") from error
        finally:
            if db:
                db.close()


def document(result: ReadResult) -> str:
    """What stands for a screenshot when searching by meaning, in the form embeddinggemma-2 expects."""
    return f"title: {result.topic or 'none'} | text: {result.summary}"


def _result(row) -> ReadResult:
    image_id, genre, topic, summary, source, confidence = row
    return ReadResult(image_id, genre != NOT_STUDY, genre, topic, summary, source, confidence)


def _shot(row, times: list[StudyTime]) -> SavedShot:
    result = _result(row[:6])
    saved, text, goal, resources, first, last, sessions, embedded, vector = row[6:]
    if times:
        sessions = sum(time.kind == "event" for time in times)
    elif first:
        times = [StudyTime(datetime.fromisoformat(when), None) for when in sorted({first, last})]
    return SavedShot(
        result, datetime.fromisoformat(saved), text, goal, [Resource(**link) for link in json.loads(resources)],
        times, sessions,
        array("f", vector) if vector and embedded == document(result) else None)
