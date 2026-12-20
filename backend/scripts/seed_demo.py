"""Seed a clearly-labelled fixture-backed demonstration run into DevDigest.

What is real here:
  * The actual LangGraph workflow, agents, fact-check loop, editor, SEO agent,
    human-approval interrupt, SQLite persistence and local JSONL tracing all run.
  * Sources are real pages retrieved by the keyless Researcher during a live
    collection on 2026-12-19 (cached snapshot in examples/demo_run/demo_sources.json).

What is fixture data here:
  * LLM outputs (plan, extraction, analysis, outline, drafts, fact-check reports,
    editorial output, SEO metadata) are authored fixture responses replayed by
    FixtureLLMClient. No DeepSeek API call is made.
  * The demo run is stored with is_demo=True, execution_mode="fixture_demo" and a
    visible banner in the UI.

Usage (from backend/):
    .\\.venv\\Scripts\\python.exe scripts\\seed_demo.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.agents.researcher import ResearcherAgent  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.text import canonicalize_url, extract_citation_numbers  # noqa: E402
from app.database.models import ResearchRun  # noqa: E402
from app.runtime import close_runtime, create_runtime  # noqa: E402
from app.services.research.types import FetchedSource  # noqa: E402
from app.services.tracing import read_local_trace  # noqa: E402
from scripts.fixture_llm import FixtureLLMClient  # noqa: E402

FIXTURE_DIR = ROOT / "examples" / "demo_run"
TITLE = "FastAPI vs Django: Choosing the Right Python Framework for Modern Backend Development"
TOPIC = "Is FastAPI better than Django for building modern APIs?"


def load_json(name: str) -> Any:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def load_text(name: str) -> str:
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


class CachedResearchService:
    """Replays the real retrieved-source snapshot instead of hitting the network."""

    def __init__(self, snapshot_path: Path):
        self.snapshot_path = snapshot_path

    async def collect(self, topic: str, queries: list[str], progress: Any = None) -> tuple[list[FetchedSource], list[str]]:
        data = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        if progress:
            await progress(
                "Demo mode: loading cached real research snapshot (live keyless collection)…",
                {"cached_snapshot": True},
            )
        fetched: list[FetchedSource] = []
        for order, s in enumerate(data["sources"], start=1):
            fetched.append(
                FetchedSource(
                    title=s["title"],
                    url=s["url"],
                    canonical_url=canonicalize_url(s["url"]),
                    domain=s["domain"],
                    publication_date=s.get("publication_date"),
                    description=s.get("description", ""),
                    source_type=s.get("source_type", "other"),
                    credibility_score=int(s.get("credibility_score", 50)),
                    credibility_level=s.get("credibility_level", "low"),
                    relevance_score=float(s.get("relevance_score", 0.0)),
                    retrieved_at=datetime.fromisoformat(str(s.get("retrieved_at")).replace("Z", "+00:00")),
                    excerpt=s.get("excerpt", ""),
                    provider="cached_live_snapshot",
                    query=queries[0] if queries else topic,
                    ref=int(s.get("ref", order)),
                    findings=[],
                )
            )
        diagnostics = list(data.get("diagnostics", [])) + [
            "Demo run: retrieval replayed from examples/demo_run/demo_sources.json (real pages fetched during live collection; no network calls made while seeding)."
        ]
        if progress:
            await progress(
                f"Demo mode: loaded {len(fetched)} cached real sources and {sum(len(s.excerpt) for s in fetched):,} characters of page text.",
                {"sources": len(fetched), "cached_snapshot": True},
            )
        return fetched, diagnostics


def build_responses() -> dict[str, list[Any]]:
    editorial = load_json("editorial.json")
    editorial_response = {**editorial, "edited_markdown": load_text("edited_draft.md")}
    return {
        "research_plan": [load_json("research_plan.json")],
        "extract_findings": [load_json("extraction.json")],
        "critical_analysis": [load_json("critical_analysis.json")],
        "outline": [load_json("outline.json")],
        "write_article": [
            {"title": TITLE, "markdown": load_text("initial_draft.md")},
            {"title": TITLE, "markdown": load_text("revised_draft.md")},
        ],
        "fact_check": [load_json("fact_check_1_rejected.json"), load_json("fact_check_2_approved.json")],
        "edit_article": [editorial_response],
        "seo_metadata": [load_json("seo.json")],
    }


async def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    llm = FixtureLLMClient(build_responses())
    research = ResearcherAgent(llm, settings, CachedResearchService(FIXTURE_DIR / "demo_sources.json"))
    runtime = await create_runtime(
        settings,
        llm=llm,
        research_agent=research,
        require_llm_key=False,
        reconcile=False,
    )
    try:
        # Remove any previous demo runs so re-seeding stays deterministic (live runs are untouched).
        db = runtime.session_factory()
        try:
            old_demo_runs = list(db.execute(select(ResearchRun).where(ResearchRun.is_demo.is_(True))).scalars().all())
            for old in old_demo_runs:
                db.delete(old)
            db.commit()
        finally:
            db.close()
        if old_demo_runs:
            print(f"Removed {len(old_demo_runs)} previous demo run(s).")

        run_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        db = runtime.session_factory()
        try:
            db.add(
                ResearchRun(
                    id=run_id,
                    topic=TOPIC,
                    normalized_topic=" ".join(TOPIC.lower().split()),
                    target_audience="Software developers",
                    target_word_count=1500,
                    writing_style="Professional and analytical",
                    status="queued",
                    current_stage="queued",
                    approval_status="pending",
                    revision_count=0,
                    human_revision_count=0,
                    max_revisions=settings.max_revisions,
                    max_human_revisions=settings.max_human_revisions,
                    execution_mode="fixture_demo",
                    is_demo=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.commit()
        finally:
            db.close()

        print(f"Running the real LangGraph pipeline with fixture LLM responses (run_id={run_id})…")
        result = await runtime.pipeline.start_run(run_id, wait=True)
        if not result or not result.get("__interrupt__"):
            run = runtime.journal.get_run(run_id)
            raise RuntimeError(f"Demo pipeline did not reach the human-approval gate (status={run.status if run else '?'}, error={run.error_message if run else '?'})")
        run = runtime.journal.get_run(run_id)
        assert run is not None and run.status == "awaiting_approval"

        # ---- Persist example artifacts -------------------------------------------------
        final_artifact = runtime.journal.get_artifact(run_id, "final_article")
        assert final_artifact is not None
        final_payload = final_artifact["payload"]
        article_md = f"# {final_payload['title']}\n\n{final_payload['markdown'].rstrip()}\n"
        (ROOT / "examples" / "fastapi_vs_django.md").write_text(article_md, encoding="utf-8")

        trace_src = settings.resolved_traces_dir / "runs" / f"{run_id}.jsonl"
        trace_dst = ROOT / "traces" / "example_run.jsonl"
        trace_dst.parent.mkdir(parents=True, exist_ok=True)
        trace_dst.write_text(trace_src.read_text(encoding="utf-8"), encoding="utf-8")
        spans = read_local_trace(trace_dst)

        corpus = result["research_corpus"]
        drafts = runtime.journal.list_drafts(run_id)
        fc_records = runtime.journal.list_fact_checks(run_id)
        editorial_artifact = runtime.journal.get_artifact(run_id, "editorial_result")
        seo_artifact = runtime.journal.get_artifact(run_id, "seo_metadata")

        events = runtime.events.fetch_backlog(run_id)
        bundle = {
            "meta": {
                "run_id": run_id,
                "topic": TOPIC,
                "article_title": final_payload["title"],
                "status": run.status,
                "approval_status": run.approval_status,
                "execution_mode": "fixture_demo",
                "is_demo": True,
                "notice": (
                    "DEMONSTRATION DATA. The real LangGraph pipeline executed end-to-end, but all LLM outputs "
                    "(research plan, extraction, critical analysis, outline, drafts, fact-check reports, editorial "
                    "output and SEO metadata) are authored fixture responses replayed by FixtureLLMClient. "
                    "No DeepSeek API call was made. Sources are real pages from a live keyless collection snapshot."
                ),
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "model": "fixture-demo (scripted, not DeepSeek)",
                "revisions_used": run.revision_count,
                "max_revisions": run.max_revisions,
                "human_revision_count": run.human_revision_count,
                "word_count": final_payload["word_count"],
                "references_inline": sorted(set(extract_citation_numbers(final_payload["markdown"]))),
                "trace_file": "traces/example_run.jsonl",
                "trace_spans": len(spans),
                "llm_calls": [{"purpose": c["purpose"], "index": c["index"]} for c in llm.calls],
            },
            "research_question": TOPIC,
            "research_questions": corpus["research_questions"],
            "search_queries": corpus["search_queries"],
            "research_diagnostics": corpus["research_diagnostics"],
            "sources": corpus["sources"],
            "key_facts": corpus["key_facts"],
            "supporting_evidence": corpus["supporting_evidence"],
            "contradictory_findings": corpus["contradictory_findings"],
            "research_limitations": corpus["limitations"],
            "critical_analysis": result["critical_analysis"],
            "outline": result["outline"],
            "initial_draft": {"version": drafts[0].version, "title": drafts[0].title, "word_count": drafts[0].word_count, "markdown": drafts[0].markdown},
            "revised_draft": {"version": drafts[1].version, "title": drafts[1].title, "word_count": drafts[1].word_count, "markdown": drafts[1].markdown},
            "fact_check_rejected": fc_records[0].payload,
            "fact_check_approved": fc_records[1].payload,
            "editorial_result": editorial_artifact["payload"] if editorial_artifact else None,
            "seo_metadata": seo_artifact["payload"] if seo_artifact else None,
            "final_article": {
                "title": final_payload["title"],
                "word_count": final_payload["word_count"],
                "draft_version": final_payload["draft_version"],
                "markdown": final_payload["markdown"],
            },
            "events_summary": [{"id": e["id"], "type": e["type"], "agent": e["agent"], "message": e["message"]} for e in events],
        }
        (FIXTURE_DIR / "run_bundle.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
        meta = {
            "run_id": run_id,
            "topic": TOPIC,
            "article_title": final_payload["title"],
            "status": run.status,
            "is_demo": True,
            "execution_mode": "fixture_demo",
            "notice": "Fixture-backed demonstration run — not a live DeepSeek execution. See run_bundle.json.",
            "word_count": final_payload["word_count"],
            "revision_count": run.revision_count,
            "fact_check_status": run.fact_check_status,
            "fact_check_approved": run.fact_check_approved,
            "source_count": len(corpus["sources"]),
            "trace_file": "traces/example_run.jsonl",
            "trace_spans": len(spans),
            "example_article": "examples/fastapi_vs_django.md",
            "seeded_at": datetime.now(timezone.utc).isoformat(),
        }
        (FIXTURE_DIR / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        print("\nDemo run seeded successfully (labelled fixture_demo; awaiting human approval).")
        print(f"  run_id:         {run_id}")
        print(f"  status:         {run.status} / approval={run.approval_status}")
        print(f"  article:        {final_payload['title']} ({final_payload['word_count']} words)")
        print(f"  sources:        {len(corpus['sources'])} real retrieved pages")
        print(f"  revisions:      {run.revision_count}/{run.max_revisions} automatic")
        print(f"  fact-check:     {run.fact_check_status} (approved={run.fact_check_approved})")
        print(f"  example md:     examples/fastapi_vs_django.md")
        print(f"  trace:          traces/example_run.jsonl ({len(spans)} spans)")
        print(f"  bundle:         examples/demo_run/run_bundle.json")
        print(f"  LLM fixture calls: {[(c['purpose'], c['index']) for c in llm.calls]}")
    finally:
        await close_runtime(runtime)


if __name__ == "__main__":
    asyncio.run(main())
