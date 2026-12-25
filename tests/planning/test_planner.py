import json

import pytest

from agent.models import Topic
from agent.planning.planner import PlannerStopped, plan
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


def test_stop_between_searches():
    searches = []
    client = Scripted([look("a", "c1"), look("b", "c2")])
    with pytest.raises(PlannerStopped):
        run(client, search=lambda query, sites: searches.append(query) or [], should_stop=lambda: bool(searches))
    assert searches == ["a"]


def test_no_topics_costs_nothing():
    client = Scripted([GOOD])
    assert run(client, topics=[]).steps == [] and client.requests == []
