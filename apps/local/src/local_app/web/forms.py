"""Reads the topics form: moved screenshots, corrected topics and study times."""
from dataclasses import replace
from datetime import date, datetime, time

from agent.models import GENRES, Prefs, ReadResult, Topic
from agent.planning.scheduler import check_prefs
from agent.run import Run
from agent.screenshots.reader import MAX_TOPIC

from .state import TopicsForm, When


def approve_topics(run: Run, form: TopicsForm, now: datetime) -> None:
    """Moves screenshots or starts planning. A mistake is explained, and the form is kept."""
    if run.stage != "topics":
        return
    run.form = form
    try:
        if (moved := _read_moves(run.results, form)) or form.move:
            _move(run, moved, form)
        else:
            run.approve_topics(_read_topics(run.topics, form), _read_prefs(form.when, now))
    except ValueError as error:
        run.notice = str(error)


def _read_moves(results: list[ReadResult], form: TopicsForm) -> dict[str, str]:
    """The screenshots whose category was changed on the page."""
    moved = {}
    for result in results:
        genre = form.categories.get(result.image_id, result.genre)
        if genre not in GENRES:
            raise ValueError("Pick a category from the list for every screenshot.")
        if genre != result.genre:
            moved[result.image_id] = genre
    return moved


def _move(run: Run, moved: dict[str, str], form: TopicsForm) -> None:
    """Moves screenshots, keeping the titles, ticks and study times on the page."""
    keep = set(form.keep)
    unticked = {image_id for topic in run.topics if topic.id not in keep for image_id in topic.image_ids}
    run.sort_again({topic.id: _title(topic, form) for topic in run.topics}, moved)
    # topics are numbered afresh, so the old numbers in the form no longer fit
    run.form = form.model_copy(update={
        "titles": {}, "categories": {},
        "keep": [t.id for t in run.topics if not set(t.image_ids) <= unticked - moved.keys()]})
    if not moved:
        run.notice = "No screenshots were moved. Change a category first."
    else:
        count = f"{len(moved)} screenshot{'' if len(moved) == 1 else 's'}"
        run.notice = f"Moved {count}. Check your topics" + ("." if form.move else ", then plan.")


def _title(topic: Topic, form: TopicsForm) -> str:
    return " ".join(form.titles.get(topic.id, "").split())[:MAX_TOPIC]


def _read_topics(topics: list[Topic], form: TopicsForm) -> list[Topic]:
    keep = set(form.keep)
    kept = []
    for topic in topics:
        if topic.id not in keep:
            continue
        title = _title(topic, form)
        if not title:
            raise ValueError("Every topic you keep needs a title.")
        kept.append(replace(topic, title=title))
    if not kept:
        raise ValueError("Keep at least one topic.")
    if len({topic.title.casefold() for topic in kept}) < len(kept):
        raise ValueError("Give each topic a different title, or untick one of them.")
    return kept


def _read_prefs(when: When, now: datetime) -> Prefs:
    def read(text, convert, message):
        try:
            return convert(text)
        except ValueError:
            raise ValueError(message) from None

    prefs = Prefs(
        start=read(when.start, date.fromisoformat, "Enter a start date."),
        deadline=read(when.deadline, date.fromisoformat, "Enter a deadline date."),
        days=set(when.days),
        start_time=read(when.start_time, time.fromisoformat, "Enter a start time."),
        session_minutes=read(when.session_minutes, int, "Session length must be a whole number of minutes."),
        hours_per_week=read(when.hours_per_week, float, "Hours a week must be a number."))
    check_prefs(prefs)
    if prefs.deadline < now.date():
        raise ValueError("The deadline has already passed.")
    return prefs
