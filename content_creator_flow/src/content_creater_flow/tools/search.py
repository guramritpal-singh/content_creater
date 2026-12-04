"""Web search behind a small interface, so another search service is one more class.

    SEARCH_PROVIDER   auto (default), duckduckgo or tavily
    TAVILY_API_KEY    with a key, auto uses Tavily (built for AI agents); without one it uses DuckDuckGo,
                      which needs no key
"""

import logging
import os
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

SNIPPET_LENGTH = 400


class SearchError(Exception):
    """A search could not be done. The message is meant to be read by the agent."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Results for a query, best first. Raises SearchError if it cannot search."""


def _ddgs():
    from ddgs import DDGS  # imported when first used, so loading the engine does not need it

    return DDGS()


class DuckDuckGoProvider:
    """DuckDuckGo through the `ddgs` library. No key needed, but its answers are flaky: the same query can come back
    with "No results found" once and work on the next try. So a failed search is tried again a couple of times."""

    name = "duckduckgo"
    ATTEMPTS = 3

    def __init__(self, ddgs_factory=None, pause: float = 1.0) -> None:
        self._factory = ddgs_factory or _ddgs
        self._pause = pause

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        rows, last_error = None, None
        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                rows = self._factory().text(query, max_results=max_results)
            except Exception as exc:  # noqa: BLE001 - the library raises many kinds of errors
                last_error = exc
                log.warning("DuckDuckGo search failed (try %d of %d): %s: %s", attempt, self.ATTEMPTS, type(exc).__name__, exc)
                if attempt < self.ATTEMPTS:
                    time.sleep(self._pause)
                continue
            if rows:
                break
        if not rows and last_error is not None and "no results" not in str(last_error).lower():
            raise SearchError("The web search is not available right now. Try again, or write from what you know.") from last_error
        return [
            SearchResult(
                title=(row.get("title") or "").strip(),
                url=(row.get("href") or row.get("url") or "").strip(),
                snippet=(row.get("body") or "").strip()[:SNIPPET_LENGTH],
            )
            for row in rows or []
            if row.get("href") or row.get("url")
        ]


class TavilyProvider:
    """Tavily's search API. Needs TAVILY_API_KEY."""

    name = "tavily"
    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None) -> None:
        self._api_key = api_key
        self._client = client

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        key = self._api_key or os.getenv("TAVILY_API_KEY")
        if not key:
            raise SearchError("TAVILY_API_KEY is not set.")
        client = self._client or httpx.Client(timeout=20)
        try:
            response = client.post(
                self.URL, headers={"Authorization": f"Bearer {key}"},
                json={"query": query, "max_results": max_results, "search_depth": "basic"},
            )
        except httpx.HTTPError as exc:
            raise SearchError("The search service could not be reached. Try again later.") from exc
        finally:
            if self._client is None:
                client.close()
        if response.status_code in (401, 403):
            raise SearchError("The search service rejected its API key.")
        if response.status_code >= 400:
            raise SearchError(f"The search service answered {response.status_code}.")
        return [
            SearchResult(
                title=(row.get("title") or "").strip(),
                url=(row.get("url") or "").strip(),
                snippet=(row.get("content") or "").strip()[:SNIPPET_LENGTH],
            )
            for row in response.json().get("results") or []
            if row.get("url")
        ]


def get_provider() -> SearchProvider:
    """The provider SEARCH_PROVIDER names (auto: Tavily when its key is set, otherwise DuckDuckGo)."""
    choice = (os.getenv("SEARCH_PROVIDER") or "auto").strip().lower()
    if choice == "auto":
        choice = "tavily" if os.getenv("TAVILY_API_KEY") else "duckduckgo"
    if choice == "tavily":
        return TavilyProvider()
    if choice == "duckduckgo":
        return DuckDuckGoProvider()
    raise SearchError(f"SEARCH_PROVIDER={choice!r} is not one of auto, duckduckgo, tavily.")
