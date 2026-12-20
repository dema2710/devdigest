"""Reusable test doubles: scripted LLM, fake search provider/fetcher, realistic fixture payloads.

No network, no API keys and no real DeepSeek calls are needed for tests.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel

from app.core.config import Settings
from app.llm.client import LLMResult
from app.services.research.fetcher import PageContent
from app.services.research.providers import SearchProvider
from app.services.research.types import SearchResult


def make_settings(tmp_path: Any, **overrides: Any) -> Settings:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    values: dict[str, Any] = dict(
        _env_file=None,
        deepseek_api_key="test-key-not-real",
        llm_model="deepseek-chat",
        llm_base_url="https://api.deepseek.com",
        llm_retry_backoff_seconds=0.01,
        llm_timeout_seconds=5.0,
        llm_max_retries=2,
        llm_parse_retries=2,
        max_revisions=3,
        max_human_revisions=3,
        database_url=f"sqlite:///{(data_dir / 'test.db').as_posix()}",
        checkpoint_db_path=str(data_dir / "checkpoints.sqlite"),
        traces_dir=str(tmp_path / "traces"),
        research_enable_ddgs=False,
        research_enable_wikipedia=False,
        research_enable_arxiv=False,
        research_enable_stackexchange=False,
        research_enable_hackernews=False,
        research_enable_official_docs=False,
        research_enable_rss=False,
        research_max_sources=5,
        research_max_queries=4,
        research_fetch_timeout_seconds=2.0,
        research_search_timeout_seconds=2.0,
        research_results_per_query=5,
        research_max_chars_per_source=2000,
        langchain_api_key="",
        langchain_tracing_v2=False,
    )
    values.update(overrides)
    return Settings(**values)


# --------------------------------------------------------------------------- LLM fake
class ScriptedLLM:
    """Returns scripted structured outputs per purpose.

    For each purpose a list of responses is configured. Calls consume the list in
    order and repeat the final response once exhausted (handy for "always reject"
    maximum-revision tests). Responses may be Pydantic models, dicts, or callables
    taking (schema, call_context).
    """

    def __init__(self, responses: dict[str, list[Any]], *, repeat_last: bool = True):
        self.responses = responses
        self.repeat_last = repeat_last
        self.calls: list[dict[str, Any]] = []
        self._counts: dict[str, int] = {}

    def calls_for(self, purpose: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["purpose"] == purpose]

    async def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
        purpose: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tracer: Any = None,
        run_id: str | None = None,
    ) -> LLMResult[Any]:
        if tracer is not None:
            # Mirror the real DeepSeekClient's LLM span so workflow trace assertions exercise actual tracing.
            async with tracer.span(
                f"llm:{purpose}",
                "llm",
                inputs={
                    "model": "scripted-fixture",
                    "purpose": purpose,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                metadata={"purpose": purpose, "scripted": True},
            ) as span:
                result = await self.complete_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                    purpose=purpose,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    tracer=None,
                    run_id=run_id,
                )
                span.set_outputs({"parsed": result.data.model_dump(mode="json"), "model": result.model, "attempts": result.attempts})
                return result
        index = self._counts.get(purpose, 0)
        self._counts[purpose] = index + 1
        call_ctx = {
            "purpose": purpose,
            "index": index,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "run_id": run_id,
        }
        self.calls.append(call_ctx)
        if purpose not in self.responses or not self.responses[purpose]:
            raise AssertionError(f"ScriptedLLM has no response configured for purpose '{purpose}'")
        queue = self.responses[purpose]
        if index >= len(queue):
            if not self.repeat_last:
                raise AssertionError(f"ScriptedLLM exhausted responses for purpose '{purpose}' (call {index + 1})")
            raw = queue[-1]
        else:
            raw = queue[index]
        if callable(raw):
            raw = raw(schema, call_ctx)
        if isinstance(raw, BaseModel):
            payload = raw.model_dump(mode="json")
            data = schema.model_validate(payload)
        elif isinstance(raw, str):
            data = schema.model_validate_json(raw)
            payload = data.model_dump(mode="json")
        else:
            payload = copy.deepcopy(raw)
            data = schema.model_validate(payload)
        return LLMResult(
            data=data,
            raw_content=json.dumps(payload, ensure_ascii=False),
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            model="scripted-fixture",
            latency_ms=1,
            attempts=1,
        )


# ------------------------------------------------------------------- research fakes
FAKE_PAGES: dict[str, dict[str, Any]] = {
    "https://fastapi.tiangolo.com/": {
        "title": "FastAPI Documentation",
        "snippet": "FastAPI is a modern, high-performance web framework for building APIs with Python.",
        "text": (
            "FastAPI is a modern, fast (high-performance), web framework for building APIs with Python based on "
            "standard Python type hints. It supports asynchronous programming with async and await and includes "
            "automatic interactive API documentation. FastAPI is designed to help developers build APIs quickly "
            "with fewer bugs and less code."
        ),
        "description": "FastAPI documentation: a modern, high-performance Python web framework for building APIs.",
        "publication_date": None,
    },
    "https://docs.djangoproject.com/en/stable/": {
        "title": "Django documentation",
        "snippet": "Django is a high-level Python web framework that encourages rapid development.",
        "text": (
            "Django is a high-level Python web framework that encourages rapid development and clean, pragmatic "
            "design. Django includes an ORM, an automatic admin interface, and built-in authentication. Django "
            "supports asynchronous code through async views and middleware. The framework follows a batteries-included "
            "philosophy with many built-in features."
        ),
        "description": "Official Django documentation covering models, views, the ORM and async support.",
        "publication_date": None,
    },
    "https://betterstack.com/community/guides/scaling-python/django-vs-fastapi/": {
        "title": "Django vs FastAPI: A Practical Performance Comparison",
        "snippet": "A comparison of Django and FastAPI with benchmark caveats.",
        "text": (
            "Django and FastAPI are both popular Python web frameworks. In a simple JSON serialization benchmark, "
            "FastAPI handled more requests per second than Django. Benchmarks depend heavily on workload, database "
            "access, middleware, and deployment configuration, so results should not be generalized. Teams should "
            "measure their own workloads before choosing a framework."
        ),
        "description": "Practical comparison of Django and FastAPI, including benchmark caveats.",
        "publication_date": "2025-02-10",
    },
    "https://news.ycombinator.com/item?id=123456": {
        "title": "Ask HN: FastAPI vs Django in practice?",
        "snippet": "Developers discuss when they choose Django and when they choose FastAPI.",
        "text": (
            "Developers note that Django's batteries-included ecosystem speeds up large content-heavy applications, "
            "while FastAPI is often chosen for focused API services and machine learning endpoints. Several "
            "commenters emphasize that team familiarity matters as much as raw framework speed."
        ),
        "description": "Hacker News discussion about choosing between FastAPI and Django.",
        "publication_date": "2025-03-02",
    },
}

FAKE_URLS = list(FAKE_PAGES.keys())


class FakeSearchProvider(SearchProvider):
    name = "fake_search"

    def __init__(self, urls: list[str] | None = None):
        self.urls = FAKE_URLS if urls is None else urls

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        return [
            SearchResult(
                title=FAKE_PAGES[url]["title"],
                url=url,
                snippet=FAKE_PAGES[url]["snippet"],
                provider=self.name,
                published_date=FAKE_PAGES[url].get("publication_date"),
                query=query,
            )
            for url in self.urls[:max_results]
        ]


class FakeFetcher:
    def __init__(self, pages: dict[str, dict[str, Any]] | None = None, fail_urls: set[str] | None = None):
        self.pages = pages or FAKE_PAGES
        self.fail_urls = fail_urls or set()
        self.calls: list[str] = []

    async def fetch(self, url: str) -> PageContent:
        self.calls.append(url)
        if url in self.fail_urls:
            raise RuntimeError("Simulated fetch failure")
        page = self.pages[url]
        return PageContent(
            url=url,
            final_url=url,
            title=page["title"],
            description=page["description"],
            publication_date=page.get("publication_date"),
            text=page["text"],
        )


def fake_provider_factory(topic: str, client: Any) -> list[SearchProvider]:
    return [FakeSearchProvider()]


# ------------------------------------------------------------------ fixture models
def research_plan_payload() -> dict[str, Any]:
    return {
        "research_questions": [
            {"id": "Q1", "question": "What are FastAPI's core strengths for modern API development?", "rationale": "Establish the case for FastAPI."},
            {"id": "Q2", "question": "What does Django provide that FastAPI does not?", "rationale": "Establish the case for Django."},
            {"id": "Q3", "question": "What does benchmark evidence actually show, and what are its limits?", "rationale": "Separate evidence from hype."},
        ],
        "search_queries": [
            "FastAPI vs Django modern API development",
            "FastAPI vs Django benchmark performance",
            "Django batteries included ORM admin authentication",
            "FastAPI vs Django developer experience criticism",
        ],
    }


def extraction_payload() -> dict[str, Any]:
    return {
        "findings": [
            {
                "source_ref": 1,
                "statement": "FastAPI is a Python web framework for building APIs that supports async/await and automatic interactive API documentation.",
                "finding_type": "fact",
                "evidence_quote": "It supports asynchronous programming with async and await and includes automatic interactive API documentation.",
                "confidence": "high",
                "topics": ["fastapi", "async"],
            },
            {
                "source_ref": 1,
                "statement": "FastAPI is built on standard Python type hints and aims to reduce bugs and code volume.",
                "finding_type": "argument",
                "evidence_quote": "FastAPI is designed to help developers build APIs quickly with fewer bugs and less code.",
                "confidence": "medium",
                "topics": ["fastapi", "developer-experience"],
            },
            {
                "source_ref": 2,
                "statement": "Django includes an ORM, an automatic admin interface, and built-in authentication.",
                "finding_type": "fact",
                "evidence_quote": "Django includes an ORM, an automatic admin interface, and built-in authentication.",
                "confidence": "high",
                "topics": ["django", "features"],
            },
            {
                "source_ref": 2,
                "statement": "Django supports asynchronous code through async views and middleware.",
                "finding_type": "fact",
                "evidence_quote": "Django supports asynchronous code through async views and middleware.",
                "confidence": "high",
                "topics": ["django", "async"],
            },
            {
                "source_ref": 3,
                "statement": "In a simple JSON serialization benchmark, FastAPI handled more requests per second than Django.",
                "finding_type": "benchmark",
                "evidence_quote": "In a simple JSON serialization benchmark, FastAPI handled more requests per second than Django.",
                "confidence": "medium",
                "topics": ["benchmark", "performance"],
            },
            {
                "source_ref": 3,
                "statement": "Benchmark results depend on workload, database access, middleware, and deployment configuration and should not be generalized.",
                "finding_type": "limitation",
                "evidence_quote": "Benchmarks depend heavily on workload, database access, middleware, and deployment configuration, so results should not be generalized.",
                "confidence": "high",
                "topics": ["benchmark", "limitations"],
            },
            {
                "source_ref": 4,
                "statement": "Developers report that Django's batteries-included ecosystem speeds up large content-heavy applications, while FastAPI is often chosen for focused API services and machine learning endpoints.",
                "finding_type": "opinion",
                "evidence_quote": "Developers note that Django's batteries-included ecosystem speeds up large content-heavy applications, while FastAPI is often chosen for focused API services and machine learning endpoints.",
                "confidence": "medium",
                "topics": ["django", "fastapi", "practitioners"],
            },
        ],
        "key_facts": [
            {"statement": "FastAPI supports async/await and automatic interactive API docs.", "source_refs": [1]},
            {"statement": "Django bundles an ORM, admin interface, and authentication.", "source_refs": [2]},
            {"statement": "A simple JSON benchmark favored FastAPI, but benchmarks are workload-dependent.", "source_refs": [3]},
        ],
        "supporting_evidence": [
            {"statement": "Django is not synchronous-only; it supports async views and middleware.", "source_refs": [2]},
            {"statement": "Practitioners associate Django with content-heavy apps and FastAPI with focused API services.", "source_refs": [4]},
        ],
        "contradictory_findings": [
            {
                "description": "Simple benchmark results favor FastAPI, while practitioners emphasize that workload and built-in features can matter more than raw throughput.",
                "source_refs": [3, 4],
                "positions": ["FastAPI is faster in simple benchmarks.", "Framework choice depends on workload and ecosystem needs."],
            }
        ],
        "limitations": [
            "The corpus contains one simple synthetic benchmark and does not include production workload measurements.",
            "Practitioner experience is anecdotal community evidence.",
        ],
    }


def critical_analysis_payload() -> dict[str, Any]:
    return {
        "topic": "placeholder",
        "positions": [
            {
                "label": "FastAPI for API-first services",
                "summary": "FastAPI is a strong fit for API-focused services that benefit from async I/O, type hints and automatic documentation.",
                "best_case": "For a focused JSON API, FastAPI provides async support and interactive docs with little boilerplate [1].",
                "arguments": [
                    {
                        "claim": "FastAPI offers async/await support and automatic interactive API documentation.",
                        "reasoning": "These are documented framework capabilities that reduce boilerplate for API services.",
                        "source_refs": [1],
                        "evidence_strength": "strong",
                        "evidence_type": "official_docs",
                    },
                    {
                        "claim": "FastAPI outperformed Django in a simple JSON serialization benchmark.",
                        "reasoning": "The benchmark measured a narrow synthetic workload.",
                        "source_refs": [3],
                        "evidence_strength": "weak",
                        "evidence_type": "benchmark",
                    },
                ],
                "weaknesses": ["Does not bundle an ORM, admin interface, or authentication out of the box."],
                "source_refs": [1, 3],
            },
            {
                "label": "Django for batteries-included applications",
                "summary": "Django provides an integrated ORM, admin interface, authentication and async support, which suits content-heavy applications.",
                "best_case": "Teams building data-heavy applications can use Django's built-in ORM, admin and auth instead of assembling them [2].",
                "arguments": [
                    {
                        "claim": "Django bundles an ORM, admin interface, and authentication.",
                        "reasoning": "These built-in components reduce integration work for content-heavy products.",
                        "source_refs": [2],
                        "evidence_strength": "strong",
                        "evidence_type": "official_docs",
                    },
                    {
                        "claim": "Django supports async views and middleware.",
                        "reasoning": "Django is not limited to synchronous request handling.",
                        "source_refs": [2],
                        "evidence_strength": "strong",
                        "evidence_type": "official_docs",
                    },
                ],
                "weaknesses": ["A simple JSON serialization benchmark favored FastAPI [3]."],
                "source_refs": [2, 3, 4],
            },
        ],
        "agreements": [
            "Both frameworks are mature Python web frameworks.",
            "Raw benchmark speed is only one factor in framework choice.",
        ],
        "conflicts": [
            {
                "issue": "Whether FastAPI's benchmark advantage should drive framework selection.",
                "position_a": "FastAPI handled more requests per second in a simple JSON benchmark [3].",
                "position_b": "Practitioners choose Django for its integrated ecosystem and say workload matters more than raw speed [4].",
                "source_refs": [3, 4],
                "assessment": "Both are valid within their scope: the benchmark is narrow and the practitioner view is anecdotal, so neither establishes a universal winner.",
                "possible_resolution": "Use benchmarks only for the workload they measure and weigh ecosystem needs for content-heavy applications.",
            }
        ],
        "evidence_quality": {
            "overall": "mixed",
            "strengths": ["Official documentation supports capability claims for both frameworks [1, 2]."],
            "weaknesses": ["Only one simple synthetic benchmark [3] and anecdotal community evidence [4] are available."],
        },
        "limitations": [
            "No production workload benchmarks are included.",
            "Community opinions are anecdotal and may not generalize.",
        ],
        "fact_vs_opinion": [
            {
                "statement": "Django includes an ORM, an automatic admin interface, and built-in authentication.",
                "classification": "fact",
                "source_refs": [2],
                "note": "Stated in official Django documentation.",
            },
            {
                "statement": "FastAPI is often chosen for focused API services and machine learning endpoints.",
                "classification": "opinion",
                "source_refs": [4],
                "note": "Practitioner observation from a community discussion.",
            },
            {
                "statement": "FastAPI handled more requests per second than Django in a simple JSON serialization benchmark.",
                "classification": "benchmark",
                "source_refs": [3],
                "note": "Narrow synthetic benchmark; not a universal result.",
            },
        ],
        "conditional_conclusions": [
            {
                "condition": "the project is an API-first service that benefits from async I/O and automatic docs",
                "conclusion": "FastAPI is the more natural starting point [1].",
                "source_refs": [1],
            },
            {
                "condition": "the project is a content-heavy application needing an ORM, admin interface, and authentication",
                "conclusion": "Django's batteries-included ecosystem can reduce integration work [2, 4].",
                "source_refs": [2, 4],
            },
            {
                "condition": "throughput is a hard requirement",
                "conclusion": "measure your own workload rather than generalizing from a simple JSON benchmark [3].",
                "source_refs": [3],
            },
        ],
        "synthesis": "The evidence supports a conditional answer. FastAPI fits API-first services with async needs and automatic documentation [1], while Django fits content-heavy applications that benefit from its ORM, admin, authentication and async support [2]. A simple benchmark favored FastAPI [3], but the benchmark's own caveats and practitioner experience [4] argue against treating it as a universal verdict.",
    }


def outline_payload() -> dict[str, Any]:
    return {
        "title": "FastAPI vs Django: Choosing the Right Python Framework for Modern Backend Development",
        "thesis": "The better choice depends on whether a team primarily needs an API-first async toolkit (FastAPI) or an integrated, batteries-included application framework (Django).",
        "introduction": {
            "hook": "Start with the decision teams actually face: what kind of backend are you building?",
            "thesis": "There is no universal winner; workload and ecosystem needs determine the better fit.",
            "key_points": ["The debate is conditional", "Evidence quality is mixed", "Both frameworks support async"],
            "target_words": 150,
        },
        "sections": [
            {
                "title": "What Each Framework Is Designed to Do",
                "purpose": "Establish documented capabilities of both frameworks.",
                "subsections": [
                    {"title": "FastAPI's API-first foundation", "key_points": ["Async support", "Automatic interactive docs", "Type hints"], "source_refs": [1]},
                    {"title": "Django's batteries-included model", "key_points": ["ORM", "Admin interface", "Built-in authentication", "Async views and middleware"], "source_refs": [2]},
                ],
                "key_arguments": ["FastAPI targets API services; Django bundles application infrastructure."],
                "claims": ["FastAPI supports async/await and automatic interactive API docs [1].", "Django includes an ORM, admin, auth and async support [2]."],
                "supporting_source_refs": [1, 2],
                "target_words": 300,
            },
            {
                "title": "What the Performance Evidence Actually Shows",
                "purpose": "Evaluate the benchmark evidence and its limitations.",
                "subsections": [
                    {"title": "The simple JSON benchmark", "key_points": ["FastAPI handled more requests per second"], "source_refs": [3]},
                    {"title": "Why benchmark results do not generalize", "key_points": ["Workload, database, middleware, deployment matter"], "source_refs": [3]},
                ],
                "key_arguments": ["Benchmark advantages are workload-specific."],
                "claims": ["FastAPI handled more requests per second in a simple JSON serialization benchmark [3].", "Benchmark results depend on workload, database access, middleware and deployment [3]."],
                "supporting_source_refs": [3],
                "target_words": 300,
            },
            {
                "title": "Where Practitioners Diverge",
                "purpose": "Compare practitioner perspectives and distinguish opinion from fact.",
                "subsections": [],
                "key_arguments": ["Practitioner preferences are tied to application type."],
                "claims": ["Developers report Django's ecosystem speeds up content-heavy apps, while FastAPI is often chosen for focused API services [4]."],
                "supporting_source_refs": [4],
                "target_words": 250,
            },
            {
                "title": "A Conditional Decision Framework",
                "purpose": "Give readers conditional guidance grounded in the analysis.",
                "subsections": [],
                "key_arguments": ["Choose based on workload and ecosystem needs, not a universal ranking."],
                "claims": ["FastAPI is the more natural starting point for API-first services [1].", "Django fits content-heavy applications needing ORM, admin and auth [2, 4].", "Measure your own workload before optimizing for throughput [3]."],
                "supporting_source_refs": [1, 2, 3, 4],
                "target_words": 300,
            },
        ],
        "conclusion": {
            "summary": "Close with conditional guidance and a reminder to validate with your own workload.",
            "key_takeaways": ["No universal winner", "Match framework to workload", "Validate performance on your own workload"],
            "target_words": 150,
        },
        "target_audience": "Software developers",
        "technical_complexity": "intermediate",
        "total_target_words": 1450,
    }


BAD_DRAFT_MARKDOWN = """Choosing a Python backend framework is a practical engineering decision, not a contest with a universal winner. FastAPI and Django both support modern Python development, but they optimize for different kinds of applications.

## What Each Framework Is Designed to Do

FastAPI is a modern, high-performance Python web framework for building APIs. It supports asynchronous programming with async and await and includes automatic interactive API documentation [1]. That makes it a natural fit for API-first services where type hints and generated docs reduce boilerplate.

Django takes a different approach. Django includes an ORM, an automatic admin interface, and built-in authentication [2]. It is designed for applications that need a full set of integrated features rather than a focused API toolkit.

## What the Performance Evidence Actually Shows

Performance discussions often produce confident claims that the evidence cannot support. FastAPI is always ten times faster than Django in every production workload [1]. That is a strong reason to pick FastAPI for any new backend.

Django does not support asynchronous code at all [2]. Teams that need async views or middleware therefore cannot use Django.

## Where Practitioners Diverge

Practitioner views tend to depend on the kind of product being built. Developers report that Django's batteries-included ecosystem speeds up large content-heavy applications, while FastAPI is often chosen for focused API services and machine learning endpoints [4].

## A Conditional Decision Framework

The evidence supports a conditional decision. FastAPI is a sensible starting point for API-first services that benefit from async support and automatic documentation [1]. Django fits content-heavy applications that need an ORM, an admin interface, and built-in authentication [2, 4].

Teams should test their own workload before making performance claims. The benchmark evidence does not justify sweeping statements about every production system.

## Conclusion

There is no universal winner between FastAPI and Django. Choose FastAPI when the project is an API-first service that benefits from async support and automatic documentation [1]. Choose Django when an integrated ecosystem with an ORM, admin interface, and authentication reduces integration work [2, 4]. In both cases, validate performance against your own workload rather than repeating unsupported claims.
"""

REVISED_DRAFT_MARKDOWN = """Choosing a Python backend framework is a practical engineering decision, not a contest with a universal winner. FastAPI and Django both support modern Python development, but they optimize for different kinds of applications.

## What Each Framework Is Designed to Do

FastAPI is a modern, high-performance Python web framework for building APIs. It supports asynchronous programming with async and await and includes automatic interactive API documentation [1]. That makes it a natural fit for API-first services where type hints and generated docs reduce boilerplate.

Django takes a different approach. Django includes an ORM, an automatic admin interface, and built-in authentication [2]. It is designed for applications that need a full set of integrated features rather than a focused API toolkit. Django also supports asynchronous code through async views and middleware [2].

## What the Performance Evidence Actually Shows

Performance discussions often produce more confidence than the evidence supports. In a simple JSON serialization benchmark, FastAPI handled more requests per second than Django [3]. That result is real, but narrow.

Benchmarks depend heavily on workload, database access, middleware, and deployment configuration, so results should not be generalized [3]. Teams should measure their own workloads before treating a benchmark advantage as decisive.

## Where Practitioners Diverge

Practitioner views tend to depend on the kind of product being built. Developers report that Django's batteries-included ecosystem speeds up large content-heavy applications, while FastAPI is often chosen for focused API services and machine learning endpoints [4]. This is practitioner experience rather than a controlled benchmark, so it should be read as a signal about typical use cases.

## A Conditional Decision Framework

The evidence supports a conditional decision. FastAPI is a sensible starting point for API-first services that benefit from async support and automatic documentation [1]. Django fits content-heavy applications that need an ORM, an admin interface, authentication, and async support [2, 4].

Throughput-sensitive teams should benchmark representative workloads instead of generalizing from a simple JSON serialization test [3]. The better choice depends on which constraints dominate the project.

## Conclusion

There is no universal winner between FastAPI and Django. Choose FastAPI when the project is an API-first service that benefits from async support and automatic documentation [1]. Choose Django when an integrated ecosystem with an ORM, admin interface, authentication, and async support reduces integration work [2, 4]. In both cases, validate performance against your own workload rather than repeating unsupported claims [3].
"""


def writer_initial_payload() -> dict[str, Any]:
    return {"title": "FastAPI vs Django: Choosing the Right Python Framework for Modern Backend Development", "markdown": BAD_DRAFT_MARKDOWN}


def writer_revised_payload(extra_instruction: str = "") -> dict[str, Any]:
    body = REVISED_DRAFT_MARKDOWN
    if extra_instruction:
        body += "\n\n## A Note on Scope\n\nA framework decision should reflect the workload, team skills, and long-term maintenance needs of the project [1, 2]."
    return {"title": "FastAPI vs Django: Choosing the Right Python Framework for Modern Backend Development", "markdown": body}


def fact_check_rejected_payload() -> dict[str, Any]:
    return {
        "claims": [
            {
                "id": "C1",
                "claim": "FastAPI supports asynchronous programming with async and await and includes automatic interactive API documentation.",
                "section": "What Each Framework Is Designed to Do",
                "cited_source_refs": [1],
                "supporting_source_refs": [1],
                "status": "VERIFIED",
                "explanation": "FastAPI's official documentation states both capabilities directly.",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C2",
                "claim": "FastAPI is always ten times faster than Django in every production workload.",
                "section": "What the Performance Evidence Actually Shows",
                "cited_source_refs": [1],
                "supporting_source_refs": [],
                "status": "UNSUPPORTED",
                "explanation": "Source [1] does not contain this benchmark, and the corpus benchmark [3] is limited to a simple JSON serialization test and explicitly warns against generalization.",
                "issue_type": "overstated",
                "suggested_fix": "Remove the 'always ten times faster' claim and replace it with the narrow benchmark finding from [3], including its limitations.",
            },
            {
                "id": "C3",
                "claim": "Django includes an ORM, an automatic admin interface, and built-in authentication.",
                "section": "What Each Framework Is Designed to Do",
                "cited_source_refs": [2],
                "supporting_source_refs": [2],
                "status": "VERIFIED",
                "explanation": "Django's official documentation lists these components.",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C4",
                "claim": "Django does not support asynchronous code at all.",
                "section": "What the Performance Evidence Actually Shows",
                "cited_source_refs": [2],
                "supporting_source_refs": [2],
                "status": "CONTRADICTED",
                "explanation": "Source [2] states that Django supports asynchronous code through async views and middleware.",
                "issue_type": "contradicted",
                "suggested_fix": "Correct the claim: Django supports asynchronous code through async views and middleware [2].",
            },
        ],
        "citation_issues": [
            {
                "claim_id": "C2",
                "claim": "FastAPI is always ten times faster than Django in every production workload.",
                "issue_type": "incorrect_citation",
                "cited_source_refs": [1],
                "details": "Source [1] does not support a 'ten times faster' claim; the only benchmark in the corpus is [3] and it is workload-specific.",
                "suggested_fix": "Replace the citation with the benchmark result and its limitation from [3], or remove the claim.",
            }
        ],
        "revision_instructions": [
            "Remove or rewrite the claim that 'FastAPI is always ten times faster than Django in every production workload' using only the benchmark result and caveats in [3].",
            "Correct the claim that Django does not support asynchronous code: source [2] states Django supports async views and middleware.",
            "Re-run a careful citation check so every factual claim maps to a corpus source.",
        ],
        "summary": "The draft contains two serious factual errors: an unsupported 'ten times faster' claim and a claim contradicted by Django's documentation about async support.",
    }


def fact_check_approved_payload() -> dict[str, Any]:
    return {
        "claims": [
            {
                "id": "C1",
                "claim": "FastAPI supports asynchronous programming with async and await and includes automatic interactive API documentation.",
                "section": "What Each Framework Is Designed to Do",
                "cited_source_refs": [1],
                "supporting_source_refs": [1],
                "status": "VERIFIED",
                "explanation": "Directly supported by FastAPI's official documentation [1].",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C2",
                "claim": "Django includes an ORM, an automatic admin interface, and built-in authentication.",
                "section": "What Each Framework Is Designed to Do",
                "cited_source_refs": [2],
                "supporting_source_refs": [2],
                "status": "VERIFIED",
                "explanation": "Directly supported by Django's official documentation [2].",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C3",
                "claim": "Django supports asynchronous code through async views and middleware.",
                "section": "What Each Framework Is Designed to Do",
                "cited_source_refs": [2],
                "supporting_source_refs": [2],
                "status": "VERIFIED",
                "explanation": "Directly supported by Django's official documentation [2].",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C4",
                "claim": "In a simple JSON serialization benchmark, FastAPI handled more requests per second than Django.",
                "section": "What the Performance Evidence Actually Shows",
                "cited_source_refs": [3],
                "supporting_source_refs": [3],
                "status": "VERIFIED",
                "explanation": "The benchmark article reports this result for a simple JSON serialization test [3].",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C5",
                "claim": "Benchmarks depend heavily on workload, database access, middleware, and deployment configuration, so results should not be generalized.",
                "section": "What the Performance Evidence Actually Shows",
                "cited_source_refs": [3],
                "supporting_source_refs": [3],
                "status": "VERIFIED",
                "explanation": "The benchmark article explicitly states this limitation [3].",
                "issue_type": "none",
                "suggested_fix": "",
            },
            {
                "id": "C6",
                "claim": "Developers report that Django's batteries-included ecosystem speeds up large content-heavy applications, while FastAPI is often chosen for focused API services and machine learning endpoints.",
                "section": "Where Practitioners Diverge",
                "cited_source_refs": [4],
                "supporting_source_refs": [4],
                "status": "VERIFIED",
                "explanation": "Source [4] reports this practitioner perspective, and the draft attributes it as practitioner experience rather than a controlled finding.",
                "issue_type": "none",
                "suggested_fix": "",
            },
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "All six checked claims are supported by the cited corpus sources. The revised draft corrects both earlier errors and properly hedges the benchmark and practitioner evidence.",
    }


def fact_check_approved_with_note_payload() -> dict[str, Any]:
    """Approved report for the human-revised draft that appends the 'A Note on Scope' section."""
    payload = fact_check_approved_payload()
    payload["claims"].append(
        {
            "id": "C7",
            "claim": "A framework decision should reflect the workload, team skills, and long-term maintenance needs of the project.",
            "section": "A Note on Scope",
            "cited_source_refs": [1, 2],
            "supporting_source_refs": [1, 2],
            "status": "VERIFIED",
            "explanation": "Conditional decision guidance consistent with sources [1] and [2].",
            "issue_type": "none",
            "suggested_fix": "",
        }
    )
    payload["summary"] = "All seven checked claims are supported by the cited corpus sources."
    return payload


def editor_payload() -> dict[str, Any]:
    return {
        "title": "FastAPI vs Django: Choosing the Right Python Framework for Modern Backend Development",
        "edited_markdown": REVISED_DRAFT_MARKDOWN.replace(
            "Choosing a Python backend framework is a practical engineering decision, not a contest with a universal winner.",
            "Choosing a Python backend framework is a practical engineering decision, not a contest with a universal winner — yet the debate is often framed as one.",
        ).replace(
            "## Conclusion\n\nThere is no universal winner between FastAPI and Django.",
            "## Conclusion: Match the Framework to the Workload\n\nThere is no universal winner between FastAPI and Django.",
        ),
        "editorial_notes": [
            "Sharpened the opening hook to frame the debate as a decision rather than a winner-takes-all contest.",
            "Renamed the conclusion heading to make the conditional takeaway explicit.",
            "Kept every citation marker unchanged.",
        ],
        "changes_summary": "Small clarity and structure improvements to the introduction and conclusion; factual claims and citations were preserved.",
        "quality_assessment": {
            "clarity": 9,
            "structure": 8,
            "readability": 9,
            "audience_fit": 9,
            "citation_integrity": 10,
            "overall": "excellent",
            "summary": "Clear, balanced, well-cited analysis with conditional guidance.",
        },
    }


def seo_payload() -> dict[str, Any]:
    return {
        "seo_title": "FastAPI vs Django: Which Python Framework Fits Your Backend?",
        "meta_description": "A research-backed comparison of FastAPI and Django covering async support, built-in features, benchmark caveats, and when each framework fits.",
        "primary_keyword": "FastAPI vs Django",
        "secondary_keywords": ["Python web framework comparison", "FastAPI performance", "Django async support", "backend framework choice"],
        "slug": "fastapi-vs-django-python-backend-framework",
        "tags": ["FastAPI", "Django", "Python", "Backend Development", "Web Frameworks"],
        "excerpt": "There is no universal winner between FastAPI and Django. The better choice depends on whether you need an API-first async toolkit or an integrated, batteries-included application framework.",
    }


def standard_responses(*, writer_extra: int = 0, fact_check_response: list[Any] | None = None) -> dict[str, list[Any]]:
    """Responses for a normal run: one rejection, one revision, then approval."""
    writers: list[Any] = [writer_initial_payload(), writer_revised_payload()]
    for _ in range(writer_extra):
        writers.append(writer_revised_payload(extra_instruction="human"))
    if fact_check_response is not None:
        fact_checks = fact_check_response
    elif writer_extra >= 1:
        # Human revisions append the "A Note on Scope" paragraph; the scripted LLM must
        # report verifying that new cited sentence too (otherwise coverage is correctly too low).
        fact_checks = [
            fact_check_rejected_payload(),
            fact_check_approved_payload(),
            *[fact_check_approved_with_note_payload() for _ in range(writer_extra)],
        ]
    else:
        fact_checks = [fact_check_rejected_payload(), fact_check_approved_payload()]
    return {
        "research_plan": [research_plan_payload()],
        "extract_findings": [extraction_payload()],
        "critical_analysis": [critical_analysis_payload()],
        "outline": [outline_payload()],
        "write_article": writers,
        "fact_check": fact_checks,
        "edit_article": [editor_payload()],
        "post_edit_fact_check": [fact_check_approved_with_note_payload() if writer_extra >= 1 else fact_check_approved_payload()],
        "seo_metadata": [seo_payload()],
    }


# ----------------------------------------------------------------------- runtime helpers
DEFAULT_TOPIC = "Is FastAPI better than Django for building modern APIs?"


async def build_test_runtime(
    tmp_path: Any,
    *,
    responses: dict[str, list[Any]] | None = None,
    llm: Any | None = None,
    settings_overrides: dict[str, Any] | None = None,
    research_agent: Any | None = None,
    fake_research: bool = True,
    agent_overrides: dict[str, Any] | None = None,
    checkpointer: Any | None = None,
    require_llm_key: bool = True,
) -> Any:
    """Create a fully wired runtime with an InMemorySaver and fake research/LLM."""
    from langgraph.checkpoint.memory import InMemorySaver

    from app.agents.researcher import ResearcherAgent
    from app.runtime import create_runtime
    from app.services.research.service import ResearchService

    settings = make_settings(tmp_path, **(settings_overrides or {}))
    if llm is None:
        llm = ScriptedLLM(responses if responses is not None else standard_responses())
    if research_agent is None and fake_research:
        research = ResearchService(settings, provider_factory=fake_provider_factory, fetcher=FakeFetcher())
        research_agent = ResearcherAgent(llm, settings, research)
    runtime = await create_runtime(
        settings,
        llm=llm,
        checkpointer=checkpointer or InMemorySaver(),
        research_agent=research_agent,
        agent_overrides=agent_overrides,
        require_llm_key=require_llm_key,
        reconcile=False,
    )
    runtime.extra["llm"] = llm
    return runtime


def insert_run(runtime: Any, *, topic: str = DEFAULT_TOPIC, run_id: str | None = None, **overrides: Any) -> str:
    import datetime as dt
    import uuid

    from app.database.models import ResearchRun

    now = dt.datetime.now(dt.timezone.utc)
    rid = run_id or str(uuid.uuid4())
    values: dict[str, Any] = dict(
        id=rid,
        topic=topic,
        normalized_topic=" ".join(topic.lower().split()),
        target_audience="Software developers",
        target_word_count=1500,
        writing_style="Professional and analytical",
        status="queued",
        current_stage="queued",
        approval_status="pending",
        revision_count=0,
        human_revision_count=0,
        max_revisions=3,
        max_human_revisions=3,
        execution_mode="live",
        is_demo=False,
        created_at=now,
        updated_at=now,
    )
    values.update(overrides)
    db = runtime.session_factory()
    try:
        db.add(ResearchRun(**values))
        db.commit()
    finally:
        db.close()
    return rid


async def wait_until(predicate: Callable[[], bool], *, timeout: float = 8.0, interval: float = 0.02) -> None:
    import asyncio
    import time

    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if predicate():
            return
        await asyncio.sleep(interval)
    raise AssertionError("Condition was not met before timeout")


async def state_through_outline(tmp_path: Any, llm: ScriptedLLM) -> tuple[dict[str, Any], Settings]:
    """Run Researcher -> Critical Analyst -> Outliner directly (no graph) and return the shared state."""
    from app.agents.critical_analyst import CriticalAnalystAgent
    from app.agents.outliner import OutlinerAgent
    from app.agents.researcher import ResearcherAgent
    from app.graph.state import initial_state
    from app.services.research.service import ResearchService

    settings = make_settings(tmp_path)
    research = ResearchService(settings, provider_factory=fake_provider_factory, fetcher=FakeFetcher())
    state: dict[str, Any] = dict(
        initial_state(
            run_id="unit-test-run",
            user_topic=DEFAULT_TOPIC,
            target_audience="Software developers",
            target_word_count=1500,
            writing_style="Professional and analytical",
            max_revisions=3,
        )
    )
    for agent in (ResearcherAgent(llm, settings, research), CriticalAnalystAgent(llm), OutlinerAgent(llm)):
        result = await agent.run(state)  # type: ignore[arg-type]
        state.update(result.updates)
    return state, settings
