import json
import re

import pytest

from agent.library.language import known_language
from agent.library.store import Library
from evals.kal import plans
from tests.evals.test_kal_grader import Client
from tests.helpers import call

CASES = plans.load()["questions"]


def test_sends_nothing_without_yes(capsys):
    plans.main([], client := Client("never"))
    assert client.requests == [] and "Nothing was sent" in capsys.readouterr().out


def test_the_cases_name_posts_that_exist(tmp_path):
    plans.fill_plans(library := Library(tmp_path / "library.db"))
    shots = {shot.result.image_id: shot for shot in library.all()}
    assert all(set(case["right"]) <= set(shots) for case in CASES) and len(CASES) == 14
    assert [time.start.day for time in shots["hash"].study] == [28, 30] and shots["rag"].goal and not shots["rag"].times
    assert all(re.compile(words) for case in CASES for words in case["says"])


def test_kal_never_mistakes_the_language_of_a_question():
    known = [(case["language"], known_language(case["question"])) for case in CASES]
    assert all(found.name.startswith(language) for language, found in known if found)


@pytest.mark.parametrize("change,wrong", [({}, None), ({"message": "It is on 28 December."}, "right facts in the answer"),
    ({"shown": ["hash"]}, "right posts"), ({"details": []}, "right details"),
    ({"message": "28 aur 30 December ko hai, yeh post mila"}, "right language")])
def test_each_check_catches_its_own_mistake(change, wrong):
    right = {"message": "On 28 and 30 December at 19:00.", "shown": ["hash", "vnodes"], "details": ["study_times"]}
    assert [name for name, ok in plans.check(CASES[0], **right | change).items() if not ok] == ([wrong] if wrong else [])


def test_runs_and_saves(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(plans, "RUNS", tmp_path)
    plans.main(["--yes"], Client([call("cannot_help", {"language": "English", "message": "I can only find screenshots."})]))
    assert "right posts: 2/14" in capsys.readouterr().out
    assert len(json.loads(next((tmp_path / "kal-plans").iterdir()).read_text())) == 14
