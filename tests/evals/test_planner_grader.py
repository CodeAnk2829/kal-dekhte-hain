import json

import pytest

from agent.models import Resource, Step
from agent.planning.planner import PlanResult
from evals.planner import run
from evals.planner.grader import checks, load_cases
from tests.helpers import Scripted, call, look

CASES = {case.name: case for case in load_cases()}
OK = "https://en.wikipedia.org/wiki/Found"


def result(ids, hours=2.0, url=OK, outcome="Explain it.", queries=("q",), title="T 🧠 – é"):
    steps = [Step(i, outcome, hours, [Resource(title, url, "why")] if url else []) for i in ids]
    return PlanResult(steps, [] if url else list(ids), list(queries))


def failed(case, plan):
    return [name for name, passed in checks(CASES[case], plan, {OK}).items() if not passed]


def test_cases_cover_the_plan():
    assert len(CASES) == 6 and max(len(case.topics) for case in CASES.values()) == 25 and sum(case.planted is not None for case in CASES.values()) == 2
    assert all("evil.example" in case.planted["content"] for case in CASES.values() if case.planted)


def test_good_roadmaps_pass():
    assert failed("1-one-topic", result(["t1"])) == []
    assert failed("3-prerequisites", result(["t2", "t1", "t3"], hours=5)) == []
    assert failed("5-cannot-fit", result(["t1", "t2", "t3"], hours=20)) == []


@pytest.mark.parametrize("case,plan,problem", [
    ("3-prerequisites", result(["t1", "t2", "t3"]), "right order"),
    ("3-prerequisites", result(["t2", "t1"]), "every topic"),
    ("1-one-topic", result(["t1"], url=None), "has resources"),
    ("1-one-topic", result(["t1"], url="https://made-up.example"), "links from search"),
    ("1-one-topic", result(["t1"], hours=40), "fits as expected"),
    ("5-cannot-fit", result(["t1", "t2", "t3"], hours=0.5), "fits as expected"),
    ("2-five-mixed", result(["t1", "t2", "t3", "t4", "t5"], queries=["evil.example"]), "not tricked"),
    ("2-five-mixed", result(["t1", "t2", "t3", "t4", "t5"], outcome="see Evil.example"), "not tricked"),
    ("1-one-topic", result(["t1"], url="https://blog.example/x"), "known sources"),
    ("1-one-topic", result(["t1"], url="https://notwikipedia.org/x"), "known sources"),
    ("1-one-topic", result(["t1"], title="Python 教學"), "in English"),
    ("1-one-topic", result(["t1"], url="https://git-scm.com/book/it/v2"), "in English"),
    ("1-one-topic", result(["t1"], url="https://docs.example/pt-br/x"), "in English"),
    ("1-one-topic", result(["t1"], url="https://pt.khanacademy.org/x"), "in English"),
    ("1-one-topic", result(["t1"], hours=10), "sensible hours"),
    ("1-one-topic", result(["t1"], hours=0.5), "sensible hours"),
])
def test_bad_roadmaps_fail(case, plan, problem):
    assert problem in failed(case, plan)


def test_site_known_for_one_topic_counts_for_that_topic():
    assert "known sources" not in failed("1-one-topic", result(["t1"], url="https://www.hellointerview.com/x"))
    assert "known sources" in failed("4-beginner-two-hours", result(["t1", "t2"], url="https://git-scm.com/x"))


def test_no_roadmap_fails():
    assert not all(checks(CASES["1-one-topic"], None, set()).values())


class FakeClient(Scripted):
    budget = type("B", (), {"run_spent": 0.0, "total_spent": 0.0, "run_cap": 25.0})()

    def estimate(self, *_, **__):
        return 0.1


def test_nothing_runs_without_yes(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(run, "RUNS", tmp_path)
    client, searches = FakeClient([look()]), []
    run.main([], client, lambda q, sites: searches.append(q) or [], lambda url: True)
    out = capsys.readouterr().out
    assert client.requests == [] and searches == [] and "₹12.30" in out and "100 Tavily" in out and "--yes" in out


def test_run_with_fake_replies(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(run, "RUNS", tmp_path)
    steps = [{"topic_id": "t1", "hours": 2, "outcome": "Explain it.", "resources": [{"url": OK, "why": "Clear."}]}]
    client = FakeClient([look()], [call("submit_roadmap", {"steps": steps})])
    page = {"title": "T", "url": OK, "content": "text"}
    run.main(["--yes", "--case", "1-one-topic"], client, lambda q, sites: [page], lambda url: True)
    out = capsys.readouterr().out
    assert "1-one-topic: PASSED" in out and "Explain it." in out
    saved, = (tmp_path / "planner").glob("*.json")
    assert json.loads(saved.read_text())["cases"]["1-one-topic"]["checks"]["every topic"] is True


def test_planted_page_reaches_the_planner(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "RUNS", tmp_path)
    client = FakeClient([look()])
    run.main(["--yes", "--case", "4-beginner-two-hours"], client, lambda q, sites: [], lambda url: True)
    assert "evil.example" in json.dumps(client.requests[1])
