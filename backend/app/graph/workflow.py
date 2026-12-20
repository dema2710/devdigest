"""LangGraph workflow wiring all agents, the fact-check revision loop and human approval gate."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.base import AgentResult, BaseAgent
from app.agents.critical_analyst import CriticalAnalystAgent
from app.agents.editor import EditorAgent
from app.agents.fact_checker import FactCheckerAgent
from app.agents.outliner import OutlinerAgent
from app.agents.researcher import ResearcherAgent
from app.agents.seo_agent import SEOAgent
from app.agents.writer import WriterAgent
from app.core.agents import AGENT_BY_NAME
from app.core.config import Settings
from app.core.text import normalize_ws, truncate
from app.graph.state import PipelineState
from app.llm.client import (
    LLMClient,
    LLMConfigurationError,
    LLMRequestError,
    LLMValidationError,
)
from app.services.events import EventBus
from app.services.journal import Journal
from app.services.research.types import ResearchUnavailableError
from app.services.tracing import Tracer


class AgentRunError(RuntimeError):
    """Raised by the workflow wrapper when an agent fails; carries a user-facing message."""

    def __init__(self, agent: str, message: str):
        super().__init__(message)
        self.agent = agent
        self.message = message


@dataclass
class WorkflowDeps:
    settings: Settings
    llm: LLMClient
    journal: Journal
    events: EventBus
    tracer_factory: Callable[[str], Tracer] | None = None
    research_agent: BaseAgent | None = None
    agent_overrides: dict[str, BaseAgent] = field(default_factory=dict)

    def tracer(self, run_id: str) -> Tracer:
        if self.tracer_factory is not None:
            return self.tracer_factory(run_id)
        return Tracer(run_id, self.settings)


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, (LLMConfigurationError, LLMValidationError, LLMRequestError, ResearchUnavailableError)):
        return str(exc)
    if isinstance(exc, AgentRunError):
        return exc.message
    return f"{type(exc).__name__}: {exc}"


def route_after_fact_check(state: PipelineState) -> str:
    """Approved -> Editor; rejected -> Writer while attempts remain, else Editor (unverified)."""
    report = state.get("fact_check_report") or {}
    if report.get("approved"):
        return "editor"
    revision_count = int(state.get("revision_count", 0))
    max_revisions = int(state.get("max_revisions", 3))
    if revision_count < max_revisions:
        return "writer"
    return "editor"


def route_after_human_approval(state: PipelineState) -> str:
    if state.get("approval_status") == "approved":
        return END
    if state.get("approval_status") == "changes_requested":
        human_count = int(state.get("human_revision_count", 0))
        if human_count <= int(state.get("max_human_revisions", 3)):
            return "writer"
    return END


def _build_agents(deps: WorkflowDeps) -> dict[str, BaseAgent]:
    llm = deps.llm
    agents: dict[str, BaseAgent] = {
        "researcher": deps.research_agent or ResearcherAgent(llm, deps.settings),
        "critical_analysis": CriticalAnalystAgent(llm),
        "outliner": OutlinerAgent(llm),
        "writer": WriterAgent(llm),
        "fact_checker": FactCheckerAgent(llm),
        "editor": EditorAgent(llm),
        "seo_agent": SEOAgent(llm),
    }
    agents.update(deps.agent_overrides)
    return agents


def _persist_artifacts(deps: WorkflowDeps, run_id: str, result: AgentResult) -> None:
    for kind, payload in result.artifacts:
        if kind == "research_corpus":
            deps.journal.save_artifact(run_id, kind, payload, replace=True)
            deps.journal.save_sources(run_id, payload.get("sources", []))
        elif kind == "draft":
            version = int(payload.get("version", 1))
            deps.journal.save_artifact(run_id, kind, payload, replace=False, version=version)
            deps.journal.save_draft(run_id, payload)
        elif kind == "fact_check_report":
            deps.journal.save_fact_check(run_id, payload)
        else:
            deps.journal.save_artifact(run_id, kind, payload, replace=True)


def _make_agent_node(name: str, agent: BaseAgent, deps: WorkflowDeps):
    spec = AGENT_BY_NAME[name]

    async def node(state: PipelineState) -> dict[str, Any]:
        run_id = state["run_id"]
        tracer = deps.tracer(run_id)
        handle = deps.journal.start_execution(run_id, name)
        deps.journal.set_run_stage(run_id, name, status="running")
        started = time.perf_counter()

        await deps.events.publish(
            run_id,
            "agent_started",
            agent=name,
            message=f"{spec.label} started.",
            data={
                "attempt": handle.attempt,
                "label": spec.label,
                "revision_count": int(state.get("revision_count", 0)),
                "human_revision_count": int(state.get("human_revision_count", 0)),
            },
        )

        async def progress(message: str, data: dict[str, Any] | None = None) -> None:
            await deps.events.publish(
                run_id,
                "agent_progress",
                agent=name,
                message=truncate(message, 500),
                data={"attempt": handle.attempt, **(data or {})},
            )

        span_inputs = {
            "run_id": run_id,
            "agent": name,
            "attempt": handle.attempt,
            "topic": state.get("user_topic"),
            "target_audience": state.get("target_audience"),
            "target_word_count": state.get("target_word_count"),
            "draft_version": state.get("draft_version", 0),
            "revision_count": state.get("revision_count", 0),
            "human_revision_count": state.get("human_revision_count", 0),
        }

        try:
            async with tracer.span(
                f"agent:{name}",
                "chain",
                inputs=span_inputs,
                metadata={"agent": name, "attempt": handle.attempt, "run_id": run_id},
                tags=["devdigest", name],
            ) as span:
                result = await agent.run(state, tracer=tracer, progress=progress)
                if name == "fact_checker":
                    # Make the conditional transition explicit in traces, execution details and events.
                    report = result.updates.get("fact_check_report") or {}
                    approved = bool(report.get("approved"))
                    rev_now = int(state.get("revision_count", 0))
                    max_rev = int(state.get("max_revisions", 3))
                    if approved:
                        next_route, reason = "editor", "approved"
                    elif rev_now < max_rev:
                        next_route, reason = "writer", "revision_requested"
                    else:
                        next_route, reason = "editor", "max_revisions_reached"
                    result.details.update(
                        {"approved": approved, "next_route": next_route, "transition_reason": reason}
                    )
                span.set_outputs({"summary": result.summary, "details": result.details})
        except Exception as exc:  # noqa: BLE001 - convert into persisted failure
            duration_ms = int((time.perf_counter() - started) * 1000)
            message = friendly_error(exc)
            deps.journal.finish_execution(
                handle.exec_id,
                "failed",
                duration_ms,
                f"{spec.label} failed",
                {"attempt": handle.attempt, "error_type": type(exc).__name__},
                error=message,
            )
            deps.journal.mark_failed(run_id, message, agent=name)
            await deps.events.publish(
                run_id,
                "agent_failed",
                agent=name,
                message=message,
                data={"attempt": handle.attempt, "duration_ms": duration_ms, "error": message},
            )
            await deps.events.publish(
                run_id,
                "run_failed",
                agent=name,
                message=f"Pipeline failed in {spec.label}: {message}",
                data={"failed_agent": name, "error": message},
            )
            raise AgentRunError(name, message) from exc

        duration_ms = int((time.perf_counter() - started) * 1000)
        try:
            _persist_artifacts(deps, run_id, result)
            deps.journal.apply_state_updates(run_id, result.updates)
        except Exception as exc:  # noqa: BLE001
            message = f"Persistence error after {spec.label}: {type(exc).__name__}: {exc}"
            deps.journal.finish_execution(handle.exec_id, "failed", duration_ms, f"{spec.label} persistence failed", error=message)
            deps.journal.mark_failed(run_id, message, agent=name)
            await deps.events.publish(run_id, "agent_failed", agent=name, message=message, data={"attempt": handle.attempt, "duration_ms": duration_ms, "error": message})
            await deps.events.publish(run_id, "run_failed", agent=name, message=message, data={"failed_agent": name, "error": message})
            raise AgentRunError(name, message) from exc

        exec_status = "completed"
        if name == "fact_checker":
            report = result.updates.get("fact_check_report") or {}
            if not report.get("approved"):
                exec_status = "needs_revision"

        deps.journal.finish_execution(handle.exec_id, exec_status, duration_ms, result.summary, {**result.details, "attempt": handle.attempt})

        await deps.events.publish(
            run_id,
            "agent_completed",
            agent=name,
            message=result.summary,
            data={
                "attempt": handle.attempt,
                "duration_ms": duration_ms,
                "status": exec_status,
                "summary": result.summary,
                **result.details,
            },
        )

        if name == "fact_checker":
            report = result.updates.get("fact_check_report") or {}
            approved = bool(report.get("approved"))
            counts = {
                "draft_version": report.get("draft_version"),
                "total_claims": report.get("total_claims", 0),
                "verified": report.get("verified", 0),
                "partially_supported": report.get("partially_supported", 0),
                "unsupported": report.get("unsupported", 0),
                "contradicted": report.get("contradicted", 0),
                "citation_issues": len(report.get("citation_issues") or []),
                "overall_status": report.get("overall_status"),
                "approved": approved,
            }
            if approved:
                await deps.events.publish(
                    run_id,
                    "fact_check_completed",
                    agent="fact_checker",
                    message=result.summary,
                    data=counts,
                )
            else:
                rev = int(state.get("revision_count", 0))
                max_rev = int(state.get("max_revisions", 3))
                reasons = (report.get("revision_instructions") or [])[:5]
                if rev < max_rev:
                    await deps.events.publish(
                        run_id,
                        "revision_requested",
                        agent="fact_checker",
                        message=(
                            f"Fact-checker rejected draft v{report.get('draft_version')} and sent it back to the Writer "
                            f"(revision {rev + 1} of {max_rev})."
                        ),
                        data={
                            **counts,
                            "from": "fact_checker",
                            "to": "writer",
                            "revision_count": rev,
                            "attempt": rev + 1,
                            "max_revisions": max_rev,
                            "reasons": reasons,
                        },
                    )
                else:
                    await deps.events.publish(
                        run_id,
                        "max_revisions_reached",
                        agent="fact_checker",
                        message=(
                            f"Maximum revisions ({max_rev}) reached; draft v{report.get('draft_version')} is still not verified. "
                            "Continuing to editing with unresolved issues (article will remain unverified)."
                        ),
                        data={
                            **counts,
                            "revision_count": rev,
                            "max_revisions": max_rev,
                            "remaining_issues": reasons,
                        },
                    )

        return result.updates

    node.__name__ = f"{name}_node"
    return node


def _make_human_approval_node(deps: WorkflowDeps):
    async def human_approval_node(state: PipelineState) -> dict[str, Any]:
        run_id = state["run_id"]
        cycle = int(state.get("human_revision_count", 0))
        final = state.get("final_article") or {}
        report = state.get("fact_check_report") or {}
        payload = {
            "type": "human_approval",
            "run_id": run_id,
            "cycle": cycle,
            "article_title": final.get("title") or state.get("outline", {}).get("title"),
            "word_count": final.get("word_count"),
            "fact_check_status": report.get("overall_status"),
            "fact_check_approved": bool(report.get("approved")),
            "unsupported_claims": report.get("unsupported", 0),
            "contradicted_claims": report.get("contradicted", 0),
            "partially_supported_claims": report.get("partially_supported", 0),
            "citation_issues": len(report.get("citation_issues") or []),
            "revision_count": int(state.get("revision_count", 0)),
            "max_revisions": int(state.get("max_revisions", 3)),
            "human_revision_count": cycle,
        }
        created = deps.journal.ensure_approval_gate(run_id, cycle, payload)
        if created:
            await deps.events.publish(
                run_id,
                "approval_required",
                agent="human_approval",
                message="Article is ready for review. Approve it or request changes.",
                data=payload,
            )
            await deps.events.publish(
                run_id,
                "run_awaiting_approval",
                agent="human_approval",
                message="Pipeline paused at the human approval gate.",
                data={"cycle": cycle},
            )

        decision_value = interrupt(payload)
        if not isinstance(decision_value, dict):
            raise ValueError("Human approval resume payload must be an object with a 'decision' field.")
        decision = str(decision_value.get("decision", "")).strip().lower()
        feedback = normalize_ws(str(decision_value.get("feedback") or ""))
        tracer = deps.tracer(run_id)

        if decision == "approve":
            async with tracer.span(
                "human_approval:decision",
                "chain",
                inputs={"cycle": cycle, "decision": "approve"},
                metadata={"run_id": run_id, "agent": "human_approval"},
                tags=["devdigest", "human_approval"],
            ) as span:
                deps.journal.complete_approval_gate(run_id, cycle, "approve", "", "Approved by human reviewer")
                deps.journal.mark_approved(run_id)
                await deps.events.publish(
                    run_id,
                    "approval_recorded",
                    agent="human_approval",
                    message="Human reviewer approved the article.",
                    data={"decision": "approved", "cycle": cycle, "human_revision_count": cycle},
                )
                await deps.events.publish(
                    run_id,
                    "run_completed",
                    agent="human_approval",
                    message="Article approved and finalized.",
                    data={"status": "approved", "cycle": cycle},
                )
                span.set_outputs({"status": "approved", "next_route": "END"})
            return {
                "approval_status": "approved",
                "pipeline_status": "approved",
                "execution_metadata": {**state.get("execution_metadata", {}), "approval_cycle": cycle},
            }

        if decision == "request_changes":
            if len(feedback) < 3:
                raise ValueError("Feedback is required when requesting changes.")
            new_cycle = cycle + 1
            async with tracer.span(
                "human_approval:decision",
                "chain",
                inputs={"cycle": cycle, "decision": "request_changes", "feedback": feedback},
                metadata={"run_id": run_id, "agent": "human_approval"},
                tags=["devdigest", "human_approval"],
            ) as span:
                deps.journal.complete_approval_gate(
                    run_id, cycle, "request_changes", feedback, "Changes requested by human reviewer"
                )
                deps.journal.update_counters(
                    run_id, human_revision_count=new_cycle, revision_count=0, approval_status="changes_requested"
                )
                deps.journal.mark_running(run_id, "writer")
                await deps.events.publish(
                    run_id,
                    "approval_recorded",
                    agent="human_approval",
                    message="Human reviewer requested changes.",
                    data={
                        "decision": "changes_requested",
                        "feedback": truncate(feedback, 500),
                        "cycle": cycle,
                        "next_human_revision": new_cycle,
                    },
                )
                await deps.events.publish(
                    run_id,
                    "revision_requested",
                    agent="human_approval",
                    message=f"Human reviewer requested changes; returning to the Writer (human revision {new_cycle}).",
                    data={
                        "from": "human_approval",
                        "to": "writer",
                        "human_revision_count": new_cycle,
                        "max_human_revisions": int(state.get("max_human_revisions", 3)),
                        "reasons": [truncate(feedback, 500)],
                    },
                )
                span.set_outputs({"status": "changes_requested", "next_route": "writer", "next_cycle": new_cycle})
            return {
                "approval_status": "changes_requested",
                "human_feedback": feedback,
                "human_revision_count": new_cycle,
                "revision_count": 0,
                "pipeline_status": "running",
                "execution_metadata": {**state.get("execution_metadata", {}), "approval_cycle": cycle},
            }

        raise ValueError(f"Unknown human approval decision: {decision!r}")

    human_approval_node.__name__ = "human_approval_node"
    return human_approval_node


def build_workflow(deps: WorkflowDeps, checkpointer: Any | None = None):
    """Build and compile the LangGraph StateGraph.

    START -> researcher -> critical_analysis -> outliner -> writer -> fact_checker
    fact_checker -> editor (approved) | writer (rejected, attempts remain) | editor (max attempts reached)
    editor -> seo_agent -> human_approval -> END (approved) | writer (changes requested)
    """
    agents = _build_agents(deps)
    builder = StateGraph(PipelineState)

    for name in ("researcher", "critical_analysis", "outliner", "writer", "fact_checker", "editor", "seo_agent"):
        builder.add_node(name, _make_agent_node(name, agents[name], deps))
    builder.add_node("human_approval", _make_human_approval_node(deps))

    builder.add_edge(START, "researcher")
    builder.add_edge("researcher", "critical_analysis")
    builder.add_edge("critical_analysis", "outliner")
    builder.add_edge("outliner", "writer")
    builder.add_edge("writer", "fact_checker")
    builder.add_conditional_edges(
        "fact_checker",
        route_after_fact_check,
        {"editor": "editor", "writer": "writer"},
    )
    builder.add_edge("editor", "seo_agent")
    builder.add_edge("seo_agent", "human_approval")
    builder.add_conditional_edges(
        "human_approval",
        route_after_human_approval,
        {"writer": "writer", END: END},
    )
    return builder.compile(checkpointer=checkpointer)
