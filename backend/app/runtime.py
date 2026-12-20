"""Application runtime assembly (DB, checkpointer, journal, event bus, pipeline)."""
from __future__ import annotations

from typing import Any

from app.api.deps import AppRuntime
from app.core.config import Settings
from app.database import session as db_session
from app.llm.client import DeepSeekClient, LLMClient
from app.services.events import EventBus
from app.services.journal import Journal
from app.services.pipeline import PipelineService


async def create_runtime(
    settings: Settings,
    *,
    llm: LLMClient | None = None,
    checkpointer: Any | None = None,
    saver_context: Any | None = None,
    tracer_factory: Any | None = None,
    research_agent: Any | None = None,
    agent_overrides: dict[str, Any] | None = None,
    require_llm_key: bool = True,
    reconcile: bool = True,
) -> AppRuntime:
    """Build a fully wired runtime. Uses SQLite for data and the LangGraph checkpointer."""
    if checkpointer is None:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        db_session.configure_database(settings.resolved_database_url)
        saver_context = AsyncSqliteSaver.from_conn_string(str(settings.resolved_checkpoint_path))
        checkpointer = await saver_context.__aenter__()
        await checkpointer.setup()
    else:
        db_session.configure_database(settings.resolved_database_url)

    session_factory = db_session.SessionLocal
    db_session.init_db()
    events = EventBus(session_factory)
    journal = Journal(session_factory, events)
    llm_client: LLMClient = llm or DeepSeekClient(settings)
    pipeline = PipelineService(
        settings=settings,
        llm=llm_client,
        journal=journal,
        events=events,
        checkpointer=checkpointer,
        tracer_factory=tracer_factory,
        research_agent=research_agent,
        agent_overrides=agent_overrides,
    )
    if reconcile:
        pipeline.reconcile_orphaned_runs()
    return AppRuntime(
        settings=settings,
        session_factory=session_factory,
        events=events,
        journal=journal,
        pipeline=pipeline,
        checkpointer=checkpointer,
        saver_context=saver_context,
        require_llm_key=require_llm_key,
    )


async def close_runtime(runtime: AppRuntime) -> None:
    try:
        for task in list(runtime.pipeline._tasks):  # noqa: SLF001
            task.cancel()
        await runtime.pipeline.wait_for_tasks()
    finally:
        if runtime.saver_context is not None:
            await runtime.saver_context.__aexit__(None, None, None)
