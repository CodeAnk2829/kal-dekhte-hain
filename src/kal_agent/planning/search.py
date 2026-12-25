"""Web search through Tavily."""
import hashlib
import json
from pathlib import Path

import httpx

TAVILY = "https://api.tavily.com/search"
MAX_RESULTS = 5

_BLOCKED = {401: "Tavily did not accept the API key.", 403: "Tavily did not accept the API key.",
            432: "This month's Tavily searches are used up.", 433: "The Tavily spending limit is reached."}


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
