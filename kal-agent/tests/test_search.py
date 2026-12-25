"""No test here uses the network."""
import json

import httpx
import pytest

from kal_agent import search
from kal_agent.search import SearchBlocked, Searcher, SearchError, link_opens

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


# Link checks

HOSTS = {"public.example": "93.184.215.14", "other.example": "93.184.215.15", "localhost": "127.0.0.1",
         "inside.example": "10.0.0.5"}


@pytest.fixture
def web(monkeypatch):
    class Web:
        def __init__(self):
            self.pages, self.requested, self.connected = {}, [], []

        def __call__(self, request):
            url = str(request.url.copy_with(host=request.headers["host"]))
            self.requested.append(url)
            self.connected.append(request.url.host)
            reply = self.pages.get(url, 404)
            if isinstance(reply, Exception):
                raise reply
            return httpx.Response(302, headers={"Location": reply}) if isinstance(reply, str) else httpx.Response(reply)

    web = Web()
    monkeypatch.setattr(search, "resolve", HOSTS.get)
    monkeypatch.setattr(search, "_transport", httpx.MockTransport(web))
    return web


def test_open_page(web):
    web.pages["https://public.example/a"] = 200
    assert link_opens("https://public.example/a") is True


def test_connects_to_the_address_it_checked(web):
    """Otherwise the name could point somewhere else a moment later."""
    web.pages["https://public.example/a"] = 200
    link_opens("https://public.example/a")
    assert web.connected == ["93.184.215.14"]


@pytest.mark.parametrize("reply", [404, 403, 500, httpx.ConnectTimeout("slow")])
def test_page_that_does_not_open(web, reply):
    web.pages["https://public.example/a"] = reply
    assert link_opens("https://public.example/a") is False


def test_follows_public_redirects(web):
    web.pages |= {"https://public.example/a": "/b", "https://public.example/b": "https://other.example/c",
                  "https://other.example/c": 200}
    assert link_opens("https://public.example/a") is True


@pytest.mark.parametrize("target", ["http://localhost/", "http://inside.example/", "file:///etc/passwd"])
def test_refuses_redirect_to_local(web, target):
    web.pages["https://public.example/a"] = target
    assert link_opens("https://public.example/a") is False
    assert web.requested == ["https://public.example/a"]


def test_gives_up_on_endless_redirects(web):
    web.pages["https://public.example/a"] = "https://public.example/a"
    assert link_opens("https://public.example/a") is False and len(web.requested) == 6


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://192.168.1.1/", "file:///etc/passwd", "http://localhost:8000/", "http://[::1]/",
    "http://[::ffff:127.0.0.1]/", "http://2130706433/", "http://169.254.169.254/latest", "http://100.64.0.1/",
    "http://0.0.0.0/", "http://224.0.0.1/", "http://[64:ff9b::7f00:1]/", "", "not a link", "http://", "https://x:y/"])
def test_refuses_local_addresses(monkeypatch, url):
    def never(request):
        raise AssertionError("tried to connect")
    monkeypatch.setattr(search, "_transport", httpx.MockTransport(never))
    assert link_opens(url) is False


@pytest.mark.parametrize("url", ["https://public.example:8080/a", "https://user:pw@public.example/a",
                                 "https://unknown.example/"])
def test_refuses_odd_ports_logins_and_unknown_sites(web, url):
    assert link_opens(url) is False and web.requested == []


@pytest.mark.parametrize("url", ["https://www.youtube.com/watch?v=abc", "https://youtu.be/abc", "https://m.youtube.com/watch?v=abc"])
@pytest.mark.parametrize("status,opens", [(200, True), (404, False)])
def test_youtube_videos_are_looked_up_not_opened(web, monkeypatch, url, status, opens):
    """YouTube sends automated visits to a video page to a robot check."""
    monkeypatch.setitem(HOSTS, "www.youtube.com", "93.184.215.16")
    lookup = str(httpx.URL("https://www.youtube.com/oembed", params={"url": url, "format": "json"}))
    web.pages[lookup] = status
    assert link_opens(url) is opens and web.requested == [lookup]
