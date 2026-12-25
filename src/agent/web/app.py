"""The approval pages: folder, images, topics, roadmap, done.

    uv run kal-agent
"""
import calendar
import json
import re
import secrets
import subprocess
import sys
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

from flask import Flask, Response, abort, redirect, render_template, request, stream_with_context
from werkzeug.datastructures import MultiDict

from ..apple.items import topic_of
from ..apple.journal import MAX_ITEMS
from ..apple.store import AppleStore
from ..keys import MissingKey, get_key
from ..models import GENRES, Prefs, ReadResult, Topic
from ..paths import CACHE, RUNS
from ..planning.links import link_opens
from ..planning.scheduler import check_prefs
from ..planning.search import Searcher
from ..sarvam_api.budget import Budget, BudgetExceeded
from ..sarvam_api.client import SarvamClient
from ..screenshots.privacy import check_image
from ..screenshots.reader import MAX_TOPIC
from .local import protect, serve
from .run import WORKING, Run, Services, last_added, undo_last

HEARTBEAT = 15  # seconds. A quiet connection is checked this often, so a closed page is noticed.
STEPS = {"folder": "Folder", "images": "Images", "topics": "Topics", "roadmap": "Roadmap", "done": "Done"}
STEP_OF = {"choosing": "folder", "checking": "folder", "reading": "images", "planning": "topics"}


def create_app(services: Services, token: str) -> Flask:
    app = Flask(__name__)
    protect(app, token, "kal-agent")
    state = {"run": Run(services)}
    app.current_run = lambda: state["run"]

    def page(run: Run, stage: str = ""):
        stage = stage or run.stage  # read once: background work can change it while the page is being made
        working = stage in WORKING
        notice = run.notice
        if not working:
            run.notice = ""
        return render_template(f"{'working' if working else stage}.html", run=run, stage=stage, working=working,
                               notice=notice, steps=STEPS, step=STEP_OF.get(stage, stage),
                               spent=_spent(run.client.budget), **_details(run, stage, services))

    def on_this_run(action):
        """Runs an action from a form, unless the form belongs to an earlier run."""
        run = state["run"]
        if request.form.get("run") != run.id:
            run.notice = "That page was out of date, so nothing was done. This is the current one."
        else:
            action(run)
        return redirect("/", 303)

    @app.get("/")
    def show():
        return page(state["run"])

    @app.get("/events")
    def events():
        """Sends the progress page again each time something changes, until the next step is ready."""
        run = state["run"]

        def stream():
            seen = -1
            while (stage := run.stage) in WORKING:
                latest = run.wait_for_change(seen, HEARTBEAT)
                if latest == seen:
                    yield ": still here\n\n"
                elif (stage := run.stage) in WORKING:
                    seen = latest
                    yield f"event: page\ndata: {json.dumps(page(run, stage))}\n\n"
            yield "event: next\ndata: null\n\n"

        return Response(stream_with_context(stream()), mimetype="text/event-stream")

    @app.get("/image/<image_id>")
    def image(image_id):
        found = state["run"].pictures.get(image_id)
        return (found.jpeg, {"Content-Type": "image/jpeg"}) if found else abort(404)

    @app.get("/thumb/<image_id>")
    def thumb(image_id):
        found = state["run"].pictures.get(image_id)
        return (found.preview, {"Content-Type": "image/jpeg"}) if found else abort(404)

    @app.post("/folder")
    def folder():
        return on_this_run(Run.choose_folder)

    @app.post("/images")
    def images():
        return on_this_run(lambda run: run.approve_images(request.form.getlist("image")))

    @app.post("/topics")
    def topics():
        def approve(run):
            if run.stage != "topics":
                return
            run.form = request.form
            try:
                if (moved := _read_moves(run.results, request.form)) or "move" in request.form:
                    _move(run, moved, request.form)
                    return
                run.approve_topics(_read_topics(run.topics, request.form), _read_prefs(request.form, services.now()))
            except ValueError as error:
                run.notice = str(error)
        return on_this_run(approve)

    @app.post("/items")
    def items():
        def approve(run):
            run.ticked = set(request.form.getlist("item"))
            run.approve_items(request.form.getlist("item"))
        return on_this_run(approve)

    @app.post("/undo")
    def undo():
        def take_back(run):
            if run.stage == "folder":
                run.notice = undo_last(services)
            else:
                run.undo()
        return on_this_run(take_back)

    @app.post("/stop")
    def stop():
        return on_this_run(Run.stop)

    @app.post("/restart")
    def restart():
        def fresh(run):
            if not run.working:
                run.stop()
                state["run"] = Run(services)
        return on_this_run(fresh)

    @app.template_filter("day")
    def day(when):
        return f"{when:%a %-d %b}"

    @app.template_filter("clock")
    def clock(when):
        return f"{when:%-I:%M %p}".lower()

    @app.template_filter("tone")
    def tone(genre):
        """The colour class for a category."""
        return "tone-" + re.sub(r"[^a-z]+", "-", genre.lower())

    return app


def _details(run: Run, stage: str, services: Services) -> dict:
    """What only one page needs."""
    if stage in ("checking", "reading"):
        return {"rows": _rows(run, stage)}
    if stage == "folder":
        return {"tomorrow": services.now() + timedelta(days=1), "undoable": last_added(services.runs)[1]}
    if stage == "images":
        flagged = [p for p in run.pictures.values() if p.reasons]
        return {"plain": [p for p in run.pictures.values() if not p.reasons], "flagged": flagged,
                "most": sum(p.cost for p in run.pictures.values())}
    if stage == "topics":
        return {"form": run.form or _first_form(run.topics, services.now()), "genres": GENRES,
                "sorted": [(genre, found) for genre in GENRES
                           if (found := [r for r in run.results if r.genre == genre])],
                "weekdays": list(enumerate(calendar.day_abbr)), "longest_title": MAX_TOPIC}
    if stage == "roadmap":
        titles = {topic.id: topic for topic in run.topics}
        sessions = defaultdict(list)
        for session in run.schedule.sessions:
            sessions[session.topic_id].append(session)
        fits = [step for step in run.roadmap.steps if step.topic_id in sessions]
        return {"topics": titles, "sessions": sessions, "fits": fits,
                "left_out": [step for step in run.roadmap.steps if step.topic_id not in sessions],
                "months": _months(run.schedule.sessions, titles),
                "max_items": MAX_ITEMS, "deadline": date.fromisoformat(run.form["deadline"])}
    if stage == "done":
        added = [item for item in run.items if item.key in run.ticked]
        chosen = {topic_of(item) for item in added}
        return {"not_added": [title for title in dict.fromkeys(map(topic_of, run.items)) if title not in chosen],
                "first": min((item for item in added if item.kind == "event"), key=lambda i: i.start, default=None),
                "events": sum(item.kind == "event" for item in added),
                "reminders": sum(item.kind == "reminder" for item in added)}
    return {}


def _rows(run: Run, stage: str) -> list[dict]:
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
        rows.append({"id": image_id, "state": state, "now": image_id in busy, "shown": image_id in run.pictures,
                     "title": (result.topic or result.summary) if result else name,
                     "genre": result.genre if result else ""})
    return rows


def _months(sessions, topics: dict[str, Topic]) -> list[dict]:
    """Calendar pages from the first session to the last."""
    if not sessions:
        return []
    on = {session.start.date(): topics[session.topic_id] for session in sessions}
    first, last = min(on), max(on)
    months, month = [], first.replace(day=1)
    while month <= last:
        months.append({"name": f"{month:%B %Y}", "weeks": [
            [{"day": d.day, "topic": on.get(d), "ours": d.month == month.month} for d in week]
            for week in calendar.Calendar().monthdatescalendar(month.year, month.month)]})
        month = (month + timedelta(days=32)).replace(day=1)
    return months


def _spent(budget) -> dict:
    try:
        return {"run": budget.run_spent, "total": budget.total_spent, "cap": budget.total_cap,
                "warning": budget.warning}
    except BudgetExceeded as error:
        return {"run": budget.run_spent, "problem": str(error)}


def _first_form(topics: list[Topic], now: datetime) -> MultiDict:
    start = now.date() + timedelta(days=1)
    form = MultiDict({"start": start.isoformat(), "deadline": (start + timedelta(weeks=4)).isoformat(),
                      "start_time": "19:00", "session_minutes": "60", "hours_per_week": "3"})
    form.setlist("days", ["0", "2", "4"])
    form.setlist("keep", [topic.id for topic in topics])
    return form


def _read_moves(results: list[ReadResult], form: MultiDict) -> dict[str, str]:
    """The screenshots whose category was changed on the page."""
    moved = {}
    for result in results:
        genre = form.get(f"category-{result.image_id}", result.genre)
        if genre not in GENRES:
            raise ValueError("Pick a category from the list for every screenshot.")
        if genre != result.genre:
            moved[result.image_id] = genre
    return moved


def _move(run: Run, moved: dict[str, str], form: MultiDict) -> None:
    """Moves screenshots, keeping the titles, ticks and study times on the page."""
    keep = set(form.getlist("keep"))
    unticked = {image_id for topic in run.topics if topic.id not in keep for image_id in topic.image_ids}
    run.sort_again({topic.id: _title(topic, form) for topic in run.topics}, moved)
    # topics are numbered afresh, so the old numbers in the form no longer fit
    run.form = MultiDict([(name, value) for name, value in form.items(multi=True)
                          if name != "keep" and not name.startswith(("title-", "category-"))])
    run.form.setlist("keep", [t.id for t in run.topics if not set(t.image_ids) <= unticked - moved.keys()])
    if not moved:
        run.notice = "No screenshots were moved. Change a category first."
    else:
        count = f"{len(moved)} screenshot{'' if len(moved) == 1 else 's'}"
        run.notice = f"Moved {count}. Check your topics" + (", then plan." if "move" not in form else ".")


def _title(topic: Topic, form: MultiDict) -> str:
    return " ".join(form.get(f"title-{topic.id}", "").split())[:MAX_TOPIC]


def _read_topics(topics: list[Topic], form: MultiDict) -> list[Topic]:
    keep = set(form.getlist("keep"))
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


def _read_prefs(form: MultiDict, now: datetime) -> Prefs:
    def read(name, convert, message):
        try:
            return convert(form.get(name, ""))
        except ValueError:
            raise ValueError(message) from None

    prefs = Prefs(
        start=read("start", date.fromisoformat, "Enter a start date."),
        deadline=read("deadline", date.fromisoformat, "Enter a deadline date."),
        days={int(day) for day in form.getlist("days") if day.isdecimal()},
        start_time=read("start_time", time.fromisoformat, "Enter a start time."),
        session_minutes=read("session_minutes", int, "Session length must be a whole number of minutes."),
        hours_per_week=read("hours_per_week", float, "Hours a week must be a number."))
    check_prefs(prefs)
    if prefs.deadline < now.date():
        raise ValueError("The deadline has already passed.")
    return prefs


def _ask_for_folder() -> Path | None:
    """The macOS folder picker. None if the user cancels."""
    answer = subprocess.run(
        ["osascript", "-e", "activate", "-e",
         'POSIX path of (choose folder with prompt "Pick the folder of screenshots to read")'],
        capture_output=True, text=True)
    return Path(answer.stdout.rstrip("\n")) if answer.returncode == 0 and answer.stdout.strip() else None


def main() -> None:
    try:
        for name in ("sarvam", "tavily"):
            get_key(name)
    except MissingKey as error:
        sys.exit(str(error))
    token = secrets.token_urlsafe(24)
    services = Services(
        pick_folder=_ask_for_folder, check_image=check_image,
        make_client=lambda: SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json")),
        make_search=lambda: Searcher(get_key("tavily"), CACHE / "search").search,
        link_opens=link_opens, make_store=AppleStore, runs=RUNS, now=datetime.now)
    serve(create_app(services, token), token, "Opening Kal Dekhte Hain in your browser.",
          "Closed. Items you added stay in Reminders and Calendar.")
