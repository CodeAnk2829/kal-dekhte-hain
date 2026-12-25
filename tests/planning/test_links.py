"""No test here uses the network."""
import httpx
import pytest

from kal_agent.planning import links
from kal_agent.planning.links import link_opens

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
    monkeypatch.setattr(links, "resolve", HOSTS.get)
    monkeypatch.setattr(links, "_transport", httpx.MockTransport(web))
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
    monkeypatch.setattr(links, "_transport", httpx.MockTransport(never))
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
