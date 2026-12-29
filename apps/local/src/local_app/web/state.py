"""What the pages show, taken from a run. The pages get this as JSON and decide nothing themselves.

packages/ui/src/api-types.ts is made from these classes. After changing them, run:
    uv run python -m local_app.web.types
"""
import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent.calendar.items import topic_of
from agent.calendar.journal import MAX_ITEMS
from agent.library.kal import MAX_QUESTION, Chat
from agent.library.search import Wanted, times_wanted
from agent.library.store import Library, LibraryError, SavedShot, StudyTime
from agent.models import GENRES, ReadResult, Topic
from agent.run import WORKING, Run, Services, last_added
from agent.sarvam_api.budget import BudgetExceeded
from agent.screenshots.reader import MAX_TOPIC

SURE = 1.0  # gemma4 says this for nearly every image, right or wrong, so anything less is worth a look


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# What a page sends

class Action(Strict):
    run: str  # the run the page was showing


class ImagesChosen(Action):
    images: list[str]


class When(Strict):
    """As typed, so a mistake can be explained and kept on the page."""
    days: list[int]  # Monday is 0
    start: str
    deadline: str
    start_time: str
    session_minutes: str
    hours_per_week: str


class TopicsForm(Strict):
    keep: list[str]
    titles: dict[str, str]
    categories: dict[str, str]
    when: When
    move: bool  # only move screenshots, don't plan yet


class TopicsChosen(Action):
    form: TopicsForm


class ItemsChosen(Action):
    items: list[str]


class Question(Strict):
    question: str = Field(max_length=MAX_QUESTION)
    heard: str = Field("", max_length=10)  # the language, if it was spoken


class Speak(Strict):
    turn: int


class Forget(Strict):
    id: str


# What a page shows

class Skipped(Strict):
    name: str
    why: str


class FolderPage(Strict):
    kind: Literal["folder"] = "folder"
    tomorrow: date
    undoable: int


class ImageRow(Strict):
    id: str
    title: str
    genre: str
    state: Literal["Waiting", "Checking", "Checked", "Reading", "Read", "Skipped"]
    shown: bool


class SearchRow(Strict):
    query: str
    now: bool


class WorkingPage(Strict):
    kind: Literal["working"] = "working"
    stage: Literal["choosing", "checking", "reading", "planning"]
    what: str
    done: int
    total: int
    rows: list[ImageRow]
    searches: list[SearchRow]  # newest first


class ImageToSend(Strict):
    id: str
    name: str
    reasons: list[str]
    known: bool  # read before, so it won't be sent again


class ImagesPage(Strict):
    kind: Literal["images"] = "images"
    flagged: list[ImageToSend]
    plain: list[ImageToSend]
    ticked: list[str]
    most: float
    skipped: list[Skipped]


class TopicRow(Strict):
    id: str
    title: str
    genre: str
    summary: str
    image_ids: list[str]


class Screenshot(Strict):
    id: str
    name: str
    label: str
    genre: str


class TopicsPage(Strict):
    kind: Literal["topics"] = "topics"
    topics: list[TopicRow]
    screenshots: list[Screenshot]  # in the order of the categories
    sorting_open: bool
    genres: list[str]
    longest_title: int
    form: TopicsForm
    skipped: list[Skipped]


class Link(Strict):
    title: str
    url: str
    why: str


class PlanItem(Strict):
    key: str
    kind: Literal["event", "reminder"]
    start: datetime
    end: datetime | None
    ticked: bool


class PlanStep(Strict):
    title: str
    genre: str
    outcome: str
    hours: float
    links: list[Link]
    first: datetime | None
    last: datetime | None
    items: list[PlanItem]


class ShotDetails(Strict):
    """A screenshot that was read, and what became of it."""
    id: str
    title: str
    genre: str
    summary: str
    author: str
    link: str  # shown in the post, so nobody has checked it
    saved: datetime
    unsure: bool
    topic: str  # the title of its step in the plan, if any


class StudySlot(Strict):
    start: datetime
    end: datetime | None  # not known for one added by an older version


class TopicFacts(Strict):
    """What was asked about a topic in the chat, taken from what is saved and not from Kal's words."""
    title: str
    planned: bool
    links: list[Link] | None  # None if resources weren't asked about
    study: list[StudySlot] | None  # in the calendar, or None if that wasn't asked about
    finish: datetime | None  # the reminder


class ChatTurn(Strict):
    question: str
    message: str
    words_only: bool
    can_speak: bool  # Sarvam can read this language out
    shots: list[ShotDetails]
    facts: list[TopicFacts]


class Heard(Strict):
    """A spoken question as text."""
    question: str
    language: str
    problem: str  # why there is no question


class ChatState(Strict):
    turns: list[ChatTurn]
    saved: int  # how many screenshots can be found
    longest_question: int
    problem: str  # why the last question has no answer, or why nothing can be found


class SavedDetails(Strict):
    """A screenshot from the library, which may be from an earlier run."""
    shot: ShotDetails
    goal: str
    links: list[Link]
    study: list[StudySlot]  # in the calendar
    others: list[ShotDetails]  # on the same topic


class Day(Strict):
    day: int
    title: str
    genre: str


class Month(Strict):
    name: str
    weeks: list[list[Day | None]]


class RoadmapPage(Strict):
    kind: Literal["roadmap"] = "roadmap"
    fits: list[PlanStep]
    left_out: list[PlanStep]
    months: list[Month]
    deadline: date
    shots: list[ShotDetails]  # in the order of the categories
    over_limit: list[str]
    max_items: int
    item_count: int
    added: int


class FirstSession(Strict):
    title: str
    start: datetime
    end: datetime


class DonePage(Strict):
    kind: Literal["done"] = "done"
    added: int
    first: FirstSession | None
    events: int
    reminders: int
    not_added: list[str]
    steps: list[PlanStep]
    shots: list[ShotDetails]


class StoppedPage(Strict):
    kind: Literal["stopped"] = "stopped"
    added: int


class Spent(Strict):
    run: float
    total: float
    cap: float
    warning: bool
    problem: str


class State(Strict):
    run: str
    version: int  # goes up with each change, so an older reply can't replace a newer one
    notice: str
    spent: Spent
    page: Annotated[FolderPage | WorkingPage | ImagesPage | TopicsPage | RoadmapPage | DonePage | StoppedPage,
                    Field(discriminator="kind")]


def state_of(run: Run, services: Services) -> State:
    version = run.wait_for_change(-1, 0)
    stage = run.stage  # read once: background work can change it while this is being made
    page = _working(run, stage) if stage in WORKING else _PAGES[stage](run, services)
    return State(run=run.id, version=version, notice=run.notice, spent=_spent(run.client.budget), page=page)


def first_form(topics: list[Topic], now: datetime) -> TopicsForm:
    start = now.date() + timedelta(days=1)
    return TopicsForm(
        keep=[topic.id for topic in topics], titles={}, categories={}, move=False,
        when=When(days=[0, 2, 4], start=start.isoformat(), deadline=(start + timedelta(weeks=4)).isoformat(),
                  start_time="19:00", session_minutes="60", hours_per_week="3"))


def _folder(run: Run, services: Services) -> FolderPage:
    return FolderPage(tomorrow=services.now().date() + timedelta(days=1), undoable=last_added(services.runs)[1])


def _working(run: Run, stage: str) -> WorkingPage:
    what, done, total = run.progress
    searches = list(run.searches) if stage == "planning" else []
    return WorkingPage(
        stage=stage, what=what, done=done, total=total,
        rows=_rows(run, stage) if stage in ("checking", "reading") else [],
        searches=[SearchRow(query=query, now=n in run.searching) for n, query in enumerate(searches)][::-1])


def _rows(run: Run, stage: str) -> list[ImageRow]:
    """Each image being checked or read, and how far it has got."""
    doing, finished = ("Checking", "Checked") if stage == "checking" else ("Reading", "Read")
    read = {result.image_id: result for result in list(run.results)}
    kept = read if stage == "reading" else dict(run.pictures)
    busy, skipped = set(run.busy), {name for name, _ in list(run.skipped)}
    rows = []
    for image_id, name in run.queue:
        state = (doing if image_id in busy else finished if image_id in kept
                 else "Skipped" if name in skipped else "Waiting")
        result = read.get(image_id)
        rows.append(ImageRow(id=image_id, state=state, shown=image_id in run.pictures,
                             title=(result.topic or result.summary) if result else name,
                             genre=result.genre if result else ""))
    return rows


def _images(run: Run, services: Services) -> ImagesPage:
    pictures = list(run.pictures.values())
    shown = [ImageToSend(id=p.id, name=p.name, reasons=p.reasons, known=p.known) for p in pictures]
    return ImagesPage(flagged=[p for p in shown if p.reasons], plain=[p for p in shown if not p.reasons],
                      ticked=sorted(run.ticked), most=sum(p.cost for p in pictures), skipped=_skipped(run))


def _topics(run: Run, services: Services) -> TopicsPage:
    form = run.form or first_form(run.topics, services.now())
    return TopicsPage(
        topics=[TopicRow(id=t.id, title=t.title, genre=t.genre, summary=t.summary, image_ids=t.image_ids)
                for t in run.topics],
        screenshots=[Screenshot(id=r.image_id, name=run.pictures[r.image_id].name, genre=genre,
                                label=r.topic or r.summary or "No topic found")
                     for genre in GENRES for r in run.results if r.genre == genre],
        sorting_open=not run.topics or form.move or run.notice.startswith("Moved"),
        genres=list(GENRES), longest_title=MAX_TOPIC, form=form, skipped=_skipped(run))


def _steps(run: Run) -> list[PlanStep]:
    topics = {topic.id: topic for topic in run.topics}
    sessions = defaultdict(list)
    for session in run.schedule.sessions:
        sessions[session.topic_id].append(session)
    items = defaultdict(list)
    for item in run.items:
        items[topic_of(item)].append(PlanItem(key=item.key, kind=item.kind, start=item.start, end=item.end,
                                              ticked=item.key in run.ticked))

    def shown(step) -> PlanStep:
        topic, mine = topics[step.topic_id], sessions.get(step.topic_id, [])
        return PlanStep(title=topic.title, genre=topic.genre, outcome=step.outcome, hours=step.hours,
                        links=[Link(title=r.title, url=r.url, why=r.why) for r in step.resources],
                        first=mine[0].start if mine else None, last=mine[-1].start if mine else None,
                        items=items.get(topic.title, []))

    return [shown(step) for step in run.roadmap.steps]


def _shots(run: Run) -> list[ShotDetails]:
    planned = {step.topic_id for step in run.roadmap.steps}
    topics = {image_id: topic for topic in run.topics for image_id in topic.image_ids}

    def shown(result: ReadResult) -> ShotDetails:
        topic = topics.get(result.image_id)
        return _details(result, run.pictures[result.image_id].saved, title=topic.title if topic else result.topic,
                        topic=topic.title if topic and topic.id in planned else "")

    return [shown(result) for genre in GENRES for result in run.results if result.genre == genre]


def _details(result: ReadResult, saved: datetime, title: str, topic: str = "") -> ShotDetails:
    source = result.visible_source or ""
    is_link = "://" in source or ("." in source and " " not in source)
    return ShotDetails(
        id=result.image_id, title=title or "No topic found", genre=result.genre, summary=result.summary,
        author="" if is_link else source, link=source if is_link else "", saved=saved,
        unsure=result.confidence < SURE, topic=topic)


def _saved(shot: SavedShot) -> ShotDetails:
    return _details(shot.result, shot.saved, title=shot.result.topic)


def chat_of(chat: Chat, library: Library, problem: str = "") -> ChatState:
    """The conversation, showing each screenshot as it is now. Ones removed since are left out."""
    try:
        shots = {shot.result.image_id: shot for shot in library.all()}
    except LibraryError as error:
        shots, problem = {}, str(error)
    return ChatState(
        turns=[ChatTurn(question=turn.question, message=turn.message, words_only=turn.words_only,
                        can_speak=bool(turn.spoken_in), shots=[_saved(shots[i]) for i in turn.ids if i in shots],
                        facts=_facts([shots[i] for i in turn.ids if i in shots], turn.wanted))
               for turn in list(chat.turns)],
        saved=len(shots), longest_question=MAX_QUESTION, problem=problem)


def _facts(shots: list[SavedShot], wanted: Wanted) -> list[TopicFacts]:
    """One for each topic, because its screenshots share a plan."""
    links, study = "resources" in wanted.about, "study_times" in wanted.about
    facts = []
    for shot in shots if links or study else []:
        on_those_days = times_wanted(shot, wanted) or shot.times
        fact = TopicFacts(
            title=shot.result.topic or "No topic found", planned=bool(shot.goal), links=_links(shot) if links else None,
            study=_slots(on_those_days) if study else None,
            finish=next((time.start for time in on_those_days if time.kind == "reminder"), None) if study else None)
        if fact not in facts:
            facts.append(fact)
    return facts


def _links(shot: SavedShot) -> list[Link]:
    return [Link(title=r.title, url=r.url, why=r.why) for r in shot.resources]


def _slots(times: list[StudyTime]) -> list[StudySlot]:
    return [StudySlot(start=time.start, end=time.end) for time in times if time.kind == "event"]


def saved_details(library: Library, image_id: str) -> SavedDetails | None:
    shots = library.all()
    shot = next((shot for shot in shots if shot.result.image_id == image_id), None)
    if not shot:
        return None

    def subject(one: SavedShot) -> tuple[str, str]:
        return one.result.genre, one.result.topic.casefold()

    return SavedDetails(
        shot=_saved(shot), goal=shot.goal, links=_links(shot), study=_slots(shot.times),
        others=[_saved(one) for one in shots if one is not shot and shot.result.is_study and subject(one) == subject(shot)])


def _roadmap(run: Run, services: Services) -> RoadmapPage:
    steps = _steps(run)
    return RoadmapPage(
        fits=[step for step in steps if step.first], left_out=[step for step in steps if not step.first],
        months=_months(run.schedule.sessions, {topic.id: topic for topic in run.topics}), shots=_shots(run),
        deadline=date.fromisoformat(run.form.when.deadline),
        over_limit=run.over_limit, max_items=MAX_ITEMS, item_count=len(run.items), added=run.added)


def _months(sessions, topics: dict[str, Topic]) -> list[Month]:
    """Calendar pages from the first session to the last. A day of another month is left empty."""
    if not sessions:
        return []
    on = {session.start.date(): topics[session.topic_id] for session in sessions}

    def shown(day: date, month: date) -> Day | None:
        if day.month != month.month:
            return None
        topic = on.get(day)
        return Day(day=day.day, title=topic.title if topic else "", genre=topic.genre if topic else "")

    first, last = min(on), max(on)
    months, month = [], first.replace(day=1)
    while month <= last:
        months.append(Month(name=f"{month:%B %Y}", weeks=[
            [shown(day, month) for day in week]
            for week in calendar.Calendar().monthdatescalendar(month.year, month.month)]))
        month = (month + timedelta(days=32)).replace(day=1)
    return months


def _done(run: Run, services: Services) -> DonePage:
    added = [item for item in run.items if item.key in run.ticked]
    chosen = {topic_of(item) for item in added}
    first = min((item for item in added if item.kind == "event"), key=lambda i: i.start, default=None)
    return DonePage(
        added=run.added, first=first and FirstSession(title=topic_of(first), start=first.start, end=first.end),
        events=sum(item.kind == "event" for item in added), reminders=sum(item.kind == "reminder" for item in added),
        not_added=[title for title in dict.fromkeys(map(topic_of, run.items)) if title not in chosen],
        steps=_steps(run), shots=_shots(run))


def _stopped(run: Run, services: Services) -> StoppedPage:
    return StoppedPage(added=run.added)


def _skipped(run: Run) -> list[Skipped]:
    return [Skipped(name=name, why=why) for name, why in run.skipped]


def _spent(budget) -> Spent:
    try:
        return Spent(run=budget.run_spent, total=budget.total_spent, cap=budget.total_cap,
                     warning=bool(budget.warning), problem="")
    except BudgetExceeded as error:
        return Spent(run=budget.run_spent, total=0, cap=0, warning=True, problem=str(error))


_PAGES = {"folder": _folder, "images": _images, "topics": _topics, "roadmap": _roadmap, "done": _done,
          "stopped": _stopped}
