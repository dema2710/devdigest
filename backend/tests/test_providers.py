"""Provider tests using mocked HTTP (no real network calls)."""
from __future__ import annotations

import datetime as dt

import httpx
import pytest

from app.services.research.providers import (
    ArxivProvider,
    CompositeSearchProvider,
    DuckDuckGoProvider,
    HackerNewsProvider,
    RSSProvider,
    SearchProvider,
    StackExchangeProvider,
    WikipediaProvider,
)
from app.services.research.types import SearchResult
from tests.fakes import make_settings


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_wikipedia_provider_parses_search_results_and_respects_flag(tmp_path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(
            200,
            json={
                "query": {
                    "search": [
                        {"title": "FastAPI", "snippet": "A <span class=\"searchmatch\">modern</span> web framework"},
                        {"title": "Django (web framework)", "snippet": "High-level Python framework"},
                    ]
                }
            },
        )

    settings = make_settings(tmp_path, research_enable_wikipedia=True)
    async with _client(handler) as client:
        results = await WikipediaProvider(settings, client).search("FastAPI web framework", max_results=4)
    assert len(results) == 2
    assert results[0].provider == "wikipedia"
    assert results[0].title == "FastAPI"
    assert results[0].url == "https://en.wikipedia.org/wiki/FastAPI"
    assert "modern" in results[0].snippet and "<span" not in results[0].snippet
    assert "Django_%28web_framework%29" in results[1].url
    assert "action=query" in seen["url"] and "srsearch=" in seen["url"]

    disabled = make_settings(tmp_path, research_enable_wikipedia=False)
    async with _client(lambda r: pytest.fail("HTTP should not be called")) as client:
        assert await WikipediaProvider(disabled, client).search("q") == []


async def test_arxiv_provider_parses_atom_feed_and_dates(tmp_path):
    atom = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>arXiv Query</title>
      <entry>
        <id>http://arxiv.org/abs/2501.00001v1</id>
        <title>FastAPI Async   Performance Study</title>
        <summary>A study of async framework performance in Python services.</summary>
        <published>2025-01-15T10:00:00Z</published>
        <link href="https://arxiv.org/abs/2501.00001v1" rel="alternate"/>
      </entry>
    </feed>"""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["query"] = request.url.params.get("search_query")
        return httpx.Response(200, content=atom.encode("utf-8"), headers={"content-type": "application/atom+xml"})

    settings = make_settings(tmp_path, research_enable_arxiv=True)
    async with _client(handler) as client:
        results = await ArxivProvider(settings, client).search("FastAPI async performance", max_results=5)
    assert len(results) == 1
    assert results[0].provider == "arxiv"
    assert results[0].title == "FastAPI Async Performance Study"
    assert results[0].url == "https://arxiv.org/abs/2501.00001v1"
    assert results[0].published_date == "2025-01-15"
    assert "fastapi" in (seen["query"] or "").lower()

    disabled = make_settings(tmp_path, research_enable_arxiv=False)
    async with _client(lambda r: pytest.fail("HTTP should not be called")) as client:
        assert await ArxivProvider(disabled, client).search("FastAPI async") == []


async def test_stackexchange_provider_parses_items_and_dates(tmp_path):
    created = int(dt.datetime(2025, 3, 4, tzinfo=dt.timezone.utc).timestamp())

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("site") == "stackoverflow"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "title": "FastAPI &amp; asyncio event loop",
                        "link": "https://stackoverflow.com/questions/12345",
                        "creation_date": created,
                        "score": 42,
                        "answer_count": 3,
                        "tags": ["python", "fastapi"],
                    },
                    {"title": "Missing link item"},
                ]
            },
        )

    settings = make_settings(tmp_path, research_enable_stackexchange=True)
    async with _client(handler) as client:
        results = await StackExchangeProvider(settings, client).search("FastAPI asyncio", max_results=2)
    assert len(results) == 1
    assert results[0].provider == "stackexchange"
    assert results[0].title == "FastAPI & asyncio event loop"
    assert results[0].url == "https://stackoverflow.com/questions/12345"
    assert results[0].published_date == "2025-03-04"
    assert "score 42" in results[0].snippet and "fastapi" in results[0].snippet


async def test_hackernews_provider_parses_hits_and_skips_missing_urls(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("tags") == "story"
        return httpx.Response(
            200,
            json={
                "hits": [
                    {
                        "title": "Ask HN: FastAPI vs Django",
                        "url": "https://news.ycombinator.com/item?id=123456",
                        "created_at": "2025-03-02T09:15:00Z",
                        "points": 120,
                        "num_comments": 45,
                    },
                    {"title": "Self post without URL", "created_at": "2025-03-01T00:00:00Z"},
                ]
            },
        )

    settings = make_settings(tmp_path, research_enable_hackernews=True)
    async with _client(handler) as client:
        results = await HackerNewsProvider(settings, client).search("FastAPI Django", max_results=3)
    assert len(results) == 1
    assert results[0].provider == "hackernews"
    assert results[0].url == "https://news.ycombinator.com/item?id=123456"
    assert results[0].published_date == "2025-03-02"
    assert "120 points" in results[0].snippet


async def test_rss_provider_loads_feed_caches_it_and_scores_matches(tmp_path):
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <title>Example Engineering</title>
      <item>
        <title>FastAPI async performance benchmark</title>
        <link>https://feed.example.com/fastapi-async</link>
        <description>&lt;p&gt;A benchmark of &lt;b&gt;FastAPI&lt;/b&gt; async performance.&lt;/p&gt;</description>
        <pubDate>Mon, 10 Feb 2025 12:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Gardening tips for winter</title>
        <link>https://feed.example.com/gardening</link>
        <description>Flowers and vegetables.</description>
        <pubDate>Sun, 09 Feb 2025 12:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=rss.encode("utf-8"), headers={"content-type": "application/rss+xml"})

    settings = make_settings(
        tmp_path,
        research_enable_rss=True,
        research_rss_feeds="https://feed.example.com/rss.xml",
    )
    async with _client(handler) as client:
        provider = RSSProvider(settings, client, "FastAPI async performance")
        first = await provider.search("FastAPI async benchmark", max_results=5)
        second = await provider.search("FastAPI async benchmark", max_results=5)
    assert calls == ["https://feed.example.com/rss.xml"]  # cached across queries
    assert len(first) == 1 and len(second) == 1
    assert first[0].provider == "rss"
    assert first[0].url == "https://feed.example.com/fastapi-async"
    assert first[0].published_date == "2025-02-10"
    assert "FastAPI" in first[0].snippet and "<b>" not in first[0].snippet
    assert all("gardening" not in r.url for r in first)


async def test_duckduckgo_provider_parses_results_and_falls_back_between_backends(tmp_path, monkeypatch):
    calls = []

    class FakeDDGS:
        def text(self, query, **kwargs):
            calls.append((query, kwargs))
            backend = kwargs.get("backend", "auto")
            if backend == "auto":
                raise RuntimeError("backend down")
            return [
                {"title": " FastAPI docs ", "href": "https://fastapi.tiangolo.com/", "body": " Modern framework "},
                {"title": "Bad link", "href": "/relative/path", "body": "skip"},
            ]

    import ddgs

    monkeypatch.setattr(ddgs, "DDGS", FakeDDGS)
    settings = make_settings(tmp_path, research_enable_ddgs=True, research_ddgs_backends="auto,google")
    provider = DuckDuckGoProvider(settings)
    results = await provider.search("FastAPI docs", max_results=5)
    assert len(results) == 1
    assert results[0].provider == "ddgs"
    assert results[0].title == "FastAPI docs"
    assert results[0].url == "https://fastapi.tiangolo.com/"
    assert [c[1].get("backend") for c in calls] == [None, "google"]

    disabled = make_settings(tmp_path, research_enable_ddgs=False)
    assert await DuckDuckGoProvider(disabled).search("q") == []


async def test_composite_provider_isolates_failures_and_aggregates_results():
    class GoodProvider(SearchProvider):
        name = "good"

        async def search(self, query: str, max_results: int = 5):
            return [SearchResult(title=f"{query} result", url="https://example.org/a", provider=self.name, query=query)]

    class BadProvider(SearchProvider):
        name = "bad"

        async def search(self, query: str, max_results: int = 5):
            raise RuntimeError("boom")

    composite = CompositeSearchProvider([GoodProvider(), BadProvider()], timeout_seconds=1.0)
    outcome = await composite.search_all(["q1", "q2"], max_results_per_query=3)
    assert len(outcome.results) == 2
    assert outcome.provider_counts == {"good": 2}
    assert any("Search results by provider: good=2" in d for d in outcome.diagnostics)
    assert any("Provider bad failed 2 time(s)" in d for d in outcome.diagnostics)
