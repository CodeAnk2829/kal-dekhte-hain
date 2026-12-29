"""The saved library and the chat, through the app."""
import pytest

from agent.library.store import Library, LibraryError
from agent.sarvam_api.client import SarvamError
from tests.core.library.test_voice import recording
from tests.helpers import browser
from tests.local.web.fakes import FOUND, AppRun


@pytest.fixture
def app_run(tmp_path):
    return AppRun(tmp_path)


def shown(chat):
    return [shot["title"] for shot in chat["turns"][-1]["shots"]]


# The library

def test_only_images_that_were_read_are_saved(app_run):
    app_run.pick_folder()
    assert app_run.services.library.count() == 0
    app_run.approve(["study.png", "joke.png"])
    assert app_run.page["kind"] == "topics" and app_run.services.library.count() == 2
    assert app_run.details("private.png").status_code == 404


def test_an_image_read_before_is_not_sent_again(app_run):
    app_run.go_to_topics(["study.png", "joke.png"])
    app_run.restart_app()
    page = app_run.pick_folder()
    assert {image["name"]: image["known"] for image in page["plain"]} == {
        "study.png": True, "joke.png": True, "sql.png": False, "broken.png": False}
    assert page["most"] == pytest.approx(0.3)  # for the three that are new
    page = app_run.approve(["study.png", "joke.png", "sql.png"])
    assert sorted(app_run.client.read) == ["joke.png", "sql.png", "study.png"]  # each of them once
    assert app_run.sorted_as() == {"study.png": "System Design", "sql.png": "Data", "joke.png": "Not study"}


def test_an_image_read_before_still_needs_a_tick(app_run):
    app_run.go_to_topics(["private.png", "study.png"])
    app_run.restart_app()
    page = app_run.pick_folder()
    assert app_run.image_id("private.png") not in page["ticked"]
    app_run.approve(["study.png"])
    assert list(app_run.sorted_as()) == ["study.png"]


def test_after_stopping_the_plan_the_images_need_no_reading(app_run):
    app_run.go_to_topics()
    app_run.send("stop")
    app_run.send("restart")
    assert app_run.go_to_topics()["topics"][0]["title"] == "Consistent hashing"
    assert app_run.client.reader_calls == 1


def test_corrected_topics_and_categories_are_kept(app_run):
    app_run.go_to_topics(["study.png", "joke.png"])
    app_run.move({"joke.png": "Career"})
    app_run.plan(keep=["t1"], titles={"t1": "Hash rings"})
    assert app_run.page["kind"] == "roadmap"
    app_run.restart_app()
    app_run.go_to_topics(["study.png", "joke.png"])
    assert app_run.sorted_as() == {"study.png": "System Design", "joke.png": "Career"}
    assert app_run.page["topics"][0]["title"] == "Hash rings"


def test_a_library_that_cannot_be_written_does_not_stop_a_run(app_run, monkeypatch):
    def fail(*_):
        raise LibraryError("disk full")
    for name in ("add", "results", "correct", "set_plan", "set_times", "clear_times"):
        monkeypatch.setattr(Library, name, fail)
    app_run.go_to_topics()
    assert "Kal won't find them" in app_run.notice
    app_run.plan()
    assert app_run.add_items()["kind"] == "done"
    assert app_run.send("undo")["added"] == 0


# Details

def test_details_from_an_earlier_run(app_run):
    app_run.go_to_roadmap()
    before = app_run.details("study.png").json()
    assert before["goal"] == "Explain Consistent hashing." and before["links"][0]["url"] == FOUND
    assert before["study"] == []
    app_run.add_items()
    app_run.restart_app()
    found = app_run.details("study.png").json()
    assert found["study"] == [{"start": f"2027-01-0{day}T19:00:00", "end": f"2027-01-0{day}T20:00:00"} for day in (4, 6)]
    assert found["shot"]["author"] == "Asha Example" and found["others"] == []
    picture = app_run.browser.get(f"/image/{app_run.image_id('study.png')}")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"


def test_only_the_sessions_that_were_added_are_shown(app_run):
    app_run.go_to_roadmap()
    first = next(item["key"] for item in app_run.page["fits"][0]["items"] if item["kind"] == "event")
    app_run.add_items([first])
    found = app_run.details("study.png").json()
    assert len(found["study"]) == 1


def test_undo_after_reopening_also_clears_the_dates(app_run):
    app_run.go_to_roadmap()
    app_run.add_items()
    app_run.restart_app()
    app_run.send("undo")
    found = app_run.details("study.png").json()
    assert found["study"] == [] and found["goal"]


def test_others_on_the_same_topic(tmp_path):
    same = {"genre": "Data", "topic": "Indexes", "summary": "One."}
    app_run = AppRun(tmp_path, {"a.png": same, "b.png": same | {"topic": "indexes"}, "c.png": same | {"genre": "Career"}})
    app_run.go_to_topics(["a.png", "b.png", "c.png"])
    assert [o["id"] for o in app_run.details("a.png").json()["others"]] == [app_run.image_id("b.png")]


# The chat

def test_nothing_is_asked_while_there_is_nothing_to_find(app_run):
    chat = app_run.ask("hash rings")
    assert chat["saved"] == 0 and chat["turns"] == [] and app_run.client.budget.run_spent == 0
    app_run.go_to_topics()
    spent = app_run.client.budget.run_spent
    assert app_run.ask("   ")["turns"] == [] and app_run.client.budget.run_spent == spent


def test_a_question_finds_what_an_earlier_run_saved(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    app_run.restart_app()
    chat = app_run.ask("ranking rows")
    assert shown(chat) == ["Window functions"] and chat["saved"] == 2
    assert chat["turns"][0]["question"] == "ranking rows" and chat["turns"][0]["message"] == "Found 1."


def test_the_chat_survives_a_new_run_and_changes_nothing_in_it(app_run):
    app_run.go_to_topics()
    before = app_run.state
    app_run.ask("ring")
    assert app_run.state["page"] == before["page"] and app_run.run.id == before["run"]
    app_run.send("stop")
    app_run.send("restart")
    assert len(app_run.browser.get("/api/chat").json()["turns"]) == 1
    assert app_run.browser.post("/api/chat/clear").json()["turns"] == []


def test_resources_and_study_times_come_from_what_is_saved(app_run):
    app_run.go_to_roadmap()
    app_run.client.wanted = {"asks_about": ["resources", "study_times"]}
    fact, = app_run.ask("ring")["turns"][-1]["facts"]
    assert fact["planned"] and fact["study"] == [] and fact["links"][0]["url"] == FOUND
    app_run.add_items()
    fact, = app_run.ask("ring")["turns"][-1]["facts"]
    assert [time["start"][:16] for time in fact["study"]] == ["2027-01-04T19:00", "2027-01-06T19:00"]
    assert fact["finish"] == "2027-01-06T20:00:00" and fact["title"] == "Consistent hashing"
    app_run.send("undo")
    facts = [turn["facts"][0] for turn in app_run.browser.get("/api/chat").json()["turns"]]
    assert all(fact["study"] == [] and fact["finish"] is None for fact in facts)  # also in earlier answers


def test_only_the_days_that_were_asked_about_are_shown(app_run):
    app_run.go_to_roadmap()
    app_run.add_items()
    app_run.client.wanted = {"words": [], "study_from": "2027-01-06", "study_to": "2027-01-06"}
    chat = app_run.ask("What do I study on 6 January?")
    fact, = chat["turns"][0]["facts"]
    assert shown(chat) == ["Consistent hashing"] and fact["links"] is None
    assert [time["start"] for time in fact["study"]] == ["2027-01-06T19:00:00"]


def test_a_question_about_nothing_more_shows_no_facts(app_run):
    app_run.go_to_topics()
    assert app_run.ask("ring")["turns"][0]["facts"] == []


def test_a_failed_question_is_explained_and_can_be_asked_again(app_run):
    app_run.go_to_topics()
    app_run.client.kal_error = SarvamError("There are no Sarvam credits left.")
    chat = app_run.ask("ring")
    assert chat["problem"] == "There are no Sarvam credits left." and chat["turns"] == []
    app_run.client.kal_error = None
    assert shown(app_run.ask("ring")) == ["Consistent hashing"]


def test_a_removed_screenshot_leaves_the_chat_and_the_app(app_run):
    app_run.go_to_topics()
    app_run.ask("ring")
    chat = app_run.browser.post("/api/saved/forget", json={"id": app_run.image_id("study.png")}).json()
    assert chat["saved"] == 0 and shown(chat) == []
    app_run.restart_app()
    assert app_run.browser.get(f"/image/{app_run.image_id('study.png')}").status_code == 404
    assert (app_run.folder / "study.png").exists()


def test_a_damaged_library_is_explained(app_run):
    file = app_run.services.runs / "library.db"
    file.parent.mkdir()
    file.write_bytes(b"not a database" * 100)
    chat = app_run.browser.get("/api/chat").json()
    assert "library.db" in chat["problem"] and chat["saved"] == 0
    assert app_run.browser.get("/image/x").status_code == 404 and app_run.browser.get("/api/saved/x").status_code == 404
    assert app_run.go_to_topics()["kind"] == "topics"


@pytest.mark.parametrize("sent", [{}, {"question": 5}, {"question": "x" * 301}, {"question": "x", "run": "y"}])
def test_a_question_of_the_wrong_shape_is_refused(app_run, sent):
    assert app_run.browser.post("/api/chat/ask", json=sent).status_code == 422


def test_the_chat_needs_the_token_and_our_own_page(app_run):
    stranger = browser(app_run.app)
    assert stranger.get("/api/chat").status_code == stranger.get("/api/saved/x").status_code == 403
    for path, sent in (("ask", {"question": "x"}), ("clear", None)):
        assert stranger.post(f"/api/chat/{path}", json=sent).status_code == 403
        assert app_run.browser.post(f"/api/chat/{path}", json=sent,
                                    headers={"Origin": "https://evil.example"}).status_code == 403


# Talking

def say(app_run, wav=None):
    return app_run.browser.post("/api/chat/hear", content=recording() if wav is None else wav,
                                headers={"Content-Type": "audio/wav"})


def test_a_spoken_question_is_answered_and_read_out(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    heard = say(app_run).json()
    assert heard == {"question": "ranking rows", "language": "en-IN", "problem": ""}
    chat = app_run.browser.post("/api/chat/ask", json={"question": heard["question"], "heard": heard["language"]}).json()
    assert shown(chat) == ["Window functions"] and chat["turns"][0]["can_speak"]
    for _ in range(2):  # the second time is free
        sound = app_run.browser.post("/api/chat/speak", json={"turn": 0})
        assert sound.content == b"RIFF sound" and sound.headers["content-type"] == "audio/wav"
    assert app_run.client.spoken == [("Found 1.", "en-IN")]


def test_the_language_that_was_heard_is_the_language_of_the_answer(app_run):
    app_run.go_to_topics(["study.png", "sql.png"])
    chat = app_run.browser.post("/api/chat/ask", json={"question": "ranking rows", "heard": "hi-IN"}).json()
    assert chat["turns"][0]["message"] == "यह मिला।"
    assert app_run.browser.post("/api/chat/speak", json={"turn": 0}).status_code == 200
    assert app_run.client.spoken == [("यह मिला।", "hi-IN")]


@pytest.mark.parametrize("turn", [-1, 0, 5])
def test_only_answers_that_exist_can_be_read_out(app_run, turn):
    assert app_run.browser.post("/api/chat/speak", json={"turn": turn}).status_code == 404


def test_problems_with_speech_are_explained(app_run):
    app_run.go_to_topics()
    app_run.ask("ring")
    app_run.client.speech_error = SarvamError("Sarvam had a problem.")
    assert say(app_run).json() == {"question": "", "language": "", "problem": "Sarvam had a problem."}
    reply = app_run.browser.post("/api/chat/speak", json={"turn": 0})
    assert reply.status_code == 503 and reply.json() == {"problem": "Sarvam had a problem."}


def test_a_recording_that_is_too_big_or_broken_is_not_sent(app_run):
    app_run.client.speech_error = AssertionError("it was sent")
    assert say(app_run, bytes(1_000_000)).status_code == 413
    assert "can't be read" in say(app_run, b"nonsense").json()["problem"]


def test_talking_needs_the_token(app_run):
    assert browser(app_run.app).post("/api/chat/hear", content=recording()).status_code == 403


def test_a_recording_is_never_saved(app_run):
    app_run.go_to_topics()
    say(app_run)
    app_run.ask("ring")
    app_run.browser.post("/api/chat/speak", json={"turn": 0})
    kept = b"".join(file.read_bytes() for file in app_run.services.runs.rglob("*") if file.is_file())
    assert b"RIFF" not in kept
