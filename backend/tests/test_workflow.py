"""Integration tests for the LangGraph workflow: revision loop, max attempts, approval gate, errors, persistence."""
from __future__ import annotations

import json

import pytest
from langgraph.graph import END
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agents.researcher import ResearcherAgent
from app.graph.workflow import route_after_fact_check, route_after_human_approval
from app.llm.client import LLMRequestError
from app.runtime import close_runtime, create_runtime
from app.services.research.service import ResearchService
from app.services.research.types import ResearchUnavailableError
from app.services.tracing import read_local_trace
from tests.fakes import (
    DEFAULT_TOPIC,
    FakeFetcher,
    FakeSearchProvider,
    ScriptedLLM,
    build_test_runtime,
    fact_check_rejected_payload,
    fake_provider_factory,
    insert_run,
    make_settings,
    standard_responses,
    wait_until,
    writer_initial_payload,
)

REQUIRED_STATE_KEYS = {
    "run_id",
    "user_topic",
    "target_audience",
    "target_word_count",
    "writing_style",
    "research_corpus",
    "research_questions",
    "critical_analysis",
    "outline",
    "current_draft",
    "previous_drafts",
    "fact_check_report",
    "revision_count",
    "editor_notes",
    "edited_article",
    "seo_metadata",
    "final_article",
    "approval_status",
    "pipeline_status",
    "execution_metadata",
}


async def _run_to_gate(tmp_path, *, responses=None, **kwargs):
    rt = await build_test_runtime(tmp_path, responses=responses, **kwargs)
    run_id = insert_run(rt)
    result = await rt.pipeline.start_run(run_id, wait=True)
    return rt, run_id, result


def test_conditional_routing_rules():
    assert route_after_fact_check({"fact_check_report": {"approved": True}, "revision_count": 0, "max_revisions": 3}) == "editor"
    assert route_after_fact_check({"fact_check_report": {"approved": False}, "revision_count": 0, "max_revisions": 3}) == "writer"
    assert route_after_fact_check({"fact_check_report": {"approved": False}, "revision_count": 2, "max_revisions": 3}) == "writer"
    # At the maximum, the rejected draft goes to the Editor but stays unverified.
    assert route_after_fact_check({"fact_check_report": {"approved": False}, "revision_count": 3, "max_revisions": 3}) == "editor"

    assert route_after_human_approval({"approval_status": "approved"}) == END
    assert route_after_human_approval({"approval_status": "changes_requested", "human_revision_count": 1, "max_human_revisions": 3}) == "writer"
    assert route_after_human_approval({"approval_status": "changes_requested", "human_revision_count": 4, "max_human_revisions": 3}) == END
    assert route_after_human_approval({"approval_status": "pending"}) == END


async def test_full_pipeline_runs_all_agents_with_real_revision_loop(tmp_path):
    rt, run_id, result = await _run_to_gate(tmp_path)
    assert result is not None and result.get("__interrupt__")
    assert REQUIRED_STATE_KEYS <= set(result.keys())

    # Shared state was updated by each agent and preserved across the graph
    assert result["run_id"] == run_id and result["user_topic"] == DEFAULT_TOPIC
    assert len(result["research_corpus"]["sources"]) == 4
    assert result["research_questions"]
    assert result["critical_analysis"]["positions"]
    assert len(result["outline"]["sections"]) == 4
    assert result["draft_version"] == 2
    assert result["current_draft"]["version"] == 2
    assert len(result["previous_drafts"]) == 1 and result["previous_drafts"][0]["version"] == 1
    assert result["revision_count"] == 1
    assert result["human_revision_count"] == 0
    assert len(result["fact_check_history"]) == 2
    assert result["fact_check_report"]["approved"] is True
    assert result["fact_check_report"]["draft_version"] == 2
    assert result["editor_notes"]
    assert result["edited_article"]["citations_preserved"] is True
    assert result["seo_metadata"]["slug"] == "fastapi-vs-django-python-backend-framework"
    assert "## References" in result["final_article"]["markdown"]
    assert result["final_article"]["human_edited"] is False
    assert result["approval_status"] == "pending"
    assert result["pipeline_status"] == "running"
    assert result["execution_metadata"]["execution_mode"] == "live"

    run = rt.journal.get_run(run_id)
    assert run.status == "awaiting_approval"
    assert run.current_stage == "human_approval"
    assert run.revision_count == 1
    assert run.fact_check_status == "verified" and run.fact_check_approved is True
    assert run.approved_at is None
    assert run.article_title.startswith("FastAPI vs Django")
    assert run.final_word_count > 100
    assert run.seo_slug == "fastapi-vs-django-python-backend-framework"

    snap = rt.journal.status_snapshot(run_id)
    by_agent: dict[str, list] = {}
    for ex in snap["executions"]:
        by_agent.setdefault(ex.agent, []).append(ex)
    assert [(e.attempt, e.status) for e in by_agent["researcher"]] == [(1, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["critical_analysis"]] == [(1, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["outliner"]] == [(1, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["writer"]] == [(1, "completed"), (2, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["fact_checker"]] == [(1, "needs_revision"), (2, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["editor"]] == [(1, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["seo_agent"]] == [(1, "completed")]
    assert [(e.attempt, e.status) for e in by_agent["human_approval"]] == [(1, "awaiting_approval")]
    assert len(by_agent["writer"][0].summary) > 0 and by_agent["writer"][0].duration_ms is not None
    # Conditional transitions are explicit in execution details, events and trace outputs
    assert by_agent["fact_checker"][0].details["next_route"] == "writer"
    assert by_agent["fact_checker"][0].details["transition_reason"] == "revision_requested"
    assert by_agent["fact_checker"][1].details["next_route"] == "editor"
    assert by_agent["fact_checker"][1].details["transition_reason"] == "approved"

    # Event stream reflects real backend execution, including the revision loop
    events = rt.events.fetch_backlog(run_id)
    types = [e["type"] for e in events]
    assert types[0] == "run_started"
    assert types[-1] == "run_awaiting_approval"
    assert "run_completed" not in types
    rev_events = [e for e in events if e["type"] == "revision_requested"]
    assert len(rev_events) == 1
    assert rev_events[0]["data"]["from"] == "fact_checker" and rev_events[0]["data"]["to"] == "writer"
    assert rev_events[0]["data"]["attempt"] == 1 and rev_events[0]["data"]["revision_count"] == 0
    writer_starts = [e for e in events if e["type"] == "agent_started" and e["agent"] == "writer"]
    assert [e["data"]["attempt"] for e in writer_starts] == [1, 2]
    fc_completed = [e for e in events if e["type"] == "agent_completed" and e["agent"] == "fact_checker"]
    assert [e["data"]["status"] for e in fc_completed] == ["needs_revision", "completed"]
    assert any(e["type"] == "fact_check_completed" and e["data"]["approved"] for e in events)
    assert any(e["type"] == "approval_required" for e in events)
    # Event IDs strictly increase
    ids = [e["id"] for e in events]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    # Revision request occurs before second writer start, which occurs before second fact-check
    idx_rev = next(i for i, e in enumerate(events) if e["type"] == "revision_requested")
    idx_w2 = next(i for i, e in enumerate(events) if e["type"] == "agent_started" and e["agent"] == "writer" and e["data"]["attempt"] == 2)
    idx_fc2 = next(i for i, e in enumerate(events) if e["type"] == "agent_started" and e["agent"] == "fact_checker" and e["data"]["attempt"] == 2)
    assert idx_rev < idx_w2 < idx_fc2

    # Persistence tables
    drafts = rt.journal.list_drafts(run_id)
    assert [d.version for d in drafts] == [1, 2]
    assert [d.revision_reason for d in drafts] == ["initial", "fact_check"]
    assert "ten times faster" in drafts[0].markdown and "ten times faster" not in drafts[1].markdown
    assert len(rt.journal.list_fact_checks(run_id)) == 2
    assert rt.journal.get_artifact(run_id, "research_corpus") is not None
    assert rt.journal.get_artifact(run_id, "critical_analysis") is not None
    assert rt.journal.get_artifact(run_id, "outline") is not None
    assert rt.journal.get_artifact(run_id, "seo_metadata") is not None
    final_art = rt.journal.get_artifact(run_id, "final_article")
    assert final_art is not None and "https://fastapi.tiangolo.com/" in final_art["payload"]["markdown"]

    # Local trace: real spans with nesting, durations, LLM calls and tool call
    trace_path = rt.settings.resolved_traces_dir / "runs" / f"{run_id}.jsonl"
    spans = read_local_trace(trace_path)
    names = [s["name"] for s in spans]
    assert names.count("agent:writer") == 2
    assert names.count("agent:fact_checker") == 2
    assert names.count("llm:fact_check") == 2
    assert names.count("llm:write_article") == 2
    assert "tool:web_research" in names
    assert all(s["status"] == "success" for s in spans)
    llm_span = next(s for s in spans if s["name"] == "llm:research_plan")
    assert llm_span["run_type"] == "llm" and llm_span["parent_id"] is not None
    assert llm_span["provider"] == "local" and llm_span["outputs"]["parsed"]["search_queries"]
    # The human approval node has not written a decision span yet
    assert "human_approval:decision" not in names

    # Every agent uses a dedicated system prompt
    purposes = ["research_plan", "extract_findings", "critical_analysis", "outline", "write_article", "fact_check", "edit_article", "seo_metadata"]
    llm = rt.extra["llm"]
    prompts = {p: llm.calls_for(p)[0]["system_prompt"] for p in purposes}
    assert len(set(prompts.values())) == len(purposes)
    await close_runtime(rt)


async def test_approval_resume_marks_run_approved_and_records_decision(tmp_path):
    rt, run_id, _ = await _run_to_gate(tmp_path)
    llm = rt.extra["llm"]
    calls_before = len(llm.calls)

    result = await rt.pipeline.resume_run(run_id, {"decision": "approve"}, wait=True)
    assert result is not None and not result.get("__interrupt__")
    assert result["approval_status"] == "approved" and result["pipeline_status"] == "approved"
    run = rt.journal.get_run(run_id)
    assert run.status == "approved" and run.approval_status == "approved" and run.current_stage == "completed"
    assert run.approved_at is not None
    assert len(llm.calls) == calls_before  # approval re-runs no LLM agents

    snap = rt.journal.status_snapshot(run_id)
    human = [e for e in snap["executions"] if e.agent == "human_approval"]
    assert len(human) == 1 and human[0].status == "completed"
    assert human[0].details["decision"] == "approve"
    approvals = rt.journal.list_approvals(run_id)
    assert [(a.decision, a.feedback) for a in approvals] == [("approved", "")]

    events = rt.events.fetch_backlog(run_id)
    tail = [e for e in events if e["type"] in ("run_resumed", "approval_recorded", "run_completed")]
    assert [e["type"] for e in tail] == ["run_resumed", "approval_recorded", "run_completed"]
    assert tail[-1]["data"]["status"] == "approved"
    assert sum(1 for e in events if e["type"] == "run_completed") == 1

    spans = read_local_trace(rt.settings.resolved_traces_dir / "runs" / f"{run_id}.jsonl")
    decision_span = next(s for s in spans if s["name"] == "human_approval:decision")
    assert decision_span["outputs"]["status"] == "approved"
    assert decision_span["outputs"]["next_route"] == "END"

    # Duplicate approval is rejected at the service layer and changes nothing
    again = await rt.pipeline.resume_run(run_id, {"decision": "approve"}, wait=True)
    assert again is None
    assert len(rt.journal.list_approvals(run_id)) == 1
    assert sum(1 for e in rt.events.fetch_backlog(run_id) if e["type"] == "run_completed") == 1
    await close_runtime(rt)


async def test_request_changes_loops_back_to_writer_then_returns_to_gate(tmp_path):
    rt, run_id, _ = await _run_to_gate(tmp_path, responses=standard_responses(writer_extra=1))
    feedback = "Please add a short note about team familiarity and maintenance costs."
    result = await rt.pipeline.resume_run(run_id, {"decision": "request_changes", "feedback": feedback}, wait=True)
    assert result is not None and result.get("__interrupt__")
    assert result["draft_version"] == 3
    assert result["human_revision_count"] == 1
    assert result["revision_count"] == 0
    assert result["current_draft"]["version"] == 3 and result["current_draft"]["revision_reason"] == "human_feedback"
    assert [d["version"] for d in result["previous_drafts"]] == [1, 2]
    assert len(result["fact_check_history"]) == 3
    assert result["fact_check_report"]["approved"] is True

    run = rt.journal.get_run(run_id)
    assert run.status == "awaiting_approval" and run.human_revision_count == 1 and run.revision_count == 0
    drafts = rt.journal.list_drafts(run_id)
    assert [d.revision_reason for d in drafts] == ["initial", "fact_check", "human_feedback"]
    assert "team familiarity" in drafts[2].feedback

    llm = rt.extra["llm"]
    writer_prompts = [c["user_prompt"] for c in llm.calls_for("write_article")]
    assert len(writer_prompts) == 3
    assert "HUMAN REVIEWER FEEDBACK" in writer_prompts[2] and "team familiarity" in writer_prompts[2]
    assert "A Note on Scope" in result["current_draft"]["markdown"]

    snap = rt.journal.status_snapshot(run_id)
    human = [e for e in snap["executions"] if e.agent == "human_approval"]
    assert [(e.attempt, e.status) for e in human] == [(1, "completed"), (2, "awaiting_approval")]
    assert human[0].details["decision"] == "request_changes" and "team familiarity" in human[0].details["feedback"]
    approvals = rt.journal.list_approvals(run_id)
    assert [a.decision for a in approvals] == ["changes_requested"]

    events = rt.events.fetch_backlog(run_id)
    recorded = [e for e in events if e["type"] == "approval_recorded"]
    assert recorded[-1]["data"]["decision"] == "changes_requested"
    assert sum(1 for e in events if e["type"] == "approval_required") == 2
    human_rev_events = [e for e in events if e["type"] == "revision_requested" and e["data"].get("from") == "human_approval"]
    assert len(human_rev_events) == 1 and human_rev_events[0]["data"]["human_revision_count"] == 1

    result2 = await rt.pipeline.resume_run(run_id, {"decision": "approve"}, wait=True)
    assert result2 is not None and result2["approval_status"] == "approved"
    run = rt.journal.get_run(run_id)
    assert run.status == "approved" and run.human_revision_count == 1
    assert [a.decision for a in rt.journal.list_approvals(run_id)] == ["changes_requested", "approved"]
    await close_runtime(rt)


async def test_max_revision_attempts_stops_loop_and_keeps_article_unverified(tmp_path):
    responses = standard_responses(
        fact_check_response=[fact_check_rejected_payload()],  # always reject
    )
    responses["write_article"] = [writer_initial_payload()]  # writer always repeats the flawed draft
    rt, run_id, result = await _run_to_gate(tmp_path, responses=responses)
    assert result is not None and result.get("__interrupt__")
    assert result["revision_count"] == 3  # exactly max_revisions, no infinite loop
    assert result["fact_check_report"]["approved"] is False
    assert result["fact_check_report"]["overall_status"] == "requires_revision"
    assert result["approval_status"] == "pending"

    run = rt.journal.get_run(run_id)
    assert run.status == "awaiting_approval"
    assert run.fact_check_approved is False and run.fact_check_status == "requires_revision"
    assert run.revision_count == 3

    snap = rt.journal.status_snapshot(run_id)
    by_agent: dict[str, list] = {}
    for ex in snap["executions"]:
        by_agent.setdefault(ex.agent, []).append(ex)
    assert [e.attempt for e in by_agent["writer"]] == [1, 2, 3, 4]
    assert [e.status for e in by_agent["fact_checker"]] == ["needs_revision"] * 4
    assert [e.details["next_route"] for e in by_agent["fact_checker"]] == ["writer", "writer", "writer", "editor"]
    assert by_agent["fact_checker"][-1].details["transition_reason"] == "max_revisions_reached"
    # After max attempts the pipeline still edits/SEO/gates, but the article remains unverified.
    assert [e.status for e in by_agent["editor"]] == ["completed"]
    assert [e.status for e in by_agent["seo_agent"]] == ["completed"]
    assert [e.status for e in by_agent["human_approval"]] == ["awaiting_approval"]

    llm = rt.extra["llm"]
    assert len(llm.calls_for("write_article")) == 4
    assert len(llm.calls_for("fact_check")) == 4
    assert len(llm.calls_for("edit_article")) == 1

    events = rt.events.fetch_backlog(run_id)
    assert sum(1 for e in events if e["type"] == "revision_requested" and e["data"].get("from") == "fact_checker") == 3
    max_events = [e for e in events if e["type"] == "max_revisions_reached"]
    assert len(max_events) == 1
    assert max_events[0]["data"]["revision_count"] == 3 and max_events[0]["data"]["max_revisions"] == 3
    assert max_events[0]["data"]["approved"] is False
    # Editor/SEO happen after the max-revisions event, never before
    idx_max = next(i for i, e in enumerate(events) if e["type"] == "max_revisions_reached")
    idx_editor = next(i for i, e in enumerate(events) if e["type"] == "agent_started" and e["agent"] == "editor")
    assert idx_max < idx_editor

    # Human approval does not turn an unverified article into a verified one
    await rt.pipeline.resume_run(run_id, {"decision": "approve"}, wait=True)
    run = rt.journal.get_run(run_id)
    assert run.status == "approved"
    assert run.fact_check_approved is False
    assert run.fact_check_status == "requires_revision"
    await close_runtime(rt)


async def test_agent_failure_marks_run_failed_and_never_completed(tmp_path):
    def boom(schema, ctx):
        raise LLMRequestError("DeepSeek request failed after 3 attempt(s): simulated outage")

    responses = standard_responses()
    responses["critical_analysis"] = [boom]
    rt, run_id, result = await _run_to_gate(tmp_path, responses=responses)
    assert result is None

    run = rt.journal.get_run(run_id)
    assert run.status == "failed"
    assert run.current_stage == "critical_analysis"
    assert "simulated outage" in (run.error_message or "")
    assert run.approved_at is None

    snap = rt.journal.status_snapshot(run_id)
    by_agent: dict[str, list] = {}
    for ex in snap["executions"]:
        by_agent.setdefault(ex.agent, []).append(ex)
    assert [e.status for e in by_agent["researcher"]] == ["completed"]
    assert [e.status for e in by_agent["critical_analysis"]] == ["failed"]
    assert "simulated outage" in (by_agent["critical_analysis"][0].error or "")
    for later in ("outliner", "writer", "fact_checker", "editor", "seo_agent", "human_approval"):
        assert later not in by_agent  # never executed

    events = rt.events.fetch_backlog(run_id)
    types = [e["type"] for e in events]
    assert "agent_failed" in types and types[-1] == "run_failed"
    assert "run_completed" not in types
    failed_event = next(e for e in events if e["type"] == "agent_failed")
    assert failed_event["agent"] == "critical_analysis" and "simulated outage" in failed_event["data"]["error"]
    assert sum(1 for e in events if e["type"] == "run_failed") == 1
    assert rt.journal.get_artifact(run_id, "final_article") is None
    assert rt.journal.get_artifact(run_id, "critical_analysis") is None

    spans = read_local_trace(rt.settings.resolved_traces_dir / "runs" / f"{run_id}.jsonl")
    crit_span = next(s for s in spans if s["name"] == "agent:critical_analysis")
    assert crit_span["status"] == "error" and "simulated outage" in crit_span["error"]
    await close_runtime(rt)


async def test_research_unavailable_fails_honestly_without_fabricating_sources(tmp_path):
    settings = make_settings(tmp_path)
    llm = ScriptedLLM(standard_responses())
    empty_service = ResearchService(
        settings, provider_factory=lambda t, c: [FakeSearchProvider(urls=[])], fetcher=FakeFetcher()
    )
    research = ResearcherAgent(llm, settings, empty_service)
    rt = await build_test_runtime(tmp_path, llm=llm, research_agent=research)
    run_id = insert_run(rt)
    result = await rt.pipeline.start_run(run_id, wait=True)
    assert result is None
    run = rt.journal.get_run(run_id)
    assert run.status == "failed"
    assert "No usable external sources" in (run.error_message or "")
    events = rt.events.fetch_backlog(run_id)
    assert any(e["type"] == "agent_failed" and e["agent"] == "researcher" for e in events)
    assert events[-1]["type"] == "run_failed"
    assert rt.journal.status_snapshot(run_id)["executions"][0].agent == "researcher"
    assert rt.journal.status_snapshot(run_id)["executions"][0].status == "failed"
    assert rt.journal.get_artifact(run_id, "research_corpus") is None
    # No extraction or later agent was invoked; no citations could be fabricated
    assert len(llm.calls_for("extract_findings")) == 0
    assert len(llm.calls_for("write_article")) == 0
    await close_runtime(rt)


async def test_awaiting_approval_survives_backend_restart_with_sqlite_checkpointer(tmp_path):
    settings = make_settings(tmp_path)
    llm = ScriptedLLM(standard_responses())
    research = ResearcherAgent(
        llm, settings, ResearchService(settings, provider_factory=fake_provider_factory, fetcher=FakeFetcher())
    )
    saver_cm = AsyncSqliteSaver.from_conn_string(str(settings.resolved_checkpoint_path))
    saver = await saver_cm.__aenter__()
    await saver.setup()
    rt1 = await create_runtime(settings, llm=llm, checkpointer=saver, saver_context=saver_cm, research_agent=research, reconcile=False)
    run_id = insert_run(rt1)
    result = await rt1.pipeline.start_run(run_id, wait=True)
    assert result is not None and result.get("__interrupt__")
    assert rt1.journal.get_run(run_id).status == "awaiting_approval"
    await close_runtime(rt1)

    # --- Simulated backend restart: new process-level runtime objects, same SQLite files ---
    llm2 = ScriptedLLM(standard_responses())
    research2 = ResearcherAgent(
        llm2, settings, ResearchService(settings, provider_factory=fake_provider_factory, fetcher=FakeFetcher())
    )
    saver_cm2 = AsyncSqliteSaver.from_conn_string(str(settings.resolved_checkpoint_path))
    saver2 = await saver_cm2.__aenter__()
    await saver2.setup()
    rt2 = await create_runtime(settings, llm=llm2, checkpointer=saver2, saver_context=saver_cm2, research_agent=research2, reconcile=False)
    run = rt2.journal.get_run(run_id)
    assert run is not None and run.status == "awaiting_approval"
    assert len(rt2.journal.get_artifact(run_id, "research_corpus")["payload"]["sources"]) == 4
    assert [d.version for d in rt2.journal.list_drafts(run_id)] == [1, 2]
    assert len(rt2.journal.list_fact_checks(run_id)) == 2
    # reconcile_orphaned_runs must NOT touch awaiting-approval runs
    assert rt2.pipeline.reconcile_orphaned_runs() == 0

    resumed = await rt2.pipeline.resume_run(run_id, {"decision": "approve"}, wait=True)
    assert resumed is not None and resumed["approval_status"] == "approved"
    assert rt2.journal.get_run(run_id).status == "approved"
    assert len(llm2.calls) == 0  # approval needed only the persisted graph state
    await close_runtime(rt2)


async def test_reconcile_orphaned_running_runs_marks_them_failed(tmp_path):
    rt = await build_test_runtime(tmp_path)
    running_id = insert_run(rt, status="running", current_stage="writer")
    queued_id = insert_run(rt, topic="Is Rust safer than C++ for systems programming?", status="queued")
    waiting_id = insert_run(rt, topic="Are microservices worth it for small projects?", status="awaiting_approval")
    assert rt.pipeline.reconcile_orphaned_runs() == 2
    assert rt.journal.get_run(running_id).status == "failed"
    assert "restarted" in (rt.journal.get_run(running_id).error_message or "").lower()
    assert rt.journal.get_run(queued_id).status == "failed"
    assert rt.journal.get_run(waiting_id).status == "awaiting_approval"
    await close_runtime(rt)


async def test_post_editor_fact_check_rejects_unsupported_edit_and_keeps_verified_draft(tmp_path):
    from tests.fakes import editor_payload

    responses = standard_responses()
    bad_edit = editor_payload()
    bad_edit["edited_markdown"] = (
        bad_edit["edited_markdown"]
        + "\n\n## Unsupported Addition\n\nFastAPI is always ten times faster than Django in every production workload [1]."
    )
    responses["edit_article"] = [bad_edit]
    responses["post_edit_fact_check"] = [fact_check_rejected_payload()]
    rt, run_id, result = await _run_to_gate(tmp_path, responses=responses)
    assert result is not None and result.get("__interrupt__")

    final_markdown = result["final_article"]["markdown"]
    assert "ten times faster" not in final_markdown
    assert result["edited_article"]["changes_summary"].startswith("Post-edit fact-check rejected")
    assert result["fact_check_report"]["approved"] is True  # final body is the fact-checked draft
    assert result["approval_status"] == "pending"

    run = rt.journal.get_run(run_id)
    assert run.status == "awaiting_approval"
    assert run.fact_check_approved is True
    artifact = rt.journal.get_artifact(run_id, "post_edit_fact_check")
    assert artifact is not None and artifact["payload"]["approved"] is False
    assert artifact["payload"]["unsupported"] >= 1

    snap = rt.journal.status_snapshot(run_id)
    editor_exec = next(e for e in snap["executions"] if e.agent == "editor")
    assert editor_exec.status == "completed"
    assert editor_exec.details["post_edit_fact_check"] == "rejected_fallback"
    assert editor_exec.details["post_edit_fallback"] is True
    await close_runtime(rt)
