"""No test here uses the network."""
import json

import httpx
import pytest

from agent.planning.search import SearchBlocked, Searcher, SearchError

RESULTS = [{"title": f"Page {n}", "url": f"https://site.example/{n}", "content": "text", "score": 1} for n in range(8)]


class FakeTavily:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.sent = status, body if body is not None else {"results": RESULTS}, []

    def __call__(self, request):
        self.sent.append(request)
        if isinstance(self.status, Exception):
            raise self.status
        return httpx.Response(self.status, json=self.body)


@pytest.fixture
def searcher(tmp_path):
    return lambda fake: Searcher("test-key", tmp_path / "cache", transport=httpx.MockTransport(fake))


def test_returns_at_most_five_results(searcher):
    fake = FakeTavily()
    results = searcher(fake).search("consistent hashing")
    assert len(results) == 5 and results[0] == {"title": "Page 0", "url": "https://site.example/0", "content": "text"}
    request = fake.sent[0]
    assert str(request.url) == "https://api.tavily.com/search"
    assert request.headers["authorization"] == "Bearer test-key"
    assert json.loads(request.content) == {"query": "consistent hashing", "search_depth": "basic", "max_results": 5}


def test_search_limited_to_sites(searcher):
    fake = FakeTavily()
    for sites in (["mit.edu"], ["mit.edu"], []):
        searcher(fake).search("consistent hashing", sites)
    asked = [json.loads(request.content) for request in fake.sent]
    assert [request.get("include_domains") for request in asked] == [["mit.edu"], None]  # each saved separately
    assert all(request["search_depth"] == "basic" for request in asked)  # the other kind costs double


def test_same_search_is_free_the_second_time(searcher, tmp_path):
    fake = FakeTavily()
    first = searcher(fake).search("Consistent hashing")
    assert searcher(fake).search(" consistent  HASHING ") == first and len(fake.sent) == 1
    assert "test-key" not in "".join(p.read_text() for p in (tmp_path / "cache").iterdir())


def test_damaged_saved_search_is_done_again(searcher, tmp_path):
    fake = FakeTavily()
    searcher(fake).search("a")
    next((tmp_path / "cache").iterdir()).write_text("not json")
    assert len(searcher(fake).search("a")) == 5 and len(fake.sent) == 2


@pytest.mark.parametrize("status,error", [
    (401, SearchBlocked), (432, SearchBlocked), (433, SearchBlocked),
    (429, SearchError), (500, SearchError), (httpx.ReadTimeout("slow"), SearchError)])
def test_failures(searcher, tmp_path, status, error):
    with pytest.raises(error):
        searcher(FakeTavily(status, {"error": "test-key"})).search("a")
    assert not list((tmp_path / "cache").glob("*"))


@pytest.mark.parametrize("body", [[], {}, {"results": "x"}])
def test_unreadable_reply(searcher, body):
    with pytest.raises(SearchError):
        searcher(FakeTavily(body=body)).search("a")


def test_unusable_results_are_dropped(searcher):
    odd = [{"title": "x", "url": "javascript:alert(1)", "content": ""}, {"title": "no link"}, "text",
           {"title": None, "url": "https://ok.example/", "content": None}]
    assert searcher(FakeTavily(body={"results": odd})).search("a") == [
        {"title": "", "url": "https://ok.example/", "content": ""}]
