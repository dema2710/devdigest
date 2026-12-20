"""Modular keyless web research providers.

Every provider implements ``SearchProvider.search(query, max_results)`` and
returns normalized ``SearchResult`` objects. Adding a paid provider (Tavily,
SerpAPI, Brave, ...) later means implementing the same interface and registering
it here — neither the Researcher agent nor the LangGraph workflow changes.
"""
from __future__ import annotations

import asyncio
import calendar
import datetime as dt
import html
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus

import feedparser
import httpx

from app.core.config import Settings
from app.core.text import extract_domain, normalize_ws, truncate
from app.services.research.credibility import key_terms
from app.services.research.types import SearchResult

ProgressFn = Callable[[str, dict[str, Any]], Awaitable[None]]

# Wikimedia rate-limits browser-like bot user agents; a descriptive client UA is recommended.
WIKIMEDIA_USER_AGENT = "DevDigestResearch/1.0 (https://example.org/devdigest; university research project)"


class SearchProvider(ABC):
    name: str = "provider"

    @abstractmethod
    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        raise NotImplementedError


# --------------------------------------------------------------------------- DDGS
class DuckDuckGoProvider(SearchProvider):
    """Keyless metasearch through the ``ddgs`` package (Google/Bing/Yahoo/DDG backends)."""

    name = "ddgs"

    def __init__(self, settings: Settings):
        self.settings = settings

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.settings.research_enable_ddgs:
            return []

        def _sync() -> list[SearchResult]:
            from ddgs import DDGS

            errors: list[str] = []
            for backend in self.settings.ddgs_backend_list:
                try:
                    kwargs: dict[str, Any] = {"max_results": max_results}
                    if backend.lower() != "auto":
                        kwargs["backend"] = backend
                    raw = DDGS().text(query, **kwargs) or []
                    results: list[SearchResult] = []
                    for item in raw:
                        href = str(item.get("href") or item.get("url") or "").strip()
                        if not href.startswith(("http://", "https://")):
                            # Some backends return relative redirect paths that cannot be resolved reliably.
                            continue
                        results.append(
                            SearchResult(
                                title=normalize_ws(str(item.get("title") or ""))[:300],
                                url=href,
                                snippet=normalize_ws(str(item.get("body") or item.get("snippet") or ""))[:600],
                                provider=self.name,
                                query=query,
                            )
                        )
                    if results:
                        return results
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{backend}: {type(exc).__name__}")
            if errors:
                raise RuntimeError("; ".join(errors[:4]))
            return []

        return await asyncio.to_thread(_sync)


# ------------------------------------------------------------------------ Wikipedia
class WikipediaProvider(SearchProvider):
    name = "wikipedia"

    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.settings.research_enable_wikipedia:
            return []
        params = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": min(max_results, 4),
            "format": "json",
        }
        response = await self.client.get(
            "https://en.wikipedia.org/w/api.php",
            params=params,
            headers={"User-Agent": WIKIMEDIA_USER_AGENT, "Accept": "application/json"},
        )
        response.raise_for_status()
        data = response.json()
        results: list[SearchResult] = []
        for item in (data.get("query") or {}).get("search") or []:
            title = normalize_ws(str(item.get("title") or ""))
            if not title:
                continue
            snippet = normalize_ws(re.sub(r"<[^>]+>", " ", html.unescape(str(item.get("snippet") or ""))))
            results.append(
                SearchResult(
                    title=title,
                    url="https://en.wikipedia.org/wiki/" + quote_plus(title.replace(" ", "_")),
                    snippet=snippet[:500],
                    provider=self.name,
                    query=query,
                )
            )
        return results


# --------------------------------------------------------------------------- arXiv
class ArxivProvider(SearchProvider):
    name = "arxiv"

    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.settings.research_enable_arxiv:
            return []
        terms = key_terms(query, remove_generic_queries=True)[:4]
        if not terms:
            return []
        search_query = " AND ".join(f'all:"{term}"' for term in terms)
        params = {
            "search_query": search_query,
            "start": 0,
            "max_results": min(max_results, 3),
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        response = await self.client.get("https://export.arxiv.org/api/query", params=params)
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        results: list[SearchResult] = []
        for entry in parsed.entries[:3]:
            link = str(entry.get("link") or "")
            if not link:
                continue
            published = None
            if entry.get("published"):
                published = str(entry["published"])[:10]
            results.append(
                SearchResult(
                    title=normalize_ws(str(entry.get("title") or ""))[:300],
                    url=link,
                    snippet=normalize_ws(str(entry.get("summary") or ""))[:500],
                    provider=self.name,
                    published_date=published,
                    query=query,
                )
            )
        return results


# ------------------------------------------------------------------- Stack Exchange
class StackExchangeProvider(SearchProvider):
    name = "stackexchange"

    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.settings.research_enable_stackexchange:
            return []
        params = {
            "order": "desc",
            "sort": "relevance",
            "q": query[:300],
            "site": "stackoverflow",
            "pagesize": min(max_results, 3),
            "filter": "default",
        }
        response = await self.client.get("https://api.stackexchange.com/2.3/search/advanced", params=params)
        response.raise_for_status()
        data = response.json()
        results: list[SearchResult] = []
        for item in data.get("items") or []:
            link = str(item.get("link") or "")
            if not link:
                continue
            created = item.get("creation_date")
            published = None
            if isinstance(created, (int, float)):
                published = dt.datetime.fromtimestamp(created, tz=dt.timezone.utc).strftime("%Y-%m-%d")
            tags = ", ".join(item.get("tags") or [])
            snippet = f"Stack Overflow question (score {item.get('score', 0)}, {item.get('answer_count', 0)} answers). Tags: {tags}."
            results.append(
                SearchResult(
                    title=normalize_ws(html.unescape(str(item.get("title") or "")))[:300],
                    url=link,
                    snippet=snippet[:500],
                    provider=self.name,
                    published_date=published,
                    query=query,
                )
            )
        return results


# -------------------------------------------------------------------- Hacker News
class HackerNewsProvider(SearchProvider):
    name = "hackernews"

    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.settings.research_enable_hackernews:
            return []
        params = {"query": query[:300], "tags": "story", "hitsPerPage": min(max_results, 3)}
        response = await self.client.get("https://hn.algolia.com/api/v1/search", params=params)
        response.raise_for_status()
        data = response.json()
        results: list[SearchResult] = []
        for hit in data.get("hits") or []:
            url = str(hit.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            created = str(hit.get("created_at") or "")
            results.append(
                SearchResult(
                    title=normalize_ws(str(hit.get("title") or ""))[:300],
                    url=url,
                    snippet=f"Hacker News discussion: {hit.get('points', 0)} points, {hit.get('num_comments', 0)} comments.",
                    provider=self.name,
                    published_date=created[:10] or None,
                    query=query,
                )
            )
        return results


# ---------------------------------------------------------------- Official docs
# Curated discovery index: technology -> official documentation pages.
# These are only candidate URLs; the page fetcher retrieves real content and
# drops anything unavailable. Keywords decide which sub-pages match a query.
TECH_DOCS: dict[str, dict[str, Any]] = {
    "fastapi": {
        "label": "FastAPI",
        "aliases": ["fastapi"],
        "pages": [
            ("FastAPI Documentation", "https://fastapi.tiangolo.com/", [], True),
            ("FastAPI — Features", "https://fastapi.tiangolo.com/features/", ["feature", "features", "overview", "comparison", "alternatives"], False),
            ("FastAPI — Concurrency and async / await", "https://fastapi.tiangolo.com/async/", ["async", "concurrency", "await", "performance", "blocking"], False),
            ("FastAPI — Benchmarks", "https://fastapi.tiangolo.com/benchmarks/", ["benchmark", "benchmarks", "performance", "speed", "fast", "faster"], False),
        ],
    },
    "django": {
        "label": "Django",
        "aliases": ["django"],
        "pages": [
            ("Django documentation", "https://docs.djangoproject.com/en/stable/", [], True),
            ("Django overview", "https://www.djangoproject.com/start/overview/", ["overview", "features", "batteries", "introduction"], False),
            ("Django — Asynchronous support", "https://docs.djangoproject.com/en/stable/topics/async/", ["async", "asynchronous", "concurrency", "performance"], False),
            ("Django — Performance and optimization", "https://docs.djangoproject.com/en/stable/topics/performance/", ["performance", "optimization", "speed", "benchmark", "scaling"], False),
            ("Django — Models", "https://docs.djangoproject.com/en/stable/topics/db/models/", ["orm", "model", "models", "database"], False),
        ],
    },
    "flask": {
        "label": "Flask",
        "aliases": ["flask"],
        "pages": [
            ("Flask Documentation", "https://flask.palletsprojects.com/en/stable/", [], True),
        ],
    },
    "python": {
        "label": "Python",
        "aliases": ["python"],
        "pages": [
            ("Python Documentation", "https://docs.python.org/3/", [], True),
            ("Python — asyncio", "https://docs.python.org/3/library/asyncio.html", ["async", "asyncio", "concurrency", "performance"], False),
        ],
    },
    "go": {
        "label": "Go",
        "aliases": ["golang", "go language", "go programming"],
        "pages": [
            ("The Go Programming Language — Documentation", "https://go.dev/doc/", [], True),
            ("Go FAQ", "https://go.dev/doc/faq", ["performance", "concurrency", "comparison", "faq", "fast"], False),
        ],
    },
    "rust": {
        "label": "Rust",
        "aliases": ["rust", "rustlang"],
        "pages": [
            ("The Rust Programming Language (The Book)", "https://doc.rust-lang.org/book/", [], True),
            ("Rust — What Is Ownership?", "https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html", ["safety", "safer", "memory", "ownership", "borrow", "security"], False),
        ],
    },
    "postgresql": {
        "label": "PostgreSQL",
        "aliases": ["postgresql", "postgres"],
        "pages": [("PostgreSQL Documentation", "https://www.postgresql.org/docs/current/", [], True)],
    },
    "mongodb": {
        "label": "MongoDB",
        "aliases": ["mongodb", "mongo"],
        "pages": [("MongoDB Manual", "https://www.mongodb.com/docs/manual/", [], True)],
    },
    "react": {
        "label": "React",
        "aliases": ["react", "reactjs"],
        "pages": [("React Learn", "https://react.dev/learn", [], True)],
    },
    "nodejs": {
        "label": "Node.js",
        "aliases": ["node.js", "nodejs", "node"],
        "pages": [("Introduction to Node.js", "https://nodejs.org/en/learn/getting-started/introduction-to-nodejs", [], True)],
    },
    "typescript": {
        "label": "TypeScript",
        "aliases": ["typescript"],
        "pages": [("TypeScript Documentation", "https://www.typescriptlang.org/docs/", [], True)],
    },
    "docker": {
        "label": "Docker",
        "aliases": ["docker", "container", "containers"],
        "pages": [("Docker Get Started", "https://docs.docker.com/get-started/", [], True)],
    },
    "kubernetes": {
        "label": "Kubernetes",
        "aliases": ["kubernetes", "k8s"],
        "pages": [("Kubernetes — Cluster Architecture", "https://kubernetes.io/docs/concepts/architecture/", [], True)],
    },
    "redis": {
        "label": "Redis",
        "aliases": ["redis"],
        "pages": [("Redis Docs", "https://redis.io/docs/latest/", [], True)],
    },
}

_OFFICIAL_DOCS_QUERY_WORDS = {
    "documentation", "docs", "official", "overview", "features", "async", "asynchronous", "concurrency",
    "benchmark", "benchmarks", "performance", "optimization", "orm", "model", "models", "safety",
    "ownership", "memory", "security", "learn", "introduction", "guide", "manual", "reference",
}


class OfficialDocsProvider(SearchProvider):
    """Suggests official documentation pages for technologies named in the topic."""

    name = "official_docs"

    def __init__(self, settings: Settings, topic: str):
        self.settings = settings
        self.topic = topic

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.settings.research_enable_official_docs:
            return []
        topic_l = self.topic.lower()
        query_l = query.lower()
        results: list[SearchResult] = []
        seen: set[str] = set()
        for tech, cfg in TECH_DOCS.items():
            aliases = cfg["aliases"]
            if not any(re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", topic_l) for alias in aliases):
                continue
            for idx, (title, url, keywords, always) in enumerate(cfg["pages"]):
                if url in seen:
                    continue
                if not always:
                    if idx > 1 and not any(k in query_l for k in keywords):
                        continue
                    if not any(k in query_l for k in keywords):
                        continue
                seen.add(url)
                results.append(
                    SearchResult(
                        title=title,
                        url=url,
                        snippet=f"Official {cfg['label']} documentation — primary source for {cfg['label']} capabilities and behavior.",
                        provider=self.name,
                        query=query,
                        hint_source_type="official_docs",
                        hint_credibility=95,
                        hint_relevance=0.82,
                    )
                )
                if len(results) >= max_results:
                    return results
        return results


# ------------------------------------------------------------------------------ RSS
def _parse_feed_date(entry: Any) -> str | None:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return dt.datetime.fromtimestamp(calendar.timegm(parsed), tz=dt.timezone.utc).strftime("%Y-%m-%d")
            except (ValueError, OverflowError, TypeError):
                continue
    return None


class RSSProvider(SearchProvider):
    """Searches recent items from curated technical RSS/Atom feeds (cached per run)."""

    name = "rss"

    def __init__(self, settings: Settings, client: httpx.AsyncClient, topic: str):
        self.settings = settings
        self.client = client
        self.topic = topic
        self._items: list[dict[str, Any]] | None = None
        self._load_lock = asyncio.Lock()

    async def _load(self) -> list[dict[str, Any]]:
        if not self.settings.research_enable_rss:
            return []
        async with self._load_lock:
            if self._items is not None:
                return self._items
            feeds = self.settings.rss_feed_list
            responses = await asyncio.gather(*(self._fetch_feed(url) for url in feeds), return_exceptions=True)
            items: list[dict[str, Any]] = []
            for batch in responses:
                if isinstance(batch, list):
                    items.extend(batch)
            self._items = items
            return items

    async def _fetch_feed(self, url: str) -> list[dict[str, Any]]:
        response = await self.client.get(url, timeout=12.0)
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        feed_title = normalize_ws(str((parsed.feed or {}).get("title") or extract_domain(url)))
        out: list[dict[str, Any]] = []
        for entry in parsed.entries[:40]:
            title = normalize_ws(str(entry.get("title") or ""))
            link = str(entry.get("link") or "")
            if not title or not link.startswith(("http://", "https://")):
                continue
            raw_summary = str(entry.get("summary") or entry.get("description") or "")
            summary = normalize_ws(re.sub(r"<[^>]+>", " ", html.unescape(raw_summary)))
            out.append(
                {
                    "title": title,
                    "url": link,
                    "summary": summary[:500],
                    "published": _parse_feed_date(entry),
                    "feed_title": feed_title,
                }
            )
        return out

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        items = await self._load()
        if not items:
            return []
        tokens = list(dict.fromkeys(key_terms(self.topic, remove_generic_queries=True) + key_terms(query, remove_generic_queries=True)))
        if not tokens:
            return []
        scored: list[tuple[int, str, dict[str, Any]]] = []
        for item in items:
            haystack = f"{item['title']} {item['summary']}".lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            title_hits = sum(1 for tok in tokens if tok in item["title"].lower())
            if hits >= 2 or (title_hits >= 1 and len(tokens) <= 2):
                scored.append((hits * 2 + title_hits, item.get("published") or "", item))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [
            SearchResult(
                title=item["title"][:300],
                url=item["url"],
                snippet=(f"{item['feed_title']}: " + item["summary"])[:500],
                provider=self.name,
                published_date=item.get("published"),
                query=query,
            )
            for _, _, item in scored[:max_results]
        ]


def build_providers(settings: Settings, topic: str, client: httpx.AsyncClient) -> list[SearchProvider]:
    """Provider registry. Add paid providers here without touching the Researcher."""
    return [
        OfficialDocsProvider(settings, topic),
        DuckDuckGoProvider(settings),
        WikipediaProvider(settings, client),
        StackExchangeProvider(settings, client),
        ArxivProvider(settings, client),
        HackerNewsProvider(settings, client),
        RSSProvider(settings, client, topic),
    ]


@dataclass
class SearchOutcome:
    results: list[SearchResult] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
    provider_counts: dict[str, int] = field(default_factory=dict)


class CompositeSearchProvider:
    """Runs all configured providers concurrently and isolates their failures."""

    def __init__(self, providers: list[SearchProvider], timeout_seconds: float = 20.0):
        self.providers = providers
        self.timeout_seconds = timeout_seconds

    async def search_all(
        self,
        queries: list[str],
        max_results_per_query: int = 5,
        progress: ProgressFn | None = None,
    ) -> SearchOutcome:
        semaphore = asyncio.Semaphore(8)
        outcome = SearchOutcome()
        failures: dict[str, int] = {}
        samples: dict[str, str] = {}

        async def _one(provider: SearchProvider, query: str) -> list[SearchResult]:
            async with semaphore:
                try:
                    res = await asyncio.wait_for(provider.search(query, max_results_per_query), timeout=self.timeout_seconds)
                    outcome.provider_counts[provider.name] = outcome.provider_counts.get(provider.name, 0) + len(res)
                    return res
                except Exception as exc:  # noqa: BLE001 - provider isolation
                    failures[provider.name] = failures.get(provider.name, 0) + 1
                    samples.setdefault(provider.name, f"{type(exc).__name__}: {str(exc)[:140]}")
                    return []

        tasks = [_one(p, q) for q in queries for p in self.providers]
        if progress:
            await progress(f"Searching {len(self.providers)} keyless providers with {len(queries)} queries…", {"queries": len(queries), "providers": len(self.providers)})
        batches = await asyncio.gather(*tasks)
        for batch in batches:
            outcome.results.extend(batch)
        summary_counts = ", ".join(f"{k}={v}" for k, v in sorted(outcome.provider_counts.items()) if v)
        outcome.diagnostics.append("Search results by provider: " + (summary_counts or "none"))
        for name, count in sorted(failures.items()):
            outcome.diagnostics.append(f"Provider {name} failed {count} time(s) ({samples.get(name, 'error')}); continuing with other providers.")
        if progress:
            await progress(
                f"Collected {len(outcome.results)} raw search results; {len(failures)} provider error type(s) isolated.",
                {"raw_results": len(outcome.results)},
            )
        return outcome
