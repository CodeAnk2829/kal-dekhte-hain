"""The app: gives the pages what to show as JSON, and passes on what the user approves.

    uv run kal-agent
"""
import secrets
import sys
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from agent.keys import MissingKey
from agent.planning.links import link_opens
from agent.planning.search import Searcher
from agent.run import Run, Services, undo_last
from agent.sarvam_api.budget import Budget
from agent.sarvam_api.client import SarvamClient

from ..paths import CACHE, RUNS
from ..platforms.macos.calendar import AppleStore
from ..platforms.macos.folder_picker import ask_for_folder
from ..platforms.macos.keychain import get_key
from ..platforms.macos.text import check_image
from .forms import approve_topics
from .local import new_app, protect, serve
from .state import Action, ImagesChosen, ItemsChosen, State, TopicsChosen, state_of

PAGES = Path(__file__).parent / "static"  # built from packages/ui
HEARTBEAT = 1  # seconds. A quiet connection is checked this often, so a closed page or app is noticed.


def create_app(services: Services, token: str) -> FastAPI:
    app = new_app()
    protect(app, token, "kal-agent")
    app.state.run = Run(services)

    def act(sent: Action, action: Callable[[Run], None]) -> State:
        """Does what a page asks, unless the page was showing an earlier run."""
        run = app.state.run
        if sent.run != run.id:
            run.notice = "That page was out of date, so nothing was done. This is the current one."
        else:
            run.notice = ""  # it has been seen
            action(run)
        return state_of(app.state.run, services)

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(PAGES / "index.html")

    app.mount("/assets", StaticFiles(directory=PAGES / "assets"))

    @app.get("/api/state")
    def state() -> State:
        return state_of(app.state.run, services)

    @app.get("/api/events")
    def events() -> StreamingResponse:
        """Sends the state each time something changes, until the next step is ready."""
        run = app.state.run

        def stream():
            seen = -1
            while not app.state.closing():
                latest = run.wait_for_change(seen, HEARTBEAT)
                if latest == seen:
                    yield ": still here\n\n"
                    continue
                seen, now = latest, state_of(run, services)
                yield f"data: {now.model_dump_json()}\n\n"
                if now.page.kind != "working":
                    return

        return StreamingResponse(stream(), media_type="text/event-stream")

    def picture(image_id: str, part: str) -> Response:
        found = app.state.run.pictures.get(image_id)
        if not found:
            raise HTTPException(404)
        return Response(getattr(found, part), media_type="image/jpeg")

    @app.get("/image/{image_id}")
    def image(image_id: str) -> Response:
        return picture(image_id, "jpeg")

    @app.get("/thumb/{image_id}")
    def thumb(image_id: str) -> Response:
        return picture(image_id, "preview")

    @app.post("/api/folder")
    def folder(sent: Action) -> State:
        def choose(run: Run) -> None:
            """Answers as soon as the window is open. The rest arrives as events."""
            if run.stage == "folder":
                before = run.wait_for_change(-1, 0)
                threading.Thread(target=run.choose_folder, daemon=True).start()
                run.wait_for_change(before, 5)
        return act(sent, choose)

    @app.post("/api/images")
    def images(sent: ImagesChosen) -> State:
        return act(sent, lambda run: run.approve_images(sent.images))

    @app.post("/api/topics")
    def topics(sent: TopicsChosen) -> State:
        return act(sent, lambda run: approve_topics(run, sent.form, services.now()))

    @app.post("/api/items")
    def items(sent: ItemsChosen) -> State:
        def approve(run: Run) -> None:
            if run.stage == "roadmap":
                run.ticked = set(sent.items)
                run.approve_items(sent.items)
        return act(sent, approve)

    @app.post("/api/undo")
    def undo(sent: Action) -> State:
        def take_back(run: Run) -> None:
            if run.stage == "folder":
                run.notice = undo_last(services)
            else:
                run.undo()
        return act(sent, take_back)

    @app.post("/api/stop")
    def stop(sent: Action) -> State:
        return act(sent, Run.stop)

    @app.post("/api/restart")
    def restart(sent: Action) -> State:
        def fresh(run: Run) -> None:
            if not run.working:
                run.stop()
                app.state.run = Run(services)
        return act(sent, fresh)

    return app


def main() -> None:
    try:
        for name in ("sarvam", "tavily"):
            get_key(name)
    except MissingKey as error:
        sys.exit(str(error))
    token = secrets.token_urlsafe(24)
    services = Services(
        pick_folder=ask_for_folder, check_image=check_image,
        make_client=lambda: SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json")),
        make_search=lambda: Searcher(get_key("tavily"), CACHE / "search").search,
        link_opens=link_opens, make_store=AppleStore, runs=RUNS, now=datetime.now)
    serve(create_app(services, token), token, "Opening Kal Dekhte Hain in your browser.",
          "Closed. Items you added stay in Reminders and Calendar.")
