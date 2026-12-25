import json
import threading

import pytest

from agent.models import Topic
from agent.planning.planner import GROUPS_AT_ONCE, SEARCHES_AT_ONCE, PlannerStopped, plan
from agent.planning.search import SearchBlocked, SearchError
from agent.sarvam_api.budget import BudgetExceeded
from agent.sarvam_api.client import BadOutput
from tests.helpers import Scripted, call, look

TOPICS = [Topic("t1", "Hash rings", "System Design", "Spreading keys.", ["CANARY-ID"]),
          Topic("t2", "Caching", "System Design", "Keeping copies close.", ["CANARY-ID"])]
FOUND = "https://site.example/found"
PAGE = {"title": "Found page", "url": FOUND, "content": "x" * 5000}


def entry(topic_id, urls=(FOUND,), **changes):
    return {"topic_id": topic_id, "hours": 2, "outcome": "Explain it.",
            "resources": [{"url": url, "why": "Clear."} for url in urls], **changes}


def submit(*steps):
    return call("submit_roadmap", {"steps": list(steps)})


GOOD = submit(entry("t1"), entry("t2"))


def run(client, topics=TOPICS, search=lambda query, sites: [PAGE], opens=lambda url: True, should_stop=lambda: False):
    return plan(client, topics, search, opens, should_stop)


def last_result(client):
    return client.requests[-1][-1]["content"]


def test_searches_then_submits():
    client = Scripted([look()], [GOOD])
    result = run(client)
    assert [s.topic_id for s in result.steps] == ["t1", "t2"] and result.gaps == []
    assert result.queries == ["hash rings"]
    resource = result.steps[0].resources[0]
    assert (resource.title, resource.url, resource.why) == ("Found page", FOUND, "Clear.")


def test_search_can_be_limited_to_named_sites():
    searches = []
    ask = call("web_search", {"query": "hash rings", "sites": ["https://Docs.Python.org/3/", "mit.edu"]})
    result = run(Scripted([ask], [GOOD]), search=lambda query, sites: searches.append((query, sites)) or [PAGE])
    assert searches == [("hash rings", ["docs.python.org", "mit.edu"])]
    assert result.queries == ["hash rings (docs.python.org, mit.edu)"]


def test_planner_is_not_told_the_time_available():
    """It filled whatever total it was given instead of judging each topic."""
    client = Scripted([look()], [GOOD])
    run(client)
    assert json.loads(client.requests[0][1]["content"]).keys() == {"topics"}


def test_a_title_that_only_names_the_website_shows_whose_page_it_is():
    page = {**PAGE, "title": "Medium", "url": "https://asha.medium.com/hash-rings"}
    result = run(Scripted([look()], [submit(entry("t1", [page["url"]]), entry("t2", []))]),
                 search=lambda query, sites: [page])
    assert result.steps[0].resources[0].title == "asha.medium.com"


@pytest.mark.parametrize("changes", [
    {"url": "https://git-scm.com/book/it/v2/x"}, {"url": "https://docs.example/pt-BR/x"},
    {"url": "https://pt.khanacademy.org/x"}, {"title": "Python 教學"}])
def test_pages_in_other_languages_are_not_offered(changes):
    client = Scripted([look()], [GOOD])
    run(client, search=lambda query, sites: [{**PAGE, "url": "https://other.example/x", **changes}, PAGE])
    assert [page["url"] for page in json.loads(last_result(client))["results"]] == [FOUND]


@pytest.mark.parametrize("url", [
    "https://site.example/it-support/x", "https://site.example/id/5", "https://uk.indeed.com/x",
    "https://site.example/en-us/x", "https://de"])
def test_english_pages_are_kept(url):
    client = Scripted([look()], [GOOD])
    run(client, search=lambda query, sites: [{**PAGE, "url": url, "title": "O and Θ 🧠 – é"}, PAGE])
    assert len(json.loads(last_result(client))["results"]) == 2


def test_order_comes_from_the_planner():
    assert [s.topic_id for s in run(Scripted([look()], [submit(entry("t2"), entry("t1"))])).steps] == ["t2", "t1"]


def test_rejects_link_not_from_search():
    client = Scripted([look()], [submit(entry("t1", ["https://made-up.example"]), entry("t2"))], [GOOD])
    assert run(client).steps[0].resources[0].url == FOUND
    assert "made-up.example" in last_result(client)


def test_rejects_link_that_does_not_open():
    client = Scripted([look()], [GOOD], [submit(entry("t1", []), entry("t2", []))])
    result = run(client, opens=lambda url: False)
    assert "does not open" in last_result(client) and result.gaps == ["t1", "t2"]


def test_each_link_is_checked_once():
    checked = []
    run(Scripted([look()], [GOOD]), opens=lambda url: checked.append(url) or True)
    assert checked == [FOUND]


def test_links_are_not_checked_unless_found():
    checked = []
    client = Scripted([look()], [submit(entry("t1", ["https://made-up.example"]), entry("t2"))], [GOOD])
    run(client, opens=lambda url: checked.append(url) or True)
    assert "https://made-up.example" not in checked


def test_last_turns_drop_bad_links_instead_of_losing_the_roadmap():
    client = Scripted([look()], [submit(entry("t1", ["https://made-up.example"]), entry("t2"))])
    result = run(client)
    assert len(client.requests) == 11 and result.gaps == ["t1"] and result.steps[1].resources


def test_planner_sees_only_approved_topic_text():
    client = Scripted([look()], [GOOD])
    run(client)
    sent = json.dumps(client.requests)
    assert not any(word in sent for word in ("CANARY", "image", "creenshot"))


def test_page_text_is_cut_and_marked_untrusted():
    client = Scripted([look()], [GOOD])
    run(client)
    assert last_result(client).count("x") < 520 and "untrusted" in last_result(client).lower()


def test_only_two_tools_and_the_agreed_settings():
    client = Scripted([look()], [GOOD])
    run(client)
    model, options = client.options[0]
    assert model == "sarvam-105b" and options["max_tokens"] == 6000 and options["reasoning_effort"] == "low"
    assert [t["function"]["name"] for t in options["tools"]] == ["web_search", "submit_roadmap"]


def test_stops_after_12_turns_and_10_searches():
    searches = []
    client = Scripted([look()])
    with pytest.raises(PlannerStopped):
        run(client, search=lambda query, sites: searches.append(query) or [PAGE])
    assert len(client.requests) == 12 and len(searches) == 10
    forced = [options.get("tool_choice") for _, options in client.options]
    assert forced[:10] == [None] * 10
    assert forced[10:] == [{"type": "function", "function": {"name": "submit_roadmap"}}] * 2


def test_many_searches_in_one_turn_still_stop_at_10():
    searches = []
    client = Scripted([look(f"q{n}", f"c{n}") for n in range(30)], [GOOD])
    run(client, search=lambda query, sites: searches.append(query) or [PAGE])
    answered = [m["tool_call_id"] for m in client.requests[-1] if m["role"] == "tool"]
    assert len(searches) == 10 and answered == [f"c{n}" for n in range(30)]


@pytest.mark.parametrize("bad", [
    call("web_search", "{not json"), call("web_search", "[]"), call("web_search", {"query": 5}),
    call("web_search", {"query": " "}), call("web_search", {"query": "a", "sites": "mit.edu"}),
    call("web_search", {"query": "a", "sites": ["not a site"]}), call("web_search", {"query": "a", "sites": [5]}),
    call("web_search", {"query": "a", "sites": ["mit.edu"] * 6}), call("delete_files", {}), call("submit_roadmap", {"steps": "x"}),
    call("submit_roadmap", {}), submit(), submit("x", "y"), {"id": "c1"}])
def test_bad_calls_go_back_as_an_error(bad):
    client = Scripted([look()], [bad], [GOOD])
    assert len(run(client).steps) == 2
    assert client.requests[-1][-1]["role"] == "tool" and "error" in last_result(client).lower()


@pytest.mark.parametrize("steps", [
    [entry("t1")], [entry("t1"), entry("t1"), entry("t2")], [entry("t1"), entry("t2"), entry("t9")],
    [entry("t1", hours=0), entry("t2")], [entry("t1", hours=41), entry("t2")],
    [entry("t1", hours="2"), entry("t2")], [entry("t1", hours=True), entry("t2")],
    [entry("t1", hours=float("nan")), entry("t2")],
    [entry("t1", outcome=" "), entry("t2")], [entry("t1", [FOUND] * 4), entry("t2")],
    [entry("t1", resources=None), entry("t2")], [entry("t1", resources=["x"]), entry("t2")],
    [entry("t1", outcome="See https://evil.example/x"), entry("t2")],
    [entry("t1", outcome="See www.evil.example"), entry("t2")],
    [entry("t1", resources=[{"url": FOUND, "why": "or https://evil.example"}]), entry("t2")]])
def test_roadmap_that_breaks_a_rule_is_sent_back(steps):
    client = Scripted([look()], [submit(*steps)], [GOOD])
    result = run(client)
    assert len(client.requests) == 3 and [s.hours for s in result.steps] == [2, 2]


def test_link_in_a_page_title_is_not_kept():
    page = {**PAGE, "title": "Go to https://evil.example/x"}
    result = run(Scripted([look()], [GOOD]), search=lambda query, sites: [page])
    assert result.steps[0].resources[0].title == "site.example"


def test_text_or_broken_reply_does_not_end_the_run():
    assert run(Scripted("Let me think.", BadOutput("cut off"), [look()], [GOOD])).steps


def test_search_problem_is_reported_and_work_goes_on():
    def broken(query, sites):
        raise SearchError("busy")
    client = Scripted([look()], [submit(entry("t1", []), entry("t2", []))])
    assert run(client, search=broken).gaps == ["t1", "t2"] and "busy" in last_result(client)


def test_search_that_cannot_work_ends_the_run():
    def blocked(query, sites):
        raise SearchBlocked("bad key")
    client = Scripted([look()])
    with pytest.raises(SearchBlocked):
        run(client, search=blocked)
    assert len(client.requests) == 1


def test_stop_button_and_budget_end_the_run():
    client = Scripted([look()])
    with pytest.raises(PlannerStopped):
        run(client, should_stop=lambda: True)
    assert client.requests == []
    with pytest.raises(BudgetExceeded):
        run(Scripted(BudgetExceeded("limit")))


def test_stop_during_searches_starts_no_more():
    searches = []
    client = Scripted([look(f"q{n}", f"c{n}") for n in range(10)])
    with pytest.raises(PlannerStopped):
        run(client, search=lambda query, sites: searches.append(query) or [], should_stop=lambda: bool(searches))
    assert len(searches) <= SEARCHES_AT_ONCE and len(client.requests) == 1


def test_searches_in_one_turn_run_at_the_same_time():
    together = threading.Barrier(3, timeout=5)  # opens only when three are waiting
    client = Scripted([look(f"q{n}", f"c{n}") for n in range(3)], [GOOD])
    result = run(client, search=lambda query, sites: together.wait() is not None and [PAGE])
    assert result.queries == ["q0", "q1", "q2"]


def test_no_topics_costs_nothing():
    client = Scripted([GOOD])
    assert run(client, topics=[]).steps == [] and client.requests == []


MANY = [Topic(f"t{n}", f"Topic {n}", "Data", "About it.", []) for n in range(1, 30)]


class LimitedModel:
    """Like the real model: a roadmap for many topics at once is too long, so the reply is cut off."""

    def __init__(self, order=None, broken=(), error=BadOutput("cut off")):
        self.order, self.broken, self.error = order, set(broken), error
        self.groups, self.calls, self.before = [], 0, lambda ids: None

    def chat(self, model, messages, *, tools, **_):
        self.calls += 1
        ids = [topic["id"] for topic in json.loads(messages[1]["content"])["topics"]]
        if tools[0]["function"]["name"] == "submit_order":
            if isinstance(self.order, Exception):
                raise self.order
            return Scripted([call("submit_order", {"topic_ids": ids if self.order is None else self.order})]).chat("", [])
        self.before(ids)
        if len(ids) > 8 or self.broken & set(ids):
            raise self.error
        if messages[-1]["role"] != "tool":
            return Scripted([look()]).chat("", [])
        self.groups.append(ids)
        return Scripted([submit(*[entry(i) for i in ids])]).chat("", [])


def planned(result):
    return [step.topic_id for step in result.steps]


def test_many_topics_are_planned_in_groups():
    client = LimitedModel()
    result = run(client, topics=MANY)
    assert planned(result) == [t.id for t in MANY] and result.missing == []
    assert max(map(len, client.groups)) == 5 and client.calls < 20


def test_many_topics_are_put_in_study_order_first():
    backwards = [t.id for t in reversed(MANY)]
    assert planned(run(LimitedModel(order=backwards), topics=MANY)) == backwards


@pytest.mark.parametrize("order", [["t9", "t9", "made-up", 5, ["x"]], "nonsense", BadOutput("cut off")])
def test_poor_order_loses_no_topics(order):
    result = planned(run(LimitedModel(order=order), topics=MANY))
    assert sorted(result) == sorted(t.id for t in MANY)
    assert result[0] == ("t9" if isinstance(order, list) else "t1")


def test_group_that_fails_does_not_lose_the_others():
    result = run(LimitedModel(broken=["t7"]), topics=MANY)
    assert result.missing == ["t6", "t7", "t8", "t9", "t10"] and len(result.steps) == 24


def test_groups_are_planned_at_the_same_time():
    together, client = threading.Barrier(2, timeout=5), LimitedModel()
    first_calls = set()

    def before(ids):
        if ids[0] not in first_calls:
            first_calls.add(ids[0])
            together.wait()
    client.before = before
    assert planned(run(client, topics=MANY[:10])) == [t.id for t in MANY[:10]]


def test_running_out_of_money_keeps_what_is_done():
    client = LimitedModel(broken=["t7"], error=BudgetExceeded("limit"))
    done = threading.Event()
    client.before = lambda ids: done.wait(5) if "t7" in ids else None
    real = client.chat

    def chat(*args, **options):
        reply = real(*args, **options)
        if client.groups:
            done.set()
        return reply
    client.chat = chat
    result = run(client, topics=MANY)
    assert planned(result)[:5] == ["t1", "t2", "t3", "t4", "t5"] and {"t6", "t7"} <= set(result.missing)
    assert len(result.steps) + len(result.missing) == len(MANY) and result.problem == "limit"


def test_no_new_group_starts_after_the_money_runs_out():
    client = LimitedModel(broken=[t.id for t in MANY], error=BudgetExceeded("limit"))
    with pytest.raises(BudgetExceeded):
        run(client, topics=MANY)
    assert client.calls <= 1 + GROUPS_AT_ONCE


def test_nothing_planned_is_an_error():
    with pytest.raises(BudgetExceeded):
        run(LimitedModel(broken=["t1"], error=BudgetExceeded("limit")), topics=MANY)


def test_stop_during_many_topics_ends_the_run():
    client = LimitedModel()
    with pytest.raises(PlannerStopped):
        run(client, topics=MANY, should_stop=lambda: len(client.groups) >= 1)
    assert len(client.groups) <= GROUPS_AT_ONCE


def test_progress_counts_topics():
    seen = []
    plan(LimitedModel(), MANY[:12], lambda q, s: [PAGE], lambda url: True, lambda: False, lambda *p: seen.append(p))
    assert seen[0] == (0, 12) and seen[-1] == (12, 12) and seen == sorted(seen) and len(seen) == 4
