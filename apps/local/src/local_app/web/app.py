"""The app: gives the pages what to show as JSON, and passes on what the user approves.

    uv run kal-agent
"""
import secrets
import sys
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from agent.keys import MissingKey
from agent.library.kal import Chat
from agent.library.store import LibraryError
from agent.library.voice import MOST_BYTES
from agent.planning.links import link_opens
from agent.planning.search import Searcher
from agent.run import Run, Services, undo_last
from agent.sarvam_api.budget import Budget, BudgetExceeded
from agent.sarvam_api.client import SarvamClient, SarvamError

from ..paths import CACHE, RUNS
from ..platforms.macos.calendar import AppleStore
from ..platforms.macos.folder_picker import ask_for_folder
from ..platforms.macos.keychain import get_key
from ..platforms.macos.text import check_image
from .forms import approve_topics
from .local import new_app, protect, serve
from .state import (Action, ChatState, Forget, Heard, ImagesChosen, ItemsChosen, Question, SavedDetails, Speak, State,
                    TopicsChosen, chat_of, saved_details, state_of)

PAGES = Path(__file__).parent / "static"  # built from packages/ui
HEARTBEAT = 1  # seconds. A quiet connection is checked this often, so a closed page or app is noticed.


def create_app(services: Services, token: str) -> FastAPI:
    app = new_app()
    protect(app, token, "kal-agent")
    app.state.run = Run(services)
    library = services.library

    def new_chat() -> Chat:
        return Chat(library, services.make_client, services.now)

    app.state.chat = new_chat()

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
        """From this run, or kept from an earlier one."""
        found = app.state.run.pictures.get(image_id)
        try:
            jpeg = getattr(found, part) if found else library.jpeg(image_id)
        except LibraryError:
            jpeg = None
        if not jpeg:
            raise HTTPException(404)
        return Response(jpeg, media_type="image/jpeg")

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

    # Kal, who finds saved screenshots. This works at every step, and changes nothing in a run.

    @app.get("/api/chat")
    def chat() -> ChatState:
        return chat_of(app.state.chat, library)

    @app.post("/api/chat/ask")
    def ask(sent: Question) -> ChatState:
        chat, problem = app.state.chat, ""
        try:
            if sent.question.strip() and library.count():
                chat.ask(sent.question, sent.heard)
        except (SarvamError, BudgetExceeded, LibraryError, MissingKey) as error:
            problem = str(error)
        return chat_of(chat, library, problem)

    @app.post("/api/chat/hear")
    def hear(wav: bytes = Depends(recording)) -> Heard:
        try:
            question, language = app.state.chat.hear(wav)
        except (SarvamError, BudgetExceeded, MissingKey) as error:
            return Heard(question="", language="", problem=str(error))
        return Heard(question=question, language=language, problem="")

    @app.post("/api/chat/speak")
    def speak(sent: Speak) -> Response:
        """Reads out one of Kal's own answers, and nothing else."""
        try:
            return Response(app.state.chat.speak(sent.turn), media_type="audio/wav")
        except IndexError:
            raise HTTPException(404) from None
        except (SarvamError, BudgetExceeded, MissingKey) as error:
            return JSONResponse({"problem": str(error)}, 503)

    @app.post("/api/chat/clear")
    def clear() -> ChatState:
        app.state.chat = new_chat()
        return chat_of(app.state.chat, library)

    @app.get("/api/saved/{image_id}")
    def saved(image_id: str) -> SavedDetails:
        try:
            found = saved_details(library, image_id)
        except LibraryError:
            found = None
        if not found:
            raise HTTPException(404)
        return found

    @app.post("/api/saved/forget")
    def forget(sent: Forget) -> ChatState:
        try:
            library.forget(sent.id)
        except LibraryError as error:
            return chat_of(app.state.chat, library, str(error))
        return chat_of(app.state.chat, library)

    return app


async def recording(request: Request) -> bytes:
    """The sound that was sent. Stops reading as soon as it is too long."""
    sound = bytearray()
    async for part in request.stream():
        sound += part
        if len(sound) > MOST_BYTES:
            raise HTTPException(413)
    return bytes(sound)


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
