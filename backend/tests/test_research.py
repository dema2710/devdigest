"""Tests for keyless research: URL canonicalization, dedup, ranking, HTML extraction and fallbacks."""
from __future__ import annotations

import httpx
import pytest

from app.core.text import canonicalize_url
from app.services.research.credibility import classify_url, compute_relevance
from app.services.research.fetcher import FetchError, PageFetcher, parse_html
from app.services.research.providers import OfficialDocsProvider, SearchProvider
from app.services.research.service import (
    ResearchService,
    candidates_from_results,
    deduplicate_candidates,
    select_candidates_for_fetch,
)
from app.services.research.types import ResearchUnavailableError, SearchResult
from tests.fakes import (
    FAKE_PAGES,
    FAKE_URLS,
    FakeFetcher,
    FakeSearchProvider,
    make_settings,
    fake_provider_factory,
    fake_provider_factory as _fpf,
)


def test_canonicalize_url_strips_tracking_and_normalizes():
    a = canonicalize_url("https://www.Example.com/blog/post/?utm_source=x&b=2&a=1#section")
    b = canonicalize_url("http://example.com/blog/post?a=1&b=2")
    assert a == "https://example.com/blog/post?a=1&b=2"
    assert canonicalize_url("https://example.com/") == "https://example.com/"
    assert canonicalize_url("https://example.com/x?fbclid=abc&gclid=def") == "https://example.com/x"


def test_deduplicate_candidates_merges_same_url_and_same_title():
    results = [
        SearchResult(title="FastAPI Docs", url="https://fastapi.tiangolo.com/?utm_source=a", snippet="Short", provider="ddgs", query="q1"),
        SearchResult(title="FastAPI Docs", url="https://www.fastapi.tiangolo.com/#top", snippet="A longer snippet about the docs", provider="official_docs", query="q2", hint_source_type="official_docs", hint_credibility=95, hint_relevance=0.8),
        SearchResult(title="FastAPI Docs", url="https://fastapi.tiangolo.com/", snippet="Third duplicate", provider="rss", query="q3"),
        SearchResult(title="Different Title", url="https://example.org/a?utm_medium=z", snippet="One", provider="ddgs", query="q1"),
        SearchResult(title="different title", url="https://other.example/b", snippet="Two", provider="ddgs", query="q2"),
    ]
    candidates = deduplicate_candidates(candidates_from_results("FastAPI docs comparison", results))
    # Low-relevance "Different Title" candidates are filtered before dedup
    assert all("fastapi" in c.title.lower() or c.hint_source_type for c in candidates)
    high = [c for c in candidates if c.canonical_url == "https://fastapi.tiangolo.com/"]
    assert len(high) == 1
    assert len(high[0].providers) == 3
    assert high[0].hint_source_type == "official_docs"

    # Build candidates directly to test title-based merge independent of relevance filtering
    manual = candidates_from_results(
        "FastAPI docs",
        [
            SearchResult(title="FastAPI Guide", url="https://a.example/one?utm_source=x", snippet="alpha", provider="p1", query="FastAPI docs"),
            SearchResult(title="FastAPI Guide", url="https://b.example/two", snippet="beta", provider="p2", query="FastAPI docs"),
        ],
    )
    deduped = deduplicate_candidates(manual)
    assert len(deduped) == 1
    assert set(deduped[0].providers) == {"p1", "p2"}
    assert "beta" in deduped[0].snippet


def test_candidates_filter_excluded_domains_and_low_relevance():
    results = [
        SearchResult(title="FastAPI vs Django video", url="https://www.youtube.com/watch?v=1", snippet="FastAPI Django", provider="ddgs", query="q"),
        SearchResult(title="Unrelated cooking recipe", url="https://example.com/cooking", snippet="pasta tomato", provider="ddgs", query="q"),
        SearchResult(title="FastAPI vs Django benchmark", url="https://example.com/bench", snippet="FastAPI and Django performance", provider="ddgs", query="FastAPI vs Django performance"),
    ]
    cands = candidates_from_results("Is FastAPI better than Django?", results)
    urls = [c.url for c in cands]
    assert "https://www.youtube.com/watch?v=1" not in urls
    assert "https://example.com/cooking" not in urls
    assert "https://example.com/bench" in urls


def test_credibility_and_relevance_scoring():
    score, level, stype = classify_url("https://fastapi.tiangolo.com/async/", "ddgs")
    assert score >= 90 and level == "high" and stype == "official_docs"
    score2, level2, stype2 = classify_url("https://stackoverflow.com/questions/1", "ddgs")
    assert 60 <= score2 < 80 and stype2 == "community"
    assert compute_relevance("Is FastAPI better than Django?", "FastAPI vs Django benchmark", "FastAPI vs Django benchmark", "") > compute_relevance(
        "Is FastAPI better than Django?", "FastAPI vs Django benchmark", "Gardening tips", "flowers"
    )


def test_select_candidates_respects_domain_cap():
    results = [
        SearchResult(title=f"FastAPI vs Django article {i}", url=f"https://same.example/{i}", snippet="FastAPI Django", provider="ddgs", query="FastAPI Django")
        for i in range(4)
    ] + [SearchResult(title="FastAPI vs Django benchmark guide", url="https://other.example/a", snippet="FastAPI Django", provider="ddgs", query="FastAPI Django")]
    cands = deduplicate_candidates(candidates_from_results("FastAPI vs Django", results))
    selected = select_candidates_for_fetch(cands, limit=10, per_domain_cap=2)
    same = [c for c in selected if "same.example" in c.url]
    assert len(same) == 2
    assert any("other.example" in c.url for c in selected)


def test_parse_html_extracts_article_cleans_noise_and_dates():
    html = """
    <html><head>
      <title>Django documentation | Django documentation | Django</title>
      <meta name="description" content="Official Django docs description.">
      <meta property="article:published_time" content="2025-04-03T10:00:00Z">
    </head><body>
      <header>Site header noise</header>
      <nav>Home About Login</nav>
      <main><article>
        <h1>Django documentation ¶</h1>
        <p>Django includes an ORM, an automatic admin interface, and built-in authentication for web applications.</p>
        <p>Django supports asynchronous code through async views and middleware in modern versions.</p>
        <script>alert('noise')</script>
      </article></main>
      <footer>Copyright footer noise</footer>
    </body></html>
    """
    page = parse_html(html, "https://docs.djangoproject.com/en/stable/")
    assert page.title == "Django documentation"
    assert page.publication_date == "2025-04-03"
    assert "ORM" in page.text and "asynchronous" in page.text
    assert "Site header noise" not in page.text and "alert" not in page.text and "Copyright footer noise" not in page.text
    assert "Official Django docs description." in page.description


def test_parse_html_rejects_js_only_pages():
    with pytest.raises(FetchError):
        parse_html("<html><body><div id='app'></div><script>render()</script></body></html>", "https://example.com/spa")


def test_parse_html_handles_h1_pilcrow_and_time_tag():
    html = """<html><body><article><h1>FastAPI ¶</h1><time datetime="2024-11-20">Nov 20</time>
    <p>FastAPI supports asynchronous programming with async and await and automatic interactive API documentation.</p>
    </article></body></html>"""
    page = parse_html(html, "https://fastapi.tiangolo.com/")
    assert page.title == "FastAPI"
    assert page.publication_date == "2024-11-20"


async def test_research_service_collects_dedups_ranks_and_orders_sources(tmp_path):
    settings = make_settings(tmp_path)
    fetcher = FakeFetcher()
    service = ResearchService(settings, provider_factory=fake_provider_factory, fetcher=fetcher)
    sources, diagnostics = await service.collect(
        "Is FastAPI better than Django for building modern APIs?",
        ["FastAPI vs Django", "FastAPI vs Django benchmark", "Django documentation"],
    )
    # 4 unique URLs returned for every query, yet only 4 sources are fetched/reported.
    assert len(sources) == 4
    assert len(fetcher.calls) == 4
    assert [s.ref for s in sources] == [1, 2, 3, 4]
    # Official documentation must be ordered first.
    assert sources[0].source_type == "official_docs" and sources[1].source_type == "official_docs"
    assert {s.url for s in sources} == set(FAKE_URLS)
    assert diagnostics and any("deduplication" in d for d in diagnostics)
    assert all(s.excerpt and s.credibility_level in ("high", "medium", "low") for s in sources)
    # Dates from fake pages survive.
    assert sources[2].publication_date == "2025-02-10"


async def test_research_service_skips_failed_pages_and_reports_diagnostics(tmp_path):
    settings = make_settings(tmp_path)
    failed = "https://fastapi.tiangolo.com/"
    fetcher = FakeFetcher(fail_urls={failed})
    service = ResearchService(settings, provider_factory=fake_provider_factory, fetcher=fetcher)
    sources, diagnostics = await service.collect(
        "Is FastAPI better than Django for building modern APIs?", ["FastAPI vs Django"]
    )
    assert len(sources) == 3
    assert failed not in {s.url for s in sources}
    assert any("failed" in d.lower() for d in diagnostics)


async def test_research_service_raises_honestly_when_all_pages_fail(tmp_path):
    settings = make_settings(tmp_path)
    fetcher = FakeFetcher(fail_urls=set(FAKE_URLS))
    service = ResearchService(settings, provider_factory=fake_provider_factory, fetcher=fetcher)
    with pytest.raises(ResearchUnavailableError) as exc_info:
        await service.collect("Is FastAPI better than Django?", ["FastAPI vs Django"])
    assert "no page could be retrieved" in str(exc_info.value).lower()


async def test_research_service_raises_when_no_search_results(tmp_path):
    settings = make_settings(tmp_path)
    service = ResearchService(
        settings,
        provider_factory=lambda topic, client: [FakeSearchProvider(urls=[])],
        fetcher=FakeFetcher(),
    )
    with pytest.raises(ResearchUnavailableError):
        await service.collect("Is FastAPI better than Django?", ["FastAPI vs Django"])


async def test_official_docs_provider_lists_candidates_for_topic(tmp_path):
    settings = make_settings(tmp_path, research_enable_official_docs=True)
    provider = OfficialDocsProvider(settings, "Is FastAPI better than Django for building modern APIs?")
    results = await provider.search("FastAPI official docs benchmark performance", max_results=10)
    urls = {r.url for r in results}
    assert "https://fastapi.tiangolo.com/" in urls
    assert "https://docs.djangoproject.com/en/stable/" in urls
    assert "https://fastapi.tiangolo.com/benchmarks/" in urls
    assert all(r.hint_source_type == "official_docs" for r in results)


def test_parse_html_prefers_document_title_over_generic_og_title():
    html = """<html><head>
      <title>Features - FastAPI</title>
      <meta property="og:title" content="Features">
    </head><body><article><h1>Features</h1>
      <p>FastAPI gives you automatic interactive documentation and exploration web user interfaces based on OpenAPI.</p>
    </article></body></html>"""
    page = parse_html(html, "https://fastapi.tiangolo.com/features/")
    assert page.title == "Features - FastAPI"


async def test_fetcher_parses_uppercase_doctype_html_as_html_not_plain_text(tmp_path):
    settings = make_settings(tmp_path)
    html = """<!DOCTYPE html>
<html lang="en"><head>
  <title>Django documentation | Django documentation | Django</title>
  <meta name="description" content="Official Django docs.">
</head><body>
  <main><article><h1>Django documentation</h1>
    <p>Django includes an ORM, an automatic admin interface, and built-in authentication for web applications.</p>
  </article></main>
</body></html>"""
    seen_headers = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.update(dict(request.headers))
        return httpx.Response(200, content=html.encode("utf-8"), headers={"content-type": "text/html; charset=utf-8"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        page = await PageFetcher(settings, client).fetch("https://docs.djangoproject.com/en/6.1/")
    assert page.title == "Django documentation"
    assert page.publication_date is None
    assert "ORM" in page.text and "<!DOCTYPE" not in page.text and "<html" not in page.text
    assert "Mozilla" in seen_headers.get("user-agent", "")
    assert page.description == "Official Django docs."


def test_compute_relevance_rejects_substring_false_positives():
    topic = "Does bonesmash actually works for growing bone structure?"
    unrelated_title = "Using Python for Data Analysis – Real Python"
    unrelated_snippet = (
        "Learn data analysis with Python by following a structured workflow to acquire, cleanse, "
        "analyze, and visualize data with pandas and Matplotlib."
    )
    # Regression: "work" in "workflow" and "structure" in "structured" used to score 0.22
    # and admit this unrelated page into a live "bonesmashing" corpus.
    assert compute_relevance(topic, "bonesmashing bone growth evidence", unrelated_title, unrelated_snippet) < 0.16

    relevant_title = "Bonesmashing and Wolff's law: growing bone structure claims"
    relevant_snippet = "Analysis of bonesmashing claims about growing facial bone structure and mechanical loading."
    assert compute_relevance(topic, "bonesmashing bone growth evidence", relevant_title, relevant_snippet) > 0.7


def test_candidates_filter_rejects_realpython_substring_false_positive():
    topic = "Does bonesmash actually works for growing bone structure?"
    results = [
        SearchResult(
            title="Using Python for Data Analysis – Real Python",
            url="https://realpython.com/courses/using-python-for-data-analysis/",
            snippet="Learn data analysis with Python by following a structured workflow to analyze data with pandas and Matplotlib.",
            provider="rss",
            query="bonesmashing bone growth evidence",
        ),
        SearchResult(
            title="Bonesmashing and Wolff's law: growing bone structure",
            url="https://example.org/bonesmashing",
            snippet="Bonesmashing claims about growing bone structure and mechanical loading.",
            provider="rss",
            query="bonesmashing bone growth evidence",
        ),
    ]
    candidates = candidates_from_results(topic, results)
    urls = [c.url for c in candidates]
    assert "https://realpython.com/courses/using-python-for-data-analysis/" not in urls
    assert "https://example.org/bonesmashing" in urls


async def test_research_service_drops_fetched_page_whose_content_is_off_topic(tmp_path):
    from app.services.research.fetcher import PageContent

    class MisleadingProvider(SearchProvider):
        name = "misleading"

        async def search(self, query: str, max_results: int = 5):
            return [
                SearchResult(
                    title="Bonesmashing and growing bone structure",
                    url="https://example.org/actually-python",
                    snippet="Bonesmashing bone growth evidence and growing bone structure.",
                    provider=self.name,
                    query=query,
                )
            ]

    class OffTopicFetcher:
        async def fetch(self, url: str):
            return PageContent(
                url=url,
                final_url=url,
                title="Using Python for Data Analysis – Real Python",
                description="Learn data analysis with Python using a structured workflow and pandas.",
                publication_date=None,
                text=(
                    "Data analysis with Python is a structured workflow for cleansing data and visualizing "
                    "results with pandas and Matplotlib. This course teaches data analysis techniques."
                ),
            )

    settings = make_settings(tmp_path)
    service = ResearchService(
        settings, provider_factory=lambda t, c: [MisleadingProvider()], fetcher=OffTopicFetcher()
    )
    with pytest.raises(ResearchUnavailableError) as exc_info:
        await service.collect("Does bonesmash actually works for growing bone structure?", ["bonesmashing bone growth evidence"])
    assert "topical relevance" in str(exc_info.value).lower() or "did not match" in str(exc_info.value).lower()
