"""PipelineService: runs the LangGraph workflow, persists failures and resumes approvals."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from langgraph.types import Command
from sqlalchemy import select

from app.agents.base import BaseAgent
from app.core.config import Settings
from app.core.text import truncate
from app.database.models import ResearchRun
from app.graph.state import PipelineState, initial_state
from app.graph.workflow import (
    AgentRunError,
    WorkflowDeps,
    build_workflow,
    friendly_error,
)
from app.llm.client import LLMClient
from app.services.events import EventBus
from app.services.journal import Journal

logger = logging.getLogger("devdigest.pipeline")


class PipelineService:
    def __init__(
        self,
        *,
        settings: Settings,
        llm: LLMClient,
        journal: Journal,
        events: EventBus,
        checkpointer: Any,
        tracer_factory=None,
        research_agent: BaseAgent | None = None,
        agent_overrides: dict[str, BaseAgent] | None = None,
    ):
        self.settings = settings
        self.llm = llm
        self.journal = journal
        self.events = events
        self.tracer_factory = tracer_factory
        self.checkpointer = checkpointer
        self.deps = WorkflowDeps(
            settings=settings,
            llm=llm,
            journal=journal,
            events=events,
            tracer_factory=tracer_factory,
            research_agent=research_agent,
            agent_overrides=agent_overrides or {},
        )
        self.graph = build_workflow(self.deps, checkpointer=checkpointer)
        self._tasks: set[asyncio.Task[Any]] = set()
        self._run_locks: dict[str, asyncio.Lock] = {}

    def _lock(self, run_id: str) -> asyncio.Lock:
        lock = self._run_locks.get(run_id)
        if lock is None:
            lock = asyncio.Lock()
            self._run_locks[run_id] = lock
        return lock

    def build_state(self, run: ResearchRun) -> PipelineState:
        return initial_state(
            run_id=run.id,
            user_topic=run.topic,
            target_audience=run.target_audience,
            target_word_count=run.target_word_count,
            writing_style=run.writing_style,
            max_revisions=run.max_revisions,
            max_human_revisions=run.max_human_revisions,
            execution_metadata={
                "execution_mode": run.execution_mode,
                "is_demo": bool(run.is_demo),
                "model": self.settings.llm_model if run.execution_mode == "live" else "fixture-demo",
                "tracing": self.settings.langsmith_mode,
                "started_at": run.created_at.isoformat() if run.created_at else None,
            },
        )

    # ------------------------------------------------------------------ public API
    async def start_run(self, run_id: str, *, wait: bool = False) -> Any:
        run = self.journal.get_run(run_id)
        if run is None:
            raise ValueError(f"Run {run_id} not found")
        state = self.build_state(run)
        model_label = (
            self.settings.llm_model if run.execution_mode == "live" else "fixture-demo (scripted, not DeepSeek)"
        )
        coro = self._invoke(run_id, state, resume_value=None, topic=run.topic, model_label=model_label)
        if wait:
            return await coro
        return self._spawn(coro)

    async def resume_run(self, run_id: str, resume_value: dict[str, Any], *, wait: bool = False) -> Any:
        # Atomic claim: closes the race between concurrent approve/request-changes calls.
        if not self.journal.claim_awaiting_run(run_id):
            return None
        coro = self._invoke(run_id, None, resume_value=resume_value, topic=None)
        if wait:
            return await coro
        return self._spawn(coro)

    def _spawn(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)

        def _done(t: asyncio.Task[Any]) -> None:
            self._tasks.discard(t)
            if not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    logger.error("Pipeline task crashed: %s", exc)

        task.add_done_callback(_done)
        return task

    async def wait_for_tasks(self) -> None:
        pending = list(self._tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    def reconcile_orphaned_runs(self) -> int:
        """Mark queued/running runs orphaned by a backend restart as failed.

        Runs in ``awaiting_approval`` are left untouched: their LangGraph state is
        persisted in the SQLite checkpointer and can still be resumed.
        """
        db = self.journal._session()  # noqa: SLF001
        try:
            run_ids = list(
                db.execute(select(ResearchRun.id).where(ResearchRun.status.in_(["queued", "running"]))).scalars().all()
            )
        finally:
            db.close()
        message = "The backend restarted before this run finished. Start a new research run to try again."
        for run_id in run_ids:
            self.journal.mark_failed(run_id, message, agent=None)
        if run_ids:
            logger.warning("Marked %d orphaned queued/running run(s) as failed after restart.", len(run_ids))
        return len(run_ids)

    # ------------------------------------------------------------------- internals
    async def _invoke(
        self,
        run_id: str,
        graph_input: PipelineState | None,
        *,
        resume_value: dict[str, Any] | None,
        topic: str | None,
        model_label: str | None = None,
    ) -> Any:
        config = {"configurable": {"thread_id": run_id}, "recursion_limit": 80}
        async with self._lock(run_id):
            try:
                if graph_input is not None:
                    self.journal.mark_running(run_id, "researcher")
                    await self.events.publish(
                        run_id,
                        "run_started",
                        message="Research pipeline started.",
                        data={"topic": topic, "model": model_label or self.settings.llm_model},
                    )
                    result = await self.graph.ainvoke(graph_input, config)
                elif resume_value is not None:
                    decision = resume_value.get("decision")
                    await self.events.publish(
                        run_id,
                        "run_resumed",
                        agent="human_approval",
                        message=(
                            "Human reviewer approved the article; finalizing."
                            if decision == "approve"
                            else "Human reviewer requested changes; resuming the pipeline at the Writer."
                        ),
                        data={"decision": decision},
                    )
                    result = await self.graph.ainvoke(Command(resume=resume_value), config)
                else:
                    raise ValueError("Either graph_input or resume_value must be provided.")
            except Exception as exc:  # noqa: BLE001
                await self._handle_failure(run_id, exc)
                return None
            await self._handle_result(run_id, result)
            return result

    async def _handle_result(self, run_id: str, result: Any) -> None:
        if not isinstance(result, dict):
            return
        interrupts = result.get("__interrupt__")
        if interrupts:
            run = self.journal.get_run(run_id)
            if run is not None and run.status != "awaiting_approval":
                self.journal.mark_awaiting_approval(run_id)
                await self.events.publish(
                    run_id,
                    "run_awaiting_approval",
                    agent="human_approval",
                    message="Pipeline paused at the human approval gate.",
                    data={"cycle": int(result.get("human_revision_count", 0))},
                )
            return
        if result.get("pipeline_status") == "approved":
            self.journal.mark_approved(run_id)
            if not self.events.has_event(run_id, "run_completed"):
                await self.events.publish(
                    run_id,
                    "run_completed",
                    agent="human_approval",
                    message="Article approved and finalized.",
                    data={"status": "approved"},
                )
            return
        # A graph run that ended without approval or interrupt is a failure, never a success.
        message = "The pipeline ended without a human approval decision."
        run = self.journal.get_run(run_id)
        if run is not None and run.status != "failed":
            self.journal.mark_failed(run_id, message)
            await self.events.publish(
                run_id,
                "run_failed",
                message=message,
                data={"error": message, "failed_agent": run.current_stage},
            )

    async def _handle_failure(self, run_id: str, exc: Exception) -> None:
        run = self.journal.get_run(run_id)
        # Agent-wrapper failures already marked the run failed and emitted run_failed.
        if run is not None and run.status == "failed":
            if not self.events.has_event(run_id, "run_failed"):
                await self.events.publish(
                    run_id,
                    "run_failed",
                    agent=run.current_stage,
                    message=run.error_message or "Pipeline failed.",
                    data={"error": run.error_message or friendly_error(exc), "failed_agent": run.current_stage},
                )
            return
        message = truncate(friendly_error(exc), 2000)
        agent = exc.agent if isinstance(exc, AgentRunError) else (run.current_stage if run else None)
        self.journal.mark_failed(run_id, message, agent=agent)
        await self.events.publish(
            run_id,
            "run_failed",
            agent=agent,
            message=f"Pipeline failed: {message}",
            data={"error": message, "failed_agent": agent},
        )
