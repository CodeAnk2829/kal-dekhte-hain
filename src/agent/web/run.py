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
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from ..apple.items import make_items
from ..apple.journal import MAX_ITEMS, added_count, undo, write_items
from ..apple.store import StoreError
from ..keys import MissingKey
from ..models import NOT_STUDY, Item, Prefs, ReadResult, Schedule, Topic
from ..planning.planner import PlannerStopped, PlanResult, plan
from ..planning.scheduler import build_schedule
from ..planning.search import SearchBlocked
from ..sarvam_api.budget import BudgetExceeded
from ..sarvam_api.client import BadOutput, SarvamError
from ..screenshots.folder_gate import AccessDenied, FolderGate
from ..screenshots.reader import (READER_MODEL, build_messages, group_topics, make_preview, prepare_image, read_image,
                                  request_options)

WORKING = ("choosing", "checking", "reading", "planning")
FAILURES_IN_A_ROW = 3  # then Sarvam is probably down, or the key is wrong

log = logging.getLogger(__name__)


@dataclass
class Services:
    """Everything outside this app, so tests can use stand-ins."""
    pick_folder: Callable[[], Path | None]
    check_image: Callable[[bytes], tuple[str, list[str]]]
    make_client: Callable[[], object]
    make_search: Callable[[], Callable[[str, list[str]], list[dict]]]
    link_opens: Callable[[str], bool]
    make_store: Callable[[], object]
    runs: Path
    now: Callable[[], datetime]


@dataclass(frozen=True)
class Picture:
    id: str
    name: str
    text: str  # read on this Mac
    reasons: list[str]  # why it looks private
    jpeg: bytes  # what would be sent
    cost: float  # at most
    preview: bytes  # a small copy for lists


class _Stopped(Exception):
    pass


class Run:
    def __init__(self, services: Services):
        self.id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(8)}"
        self.stage = "folder"
        self.notice = ""  # one message for the next page
        self.progress = ("", 0, 0)  # what, done, total
        self.queue: list[tuple[str, str]] = []  # id and name of each image being checked or read
        self.searches: list[str] = []  # what the planner has looked for
        self.searching = False
        self.pictures: dict[str, Picture] = {}
        self.ticked: set[str] = set()
        self.skipped: list[tuple[str, str]] = []  # name, why
        self.results: list[ReadResult] = []
        self.topics: list[Topic] = []
        self.form = None  # the topics form as last sent
        self.roadmap: PlanResult | None = None
        self.schedule: Schedule | None = None
        self.items: list[Item] = []
        self.client = services.make_client()
        self._services = services
        self._gate: FolderGate | None = None
        self._lock = threading.Lock()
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
            results.append(replace(result, genre=genre, is_study=genre != NOT_STUDY,
                                   topic=title_of.get(result.image_id, result.topic)))
        with self._lock:
            if self.stage == "topics":
                self.results, self.topics = results, group_topics(results)

    def approve_topics(self, topics: list[Topic], prefs: Prefs) -> None:
        if self._move("topics", "planning"):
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

    def undo(self) -> None:
        self.notice = _undo(self._services, self.journal)

    def stop(self) -> None:
        """Ends the run at once. A reply already on its way is thrown away."""
        with self._lock:
            if self.stage in ("folder", "done", "stopped"):
                return
            self.stage = "stopped"
        self._close_folder()

    def wait(self) -> None:
        """Until background work has ended. For tests."""
        if self._worker:
            self._worker.join(10)

    # Background work

    def _check_images(self) -> None:
        try:
            found = self._gate.list_images()
            self.queue = [(ref.id, ref.name) for ref in found]
            for n, ref in enumerate(found):
                self._tell("Checking images on this Mac", n, len(found))
                try:
                    data = self._gate.read_bytes(ref.name)
                    text, reasons = self._services.check_image(data)
                    jpeg = prepare_image(data)
                    cost = self.client.estimate(READER_MODEL, build_messages(jpeg, text),
                                                max_tokens=request_options(READER_MODEL)["max_tokens"],
                                                response_format=request_options(READER_MODEL)["response_format"])
                except (AccessDenied, ValueError) as error:
                    self.skipped.append((ref.name, str(error)))
                    continue
                self.pictures[ref.id] = Picture(ref.id, ref.name, text, reasons, jpeg, cost,
                                                make_preview(jpeg))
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
        wanted = [p for p in self.pictures.values() if p.id in self.ticked]
        self.queue = [(p.id, p.name) for p in wanted]
        in_a_row = 0
        for n, picture in enumerate(wanted):
            self._tell("Reading images with gemma4", n, len(wanted))
            try:
                data = self._gate.read_bytes(picture.name)  # refused if it changed since it was shown
                self.results.append(read_image(self.client, data, picture.text, picture.id))
                in_a_row = 0
            except (AccessDenied, ValueError, BadOutput) as error:
                self.skipped.append((picture.name, str(error)))
            except (SarvamError, BudgetExceeded) as error:
                self.skipped.append((picture.name, str(error)))
                in_a_row += 1
                if isinstance(error, BudgetExceeded) or in_a_row == FAILURES_IN_A_ROW:
                    self.skipped += [(p.name, "not sent") for p in wanted[n + 1:]]
                    self.notice = f"Reading ended early. {error}"
                    break
        self._tell("")
        self.topics = group_topics(self.results)
        self._close_folder()
        self._go("reading", "topics")

    def _plan(self, topics: list[Topic], prefs: Prefs) -> None:
        so_far = (0, 0)
        self.searches = []
        self._tell("Planning with sarvam-105b")
        try:
            search = self._services.make_search()

            def told(query: str, sites: list[str]) -> list[dict]:
                self._tell("Planning with sarvam-105b", *so_far)
                self.searches.append(query)
                self.searching = True
                try:
                    return search(query, sites)
                finally:
                    self.searching = False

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
        if roadmap.missing:
            left = [topic.title for topic in topics if topic.id in roadmap.missing]
            self.notice = f"Not planned, so not in this roadmap: {', '.join(left)}. {roadmap.problem}"
        self.ticked = {item.key for item in self.items[:MAX_ITEMS]}
        self._go("planning", "roadmap")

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
                self._close_folder()

        self._worker = threading.Thread(target=safely, daemon=True)
        self._worker.start()

    def _tell(self, what: str, done: int = 0, total: int = 0) -> None:
        if self.stage == "stopped":
            raise _Stopped
        self.progress = (what, done, total)

    def _move(self, start: str, end: str) -> bool:
        with self._lock:
            if self.stage != start:
                return False
            self.stage = end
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
        return f"Removed {undo(services.make_store(), journal)} items."
    except StoreError as error:
        return str(error)


def _added(journal: Path) -> int:
    try:
        return added_count(journal)
    except StoreError:
        return 0

