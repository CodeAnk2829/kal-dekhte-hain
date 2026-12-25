import json
import re
import threading

import pytest

from agent.apple.store import AccessNotGranted, StoreError
from agent.models import Step
from agent.planning.planner import PlanResult
from agent.planning.search import SearchBlocked
from agent.sarvam_api.budget import BudgetExceeded
from agent.sarvam_api.client import BadOutput, SarvamError
from agent.web.run import CALLS_AT_ONCE
from tests.web.fakes import FOUND, IMAGES, STUDY, AppRun


@pytest.fixture
def app_run(tmp_path):
    return AppRun(tmp_path)


# Who can use the page

def test_needs_token_and_local_host(app_run):
    stranger = app_run.app.test_client()
    for path in ("/", "/images", "/image/x", "/static/style.css", "/?token=wrong"):
        assert stranger.get(path).status_code == 403
    assert stranger.post("/folder").status_code == 403
    # with the right token, so only the address can be the reason
    assert stranger.get("/?token=secret", headers={"Host": "evil.example"}).status_code == 403
    assert stranger.get("/?token=secret").status_code == 302


def test_another_website_cannot_send_forms(app_run):
    reply = app_run.browser.post("/folder", headers={"Origin": "http://localhost:9999"})
    assert reply.status_code == 403
    assert app_run.browser.get("/").headers["Content-Security-Policy"].startswith("default-src 'none'")


def test_form_from_an_older_run_does_nothing(app_run):
    app_run.pick_folder()
    app_run.browser.post("/images", data={"run": "old", "image": [app_run.image_id("study.png")]})
    assert "out of date" in app_run.page and app_run.client.read == []


# Folder and images

def test_nothing_sent_before_approval(app_run):
    app_run.pick_folder()
    assert app_run.client.read == []


def test_flagged_images_start_unticked(app_run):
    page = app_run.pick_folder()
    assert app_run.ticked("private.png") is False and app_run.ticked("study.png") is True
    assert "one-time code" in page


def test_only_ticked_images_are_sent(app_run):
    app_run.go_to_topics(["study.png"])
    assert app_run.client.read == ["study.png"]


def test_flagged_image_can_still_be_chosen(app_run):
    app_run.go_to_topics(["private.png"])
    assert app_run.client.read == ["private.png"]


@pytest.mark.parametrize("images", [[], ["made-up"]])
def test_nothing_or_unknown_ticked(app_run, images):
    app_run.pick_folder()
    app_run.send("/images", image=images)
    assert app_run.client.read == []


def test_empty_folder_and_cancelled_picker(app_run, tmp_path):
    app_run.picked = tmp_path / "empty"
    app_run.picked.mkdir()
    assert "No images found" in app_run.pick_folder()
    app_run.picked = None
    assert "No folder was picked" in app_run.pick_folder()
    app_run.picked = app_run.folder
    assert len(app_run.pick_folder()) and app_run.boxes("image")


def test_shows_the_picture_and_the_highest_cost(app_run):
    page = app_run.pick_folder()
    assert "₹0.50" in page
    reply = app_run.browser.get(f"/image/{app_run.image_id('study.png')}")
    assert reply.mimetype == "image/jpeg" and app_run.browser.get("/image/made-up").status_code == 404


def test_image_changed_after_approval_page_is_not_sent(app_run):
    app_run.pick_folder()
    wanted = app_run.image_id("study.png")
    (app_run.folder / "study.png").write_bytes((app_run.folder / "private.png").read_bytes())
    page = app_run.send("/images", image=[wanted])
    assert app_run.client.read == [] and "Skipped: study.png" in page


def test_no_study_material(app_run):
    assert "No study material found" in app_run.go_to_topics(["joke.png"])


def test_one_failed_image_does_not_stop_the_run(app_run):
    page = app_run.go_to_topics(["broken.png", "study.png"])
    assert "Skipped: broken.png" in page and "Consistent hashing" in page


def test_stops_early_when_sarvam_keeps_failing(tmp_path):
    names = {f"{n}.png": SarvamError("bad key") for n in range(50)}
    app_run = AppRun(tmp_path, names)
    page = app_run.go_to_topics(names)
    assert "bad key" in page and "not sent" in page and app_run.client.reader_calls < 3 + CALLS_AT_ONCE


def test_says_why_when_nothing_could_be_read(tmp_path):
    app_run = AppRun(tmp_path, {"a.png": SarvamError("bad key")})
    assert "bad key" in app_run.go_to_topics(["a.png"])


def test_spending_limit_keeps_what_was_read(tmp_path):
    names = {f"{n}.png": STUDY for n in range(4)} | {f"{n}.png": BudgetExceeded("run limit reached") for n in range(4, 9)}
    app_run = AppRun(tmp_path, names)
    page = app_run.go_to_topics(names)
    run = app_run.app.current_run()
    assert "run limit reached" in page and len(run.results) + len(run.skipped) == 9


def test_many_images_need_few_calls(tmp_path):
    app_run = AppRun(tmp_path, {f"{n}.png": STUDY for n in range(20)})
    app_run.go_to_topics([f"{n}.png" for n in range(20)])
    assert app_run.client.reader_calls == 5 and len(app_run.app.current_run().results) == 20


def test_calls_run_at_the_same_time_and_keep_the_order(tmp_path):
    app_run = AppRun(tmp_path, {f"{n}.png": {**STUDY, "topic": f"Topic {n}"} for n in range(8)})
    app_run.client.before_reply = threading.Barrier(2, timeout=5).wait  # opens only when two calls are waiting
    app_run.go_to_topics([f"{n}.png" for n in range(8)])
    run = app_run.app.current_run()
    assert [r.image_id for r in run.results] == [image_id for image_id, _ in run.queue]


def test_folder_access_ends_after_reading(app_run):
    app_run.go_to_topics()
    assert app_run.app.current_run().has_folder_access is False


# Categories

ALL = ["study.png", "sql.png", "joke.png"]


def test_every_screenshot_is_shown_under_its_category(app_run):
    page = app_run.go_to_topics(ALL)
    assert app_run.sorted_as() == {"study.png": "System Design", "sql.png": "Data", "joke.png": "Not study"}
    assert "Not study (1)" in page and "Data (1)" in page


def test_moving_a_dropped_screenshot_makes_it_a_topic(app_run):
    app_run.go_to_topics(ALL)
    page = app_run.move({"joke.png": "Career"})
    assert app_run.sorted_as()["joke.png"] == "Career"
    assert "Moved 1 screenshot" in page and len(app_run.boxes("keep")) == 3
    assert app_run.client.planner_requests == []


def test_dropped_screenshot_without_a_topic_needs_a_title(app_run):
    app_run.go_to_topics(["joke.png"])
    app_run.move({"joke.png": "Career"}, keep=[])
    assert "needs a title" in app_run.send("/topics", **app_run.topic_form(**{"title-t1": ""}))
    app_run.send("/topics", **app_run.topic_form(**{"title-t1": "Interviews"}))
    asked = json.loads(app_run.client.planner_requests[0][1]["content"])["topics"]
    assert [(t["title"], t["genre"]) for t in asked] == [("Interviews", "Career")]


def test_moving_to_not_study_removes_the_topic(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    app_run.move({"sql.png": "Not study"}, keep=["t1", "t2"])
    assert len(app_run.boxes("keep")) == 1 and app_run.sorted_as()["sql.png"] == "Not study"


def test_all_dropped_can_still_be_fixed(app_run):
    page = app_run.go_to_topics(["joke.png"])
    assert "No study material found" in page and app_run.sorted_as() == {"joke.png": "Not study"}
    assert "Plan my roadmap" not in page
    assert "Plan my roadmap" in app_run.move({"joke.png": "AI/ML"}, keep=[])


def test_moving_keeps_everything_else_typed_on_the_page(app_run):
    app_run.go_to_topics(ALL)
    first = app_run.app.current_run().topics[0]
    other = "t2"
    page = app_run.move({"joke.png": "Career"}, keep=[other], hours_per_week="5.5",
                        **{"title-t1": "My own title", "title-t2": "Second title"})
    assert "My own title" in page and "Second title" in page and 'value="5.5"' in page
    ticked = {t.title: app_run.boxes("keep")[t.id] for t in app_run.app.current_run().topics}
    assert ticked["My own title"] is False and ticked["Second title"] is True and first.title not in page


def test_same_title_moved_to_the_same_category_becomes_one_topic(tmp_path):
    app_run = AppRun(tmp_path, {"a.png": STUDY, "b.png": {**STUDY, "genre": "Data"}})
    app_run.go_to_topics(["a.png", "b.png"])
    assert len(app_run.boxes("keep")) == 2
    app_run.move({"a.png": "Data", "b.png": "Data"}, keep=["t1", "t2"], **{"title-t2": "Consistent hashing"})
    assert len(app_run.boxes("keep")) == 1


def test_planning_with_unsaved_moves_shows_them_first(app_run):
    """Otherwise a changed category would be ignored without a word."""
    app_run.go_to_topics(ALL)
    page = app_run.move({"joke.png": "Career"}, button=None, keep=["t1", "t2"], **{"title-t2": "SQL"})
    assert app_run.client.planner_requests == [] and "then plan" in page and len(app_run.boxes("keep")) == 3


def test_unknown_category_is_refused(app_run):
    app_run.go_to_topics(ALL)
    assert "category" in app_run.move({"joke.png": "Cooking"})
    assert app_run.sorted_as()["joke.png"] == "Not study"


# Topics

def test_planner_gets_the_corrected_topics_only(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    app_run.send("/topics", **app_run.topic_form(**{"title-t1": "Hash rings"}))
    asked = json.loads(app_run.client.planner_requests[0][1]["content"])["topics"]
    assert [t["title"] for t in asked] == ["Hash rings"]
    sent = json.dumps(app_run.client.planner_requests)
    assert "study.png" not in sent and "Asha" not in sent


@pytest.mark.parametrize("changes,words", [
    ({"keep": []}, "at least one topic"), ({"title-t1": " "}, "needs a title"),
    ({"days": []}, "study day"), ({"deadline": "2027-01-01"}, "deadline"), ({"deadline": "soon"}, "date"),
    ({"hours_per_week": "lots"}, "number"), ({"start_time": ""}, "time"), ({"days": ["9"]}, "study day"),
    ({"start": "2026-01-01", "deadline": "2026-02-01"}, "passed")])
def test_mistakes_in_the_form_are_explained_and_kept(app_run, changes, words):
    app_run.go_to_topics()
    form = app_run.topic_form(**{"title-t1": "My title"}) | changes
    page = app_run.send("/topics", **form)
    assert words in page and app_run.client.planner_requests == []
    assert form["title-t1"].strip() in page


def test_two_topics_need_different_titles(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    form = app_run.topic_form(keep=["t1", "t2"], **{"title-t2": "consistent hashing"})
    assert "different title" in app_run.send("/topics", **form) and app_run.client.planner_requests == []


@pytest.mark.parametrize("error", [SarvamError("model busy"), BudgetExceeded("limit"), SearchBlocked("no searches")])
def test_planner_problem_goes_back_to_topics(app_run, error):
    app_run.go_to_topics()
    app_run.client.planner_error = error
    assert str(error) in app_run.send("/topics", **app_run.topic_form())
    app_run.client.planner_error = None
    assert "Explain Consistent hashing." in app_run.send("/topics", **app_run.topic_form())


def test_topics_that_could_not_be_planned_are_named(app_run, monkeypatch):
    def partly(client, topics, *_):
        return PlanResult([Step("t1", "Explain it.", 2, [])], ["t1"], [], ["t2"], "The planner did not finish.")
    monkeypatch.setattr("agent.web.run.plan", partly)
    app_run.go_to_topics(["study.png", "sql.png"])
    titles = dict(re.findall(r'name="title-(t\d)" value="([^"]+)"', app_run.page))
    page = app_run.send("/topics", **app_run.topic_form(keep=["t1", "t2"], **{f"title-{i}": t for i, t in titles.items()}))
    assert f"not in this roadmap: {titles['t2']}. The planner did not finish." in page and "Your roadmap" in page


# Roadmap and items

def test_roadmap_shows_goal_links_and_dates(app_run):
    page = app_run.go_to_roadmap()
    for text in ("Explain Consistent hashing.", FOUND, "Found page", "January 2027", "Mon 4 Jan"):
        assert text in page
    assert 'rel="noopener noreferrer"' in page and "clash" in page


def test_nothing_written_before_item_approval(app_run):
    app_run.go_to_roadmap()
    assert app_run.store.items == {} and all(app_run.boxes("item").values())


def test_only_ticked_items_are_added(app_run):
    app_run.go_to_roadmap()
    key = list(app_run.boxes("item"))[0]
    assert "Added 1" in app_run.add_items([key])
    assert list(app_run.store.items) == [key]


@pytest.mark.parametrize("keys", [[], ["made-up"]])
def test_no_or_unknown_items_adds_nothing(app_run, keys):
    app_run.go_to_roadmap()
    app_run.add_items(keys)
    assert app_run.store.items == {}


def test_topic_that_does_not_fit_is_listed(app_run):
    app_run.client.hours = 40
    page = app_run.go_to_roadmap()
    assert "does not fit before Sun 31 Jan" in page and app_run.boxes("item") == {}


def big_plan(tmp_path, topics):
    """Topics of 80 half-hour sessions and one reminder each."""
    names = ["Topic A", "Topic B", "Topic C"][:topics]
    run = AppRun(tmp_path, {f"{n}.png": {"genre": "Data", "topic": name, "summary": name}
                            for n, name in enumerate(names)})
    run.client.hours = 40
    run.go_to_topics([f"{n}.png" for n in range(topics)])
    form = run.topic_form(deadline="2027-12-31", days=list("0123456"), session_minutes="30", hours_per_week="14")
    titles = {f"title-t{n + 1}": name for n, name in enumerate(names)}
    run.send("/topics", **form | {"keep": [f"t{n + 1}" for n in range(topics)]} | titles)
    return run


def test_plan_over_the_limit_leaves_out_whole_topics(tmp_path):
    run = big_plan(tmp_path, 3)
    assert len(run.boxes("item")) == 243
    ticked = {key for key, on in run.boxes("item").items() if on}
    chosen = [item for item in run.app.current_run().items if item.key in ticked]
    assert [item.kind for item in chosen].count("reminder") == 1 and len(chosen) == 81
    kept = chosen[0].title.removeprefix("Study: ")
    others = {"Topic A", "Topic B", "Topic C"} - {kept}
    notice = re.search(r'<div class="notice.*?</div>', run.page, re.S)[0]
    assert "150" in notice and all(name in notice for name in others) and kept not in notice
    done = run.add_items(list(ticked))
    assert "80 study sessions" in done and "1 topic to finish" in done
    left = re.search(r"<dt>Not added</dt><dd>(.*?)</dd>", done, re.S)[1]
    assert all(name in left for name in others) and kept not in left


def test_plan_within_the_limit_is_all_ticked(tmp_path):
    run = big_plan(tmp_path, 1)
    assert len(run.boxes("item")) == 81 and all(run.boxes("item").values())
    assert '<div class="notice' not in run.page and "Not added" not in run.add_items()


def test_too_many_ticked_adds_nothing(tmp_path):
    run = big_plan(tmp_path, 3)
    assert "At most 150" in run.add_items() and run.store.items == {}


def test_no_calendar_access_keeps_the_roadmap_on_screen(app_run):
    app_run.go_to_roadmap()
    app_run.store.error = AccessNotGranted("Turn on access")
    page = app_run.add_items()
    assert "Turn on access" in page and "Explain Consistent hashing." in page
    app_run.store.error = None
    assert "Added 3" in app_run.add_items()


def test_undo(app_run):
    app_run.go_to_roadmap()
    app_run.add_items()
    assert len(app_run.store.items) == 3
    assert "Removed 3" in app_run.send("/undo") and app_run.store.items == {}


def test_half_added_items_can_be_undone(app_run):
    app_run.go_to_roadmap()
    create, made = app_run.store.create, []

    def failing(item):
        if made:
            raise StoreError("disk full")
        made.append(1)
        return create(item)
    app_run.store.create = failing
    assert "disk full" in app_run.add_items() and len(app_run.store.items) == 1
    app_run.send("/undo")
    assert app_run.store.items == {}


def test_undo_after_closing_the_app(app_run, tmp_path):
    app_run.go_to_roadmap()
    app_run.add_items()
    later = AppRun(tmp_path)
    later.store = app_run.store
    assert "Undo" in later.page
    assert "Removed 3" in later.send("/undo") and app_run.store.items == {}


def test_start_again(app_run):
    app_run.go_to_roadmap()
    app_run.add_items()
    app_run.send("/restart")
    app_run.pick_folder()
    assert app_run.boxes("image") and len(app_run.store.items) == 3


# Stop

def test_stop_while_reading(app_run):
    started, go_on = threading.Event(), threading.Event()
    app_run.client.before_reply = lambda: (started.set(), go_on.wait(5))
    app_run.pick_folder()
    run_id = app_run.app.current_run().id
    ids = [app_run.image_id(name) for name in ("study.png", "sql.png", "joke.png")]
    app_run.browser.post("/images", data={"run": run_id, "image": ids})
    started.wait(5)
    working = app_run.browser.get("/").text
    assert "Stop" in working and "data-live" in working
    app_run.browser.post("/stop", data={"run": run_id})
    assert app_run.app.current_run().has_folder_access is False
    go_on.set()
    assert "Stopped" in app_run.page
    app_run.app.current_run().wait()
    assert app_run.client.reader_calls == 1 and app_run.app.current_run().results == [] and "Stopped" in app_run.page


def test_stop_while_planning(app_run):
    app_run.go_to_topics()
    started, go_on = threading.Event(), threading.Event()
    app_run.client.before_reply = lambda: (started.set(), go_on.wait(5))
    run = app_run.app.current_run()
    app_run.browser.post("/topics", data={"run": run.id, **app_run.topic_form()})
    started.wait(5)
    app_run.browser.post("/stop", data={"run": run.id})
    go_on.set()
    run.wait()
    assert "Stopped" in app_run.page and len(app_run.client.planner_requests) == 1 and app_run.queries == []


def test_stop_at_each_approval(app_run):
    app_run.pick_folder()
    assert "Stopped" in app_run.send("/stop")
    app_run.approve(["study.png"])
    assert app_run.client.read == []


# Text from outside

def test_text_from_images_and_pages_cannot_run(tmp_path):
    bad = "<script>alert(1)</script>"
    app_run = AppRun(tmp_path, {"study.png": {**STUDY, "topic": bad, "summary": bad}})
    app_run._search = None
    app_run.services.make_search = lambda: lambda q, sites: [{"title": bad, "url": FOUND, "content": bad}]
    pages = app_run.go_to_topics() + app_run.send("/topics", **app_run.topic_form(**{"title-t1": bad}))
    assert "<script" not in pages and "&lt;script&gt;" in pages


def test_page_made_while_work_finishes_is_still_live(app_run):
    """The stage changes halfway through making the page."""
    run = app_run.app.current_run()
    run.stage = "planning"

    class Changing(tuple):
        def __iter__(self):
            run.stage = "stopped"
            return super().__iter__()
    run.progress = Changing(("Planning", 0, 0))
    assert "data-live" in app_run.browser.get("/").text
    assert "Stopped" in app_run.page


def test_unexpected_problem_has_a_message(app_run):
    def broken(data):
        raise RuntimeError("SECRET DETAIL")
    app_run.services.check_image = broken
    page = app_run.pick_folder()
    assert "went wrong" in page and "SECRET DETAIL" not in page


def test_spending_is_always_shown(app_run):
    assert "₹0.02" in app_run.go_to_topics() and re.search(r"₹12\.00", app_run.page)
    assert set(IMAGES) >= {"study.png"}


# What each page shows

def states(page):
    return re.findall(r'class="state[^"]*">([^<]+)<', page)


def test_each_image_shows_its_own_progress(tmp_path, monkeypatch):
    """With one call at a time: four are read, four are being read, one waits."""
    monkeypatch.setattr("agent.web.run.CALLS_AT_ONCE", 1)
    app_run = AppRun(tmp_path, {f"{n}.png": {**STUDY, "topic": f"Topic {n}"} for n in range(9)})
    app_run.pick_folder()
    seen = []
    app_run.client.before_reply = lambda: seen.append(app_run.browser.get("/").text)
    app_run.approve([f"{n}.png" for n in range(9)])
    assert states(seen[0]) == ["Reading"] * 4 + ["Waiting"] * 5
    assert states(seen[1]) == ["Read"] * 4 + ["Reading"] * 4 + ["Waiting"]
    assert "4 of 9 images done" in seen[1]
    read_first = app_run.client.read[0][0]
    assert f"Topic {read_first}" in seen[1] and f"Topic {read_first}" not in seen[0]


def test_unreadable_image_is_not_shown_as_read(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.web.run.CALLS_AT_ONCE", 1)
    app_run = AppRun(tmp_path, {f"{n}.png": BadOutput("cut off") for n in range(5)})
    app_run.pick_folder()
    seen = []
    app_run.client.before_reply = lambda: seen.append(app_run.browser.get("/").text)
    app_run.approve([f"{n}.png" for n in range(5)])
    assert states(seen[-1]) == ["Skipped"] * 4 + ["Reading"]


def test_searches_are_listed_while_planning(app_run):
    app_run.go_to_topics()
    seen = []
    real = app_run._search
    app_run._search = lambda query, sites: seen.append(app_run.browser.get("/").text) or real(query, sites)
    app_run.services.make_search = lambda: app_run._search
    app_run.send("/topics", **app_run.topic_form())
    assert app_run.queries and app_run.queries[0] in seen[0] and 'class="state now">Searching<' in seen[0]


def test_small_previews_are_small_and_private(app_run):
    app_run.pick_folder()
    small = app_run.browser.get(f"/thumb/{app_run.image_id('study.png')}")
    assert small.status_code == 200 and small.headers["Content-Type"] == "image/jpeg" and len(small.data) < 20_000
    assert app_run.browser.get("/thumb/unknown").status_code == 404
    assert app_run.app.test_client().get(f"/thumb/{app_run.image_id('study.png')}").status_code == 403


def test_calendar_names_the_topic_on_each_day(app_run):
    page = app_run.go_to_roadmap()
    days = re.findall(r'<td class="study tone-system-design">.*?</td>', page, re.S)
    assert len(days) == 2 and all("Consistent hashing" in day for day in days)


def test_done_page_names_the_first_session_added(app_run):
    app_run.go_to_roadmap()
    events = [i for i in app_run.app.current_run().items if i.kind == "event"]
    page = app_run.add_items([events[1].key])
    assert "Wed 6 Jan" in page and "Mon 4 Jan" not in page


def test_done_page_without_sessions(app_run):
    app_run.go_to_roadmap()
    reminder = next(i for i in app_run.app.current_run().items if i.kind == "reminder")
    page = app_run.add_items([reminder.key])
    assert "Added 1 item" in page and "First session" not in page


def test_roadmap_says_closed_topics_are_added_too(app_run):
    """The page can't count boxes in closed topics, so it must not show a number."""
    page = app_run.go_to_roadmap()
    assert "in closed topics too" in page and 'class="ticked"' not in page


# Live updates

def events(reply):
    """Each update as (name, page)."""
    return [(name, json.loads(data)) for name, data in re.findall(r"event: (\w+)\ndata: (.*)\n\n", reply.text)]


def test_updates_arrive_without_asking_again(app_run):
    """One request, opened while the first image is being read, brings every change and then the next step."""
    app_run.pick_folder()
    started, go_on = threading.Event(), threading.Event()
    app_run.client.before_reply = lambda: (started.set(), go_on.wait(5))
    run = app_run.app.current_run()
    app_run.browser.post("/images", data={"run": run.id, "image": [app_run.image_id("study.png")]})
    started.wait(5)
    threading.Timer(0.1, go_on.set).start()
    reply = app_run.browser.get("/events")
    assert reply.mimetype == "text/event-stream"
    found = events(reply)
    assert found[-1][0] == "next" and {name for name, _ in found[:-1]} == {"page"}
    assert "Reading" in states(found[0][1])
    assert "http-equiv" not in found[0][1]


def test_updates_keep_the_message_for_the_next_page(app_run):
    app_run.pick_folder()
    run = app_run.app.current_run()
    run.notice = "Something to say"
    assert events(app_run.browser.get("/events")) == [("next", None)]
    assert "Something to say" in app_run.page


def test_updates_are_private_and_only_our_script_can_run(app_run):
    assert app_run.app.test_client().get("/events").status_code == 403
    rules = app_run.browser.get("/").headers["Content-Security-Policy"]
    assert "script-src 'self';" in rules and "connect-src 'self';" in rules
    assert "unsafe-eval" not in rules and "script-src 'self' 'unsafe-inline'" not in rules
    pages = app_run.browser.get("/").text + app_run.pick_folder()
    assert re.findall(r"<script[^>]*>", pages) == []  # only the progress page needs it


def test_text_from_images_cannot_run_in_an_update(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.web.run.CALLS_AT_ONCE", 1)
    bad = "<img src=x onerror=alert(1)>\n\nevent: next"
    app_run = AppRun(tmp_path, {f"{n}.png": {**STUDY, "topic": bad} for n in range(5)})
    app_run.pick_folder()
    seen = []
    app_run.client.before_reply = lambda: seen.append(app_run.browser.get("/").text)
    app_run.approve([f"{n}.png" for n in range(5)])
    assert "&lt;img src=x" in seen[-1] and "<img src=x" not in seen[-1]


# The line of steps

def line(page):
    """Each station as (name, done, current), or [] when the line isn't shown."""
    found = re.search(r'<ol class="metro.*?</ol>', page, re.S)
    return [(name, "passed" in attributes, "aria-current" in attributes)
            for attributes, name in re.findall(r"<li([^>]*)>([A-Za-z]+)", found[0])] if found else []


def test_line_appears_only_after_a_folder_is_picked(app_run):
    assert line(app_run.page) == []
    app_run.services.pick_folder = lambda: seen.append(line(app_run.browser.get("/").text)) or app_run.folder
    seen = []
    page = app_run.pick_folder()
    assert seen == [[]]  # the picker is still open
    assert line(page) == [("Folder", True, False), ("Images", False, True), ("Topics", False, False),
                          ("Roadmap", False, False), ("Done", False, False)]
    assert page.index("<main") < page.index('class="metro')
    assert line(app_run.send("/stop")) == []


def test_line_moves_while_working_and_ends_at_done(app_run):
    app_run.pick_folder()
    seen = []
    app_run.client.before_reply = lambda: seen.append(app_run.browser.get("/").text)
    page = app_run.approve(["study.png"])
    assert 'class="metro moving"' in seen[0] and 'class="metro"' in page
    app_run.send("/topics", **app_run.topic_form())
    assert all(done for _, done, _ in line(app_run.add_items()))
