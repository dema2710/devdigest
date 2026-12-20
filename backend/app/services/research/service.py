"""ResearchService: search -> deduplicate -> rank -> fetch -> curated source list."""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from app.core.config import Settings
from app.core.text import canonicalize_url, extract_domain, normalize_ws, truncate
from app.services.research.credibility import (
    SOURCE_TYPE_PRIORITY,
    classify_url,
    compute_relevance,
    is_excluded_url,
    rank_candidate,
)
from app.services.research.fetcher import FetchError, PageFetcher
from app.services.research.providers import (
    CompositeSearchProvider,
    ProgressFn,
    SearchProvider,
    build_providers,
)
from app.services.research.types import Candidate, FetchedSource, ResearchUnavailableError, SearchResult

PER_DOMAIN_CAP = 2


def _merge_snippets(a: str, b: str) -> str:
    a, b = normalize_ws(a), normalize_ws(b)
    if not a:
        return b
    if not b or b in a:
        return a
    if a in b:
        return b
    return truncate(f"{a} … {b}", 700)


def deduplicate_candidates(candidates: list[Candidate]) -> list[Candidate]:
    """Merge candidates by canonical URL and by normalized title.

    Duplicates keep the highest relevance/credibility hints, combine snippets
    and track which providers returned them.
    """
    by_url: dict[str, Candidate] = {}
    order: list[str] = []
    for cand in candidates:
        key = cand.canonical_url or canonicalize_url(cand.url)
        if not key:
            continue
        existing = by_url.get(key)
        if existing is None:
            cand.canonical_url = key
            cand.providers = list(dict.fromkeys([cand.provider, *cand.providers]))
            by_url[key] = cand
            order.append(key)
            continue
        existing.snippet = _merge_snippets(existing.snippet, cand.snippet)
        existing.providers = list(dict.fromkeys([*existing.providers, cand.provider, *cand.providers]))
        existing.relevance_score = max(existing.relevance_score, cand.relevance_score)
        existing.credibility_score = max(existing.credibility_score, cand.credibility_score)
        if cand.hint_relevance is not None:
            existing.hint_relevance = max(existing.hint_relevance or 0.0, cand.hint_relevance)
        if cand.hint_credibility is not None:
            existing.hint_credibility = max(existing.hint_credibility or 0, cand.hint_credibility)
        if cand.hint_source_type and not existing.hint_source_type:
            existing.hint_source_type = cand.hint_source_type
            existing.source_type = cand.hint_source_type
        if not existing.published_date:
            existing.published_date = cand.published_date
        existing.credibility_level = (
            "high" if existing.credibility_score >= 80 else ("medium" if existing.credibility_score >= 60 else "low")
        )

    # Title-based dedup across different URLs
    seen_titles: dict[str, Candidate] = {}
    result: list[Candidate] = []
    for key in order:
        cand = by_url[key]
        title_key = normalize_ws(cand.title).lower()
        if title_key and title_key in seen_titles:
            primary = seen_titles[title_key]
            primary.snippet = _merge_snippets(primary.snippet, cand.snippet)
            primary.providers = list(dict.fromkeys([*primary.providers, *cand.providers]))
            primary.relevance_score = max(primary.relevance_score, cand.relevance_score)
            continue
        if title_key:
            seen_titles[title_key] = cand
        result.append(cand)
    return result


def candidates_from_results(topic: str, results: list[SearchResult]) -> list[Candidate]:
    candidates: list[Candidate] = []
    for result in results:
        url = (result.url or "").strip()
        if is_excluded_url(url):
            continue
        canonical = canonicalize_url(url)
        if not canonical:
            continue
        score, level, source_type = classify_url(url, result.provider)
        if result.hint_source_type:
            source_type = result.hint_source_type
            score = max(score, result.hint_credibility or score)
            level = "high" if score >= 80 else ("medium" if score >= 60 else "low")
        relevance = compute_relevance(topic, result.query, result.title, result.snippet)
        if result.hint_relevance is not None:
            relevance = max(relevance, result.hint_relevance)
        if relevance < 0.16 and result.hint_source_type is None:
            continue
        candidates.append(
            Candidate(
                title=normalize_ws(result.title) or url,
                url=url,
                canonical_url=canonical,
                snippet=result.snippet,
                provider=result.provider,
                query=result.query,
                published_date=result.published_date,
                source_type=source_type,
                credibility_score=score,
                credibility_level=level,
                relevance_score=relevance,
                rank_score=rank_candidate(score, source_type, relevance),
                hint_source_type=result.hint_source_type,
                hint_credibility=result.hint_credibility,
                hint_relevance=result.hint_relevance,
            )
        )
    return candidates


def select_candidates_for_fetch(candidates: list[Candidate], limit: int, per_domain_cap: int = PER_DOMAIN_CAP) -> list[Candidate]:
    ranked = sorted(candidates, key=lambda c: c.rank_score, reverse=True)
    selected: list[Candidate] = []
    domain_counts: dict[str, int] = defaultdict(int)
    for cand in ranked:
        domain = extract_domain(cand.url)
        if domain_counts[domain] >= per_domain_cap:
            continue
        selected.append(cand)
        domain_counts[domain] += 1
        if len(selected) >= limit:
            break
    return selected


class ResearchService:
    def __init__(
        self,
        settings: Settings,
        *,
        provider_factory: Callable[[str, httpx.AsyncClient], list[SearchProvider]] | None = None,
        fetcher: PageFetcher | None = None,
    ):
        self.settings = settings
        self._provider_factory = provider_factory
        self._fetcher = fetcher

    async def collect(
        self,
        topic: str,
        queries: list[str],
        progress: ProgressFn | None = None,
    ) -> tuple[list[FetchedSource], list[str]]:
        started = time.perf_counter()
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.settings.research_search_timeout_seconds, connect=10.0),
            follow_redirects=True,
            headers={"User-Agent": self.settings.research_user_agent},
        )
        try:
            providers = (
                self._provider_factory(topic, client)
                if self._provider_factory is not None
                else build_providers(self.settings, topic, client)
            )
            fetcher = self._fetcher or PageFetcher(self.settings, client)
            composite = CompositeSearchProvider(providers, timeout_seconds=self.settings.research_search_timeout_seconds)
            outcome = await composite.search_all(queries, self.settings.research_results_per_query, progress=progress)
            diagnostics = list(outcome.diagnostics)

            candidates = deduplicate_candidates(candidates_from_results(topic, outcome.results))
            if not candidates:
                diagnostics.append("No candidates survived URL/relevance filtering.")
                raise ResearchUnavailableError(
                    "No usable external sources were found. " + " | ".join(diagnostics[-6:])
                )
            diagnostics.append(f"{len(candidates)} unique candidates after URL/title deduplication and relevance filtering.")

            to_fetch = select_candidates_for_fetch(candidates, self.settings.research_max_fetch_candidates)
            if progress:
                await progress(
                    f"Fetching {len(to_fetch)} candidate pages in parallel…",
                    {"candidates": len(to_fetch)},
                )

            semaphore = asyncio.Semaphore(6)
            fetched: list[tuple[Candidate, Any]] = []
            failures = 0

            async def _fetch_one(cand: Candidate):
                nonlocal failures
                async with semaphore:
                    try:
                        page = await fetcher.fetch(cand.url)
                        if progress:
                            await progress(f"Retrieved: {cand.title[:80]}", {"url": cand.url, "ok": True})
                        return cand, page
                    except (FetchError, Exception) as exc:  # noqa: BLE001 - isolate per-page failures
                        failures += 1
                        if progress:
                            await progress(
                                f"Skipped {extract_domain(cand.url) or cand.url}: {truncate(str(exc), 110)}",
                                {"url": cand.url, "ok": False, "error": truncate(str(exc), 200)},
                            )
                        return cand, None

            results = await asyncio.gather(*(_fetch_one(c) for c in to_fetch))
            for cand, page in results:
                if page is not None:
                    fetched.append((cand, page))

            diagnostics.append(f"Fetched {len(fetched)}/{len(to_fetch)} candidate pages ({failures} failed/unavailable).")
            if not fetched:
                raise ResearchUnavailableError(
                    "Search found candidates but no page could be retrieved. " + " | ".join(diagnostics[-8:])
                )

            # Build fetched sources, dedup by final canonical URL and normalized title
            built: list[FetchedSource] = []
            seen_urls: set[str] = set()
            seen_titles: set[str] = set()
            dropped_low_relevance = 0
            for cand, page in fetched:
                final_url = page.final_url or cand.url
                canonical = canonicalize_url(final_url)
                if canonical in seen_urls:
                    continue
                title_key = normalize_ws(page.title or cand.title).lower()
                if title_key in seen_titles:
                    continue
                seen_urls.add(canonical)
                seen_titles.add(title_key)

                domain = extract_domain(final_url)
                score, level, source_type = classify_url(final_url, cand.provider)
                if cand.hint_source_type or extract_domain(cand.url) == domain:
                    # Keep curated hints/classification from search stage for this domain.
                    score = max(score, cand.credibility_score)
                    if cand.hint_source_type:
                        source_type = cand.hint_source_type
                    level = "high" if score >= 80 else ("medium" if score >= 60 else "low")
                page_relevance = compute_relevance(
                    topic, cand.query, page.title or cand.title, f"{page.description} {page.text[:600]}"
                )
                # Second-layer relevance guard: reject pages whose actual retrieved content
                # does not match the topic, even if a search snippet looked relevant.
                if cand.hint_source_type is None and page_relevance < 0.16:
                    dropped_low_relevance += 1
                    seen_urls.discard(canonical)
                    seen_titles.discard(title_key)
                    continue
                relevance = max(cand.relevance_score, page_relevance)
                if cand.hint_relevance is not None:
                    relevance = max(relevance, cand.hint_relevance)
                rank = rank_candidate(score, source_type, relevance)
                built.append(
                    FetchedSource(
                        title=page.title or cand.title,
                        url=final_url,
                        canonical_url=canonical,
                        domain=domain,
                        publication_date=page.publication_date or cand.published_date,
                        description=page.description or truncate(cand.snippet, 300),
                        source_type=source_type,
                        credibility_score=score,
                        credibility_level=level,
                        relevance_score=relevance,
                        retrieved_at=datetime.now(timezone.utc),
                        excerpt=page.text[: self.settings.research_max_chars_per_source],
                        provider=",".join(cand.providers) or cand.provider,
                        query=cand.query,
                        rank_score=rank,
                        findings=[],
                    )
                )

            if dropped_low_relevance:
                diagnostics.append(
                    f"Dropped {dropped_low_relevance} fetched page(s) that did not match the research topic upon content inspection."
                )
            if not built:
                diagnostics.append("All fetched pages failed topical relevance filtering.")
                raise ResearchUnavailableError(
                    "Search found candidates but none of the retrieved pages matched the research topic. "
                    + " | ".join(diagnostics[-6:])
                )

            # Diversity selection: per-domain cap first, then fill remaining slots
            built.sort(key=lambda s: (s.rank_score, s.credibility_score), reverse=True)
            chosen: list[FetchedSource] = []
            domain_counts: dict[str, int] = defaultdict(int)
            leftovers: list[FetchedSource] = []
            for src in built:
                if len(chosen) >= self.settings.research_max_sources:
                    break
                if domain_counts[src.domain] >= PER_DOMAIN_CAP:
                    leftovers.append(src)
                    continue
                chosen.append(src)
                domain_counts[src.domain] += 1
            for src in leftovers:
                if len(chosen) >= self.settings.research_max_sources:
                    break
                chosen.append(src)

            # Prefer credible sources: drop low-credibility (<60) filler unless we have fewer than 5 sources.
            credible = [s for s in chosen if s.credibility_score >= 60]
            if len(credible) >= 5:
                chosen = credible
            elif len(chosen) < 5:
                for src in leftovers:
                    if len(chosen) >= 6:
                        break
                    if src not in chosen:
                        chosen.append(src)

            # Source-priority ordering -> citation numbers [1..N]
            chosen.sort(key=lambda s: (-SOURCE_TYPE_PRIORITY.get(s.source_type, 0.6), -s.rank_score))
            for index, src in enumerate(chosen, start=1):
                src.ref = index
            final_counts = defaultdict(int)
            for src in chosen:
                final_counts[src.domain] += 1
            selected_domains = ", ".join(f"{d} x{c}" for d, c in sorted(final_counts.items()))
            diagnostics.append(f"Selected {len(chosen)} sources ({selected_domains}) in {time.perf_counter() - started:.1f}s.")
            if progress:
                await progress(
                    f"Research collection finished: {len(chosen)} sources selected.",
                    {"sources": len(chosen), "elapsed_seconds": round(time.perf_counter() - started, 2)},
                )
            return chosen, diagnostics
        finally:
            await client.aclose()
