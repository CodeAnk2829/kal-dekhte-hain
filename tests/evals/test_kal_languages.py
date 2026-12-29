import json

from agent.library.language import known_language
from evals.kal import languages
from evals.kal.grader import FOLDER, load_cases
from tests.evals.test_kal_grader import Client
from tests.helpers import call

CASES = json.loads((FOLDER / "languages.json").read_text())


def test_sends_nothing_without_yes(capsys):
    languages.main([], client := Client("never"))
    assert client.requests == [] and "Nothing was sent" in capsys.readouterr().out


def test_counts_wrong_and_rewritten_answers(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(languages, "RUNS", tmp_path)
    client = Client([call("cannot_help", {"language": "English", "message": "I can only find screenshots."})])
    languages.main(["--yes"], client)
    out = capsys.readouterr().out
    english = sum(case["language"] == "English" for case in CASES)
    assert f"right language: {english}/{len(CASES)}" in out and "(rewritten)" in out and "right screenshots shown: 0/18" in out
    assert len(json.loads(next((tmp_path / "kal-languages").iterdir()).read_text())) == len(CASES)


def test_every_question_changes_the_language():
    assert all(a["language"] != b["language"] for a, b in zip(CASES, CASES[1:]))


def test_kal_knows_the_language_of_the_test_questions():
    """Without asking the model. The three left out have no telling words."""
    asked = [(case["language"], case["question"], case["heard"]) for case in CASES]
    asked += [(case.language, case.question, "") for case in load_cases()]
    known = [(language, known_language(question, heard)) for language, question, heard in asked]
    assert all(found.name.startswith(language) for language, found in known if found)
    assert sum(found is None for _, found in known) == 4  # one of them is asked twice
