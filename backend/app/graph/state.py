"""Central typed shared state for the LangGraph pipeline.

All agents read from and return partial updates to this state. LangGraph
checkpoints the state after every node, so it persists across interrupts
(human approval) and backend restarts.
"""
from __future__ import annotations

from typing import Any, TypedDict


class PipelineState(TypedDict, total=False):
    # Run identity and the original user brief
    run_id: str
    user_topic: str
    target_audience: str
    target_word_count: int
    writing_style: str
    max_revisions: int
    max_human_revisions: int

    # Agent outputs
    research_corpus: dict[str, Any] | None
    research_questions: list[dict[str, Any]]
    critical_analysis: dict[str, Any] | None
    outline: dict[str, Any] | None
    current_draft: dict[str, Any] | None
    previous_drafts: list[dict[str, Any]]
    draft_version: int
    fact_check_report: dict[str, Any] | None
    fact_check_history: list[dict[str, Any]]
    revision_count: int
    human_revision_count: int
    human_feedback: str
    editor_notes: list[str]
    edited_article: dict[str, Any] | None
    seo_metadata: dict[str, Any] | None
    final_article: dict[str, Any] | None

    # Control / status
    approval_status: str
    pipeline_status: str
    failed_agent: str | None
    error: str | None
    execution_metadata: dict[str, Any]


def initial_state(
    *,
    run_id: str,
    user_topic: str,
    target_audience: str,
    target_word_count: int,
    writing_style: str,
    max_revisions: int = 3,
    max_human_revisions: int = 3,
    execution_metadata: dict[str, Any] | None = None,
) -> PipelineState:
    return PipelineState(
        run_id=run_id,
        user_topic=user_topic,
        target_audience=target_audience,
        target_word_count=target_word_count,
        writing_style=writing_style,
        max_revisions=max_revisions,
        max_human_revisions=max_human_revisions,
        research_corpus=None,
        research_questions=[],
        critical_analysis=None,
        outline=None,
        current_draft=None,
        previous_drafts=[],
        draft_version=0,
        fact_check_report=None,
        fact_check_history=[],
        revision_count=0,
        human_revision_count=0,
        human_feedback="",
        editor_notes=[],
        edited_article=None,
        seo_metadata=None,
        final_article=None,
        approval_status="pending",
        pipeline_status="running",
        failed_agent=None,
        error=None,
        execution_metadata=execution_metadata or {},
    )
