"""Checks that a link is a public web page that opens."""
import ipaddress
import socket

import httpx

MAX_REDIRECTS = 5
LINK_TIMEOUT = 8.0
_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # IPv6 addresses that wrap any IPv4 one
_transport: httpx.BaseTransport | None = None  # replaced in tests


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
