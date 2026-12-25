"""Web search through Tavily, and a check that a link really opens."""
import hashlib
import ipaddress
import json
import socket
from pathlib import Path

import httpx

TAVILY = "https://api.tavily.com/search"
MAX_RESULTS = 5
MAX_REDIRECTS = 5
LINK_TIMEOUT = 8.0

_BLOCKED = {401: "Tavily did not accept the API key.", 403: "Tavily did not accept the API key.",
            432: "This month's Tavily searches are used up.", 433: "The Tavily spending limit is reached."}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # IPv6 addresses that wrap any IPv4 one
_transport: httpx.BaseTransport | None = None  # replaced in tests


class SearchError(Exception):
    """One search failed. Others may work."""


class SearchBlocked(Exception):
    """No search will work until the user fixes something."""


class Searcher:
    def __init__(self, api_key: str, cache_dir: Path, transport=None):
        self._cache = cache_dir
        self._http = httpx.Client(timeout=30, transport=transport,
                                  headers={"Authorization": f"Bearer {api_key}"})

    def search(self, query: str) -> list[dict]:
        """Up to five results with a title, url and content. Repeats come from disk."""
        query = " ".join(query.split())
        saved = self._cache / f"{hashlib.sha256(query.casefold().encode()).hexdigest()}.json"
        try:
            return json.loads(saved.read_text())
        except (OSError, ValueError):
            pass
        results = self._ask(query)
        self._cache.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(results, ensure_ascii=False))
        return results

    def _ask(self, query: str) -> list[dict]:
        try:
            reply = self._http.post(TAVILY, json={
                "query": query, "search_depth": "basic", "max_results": MAX_RESULTS})
        except httpx.TransportError:
            raise SearchError("The search service could not be reached.") from None
        if reply.status_code in _BLOCKED:
            raise SearchBlocked(_BLOCKED[reply.status_code])
        if reply.status_code != 200:
            raise SearchError(f"The search failed (HTTP {reply.status_code}).")
        try:
            found = reply.json()["results"]
        except (ValueError, KeyError, TypeError):
            found = None
        if not isinstance(found, list):
            raise SearchError("The search reply could not be read.")
        return [{"title": str(page.get("title") or ""), "url": page["url"], "content": str(page.get("content") or "")}
                for page in found if isinstance(page, dict)
                and str(page.get("url")).startswith(("https://", "http://"))][:MAX_RESULTS]


def resolve(host: str) -> str | None:
    """The address a name points to, IPv4 first."""
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return None
    return min(found, key=lambda entry: entry[0] != socket.AF_INET)[4][0] if found else None


def link_opens(url: str) -> bool:
    """Whether a public web page opens. Never connects to this Mac or its network."""
    try:
        target = _youtube_lookup(httpx.URL(url))
        with httpx.Client(timeout=LINK_TIMEOUT, transport=_transport, trust_env=False) as http:
            for _ in range(MAX_REDIRECTS + 1):
                address = _public_address(target)
                if address is None:
                    return False
                # Connect to the checked address, so the name can't be re-pointed in between.
                host = target.raw_host.decode()
                with http.stream("GET", target.copy_with(host=address),
                                 headers={"Host": host, "User-Agent": "Mozilla/5.0 (compatible; link check)"},
                                 extensions={"sni_hostname": host}) as reply:
                    if not reply.has_redirect_location:
                        return reply.is_success
                    target = target.join(reply.headers["Location"])
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        pass
    return False


def _youtube_lookup(url: httpx.URL) -> httpx.URL:
    """YouTube's public address for looking up a video. Other links are unchanged.

    Automated visits to a video page get a robot check, and a deleted video's
    page still opens. The lookup answers 200 only if the video is there.
    """
    is_video = url.host == "youtu.be" or (
        url.host in ("youtube.com", "www.youtube.com", "m.youtube.com") and url.path == "/watch")
    if not is_video or url.scheme not in ("http", "https"):
        return url
    return httpx.URL("https://www.youtube.com/oembed", params={"url": str(url), "format": "json"})


def _public_address(url: httpx.URL) -> str | None:
    if url.scheme not in ("http", "https") or not url.host or url.port not in (None, 80, 443) or url.userinfo:
        return None
    address = resolve(url.raw_host.decode())
    if address is None:
        return None
    ip = ipaddress.ip_address(address.split("%")[0])
    if not ip.is_global or ip.is_multicast or (ip.version == 6 and ip in _NAT64):
        return None
    return address
