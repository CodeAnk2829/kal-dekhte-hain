"""One run of the agent, from picking a folder to adding items.

The run moves through stages. Three of them wait for the user's approval:
images (before anything is sent), topics (before planning) and roadmap (before
anything is added). Each action works only in its own stage, so a double click
or an old page can't repeat or skip a step.
"""
import logging
import secrets
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from .calendar.items import make_items, topic_of, within_limit
from .calendar.journal import MAX_ITEMS, added_count, undo, write_items
from .calendar.store import Store, StoreError
from .keys import MissingKey
from .library.store import Library, LibraryError
from .models import NOT_STUDY, Item, Prefs, ReadResult, Schedule, Topic
from .planning.planner import PlannerStopped, PlanResult, plan
from .planning.scheduler import build_schedule
from .planning.search import SearchBlocked
from .sarvam_api.budget import BudgetExceeded
from .sarvam_api.client import BadOutput, SarvamError
from .screenshots.folder_gate import AccessDenied, FolderGate
from .screenshots.reader import (READER_MODEL, Shot, batches, build_messages, group_topics, make_preview,
                                  prepare_image, read_together, request_options)

WORKING = ("choosing", "checking", "reading", "planning")
CALLS_AT_ONCE = 4  # for reading. Sarvam allows 50 calls a minute on its smallest plan.
FAILURES_IN_A_ROW = 3  # then Sarvam is probably down, or the key is wrong

log = logging.getLogger(__name__)


@dataclass
class Services:
    """Everything outside the agent. Each app brings its own, and tests use stand-ins."""
    pick_folder: Callable[[], Path | None]
    check_image: Callable[[bytes], tuple[str, list[str]]]
    make_client: Callable[[], object]
    make_search: Callable[[], Callable[[str, list[str]], list[dict]]]
    link_opens: Callable[[str], bool]
    make_store: Callable[[], Store]
    runs: Path
    now: Callable[[], datetime]

    @property
    def library(self) -> Library:
        return Library(self.runs / "library.db")


@dataclass(frozen=True)
class Picture:
    id: str
    name: str
    saved: datetime
    text: str  # read on this Mac
    reasons: list[str]  # why it looks private
    jpeg: bytes  # what would be sent
    cost: float  # at most
    preview: bytes  # a small copy for lists
    known: bool  # read in an earlier run, so it won't be sent again


class _Stopped(Exception):
    pass


class Run:
    def __init__(self, services: Services):
        self.id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(8)}"
        self.stage = "folder"
        self.notice = ""  # one message for the next page
        self.progress = ("", 0, 0)  # what, done, total
        self.queue: list[tuple[str, str]] = []  # id and name of each image being checked or read
        self.busy: set[str] = set()  # ids of the images being checked or read now
        self.searches: list[str] = []  # what the planner has looked for
        self.searching: set[int] = set()  # places in that list still being looked for
        self.pictures: dict[str, Picture] = {}
        self.ticked: set[str] = set()
        self.skipped: list[tuple[str, str]] = []  # name, why
        self.results: list[ReadResult] = []
        self.topics: list[Topic] = []
        self.form = None  # the topics form as last sent
        self.roadmap: PlanResult | None = None
        self.schedule: Schedule | None = None
        self.items: list[Item] = []
        self.over_limit: list[str] = []  # topics that start unticked
        self.client = services.make_client()
        self._services = services
        self._gate: FolderGate | None = None
        self._lock = threading.Lock()
        self._news = threading.Condition()
        self._changes = 0
        self._worker: threading.Thread | None = None

    # What the pages ask about

    @property
    def working(self) -> bool:
        return self.stage in WORKING

    @property
    def has_folder_access(self) -> bool:
        return self._gate is not None

    @property
    def journal(self) -> Path:
        return self._services.runs / "added" / f"{self.id}.json"

    @property
    def added(self) -> int:
        return _added(self.journal)

    # What the user can do

    def choose_folder(self) -> None:
        if not self._move("folder", "choosing"):
            return
        folder = None
        try:
            folder = self._services.pick_folder()
            if folder is None:
                self.notice = "No folder was picked."
            else:
                self._gate = FolderGate(folder)
        except AccessDenied as error:
            self.notice = str(error)
        if self._gate is None:
            self._move("choosing", "folder")
        elif self._move("choosing", "checking"):
            self._work(self._check_images, back_to="folder")
        else:
            self._close_folder()

    def approve_images(self, ids: list[str]) -> None:
        if self.stage != "images":
            return
        if not set(ids) <= self.pictures.keys():
            self.notice = "Those images don't match this page. Pick again."
            return
        self.ticked = set(ids)
        if not ids:
            self.notice = "Tick at least one image to send."
        elif self._move("images", "reading"):
            self._work(self._read_images, back_to="images")

    def sort_again(self, titles: dict[str, str], genres: dict[str, str]) -> None:
        """Applies the user's topic titles and screenshot categories, then groups the topics again."""
        title_of = {image_id: titles[topic.id] for topic in self.topics if titles.get(topic.id)
                    for image_id in topic.image_ids}
        results = []
        for result in self.results:
            genre = genres.get(result.image_id, result.genre)
            sure = result.confidence if genre == result.genre else 1.0  # the user's own choice
            results.append(replace(result, genre=genre, is_study=genre != NOT_STUDY, confidence=sure,
                                   topic=title_of.get(result.image_id, result.topic)))
        with self._lock:
            if self.stage == "topics":
                self.results, self.topics = results, group_topics(results)

    def approve_topics(self, topics: list[Topic], prefs: Prefs) -> None:
        if self._move("topics", "planning"):
            title_of = {image_id: topic.title for topic in topics for image_id in topic.image_ids}
            self._remember(lambda library: library.correct(
                replace(result, topic=title_of.get(result.image_id, result.topic)) for result in self.results))
            self._work(lambda: self._plan(topics, prefs), back_to="topics")

    def approve_items(self, keys: list[str]) -> None:
        if self.stage != "roadmap":
            return
        if not keys:
            self.notice = "Tick at least one item to add."
            return
        try:
            write_items(self.items, set(keys), self._services.make_store(), self.journal)
        except (ValueError, StoreError) as error:
            self.notice = str(error)
            return
        self._move("roadmap", "done")
        for topic in self.topics:
            days = [item.start for item in self.items
                    if item.kind == "event" and item.key in keys and topic_of(item) == topic.title]
            if days:
                self._remember(lambda library: library.set_sessions(
                    topic.image_ids, self.id, min(days), max(days), len(days)))

    def undo(self) -> None:
        self.notice = _undo(self._services, self.journal)

    def stop(self) -> None:
        """Ends the run at once. A reply already on its way is thrown away."""
        with self._lock:
            if self.stage in ("folder", "done", "stopped"):
                return
            self.stage = "stopped"
        self._changed()
        self._close_folder()

    def wait_for_change(self, seen: int, longest: float) -> int:
        """Returns once something has changed since `seen`, or after `longest` seconds. Gives the new count."""
        with self._news:
            self._news.wait_for(lambda: self._changes != seen, longest)
            return self._changes

    def wait(self) -> None:
        """Until background work has ended. For tests."""
        if self._worker:
            self._worker.join(10)

    # Background work

    def _check_images(self) -> None:
        try:
            found = self._gate.list_images()
            known = self._remember(lambda library: library.results(ref.id for ref in found)) or {}
            self.queue = [(ref.id, ref.name) for ref in found]
            for n, ref in enumerate(found):
                self.busy = {ref.id}
                self._tell("Checking images on this Mac", n, len(found))
                try:
                    data = self._gate.read_bytes(ref.name)
                    text, reasons = self._services.check_image(data)
                    jpeg = prepare_image(data)
                    cost = 0.0 if ref.id in known else self.client.estimate(
                        READER_MODEL, build_messages(jpeg, text),
                        max_tokens=request_options(READER_MODEL)["max_tokens"],
                        response_format=request_options(READER_MODEL)["response_format"])
                except (AccessDenied, ValueError) as error:
                    self.skipped.append((ref.name, str(error)))
                    continue
                self.pictures[ref.id] = Picture(ref.id, ref.name, ref.saved, text, reasons, jpeg, cost,
                                                make_preview(jpeg), ref.id in known)
        except (AccessDenied, SarvamError) as error:
            self._tell("")
            self.notice = str(error)
            self.pictures, self.skipped = {}, []
            self._close_folder()
            self._go("checking", "folder")
            return
        self._tell("")
        if self.pictures:
            self.ticked = {p.id for p in self.pictures.values() if not p.reasons}
            self._go("checking", "images")
        else:
            self.notice = "No images found in that folder. Pick one with PNG, JPEG or HEIC images directly inside it."
            self.skipped = []
            self._close_folder()
            self._go("checking", "folder")

    def _read_images(self) -> None:
        """Sends a few images in each call, and several calls at the same time. Ones read before aren't sent."""
        wanted = [p for p in self.pictures.values() if p.id in self.ticked]
        self.queue, self.busy = [(p.id, p.name) for p in wanted], set()
        known = self._remember(lambda library: library.results(p.id for p in wanted)) or {}
        self.results += known.values()
        gate, lock = self._gate, threading.Lock()
        done, failures, unsaved = len(known), 0, False
        problem: Exception | None = None
        ended_early = False
        self._tell("Reading images with gemma4", done, len(wanted))

        def read(group: list[Picture]) -> None:
            nonlocal done, failures, problem, ended_early, unsaved
            if self.stage == "stopped":
                return
            with lock:
                if ended_early:
                    self.skipped += [(p.name, "not sent") for p in group]
                    return
                self.busy |= {p.id for p in group}
            self._changed()
            shots, found = [], {}
            for p in group:
                try:
                    shots.append(Shot(p.id, gate.read_bytes(p.name), p.text))  # refused if it changed since it was shown
                except AccessDenied as error:
                    found[p.id] = error
            found |= read_together(self.client, shots, should_stop=lambda: self.stage == "stopped")
            if self.stage == "stopped":
                return
            with lock:
                for p in group:
                    if isinstance(result := found[p.id], ReadResult):
                        self.results.append(result)
                        kept = self._remember(lambda library: library.add(result, p.saved, p.text, p.jpeg) or True)
                        unsaved |= not kept
                    else:
                        self.skipped.append((p.name, str(found[p.id])))
                down = [e for e in found.values() if isinstance(e, (SarvamError, BudgetExceeded))
                        and not isinstance(e, BadOutput)]
                if down:
                    failures, problem = failures + 1, down[0]
                    ended_early |= failures >= FAILURES_IN_A_ROW or any(isinstance(e, BudgetExceeded) for e in down)
                elif shots:
                    failures = 0
                self.busy -= {p.id for p in group}
                done += len(group)
                self.progress = ("Reading images with gemma4", done, len(wanted))
            self._changed()

        with ThreadPoolExecutor(max_workers=CALLS_AT_ONCE) as pool:
            list(pool.map(read, batches([p for p in wanted if p.id not in known], size=lambda p: len(p.jpeg))))
        self._tell("")
        if ended_early:
            self.notice = f"Reading ended early. {problem}"
        elif problem and not self.results:
            self.notice = str(problem)
        elif unsaved:
            self.notice = "Some screenshots could not be saved on this Mac, so Kal won't find them later."
        place = {image_id: n for n, (image_id, _) in enumerate(self.queue)}
        self.results.sort(key=lambda result: place[result.image_id])  # calls finish in any order
        self.topics = group_topics(self.results)
        self._close_folder()
        self._go("reading", "topics")

    def _plan(self, topics: list[Topic], prefs: Prefs) -> None:
        so_far = (0, 0)
        self.searches, self.searching = [], set()
        self._tell("Planning with sarvam-105b")
        try:
            search = self._services.make_search()

            def told(query: str, sites: list[str]) -> list[dict]:
                with self._lock:
                    place = len(self.searches)
                    self.searches.append(query)
                    self.searching.add(place)
                self._tell("Planning with sarvam-105b", *so_far)
                try:
                    return search(query, sites)
                finally:
                    with self._lock:
                        self.searching.discard(place)
                    self._changed()

            def progress(done: int, total: int) -> None:
                nonlocal so_far
                so_far = (done, total)
                self._tell("Planning with sarvam-105b", done, total)

            roadmap = plan(self.client, topics, told, self._services.link_opens,
                           lambda: self.stage == "stopped", progress)
        except (PlannerStopped, SarvamError, SearchBlocked, BudgetExceeded, MissingKey) as error:
            self.notice = str(error)
            self._go("planning", "topics")
            return
        self.schedule = build_schedule(roadmap.steps, prefs, self._services.now())
        self.items = make_items(topics, roadmap.steps, self.schedule)
        self.roadmap, self.topics = roadmap, topics
        images = {topic.id: topic.image_ids for topic in topics}
        for step in roadmap.steps:
            self._remember(lambda library: library.set_plan(images[step.topic_id], step.outcome, step.resources))
        if roadmap.missing:
            left = [topic.title for topic in topics if topic.id in roadmap.missing]
            self.notice = f"Not planned, so not in this roadmap: {', '.join(left)}. {roadmap.problem}"
        self.ticked, self.over_limit = within_limit(self.items, MAX_ITEMS)
        self._go("planning", "roadmap")

    def _remember(self, use: Callable[[Library], object]):
        """Uses the saved library. A run goes on without it, because it is only for finding things later."""
        try:
            return use(self._services.library)
        except LibraryError as error:
            log.warning("%s", error)
            return None

    def _work(self, job: Callable[[], None], back_to: str) -> None:
        def safely():
            try:
                job()
            except _Stopped:
                pass
            except Exception as error:  # the page must never hang on "working"
                log.error("Unexpected %s", type(error).__name__)
                with self._lock:
                    if self.stage in WORKING:
                        self.stage = "stopped"
                        self.notice = "Something went wrong, so the run was stopped. Start again."
                self._changed()
                self._close_folder()

        self._worker = threading.Thread(target=safely, daemon=True)
        self._worker.start()

    def _tell(self, what: str, done: int = 0, total: int = 0) -> None:
        if self.stage == "stopped":
            raise _Stopped
        self.progress = (what, done, total)
        self._changed()

    def _changed(self) -> None:
        with self._news:
            self._changes += 1
            self._news.notify_all()

    def _move(self, start: str, end: str) -> bool:
        with self._lock:
            if self.stage != start:
                return False
            self.stage = end
        self._changed()
        return True

    def _go(self, start: str, end: str) -> None:
        if not self._move(start, end):
            raise _Stopped

    def _close_folder(self) -> None:
        gate, self._gate = self._gate, None
        if gate:
            gate.revoke()


def last_added(runs: Path) -> tuple[Path | None, int]:
    """The newest run that still has items to undo, and how many."""
    for journal in sorted((runs / "added").glob("*.json"), reverse=True):
        if count := _added(journal):
            return journal, count
    return None, 0


def undo_last(services: Services) -> str:
    journal, _ = last_added(services.runs)
    return _undo(services, journal) if journal else ""


def _undo(services: Services, journal: Path) -> str:
    try:
        message = f"Removed {undo(services.make_store(), journal)} items."
    except StoreError as error:
        return str(error)
    if not _added(journal):
        try:
            services.library.clear_sessions(journal.stem)
        except LibraryError as error:
            log.warning("%s", error)
    return message


def _added(journal: Path) -> int:
    try:
        return added_count(journal)
    except StoreError:
        return 0

