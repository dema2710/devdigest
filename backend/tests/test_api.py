"""REST API endpoint tests (mocked LLM + fake research, real FastAPI app + SQLite)."""
from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from app.main import create_app
from app.runtime import close_runtime
from tests.fakes import (
    DEFAULT_TOPIC,
    ScriptedLLM,
    build_test_runtime,
    insert_run,
    standard_responses,
)

TOPIC_PAYLOAD = {
    "topic": DEFAULT_TOPIC,
    "target_audience": "Software developers",
    "target_word_count": 1500,
    "writing_style": "Professional and analytical",
}


async def _client(tmp_path, **kwargs):
    rt = await build_test_runtime(tmp_path, **kwargs)
    app = create_app(runtime=rt)
    transport = httpx.ASGITransport(app=app)
    client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    return rt, client


async def _wait_status(client: httpx.AsyncClient, run_id: str, predicate, *, timeout: float = 8.0) -> dict:
    start = time.monotonic()
    last = None
    while time.monotonic() - start < timeout:
        resp = await client.get(f"/api/research/{run_id}/status")
        assert resp.status_code == 200
        last = resp.json()
        if predicate(last):
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(f"Status predicate not met before timeout; last={last}")


def _parse_sse(text: str) -> list[dict]:
    events: list[dict] = []
    for block in text.strip().split("\n\n"):
        data_lines = [line[5:].strip() for line in block.splitlines() if line.startswith("data:")]
        if data_lines:
            events.append(json.loads("\n".join(data_lines)))
    return events


async def _create_and_wait(tmp_path, **kwargs):
    rt, client = await _client(tmp_path, **kwargs)
    resp = await client.post("/api/research", json=TOPIC_PAYLOAD)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    run_id = data["run_id"]
    await _wait_status(client, run_id, lambda s: s["status"] == "awaiting_approval")
    return rt, client, run_id


async def test_health_and_missing_llm_key_returns_clear_503(tmp_path):
    rt, client = await _client(tmp_path, settings_overrides={"deepseek_api_key": ""})
    health = (await client.get("/api/health")).json()
    assert health["status"] == "ok" and health["llm_configured"] is False
    assert health["tracing_mode"] == "local" and health["max_revisions"] == 3
    resp = await client.post("/api/research", json=TOPIC_PAYLOAD)
    assert resp.status_code == 503
    assert "DEEPSEEK_API_KEY" in resp.json()["detail"]
    # Even without a key, existing runs/demo data remain readable
    seeded = insert_run(rt, topic="Demo seeded run", is_demo=True, execution_mode="fixture_demo", status="awaiting_approval")
    listing = (await client.get("/api/research")).json()
    assert listing["total"] == 1 and listing["runs"][0]["run_id"] == seeded
    assert listing["runs"][0]["is_demo"] is True
    await client.aclose()
    await close_runtime(rt)


async def test_input_validation_and_404s(tmp_path):
    rt, client = await _client(tmp_path)
    bad_topic = await client.post("/api/research", json={**TOPIC_PAYLOAD, "topic": "short"})
    assert bad_topic.status_code == 422
    bad_words = await client.post("/api/research", json={**TOPIC_PAYLOAD, "target_word_count": 50})
    assert bad_words.status_code == 422
    for path in [
        "/api/research/does-not-exist",
        "/api/research/does-not-exist/status",
        "/api/research/does-not-exist/sources",
        "/api/research/does-not-exist/article",
        "/api/research/does-not-exist/fact-check",
        "/api/research/does-not-exist/seo",
        "/api/research/does-not-exist/export",
        "/api/research/does-not-exist/events?follow=false",
    ]:
        r = await client.get(path)
        assert r.status_code == 404, path
    assert (await client.post("/api/research/does-not-exist/approve")).status_code == 404
    assert (await client.post("/api/research/does-not-exist/request-changes", json={"feedback": "Please revise this."})).status_code == 404
    await client.aclose()
    await close_runtime(rt)


async def test_full_api_flow_creation_progress_sources_article_factcheck_seo_export_sse(tmp_path):
    rt, client, run_id = await _create_and_wait(tmp_path)

    # Duplicate active-topic submission is rejected with the existing run id
    dup = await client.post("/api/research", json={**TOPIC_PAYLOAD, "topic": "  " + DEFAULT_TOPIC.upper() + "  "})
    assert dup.status_code == 409
    assert dup.headers.get("x-existing-run-id") == run_id
    assert run_id in dup.json()["detail"]

    listing = (await client.get("/api/research")).json()
    assert listing["total"] == 1
    summary = listing["runs"][0]
    assert summary["run_id"] == run_id and summary["status"] == "awaiting_approval"
    assert summary["is_awaiting_approval"] is True and summary["progress_percent"] == 97
    assert summary["source_count"] == 4 and summary["fact_check_status"] == "verified"
    assert summary["execution_mode"] == "live" and summary["is_demo"] is False

    detail = (await client.get(f"/api/research/{run_id}")).json()
    assert detail["run_id"] == run_id and len(detail["agents"]) == 8
    agents = {a["name"]: a for a in detail["agents"]}
    assert agents["researcher"]["status"] == "completed" and agents["researcher"]["attempts"] == 1
    assert agents["researcher"]["duration_ms"] is not None and agents["researcher"]["summary"]
    assert agents["writer"]["attempts"] == 2 and agents["writer"]["status"] == "completed"
    assert agents["fact_checker"]["attempts"] == 2 and agents["fact_checker"]["status"] == "completed"
    assert agents["human_approval"]["status"] == "awaiting_approval"
    assert detail["revision_count"] == 1 and detail["pending_approval"]["fact_check_approved"] is True
    assert detail["pending_approval"]["title"].startswith("FastAPI vs Django")
    assert detail["pending_approval"]["unresolved_issues"] == []
    assert detail["progress_percent"] == 97

    status = (await client.get(f"/api/research/{run_id}/status")).json()
    assert status["status"] == "awaiting_approval" and status["is_awaiting_approval"] is True
    assert status["fact_check_approved"] is True and status["fact_check_status"] == "verified"

    sources = (await client.get(f"/api/research/{run_id}/sources")).json()
    assert sources["total"] == 4 and [s["ref"] for s in sources["sources"]] == [1, 2, 3, 4]
    assert sources["sources"][0]["url"] == "https://fastapi.tiangolo.com/"
    assert sources["sources"][0]["source_type"] == "official_docs" and sources["sources"][0]["credibility_level"] == "high"
    assert all(s["url"].startswith("https://") for s in sources["sources"])
    assert all(s["findings"] for s in sources["sources"])
    assert sum(len(s["findings"]) for s in sources["sources"]) == 7
    assert len(sources["research_questions"]) == 3
    assert sources["contradictory_findings"] and sources["limitations"]
    assert sources["search_queries"] and sources["research_diagnostics"]

    article = (await client.get(f"/api/research/{run_id}/article")).json()
    assert article["title"].startswith("FastAPI vs Django")
    assert "## References" in article["markdown"] and "https://fastapi.tiangolo.com/" in article["markdown"]
    assert article["approval_status"] == "pending" and article["run_status"] == "awaiting_approval"
    assert article["can_edit"] is True and article["is_human_edited"] is False
    assert article["word_count"] > 100 and article["draft_version"] == 2
    assert article["seo"]["slug"] == "fastapi-vs-django-python-backend-framework"
    assert article["fact_check_summary"]["approved"] is True
    assert article["fact_check_summary"]["verified"] == 6
    assert article["fact_check_summary"]["checked_draft_matches_article"] is True
    assert [r["ref"] for r in article["references"]] == [1, 2, 3, 4]
    assert set(article["citations_used"]) == {1, 2, 3, 4}
    assert article["source_count"] == 4 and article["target_word_count"] == 1500

    fc = (await client.get(f"/api/research/{run_id}/fact-check")).json()
    assert len(fc["history"]) == 2 and fc["latest"]["approved"] is True
    first, last = fc["history"]
    assert first["approved"] is False and first["draft_version"] == 1
    assert first["unsupported"] == 1 and first["contradicted"] == 1
    first_incorrect = [i for i in first["citation_issues"] if i["issue_type"] == "incorrect_citation"]
    assert len(first_incorrect) == 1
    assert any(i["issue_type"] == "claim_coverage_gap" for i in first["citation_issues"])
    assert first["claim_coverage"] < 0.5
    assert last["approved"] is True and last["overall_status"] == "verified" and last["verified"] == 6
    assert [(r["version"], r["revision_reason"]) for r in fc["revision_history"]] == [(1, "initial"), (2, "fact_check")]
    assert fc["total_revisions"] == 1 and fc["max_revisions"] == 3
    assert fc["approvals"] == []

    seo = (await client.get(f"/api/research/{run_id}/seo")).json()
    assert seo["run_id"] == run_id
    assert seo["slug"] == "fastapi-vs-django-python-backend-framework"
    assert seo["seo_title"] and seo["meta_description"] and seo["primary_keyword"]
    assert seo["tags"] and seo["secondary_keywords"] and seo["excerpt"]

    export = await client.get(f"/api/research/{run_id}/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/markdown")
    assert "attachment" in export.headers["content-disposition"]
    assert export.headers["content-disposition"].endswith('.md"')
    exported = export.text
    assert exported.startswith("# FastAPI vs Django")
    assert "## References" in exported and "https://news.ycombinator.com/item?id=123456" in exported

    # SSE backlog (finite mode) comes from persisted real events
    sse = await client.get(f"/api/research/{run_id}/events?follow=false")
    assert sse.status_code == 200
    assert sse.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(sse.text)
    types = [e["type"] for e in events]
    assert types[0] == "run_started" and types[-1] == "run_awaiting_approval"
    for required in ("agent_started", "agent_progress", "agent_completed", "revision_requested", "fact_check_completed", "approval_required"):
        assert required in types, required
    assert [e["id"] for e in events] == sorted(e["id"] for e in events)
    midpoint = events[len(events) // 2]["id"]
    sse_after = _parse_sse((await client.get(f"/api/research/{run_id}/events?follow=false&after_id={midpoint}")).text)
    assert all(e["id"] > midpoint for e in sse_after) and len(sse_after) < len(events)
    # Last-Event-ID header works too
    sse_header = _parse_sse((await client.get(f"/api/research/{run_id}/events?follow=false", headers={"Last-Event-ID": str(midpoint)})).text)
    assert [e["id"] for e in sse_header] == [e["id"] for e in sse_after]

    await client.aclose()
    await close_runtime(rt)


async def test_edit_article_approve_lock_and_events(tmp_path):
    rt, client, run_id = await _create_and_wait(tmp_path)
    article = (await client.get(f"/api/research/{run_id}/article")).json()
    edited_md = article["markdown"].replace(
        "## Conclusion",
        "## Editor's Note\n\nThis section was added by the human reviewer before approval [1].\n\n## Conclusion",
    )
    put = await client.put(
        f"/api/research/{run_id}/article",
        json={"title": "FastAPI vs Django: A Practical Decision Guide", "markdown": edited_md},
    )
    assert put.status_code == 200, put.text
    updated = put.json()
    assert updated["title"] == "FastAPI vs Django: A Practical Decision Guide"
    assert updated["is_human_edited"] is True
    assert "Editor's Note" in updated["markdown"]
    assert updated["fact_check_summary"]["checked_draft_matches_article"] is False
    assert updated["can_edit"] is True
    assert updated["approval_status"] == "pending"
    assert updated["word_count"] > article["word_count"]
    assert (await client.get(f"/api/research/{run_id}")).json()["article_title"] == "FastAPI vs Django: A Practical Decision Guide"

    too_short = await client.put(f"/api/research/{run_id}/article", json={"markdown": "tiny"})
    assert too_short.status_code == 422

    # Human-edited article (fact-check report is stale) requires explicit acknowledgement.
    needs_ack = await client.post(f"/api/research/{run_id}/approve")
    assert needs_ack.status_code == 409
    ack_detail = needs_ack.json()["detail"]
    assert "edited manually" in ack_detail and "acknowledge_unverified" in ack_detail
    assert (await client.get(f"/api/research/{run_id}/status")).json()["status"] == "awaiting_approval"

    approve = await client.post(f"/api/research/{run_id}/approve", json={"acknowledge_unverified": True})
    assert approve.status_code == 200, approve.text
    body = approve.json()
    assert body["status"] == "approved" and body["approval_status"] == "approved" and body["approved_at"]

    final_status = (await client.get(f"/api/research/{run_id}/status")).json()
    assert final_status["status"] == "approved" and final_status["approval_status"] == "approved"
    assert final_status["is_awaiting_approval"] is False
    human = next(a for a in final_status["agents"] if a["name"] == "human_approval")
    assert human["status"] == "completed" and human["details"]["decision"] == "approve"
    summary = (await client.get("/api/research")).json()["runs"][0]
    assert summary["status"] == "approved" and summary["progress_percent"] == 100

    final_article = (await client.get(f"/api/research/{run_id}/article")).json()
    assert final_article["run_status"] == "approved" and final_article["can_edit"] is False
    assert final_article["is_human_edited"] is True
    assert "Editor's Note" in final_article["markdown"]

    # Approved articles are locked and cannot be approved twice or sent back
    locked = await client.put(f"/api/research/{run_id}/article", json={"markdown": edited_md + "\nMore text."})
    assert locked.status_code == 409 and "locked" in locked.json()["detail"].lower()
    again = await client.post(f"/api/research/{run_id}/approve")
    assert again.status_code == 409
    changes = await client.post(f"/api/research/{run_id}/request-changes", json={"feedback": "Please change the intro."})
    assert changes.status_code == 409

    fc = (await client.get(f"/api/research/{run_id}/fact-check")).json()
    assert [(a["decision"], a["feedback"]) for a in fc["approvals"]] == [("approved", "")]

    events = _parse_sse((await client.get(f"/api/research/{run_id}/events?follow=false")).text)
    types = [e["type"] for e in events]
    assert "article_edited" in types and "run_resumed" in types and "approval_recorded" in types
    assert types[-1] == "run_completed" and types.count("run_completed") == 1
    await client.aclose()
    await close_runtime(rt)


async def test_request_changes_api_revision_cycle_and_limits(tmp_path):
    rt, client, run_id = await _create_and_wait(tmp_path, responses=standard_responses(writer_extra=1))

    invalid = await client.post(f"/api/research/{run_id}/request-changes", json={"feedback": "no"})
    assert invalid.status_code == 422

    resp = await client.post(
        f"/api/research/{run_id}/request-changes",
        json={"feedback": "Please add a short paragraph about team familiarity and maintenance costs."},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "running" and body["approval_status"] == "changes_requested"
    assert body["human_revision_count"] == 1

    status = await _wait_status(client, run_id, lambda s: s["status"] == "awaiting_approval" and s["human_revision_count"] == 1)
    assert status["revision_count"] == 0 and status["progress_percent"] == 97
    fc = (await client.get(f"/api/research/{run_id}/fact-check")).json()
    start = time.monotonic()
    while len(fc["history"]) < 3 and time.monotonic() - start < 5:
        await asyncio.sleep(0.02)
        fc = (await client.get(f"/api/research/{run_id}/fact-check")).json()
    assert len(fc["history"]) == 3 and fc["latest"]["draft_version"] == 3
    assert [(r["version"], r["revision_reason"]) for r in fc["revision_history"]] == [
        (1, "initial"),
        (2, "fact_check"),
        (3, "human_feedback"),
    ]
    assert any(a["decision"] == "changes_requested" and "team familiarity" in a["feedback"] for a in fc["approvals"])
    drafts = rt.journal.list_drafts(run_id)
    assert [d.revision_reason for d in drafts] == ["initial", "fact_check", "human_feedback"]
    assert "A Note on Scope" in drafts[2].markdown
    article = (await client.get(f"/api/research/{run_id}/article")).json()
    assert article["draft_version"] == 3 and article["approval_status"] == "pending"

    events = _parse_sse((await client.get(f"/api/research/{run_id}/events?follow=false")).text)
    assert sum(1 for e in events if e["type"] == "approval_required") == 2
    assert any(e["type"] == "revision_requested" and e["data"].get("from") == "human_approval" for e in events)

    approve = await client.post(f"/api/research/{run_id}/approve")
    assert approve.status_code == 200 and approve.json()["status"] == "approved"
    fc_final = (await client.get(f"/api/research/{run_id}/fact-check")).json()
    assert [a["decision"] for a in fc_final["approvals"]] == ["changes_requested", "approved"]

    # Max human revision rounds are enforced by the API
    run = rt.journal.get_run(run_id)
    run.status = "awaiting_approval"
    run.max_human_revisions = 1
    run.human_revision_count = 1
    db = rt.session_factory()
    try:
        db.merge(run)
        db.commit()
    finally:
        db.close()
    limited = await client.post(f"/api/research/{run_id}/request-changes", json={"feedback": "One more revision please."})
    assert limited.status_code == 409
    assert "Maximum human revision rounds" in limited.json()["detail"]
    await client.aclose()
    await close_runtime(rt)


async def test_not_ready_run_endpoints_return_honest_errors(tmp_path):
    rt, client = await _client(tmp_path)
    run_id = insert_run(rt, status="running", current_stage="writer")
    sources = (await client.get(f"/api/research/{run_id}/sources")).json()
    assert sources["total"] == 0 and sources["sources"] == []
    article = await client.get(f"/api/research/{run_id}/article")
    assert article.status_code == 404 and "not been generated" in article.json()["detail"]
    assert (await client.get(f"/api/research/{run_id}/seo")).status_code == 404
    assert (await client.get(f"/api/research/{run_id}/export")).status_code == 404
    fc = (await client.get(f"/api/research/{run_id}/fact-check")).json()
    assert fc["latest"] is None and fc["history"] == []
    edit = await client.put(f"/api/research/{run_id}/article", json={"markdown": "x" * 200})
    assert edit.status_code == 409
    approve = await client.post(f"/api/research/{run_id}/approve")
    assert approve.status_code == 409
    changes = await client.post(f"/api/research/{run_id}/request-changes", json={"feedback": "Change something."})
    assert changes.status_code == 409
    sse = await client.get(f"/api/research/{run_id}/events?follow=false")
    assert sse.status_code == 200 and _parse_sse(sse.text) == []
    await client.aclose()
    await close_runtime(rt)


async def test_sse_follow_streams_live_events_and_closes_on_terminal(tmp_path):
    from app.api.routes import stream_events

    rt, client = await _client(tmp_path)
    run_id = insert_run(rt)

    class FakeRequest:
        async def is_disconnected(self) -> bool:
            return False

    db = rt.session_factory()
    response = await stream_events(
        run_id, FakeRequest(), follow=True, after_id=0, last_event_id=None, runtime=rt, db=db
    )
    assert response.media_type == "text/event-stream"
    received: list[str] = []

    async def consume() -> None:
        async for chunk in response.body_iterator:
            received.append(chunk if isinstance(chunk, str) else chunk.decode())

    async def produce() -> None:
        await asyncio.sleep(0.05)
        await rt.events.publish(run_id, "agent_started", agent="researcher", message="Researcher started.")
        await asyncio.sleep(0.05)
        await rt.events.publish(run_id, "run_completed", message="Article approved and finalized.")

    await asyncio.wait_for(asyncio.gather(consume(), produce()), timeout=5)
    events = _parse_sse("".join(received))
    assert [e["type"] for e in events] == ["agent_started", "run_completed"]
    assert events[0]["agent"] == "researcher"
    assert events[1]["message"] == "Article approved and finalized."
    await client.aclose()
    await close_runtime(rt)


async def test_sse_follow_true_replays_terminal_backlog_and_closes(tmp_path):
    rt, client = await _client(tmp_path)
    run_id = insert_run(rt)
    await rt.events.publish(run_id, "run_started", message="Research pipeline started.")
    await rt.events.publish(run_id, "run_completed", message="Article approved and finalized.")
    resp = await client.get(f"/api/research/{run_id}/events?follow=true")
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    assert [e["type"] for e in events] == ["run_started", "run_completed"]
    await client.aclose()
    await close_runtime(rt)


async def test_article_references_only_include_cited_sources(tmp_path):
    from datetime import datetime, timezone

    rt, client = await _client(tmp_path)
    run_id = insert_run(rt, status="awaiting_approval", current_stage="human_approval")
    rt.journal.save_sources(
        run_id,
        [
            {
                "ref": 1,
                "title": "Cited Docs",
                "url": "https://example.org/cited",
                "domain": "example.org",
                "source_type": "official_docs",
            },
            {
                "ref": 2,
                "title": "Uncited Irrelevant Source",
                "url": "https://realpython.com/courses/using-python-for-data-analysis/",
                "domain": "realpython.com",
                "source_type": "tech_publication",
            },
        ],
    )
    rt.journal.save_artifact(
        run_id,
        "final_article",
        {
            "title": "Test article",
            "markdown": "## Body\n\nA factual sentence [1].\n\n## References\n\n1. [Cited Docs](<https://example.org/cited>)\n",
            "word_count": 5,
            "draft_version": 1,
            "human_edited": False,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        replace=True,
    )
    resp = await client.get(f"/api/research/{run_id}/article")
    assert resp.status_code == 200
    data = resp.json()
    assert [r["ref"] for r in data["references"]] == [1]
    assert data["source_count"] == 2
    assert data["citations_used"] == [1]
    await client.aclose()
    await close_runtime(rt)
