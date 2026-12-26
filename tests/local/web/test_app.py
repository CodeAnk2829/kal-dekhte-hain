import json
import re
import threading
from datetime import date, datetime

import pytest

from agent.calendar.store import AccessNotGranted, StoreError
from agent.models import Step
from agent.planning.planner import PlanResult
from agent.planning.search import SearchBlocked
from agent.run import CALLS_AT_ONCE
from agent.sarvam_api.budget import BudgetExceeded
from agent.sarvam_api.client import BadOutput, SarvamError
from local_app.web.types import FILE, typescript
from tests.helpers import browser
from tests.local.web.fakes import FOUND, IMAGES, NOT_STUDY, STUDY, AppRun


@pytest.fixture
def app_run(tmp_path):
    return AppRun(tmp_path)


# Who can use the page

def test_needs_token_and_local_host(app_run):
    stranger = browser(app_run.app)
    for path in ("/", "/api/state", "/api/events", "/image/x", "/thumb/x", "/assets/x", "/openapi.json", "/?token=wrong"):
        assert stranger.get(path).status_code == 403
    assert stranger.post("/api/folder", json={"run": app_run.run.id}).status_code == 403
    # with the right token, so only the address can be the reason
    assert stranger.get("/?token=secret", headers={"Host": "evil.example"}).status_code == 403
    assert app_run.browser.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    reply = stranger.get("/?token=secret")
    assert reply.status_code == 302 and reply.headers["location"] == "/"
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_another_website_cannot_send_anything(app_run):
    for origin in ("http://localhost:9999", "https://evil.example", "null"):
        reply = app_run.browser.post("/api/folder", json={"run": app_run.run.id}, headers={"Origin": origin})
        assert reply.status_code == 403
    ours = app_run.browser.post("/api/stop", json={"run": app_run.run.id}, headers={"Origin": "http://127.0.0.1"})
    assert ours.status_code == 200


def test_every_answer_carries_the_rules(app_run):
    for reply in (app_run.browser.get("/"), app_run.browser.get("/api/state"), app_run.browser.get("/image/unknown"),
                  browser(app_run.app).get("/")):
        rules = reply.headers["content-security-policy"]
        assert rules.startswith("default-src 'none'")
        assert "script-src 'self';" in rules and "connect-src 'self';" in rules and "unsafe-eval" not in rules
        assert reply.headers["cache-control"] == "no-store" and reply.headers["x-content-type-options"] == "nosniff"


def test_the_page_loads_only_our_own_files(app_run):
    page = app_run.browser.get("/").text
    files = re.findall(r'(?:src|href)="([^"]+)"', page)
    assert files and all(re.fullmatch(r"/assets/[\w.-]+", name) for name in files)
    assert all(app_run.browser.get(name).status_code == 200 for name in files)
    assert re.findall(r"<script[^>]*>[^<]", page) == []


def test_action_from_an_older_run_does_nothing(app_run):
    app_run.pick_folder()
    app_run.browser.post("/api/images", json={"run": "old", "images": [app_run.image_id("study.png")]})
    assert "out of date" in app_run.notice and app_run.client.read == []


@pytest.mark.parametrize("sent", [{}, {"run": 5}, {"run": "x", "images": "all"}, {"run": "x", "images": [], "extra": 1}])
def test_anything_of_the_wrong_shape_is_refused(app_run, sent):
    app_run.pick_folder()
    assert app_run.browser.post("/api/images", json=sent).status_code == 422
    assert app_run.client.read == []


def test_page_types_match_the_server():
    """If this fails, run: uv run python -m local_app.web.types"""
    assert FILE.read_text() == typescript()


# Folder and images

def test_nothing_sent_before_approval(app_run):
    app_run.pick_folder()
    assert app_run.client.read == []


def test_flagged_images_start_unticked(app_run):
    page = app_run.pick_folder()
    assert app_run.image_id("private.png") not in page["ticked"] and app_run.image_id("study.png") in page["ticked"]
    assert [(p["name"], p["reasons"]) for p in page["flagged"]] == [("private.png", ["one-time code"])]


def test_only_ticked_images_are_sent(app_run):
    app_run.go_to_topics(["study.png"])
    assert app_run.client.read == ["study.png"]


def test_flagged_image_can_still_be_chosen(app_run):
    app_run.go_to_topics(["private.png"])
    assert app_run.client.read == ["private.png"]


@pytest.mark.parametrize("images", [[], ["made-up"]])
def test_nothing_or_unknown_ticked(app_run, images):
    app_run.pick_folder()
    app_run.send("images", images=images)
    assert app_run.client.read == [] and app_run.notice


def test_empty_folder_and_cancelled_picker(app_run, tmp_path):
    app_run.picked = tmp_path / "empty"
    app_run.picked.mkdir()
    app_run.pick_folder()
    assert "No images found" in app_run.notice
    app_run.picked = None
    app_run.pick_folder()
    assert "No folder was picked" in app_run.notice
    app_run.picked = app_run.folder
    assert app_run.pick_folder()["kind"] == "images"


def test_waiting_for_the_folder_picker_does_not_hold_up_the_page(app_run):
    """The answer comes while the macOS window is still open, and a second click opens no second window."""
    close, opened = threading.Event(), []
    app_run.services.pick_folder = lambda: opened.append(1) or close.wait(5) and app_run.folder
    assert app_run.post("folder").json()["page"]["stage"] == "choosing"
    app_run.post("folder")
    close.set()
    assert app_run.page["kind"] == "images" and opened == [1]


def test_shows_the_picture_and_the_highest_cost(app_run):
    assert app_run.pick_folder()["most"] == pytest.approx(0.5)
    reply = app_run.browser.get(f"/image/{app_run.image_id('study.png')}")
    assert reply.headers["content-type"] == "image/jpeg"
    assert app_run.browser.get("/image/made-up").status_code == 404


def test_image_changed_after_approval_page_is_not_sent(app_run):
    app_run.pick_folder()
    wanted = app_run.image_id("study.png")
    (app_run.folder / "study.png").write_bytes((app_run.folder / "private.png").read_bytes())
    page = app_run.send("images", images=[wanted])
    assert app_run.client.read == [] and [s["name"] for s in page["skipped"]] == ["study.png"]


def test_no_study_material(app_run):
    page = app_run.go_to_topics(["joke.png"])
    assert page["topics"] == [] and len(page["screenshots"]) == 1


def test_one_failed_image_does_not_stop_the_run(app_run):
    page = app_run.go_to_topics(["broken.png", "study.png"])
    assert [s["name"] for s in page["skipped"]] == ["broken.png"]
    assert [t["title"] for t in page["topics"]] == ["Consistent hashing"]


def test_stops_early_when_sarvam_keeps_failing(tmp_path):
    names = {f"{n}.png": SarvamError("bad key") for n in range(50)}
    app_run = AppRun(tmp_path, names)
    page = app_run.go_to_topics(names)
    assert "bad key" in app_run.notice and "not sent" in [s["why"] for s in page["skipped"]]
    assert app_run.client.reader_calls < 3 + CALLS_AT_ONCE


def test_says_why_when_nothing_could_be_read(tmp_path):
    app_run = AppRun(tmp_path, {"a.png": SarvamError("bad key")})
    page = app_run.go_to_topics(["a.png"])
    assert "bad key" in app_run.notice and page["screenshots"] == []


def test_spending_limit_keeps_what_was_read(tmp_path):
    names = {f"{n}.png": STUDY for n in range(4)} | {f"{n}.png": BudgetExceeded("run limit reached") for n in range(4, 9)}
    app_run = AppRun(tmp_path, names)
    app_run.go_to_topics(names)
    assert "run limit reached" in app_run.notice and len(app_run.run.results) + len(app_run.run.skipped) == 9


def test_many_images_need_few_calls(tmp_path):
    app_run = AppRun(tmp_path, {f"{n}.png": STUDY for n in range(20)})
    app_run.go_to_topics([f"{n}.png" for n in range(20)])
    assert app_run.client.reader_calls == 5 and len(app_run.run.results) == 20


def test_calls_run_at_the_same_time_and_keep_the_order(tmp_path):
    app_run = AppRun(tmp_path, {f"{n}.png": {**STUDY, "topic": f"Topic {n}"} for n in range(8)})
    app_run.client.before_reply = threading.Barrier(2, timeout=5).wait  # opens only when two calls are waiting
    app_run.go_to_topics([f"{n}.png" for n in range(8)])
    assert [r.image_id for r in app_run.run.results] == [image_id for image_id, _ in app_run.run.queue]


def test_folder_access_ends_after_reading(app_run):
    app_run.go_to_topics()
    assert app_run.run.has_folder_access is False


# Categories

ALL = ["study.png", "sql.png", "joke.png"]


def test_every_screenshot_is_shown_under_its_category(app_run):
    page = app_run.go_to_topics(ALL)
    assert app_run.sorted_as() == {"study.png": "System Design", "sql.png": "Data", "joke.png": "Not study"}
    assert [s["genre"] for s in page["screenshots"]] == ["System Design", "Data", "Not study"]  # in the usual order
    assert page["sorting_open"] is False


def test_moving_a_dropped_screenshot_makes_it_a_topic(app_run):
    app_run.go_to_topics(ALL)
    page = app_run.move({"joke.png": "Career"})
    assert app_run.sorted_as()["joke.png"] == "Career" and page["sorting_open"]
    assert "Moved 1 screenshot" in app_run.notice and len(page["topics"]) == 3
    assert app_run.client.planner_requests == []


def planned(app_run):
    return json.loads(app_run.client.planner_requests[0][1]["content"])["topics"]


def test_dropped_screenshot_without_a_topic_needs_a_title(app_run):
    app_run.go_to_topics(["joke.png"])
    app_run.move({"joke.png": "Career"}, keep=[])
    app_run.plan(titles={"t1": ""})
    assert "needs a title" in app_run.notice
    app_run.plan(titles={"t1": "Interviews"})
    assert [(t["title"], t["genre"]) for t in planned(app_run)] == [("Interviews", "Career")]


def test_moving_to_not_study_removes_the_topic(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    page = app_run.move({"sql.png": "Not study"}, keep=["t1", "t2"])
    assert len(page["topics"]) == 1 and app_run.sorted_as()["sql.png"] == "Not study"


def test_all_dropped_can_still_be_fixed(app_run):
    page = app_run.go_to_topics(["joke.png"])
    assert page["topics"] == [] and page["sorting_open"] and app_run.sorted_as() == {"joke.png": "Not study"}
    assert len(app_run.move({"joke.png": "AI/ML"}, keep=[])["topics"]) == 1


def test_moving_keeps_everything_else_typed_on_the_page(app_run):
    app_run.go_to_topics(ALL)
    first = app_run.run.topics[0]
    page = app_run.move({"joke.png": "Career"}, keep=["t2"], hours_per_week="5.5",
                        titles={"t1": "My own title", "t2": "Second title"})
    assert page["form"]["when"]["hours_per_week"] == "5.5" and page["form"]["titles"] == {}
    ticked = {t["title"]: t["id"] in page["form"]["keep"] for t in page["topics"]}
    assert ticked["My own title"] is False and ticked["Second title"] is True and first.title not in ticked


def test_same_title_moved_to_the_same_category_becomes_one_topic(tmp_path):
    app_run = AppRun(tmp_path, {"a.png": STUDY, "b.png": {**STUDY, "genre": "Data"}})
    assert len(app_run.go_to_topics(["a.png", "b.png"])["topics"]) == 2
    page = app_run.move({"a.png": "Data", "b.png": "Data"}, keep=["t1", "t2"], titles={"t2": "Consistent hashing"})
    assert len(page["topics"]) == 1


def test_planning_with_unsaved_moves_shows_them_first(app_run):
    """Otherwise a changed category would be ignored without a word."""
    app_run.go_to_topics(ALL)
    page = app_run.plan(categories={"joke.png": "Career"}, keep=["t1", "t2"], titles={"t2": "SQL"})
    assert app_run.client.planner_requests == [] and "then plan" in app_run.notice
    assert len(page["topics"]) == 3 and page["sorting_open"]


def test_unknown_category_is_refused(app_run):
    app_run.go_to_topics(ALL)
    app_run.move({"joke.png": "Cooking"})
    assert "category" in app_run.notice and app_run.sorted_as()["joke.png"] == "Not study"


# Topics

def test_planner_gets_the_corrected_topics_only(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    app_run.plan(titles={"t1": "Hash rings"})
    assert [t["title"] for t in planned(app_run)] == ["Hash rings"]
    sent = json.dumps(app_run.client.planner_requests)
    assert "study.png" not in sent and "Asha" not in sent


@pytest.mark.parametrize("changes,words", [
    ({"keep": []}, "at least one topic"), ({"titles": {"t1": " "}}, "needs a title"),
    ({"days": []}, "study day"), ({"deadline": "2027-01-01"}, "deadline"), ({"deadline": "soon"}, "date"),
    ({"hours_per_week": "lots"}, "number"), ({"start_time": ""}, "time"), ({"days": [9]}, "study day"),
    ({"start": "2026-01-01", "deadline": "2026-02-01"}, "passed")])
def test_mistakes_in_the_form_are_explained_and_kept(app_run, changes, words):
    app_run.go_to_topics()
    form = app_run.topic_form(**{"titles": {"t1": "My title"}} | changes)
    page = app_run.send("topics", form=form)
    assert words in app_run.notice and app_run.client.planner_requests == [] and page["form"] == form


def test_two_topics_need_different_titles(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    app_run.plan(keep=["t1", "t2"], titles={"t2": "consistent hashing"})
    assert "different title" in app_run.notice and app_run.client.planner_requests == []


@pytest.mark.parametrize("error", [SarvamError("model busy"), BudgetExceeded("limit"), SearchBlocked("no searches")])
def test_planner_problem_goes_back_to_topics(app_run, error):
    app_run.go_to_topics()
    app_run.client.planner_error = error
    page = app_run.plan(titles={"t1": "My title"})
    assert str(error) in app_run.notice and page["form"]["titles"] == {"t1": "My title"}
    app_run.client.planner_error = None
    assert app_run.plan()["fits"][0]["outcome"] == "Explain Consistent hashing."


def test_topics_that_could_not_be_planned_are_named(app_run, monkeypatch):
    def partly(client, topics, *_):
        return PlanResult([Step("t1", "Explain it.", 2, [])], ["t1"], [], ["t2"], "The planner did not finish.")
    monkeypatch.setattr("agent.run.plan", partly)
    titles = {t["id"]: t["title"] for t in app_run.go_to_topics(["study.png", "sql.png"])["topics"]}
    assert app_run.plan(keep=["t1", "t2"], titles=titles)["kind"] == "roadmap"
    assert f"not in this roadmap: {titles['t2']}. The planner did not finish." in app_run.notice


# Roadmap and items

def test_roadmap_shows_goal_links_and_dates(app_run):
    page = app_run.go_to_roadmap()
    step, = page["fits"]
    assert step["outcome"] == "Explain Consistent hashing." and step["genre"] == "System Design" and step["hours"] == 2
    assert [(link["title"], link["url"]) for link in step["links"]] == [("Found page", FOUND)]
    assert step["first"] == "2027-01-04T19:00:00" and [month["name"] for month in page["months"]] == ["January 2027"]


def test_nothing_written_before_item_approval(app_run):
    app_run.go_to_roadmap()
    assert app_run.store.items == {} and app_run.boxes() and all(app_run.boxes().values())


def test_only_ticked_items_are_added(app_run):
    app_run.go_to_roadmap()
    key = list(app_run.boxes())[0]
    assert app_run.add_items([key])["added"] == 1 and list(app_run.store.items) == [key]


@pytest.mark.parametrize("keys", [[], ["made-up"]])
def test_no_or_unknown_items_adds_nothing(app_run, keys):
    app_run.go_to_roadmap()
    app_run.add_items(keys)
    assert app_run.store.items == {} and app_run.notice


def test_topic_that_does_not_fit_is_listed(app_run):
    app_run.client.hours = 40
    page = app_run.go_to_roadmap()
    assert page["deadline"] == "2027-01-31" and page["fits"] == []
    assert [step["title"] for step in page["left_out"]] == ["Consistent hashing"]


def big_plan(tmp_path, topics):
    """Topics of 80 half-hour sessions and one reminder each."""
    names = ["Topic A", "Topic B", "Topic C"][:topics]
    run = AppRun(tmp_path, {f"{n}.png": {"genre": "Data", "topic": name, "summary": name}
                            for n, name in enumerate(names)})
    run.client.hours = 40
    run.go_to_topics([f"{n}.png" for n in range(topics)])
    titles = {f"t{n + 1}": name for n, name in enumerate(names)}
    run.plan(keep=list(titles), titles=titles, deadline="2027-12-31", days=list(range(7)), session_minutes="30",
             hours_per_week="14")
    return run


def test_plan_over_the_limit_leaves_out_whole_topics(tmp_path):
    run = big_plan(tmp_path, 3)
    assert len(run.boxes()) == 243 == run.page["item_count"]
    ticked = {key for key, on in run.boxes().items() if on}
    chosen = [item for item in run.run.items if item.key in ticked]
    assert [item.kind for item in chosen].count("reminder") == 1 and len(chosen) == 81
    kept = chosen[0].title.removeprefix("Study: ")
    others = {"Topic A", "Topic B", "Topic C"} - {kept}
    assert run.page["max_items"] == 150 and set(run.page["over_limit"]) == others
    done = run.add_items(list(ticked))
    assert (done["events"], done["reminders"], set(done["not_added"])) == (80, 1, others)


def test_plan_within_the_limit_is_all_ticked(tmp_path):
    run = big_plan(tmp_path, 1)
    assert len(run.boxes()) == 81 and all(run.boxes().values()) and run.page["over_limit"] == []
    assert run.add_items()["not_added"] == []


def test_too_many_ticked_adds_nothing(tmp_path):
    run = big_plan(tmp_path, 3)
    run.add_items()
    assert "At most 150" in run.notice and run.store.items == {} and all(run.boxes().values())


def test_no_calendar_access_keeps_the_roadmap_on_screen(app_run):
    app_run.go_to_roadmap()
    app_run.store.error = AccessNotGranted("Turn on access")
    assert app_run.add_items()["kind"] == "roadmap" and "Turn on access" in app_run.notice
    app_run.store.error = None
    assert app_run.add_items()["added"] == 3 and app_run.notice == ""


def test_undo(app_run):
    app_run.go_to_roadmap()
    app_run.add_items()
    assert len(app_run.store.items) == 3
    assert app_run.send("undo")["added"] == 0 and "Removed 3" in app_run.notice and app_run.store.items == {}


def test_half_added_items_can_be_undone(app_run):
    app_run.go_to_roadmap()
    create, made = app_run.store.create, []

    def failing(item):
        if made:
            raise StoreError("disk full")
        made.append(1)
        return create(item)
    app_run.store.create = failing
    assert app_run.add_items()["added"] == 1 and "disk full" in app_run.notice and len(app_run.store.items) == 1
    app_run.send("undo")
    assert app_run.store.items == {}


def test_undo_after_closing_the_app(app_run, tmp_path):
    app_run.go_to_roadmap()
    app_run.add_items()
    later = AppRun(tmp_path)
    later.store = app_run.store
    assert later.page["undoable"] == 3
    assert later.send("undo")["undoable"] == 0 and "Removed 3" in later.notice and app_run.store.items == {}


def test_start_again(app_run):
    app_run.go_to_roadmap()
    app_run.add_items()
    app_run.send("restart")
    assert app_run.pick_folder()["kind"] == "images" and len(app_run.store.items) == 3


def test_adding_twice_changes_nothing(app_run):
    """An old tab can still send the roadmap after it was added."""
    app_run.go_to_roadmap()
    keys = list(app_run.boxes())
    done = app_run.add_items(keys)
    assert app_run.add_items(keys[:1]) == done and len(app_run.store.items) == 3


# Stop

def hold(app_run):
    """Makes the model wait. Returns what says it has started, and what lets it go on."""
    started, go_on = threading.Event(), threading.Event()
    app_run.client.before_reply = lambda: (started.set(), go_on.wait(5))
    return started, go_on


def test_stop_while_reading(app_run):
    app_run.pick_folder()
    started, go_on = hold(app_run)
    app_run.post("images", images=[app_run.image_id(name) for name in ALL])
    started.wait(5)
    assert app_run.now["page"]["stage"] == "reading"
    app_run.post("stop")
    assert app_run.run.has_folder_access is False
    go_on.set()
    assert app_run.page["kind"] == "stopped"
    app_run.run.wait()
    assert app_run.client.reader_calls == 1 and app_run.run.results == [] and app_run.page["kind"] == "stopped"


def test_stop_while_planning(app_run):
    app_run.go_to_topics()
    started, go_on = hold(app_run)
    app_run.post("topics", form=app_run.topic_form())
    started.wait(5)
    app_run.post("stop")
    go_on.set()
    app_run.run.wait()
    assert app_run.page["kind"] == "stopped"
    assert len(app_run.client.planner_requests) == 1 and app_run.queries == []


def test_stop_at_each_approval(app_run):
    app_run.pick_folder()
    assert app_run.send("stop")["kind"] == "stopped"
    app_run.approve(["study.png"])
    assert app_run.client.read == []


# What each page shows

def test_page_made_while_work_finishes_is_still_whole(app_run):
    """The stage changes halfway through making the page."""
    run = app_run.run
    run.stage = "planning"

    class Changing(tuple):
        def __iter__(self):
            run.stage = "stopped"
            return super().__iter__()
    run.progress = Changing(("Planning", 0, 0))
    assert app_run.now["page"]["stage"] == "planning"
    assert app_run.page["kind"] == "stopped"


def test_unexpected_problem_has_a_message(app_run):
    def broken(data):
        raise RuntimeError("SECRET DETAIL")
    app_run.services.check_image = broken
    app_run.pick_folder()
    assert "went wrong" in app_run.notice and "SECRET DETAIL" not in json.dumps(app_run.state)


def test_spending_is_always_shown(app_run):
    app_run.go_to_topics()
    assert app_run.state["spent"] == {"run": 0.02, "total": 12.0, "cap": 900.0, "warning": False, "problem": ""}
    assert set(IMAGES) >= {"study.png"}


def states(page):
    return [row["state"] for row in page["rows"]]


def watch(app_run):
    """Keeps what is shown each time the model is called."""
    seen = []
    app_run.client.before_reply = lambda: seen.append(app_run.now["page"])
    return seen


def test_each_image_shows_its_own_progress(tmp_path, monkeypatch):
    """With one call at a time: four are read, four are being read, one waits."""
    monkeypatch.setattr("agent.run.CALLS_AT_ONCE", 1)
    app_run = AppRun(tmp_path, {f"{n}.png": {**STUDY, "topic": f"Topic {n}"} for n in range(9)})
    app_run.pick_folder()
    seen = watch(app_run)
    app_run.approve([f"{n}.png" for n in range(9)])
    assert states(seen[0]) == ["Reading"] * 4 + ["Waiting"] * 5
    assert states(seen[1]) == ["Read"] * 4 + ["Reading"] * 4 + ["Waiting"]
    assert (seen[1]["done"], seen[1]["total"]) == (4, 9)
    title = f"Topic {app_run.client.read[0][0]}"
    assert title in [row["title"] for row in seen[1]["rows"]] and title not in [row["title"] for row in seen[0]["rows"]]


def test_unreadable_image_is_not_shown_as_read(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.run.CALLS_AT_ONCE", 1)
    app_run = AppRun(tmp_path, {f"{n}.png": BadOutput("cut off") for n in range(5)})
    app_run.pick_folder()
    seen = watch(app_run)
    app_run.approve([f"{n}.png" for n in range(5)])
    assert states(seen[-1]) == ["Skipped"] * 4 + ["Reading"]


def test_searches_are_listed_while_planning(app_run):
    app_run.go_to_topics()
    seen, real = [], app_run._search
    app_run._search = lambda query, sites: seen.append(app_run.now["page"]) or real(query, sites)
    app_run.services.make_search = lambda: app_run._search
    app_run.plan()
    assert app_run.queries and seen[0]["searches"][0] == {"query": app_run.queries[0], "now": True}


def test_small_previews_are_small_and_private(app_run):
    app_run.pick_folder()
    small = app_run.browser.get(f"/thumb/{app_run.image_id('study.png')}")
    assert small.status_code == 200 and small.headers["Content-Type"] == "image/jpeg" and len(small.content) < 20_000
    assert app_run.browser.get("/thumb/unknown").status_code == 404
    assert browser(app_run.app).get(f"/thumb/{app_run.image_id('study.png')}").status_code == 403


def test_calendar_names_the_topic_on_each_day(app_run):
    days = [day for week in app_run.go_to_roadmap()["months"][0]["weeks"] for day in week]
    assert len(days) % 7 == 0 and [day["day"] for day in days if day] == list(range(1, 32))
    study = [day for day in days if day and day["title"]]
    assert [(day["day"], day["title"], day["genre"]) for day in study] == [
        (4, "Consistent hashing", "System Design"), (6, "Consistent hashing", "System Design")]


def test_done_page_names_the_first_session_added(app_run):
    app_run.go_to_roadmap()
    events = [i for i in app_run.run.items if i.kind == "event"]
    first = app_run.add_items([events[1].key])["first"]
    assert first["title"] == "Consistent hashing" and first["start"] == "2027-01-06T19:00:00"


def test_done_page_without_sessions(app_run):
    app_run.go_to_roadmap()
    reminder = next(i for i in app_run.run.items if i.kind == "reminder")
    page = app_run.add_items([reminder.key])
    assert page["added"] == 1 and page["first"] is None


# Details of each screenshot

def details(page):
    return {shot["title"]: shot for shot in page["shots"]}


def test_each_screenshot_read_has_its_details(app_run):
    app_run.go_to_topics(["joke.png", "sql.png", "study.png"])
    page = app_run.plan(keep=["t1", "t2"], titles={t["id"]: t["title"] for t in app_run.page["topics"]})
    assert [shot["genre"] for shot in page["shots"]] == ["System Design", "Data", "Not study"]
    study, joke = details(page)["Consistent hashing"], details(page)["No topic found"]
    assert study["id"] == app_run.image_id("study.png") and study["summary"] == "How a hash ring works."
    assert (study["author"], study["link"], study["topic"]) == ("Asha Example", "", "Consistent hashing")
    assert study["topic"] in [step["title"] for step in page["fits"]] and joke["topic"] == ""
    assert datetime.fromisoformat(study["saved"]).date() == date.today()


def test_a_screenshot_goes_by_the_corrected_title(app_run):
    shot, = app_run.go_to_roadmap(titles={"t1": "Hash rings"})["shots"]
    assert shot["title"] == shot["topic"] == "Hash rings"


def test_screenshots_of_unticked_and_unplanned_topics_are_not_in_the_plan(app_run, monkeypatch):
    def partly(client, topics, *_):
        hashing, windows = sorted(topics, key=lambda topic: topic.title)
        return PlanResult([Step(hashing.id, "Explain it.", 2, [])], [], [], [windows.id], "Out of time.")
    monkeypatch.setattr("agent.run.plan", partly)
    app_run.client.images = IMAGES | {"joke.png": {"genre": "Career", "topic": "STAR", "summary": "s"}}
    titles = {t["title"]: t["id"] for t in app_run.go_to_topics(["study.png", "sql.png", "joke.png"])["topics"]}
    keep = [titles["Consistent hashing"], titles["Window functions"]]
    shots = details(app_run.plan(keep=keep, titles={n: title for title, n in titles.items()}))
    assert {title: bool(shot["topic"]) for title, shot in shots.items()} == {
        "Consistent hashing": True, "Window functions": False, "STAR": False}


@pytest.mark.parametrize("source, author, link", [
    ("Asha Example", "Asha Example", ""), ("Dr. Rao", "Dr. Rao", ""), ("", "", ""),
    ("https://evil.example/x", "", "https://evil.example/x"), ("arxiv.org/abs/1", "", "arxiv.org/abs/1")])
def test_a_link_in_a_post_is_kept_apart_from_its_author(tmp_path, source, author, link):
    app_run = AppRun(tmp_path, {"study.png": STUDY | {"visible_source": source}})
    shot, = app_run.go_to_roadmap()["shots"]
    assert (shot["author"], shot["link"]) == (author, link)


def test_unsure_only_until_the_user_picks_the_category(tmp_path):
    images = {"study.png": STUDY | {"confidence": 1}, "sql.png": IMAGES["sql.png"] | {"confidence": 0.95},
              "joke.png": NOT_STUDY | {"confidence": 0.9}}
    app_run = AppRun(tmp_path, images)
    app_run.go_to_topics(list(images))
    as_read = {t["id"]: t["title"] for t in app_run.page["topics"]}
    app_run.move({"joke.png": "Career"}, keep=list(as_read), titles=as_read)
    titles = {t["id"]: t["title"] or "Jokes" for t in app_run.page["topics"]}
    shots = details(app_run.plan(keep=list(titles), titles=titles))
    assert {title: shot["unsure"] for title, shot in shots.items()} == {
        "Consistent hashing": False, "Window functions": True, "Jokes": False}


def test_done_page_keeps_the_details(app_run):
    roadmap = app_run.go_to_roadmap()
    first, *others = app_run.boxes()
    page = app_run.add_items([first])
    assert page["shots"] == roadmap["shots"]
    step, = page["steps"]
    assert step["links"] and [item["ticked"] for item in step["items"]] == [True] + [False] * len(others)
    assert app_run.browser.get(f"/image/{page['shots'][0]['id']}").status_code == 200


# Live updates

def events(reply):
    return [json.loads(data) for data in re.findall(r"data: (.*)\n\n", reply.text)]


def test_updates_arrive_without_asking_again(app_run):
    """One request, opened while the first image is being read, brings every change and then the next step."""
    app_run.pick_folder()
    started, go_on = hold(app_run)
    app_run.post("images", images=[app_run.image_id("study.png")])
    started.wait(5)
    threading.Timer(0.1, go_on.set).start()
    reply = app_run.browser.get("/api/events")
    assert reply.headers["content-type"].startswith("text/event-stream")
    found = events(reply)
    assert found[-1]["page"]["kind"] == "topics" and {s["page"]["kind"] for s in found[:-1]} == {"working"}
    assert "Reading" in states(found[0]["page"])
    versions = [s["version"] for s in found]
    assert versions == sorted(set(versions))


def test_updates_end_when_the_app_is_closing(app_run):
    app_run.run.stage = "planning"  # and nothing more happens
    turns = iter([False, False, True])
    app_run.app.state.closing = lambda: next(turns)
    assert len(events(app_run.browser.get("/api/events"))) == 1


def test_message_stays_until_the_next_action(app_run):
    """So it survives a reload, and an update can't use it up before the page shows it."""
    app_run.pick_folder()
    app_run.run.notice = "Something to say"
    found, = events(app_run.browser.get("/api/events"))
    assert found["notice"] == app_run.notice == "Something to say"
    app_run.approve(["study.png"])
    assert app_run.notice == ""


def test_text_from_images_cannot_break_out_of_an_update(tmp_path):
    bad = "<img src=x onerror=alert(1)>\n\ndata: {}\n\nevent: next"
    app_run = AppRun(tmp_path, {"study.png": {**STUDY, "summary": bad, "topic": bad}})
    app_run.go_to_topics()
    found, = events(app_run.browser.get("/api/events"))
    assert "onerror" in found["page"]["screenshots"][0]["label"]
    assert app_run.browser.get("/api/state").headers["content-type"] == "application/json"
