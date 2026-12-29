import sqlite3
import stat
from datetime import datetime

import pytest

from agent.library.store import TABLE, Library, LibraryError, StudyTime, document
from agent.models import ReadResult, Resource

SAVED = datetime(2026, 12, 24, 10)


def read(image_id="a", topic="Hash rings", genre="System Design", **more):
    return ReadResult(**{"image_id": image_id, "is_study": genre != "Not study", "genre": genre, "topic": topic,
                         "summary": "How a ring works.", "visible_source": "Asha", "confidence": 1.0} | more)


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "runs" / "library.db")


def test_keeps_what_was_read_with_the_picture(library):
    library.add(read(), SAVED, "text in the image", b"jpeg")
    shot, = Library(library._file).all()  # as after closing the app
    assert (shot.result, shot.saved, shot.text) == (read(), SAVED, "text in the image")
    assert library.jpeg("a") == b"jpeg" and library.jpeg("b") is None and library.count() == 1
    assert library.results(["a", "b"]) == {"a": read()}


def test_newest_first(library):
    for day, name in ((1, "old"), (3, "new"), (2, "middle")):
        library.add(read(name), datetime(2026, 12, day), "", b"")
    assert [shot.result.image_id for shot in library.all()] == ["new", "middle", "old"]


def test_only_this_user_can_open_the_file(library):
    library.count()
    assert stat.S_IMODE(library._file.stat().st_mode) == 0o600


def test_a_forgotten_image_leaves_nothing_in_the_file(library):
    library.add(read(), SAVED, "CANARY-TEXT", b"CANARY-JPEG" * 2000)
    library.forget("a")
    assert library.count() == 0 and library.jpeg("a") is None
    assert b"CANARY" not in library._file.read_bytes()


def test_corrections_replace_what_the_model_said(library):
    library.add(read(confidence=0.4), SAVED, "", b"")
    library.correct([read(genre="Not study", topic="A joke"), read("unknown")])
    found = library.results(["a"])["a"]
    assert (found.genre, found.topic, found.is_study, found.confidence) == ("Not study", "A joke", False, 1.0)
    assert library.count() == 1


def test_a_vector_counts_only_while_its_text_is_the_same(library):
    library.add(read(), SAVED, "", b"")
    assert library.all()[0].vector is None
    library.set_vectors({"a": (document(read()), [0.5, 0.25])})
    assert list(library.all()[0].vector) == [0.5, 0.25]
    library.correct([read(topic="Consistent hashing")])
    assert library.all()[0].vector is None


def at(day, hour=19, kind="event"):
    start = datetime(2027, 1, day, hour)
    return StudyTime(start, start.replace(hour=hour + 1) if kind == "event" else None, kind)


def test_the_plan_and_the_study_times(library):
    library.add(read(), SAVED, "", b"")
    library.set_plan(["a"], "Explain it.", [Resource("Guide", "https://site.example", "Clear.")])
    library.set_times(["a"], "run-1", [at(6), at(6, 20, "reminder"), at(4)])
    library.clear_times("another run")
    shot, = library.all()
    assert shot.goal == "Explain it." and shot.resources == [Resource("Guide", "https://site.example", "Clear.")]
    assert shot.times == [at(4), at(6), at(6, 20, "reminder")] and shot.study == [at(4), at(6)] and shot.sessions == 2
    library.clear_times("run-1")
    shot, = library.all()
    assert (shot.times, shot.sessions) == ([], 0) and shot.goal


def test_undoing_one_roadmap_keeps_the_times_of_another(library):
    library.add(read(), SAVED, "", b"")
    library.set_times(["a"], "run-1", [at(4)])
    library.set_times(["a"], "run-2", [at(9)])
    library.set_times(["a"], "run-2", [at(8)])  # replaces what this run had
    assert library.all()[0].times == [at(4), at(8)]
    library.clear_times("run-2")
    assert library.all()[0].times == [at(4)]


def test_a_forgotten_screenshot_takes_its_times_along(library):
    library.add(read(), SAVED, "", b"")
    library.set_times(["a"], "run-1", [at(4)])
    library.forget("a")
    library.add(read(), SAVED, "", b"")
    assert library.all()[0].times == []


def test_a_library_from_an_older_version_still_opens(library):
    library._file.parent.mkdir()
    with sqlite3.connect(library._file) as db:
        db.execute(TABLE)
        db.execute("""insert into shots (id, saved, genre, topic, summary, confidence, text, jpeg, run, first, last, sessions)
                      values ('a', '2026-12-24T10:00:00', 'Data', 'SQL', '', 1, '', '', 'run-0', '2027-01-04T19:00:00',
                              '2027-01-08T19:00:00', 3)""")
    db.close()
    shot, = library.all()
    assert shot.times == [StudyTime(datetime(2027, 1, 4, 19), None), StudyTime(datetime(2027, 1, 8, 19), None)]
    assert shot.sessions == 3  # the one in between has no known time
    library.clear_times("run-0")
    assert library.all()[0].times == [] and library.all()[0].sessions == 0


def test_a_damaged_file_is_explained_and_left_alone(library):
    library._file.parent.mkdir()
    library._file.write_bytes(b"not a database" * 100)
    with pytest.raises(LibraryError, match="library.db"):
        library.all()
    assert library._file.read_bytes() == b"not a database" * 100


def test_a_failed_change_changes_nothing(library):
    library.add(read(), SAVED, "", b"")
    with pytest.raises(LibraryError):
        with library._open() as db:
            db.execute("delete from shots")
            raise sqlite3.OperationalError("disk full")
    assert library.count() == 1
