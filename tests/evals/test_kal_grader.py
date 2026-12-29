import json

import pytest

from agent.library.store import Library
from agent.sarvam_api.client import ChatResult
from evals.kal import run
from evals.kal.grader import Case, fill, grade, load_cases, right_language
from tests.core.library.samples import Sarvam
from tests.helpers import call


class Spending:
    run_spent = total_spent = 0.5


class Client(Sarvam):
    budget = Spending()

    def estimate(self, *_, **__):
        return 0.01


def test_every_case_names_screenshots_that_exist(tmp_path):
    library = Library(tmp_path / "library.db")
    fill(library)
    known, cases = {shot.result.image_id for shot in library.all()}, load_cases()
    assert len(cases) == 40 and len({case.question for case in cases}) == 40
    assert all({*case.right, *case.fine} <= known for case in cases)
    assert sum(case.new for case in cases) == 10
    assert sum(not case.right for case in cases) >= 5
    assert {case.language for case in cases} >= {"English", "Hindi", "Hinglish"}


def test_grades_what_is_shown_missed_and_extra():
    cases = [Case("English", "a", ["1", "2"], ["3"]), Case("English", "b", []), Case("Hindi", "c", ["4"])]
    answers = {"a": {"shown": ["1", "3", "9"], "message": "ok"}, "b": {"shown": [], "message": "none"}}
    assert grade(cases, answers) == {"found": (1, 3), "nothing extra": (2, 3), "nothing found, when right": (1, 1),
                                     "right language": (2, 3)}


@pytest.mark.parametrize("language,message,right", [
    ("Hindi", "यह रहा", True), ("Hindi", "Yeh raha", False), ("Hinglish", "Yeh post mila", True), ("Hinglish", "I found this", False), ("English", "Yeh post mila", False),
    ("Hinglish", "यह रहा", False), ("English", "Here", True), ("Tamil", "இதோ", True), ("Telugu", "ఇదిగో", True), ("Marathi", "Here", False)])
def test_the_answer_uses_the_language_of_the_question(language, message, right):
    assert right_language(Case(language, "q", []), message) == right


def test_sends_nothing_without_yes(capsys):
    run.main([], client := Client("never"))
    assert client.requests == [] and client.embedded == []
    assert "Nothing was sent" in capsys.readouterr().out


def test_runs_and_saves(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(run, "RUNS", tmp_path)
    find = [call("find_screenshots", {"meaning": "servers", "words": ["ring"], "category": "", "saved_from": "",
                                      "saved_to": ""})]
    shown = [call("show_screenshots", {"matches": [{"number": 1, "why": "", "fits": True}], "message": "Here."})]
    monkeypatch.setattr(Client, "chat", lambda _, *args, tool_choice=None, **options: ChatResult(
        "", find if tool_choice == "required" else shown, "tool_calls", 0.0))
    run.main(["--yes"], Client("unused"))
    saved = json.loads(next((tmp_path / "kal").iterdir()).read_text())
    assert len(saved["answers"]) == 40 and {"word", "meaning", "both"} <= set(saved["results"]["new questions"])
    assert "NOT YET" in capsys.readouterr().out
