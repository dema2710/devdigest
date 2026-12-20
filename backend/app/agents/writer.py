"""Agent 3 — Writer: writes and revises the full cited Markdown article."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from app.agents.base import AgentResult, BaseAgent, ProgressFn, valid_refs
from app.core.text import (
    count_words,
    extract_citation_numbers,
    normalize_ws,
    strip_references_section,
    truncate,
    unique_in_order,
)
from app.graph.state import PipelineState
from app.llm.client import LLMClient, LLMValidationError
from app.prompts.writer import WRITER_SYSTEM, build_writer_user_prompt
from app.schemas.article import WriterOutput
from app.services.tracing import Tracer


def _strip_leading_h1(markdown: str) -> str:
    text = (markdown or "").replace("\r\n", "\n").strip()
    text = re.sub(r"^```(?:markdown|md)?\s*\n", "", text)
    if text.endswith("```"):
        text = text[:-3].rstrip()
    text = re.sub(r"^#\s+[^\n]+\n+", "", text, count=1)
    return text.strip()


def collect_revision_instructions(report: dict) -> list[str]:
    instructions: list[str] = []
    seen: set[str] = set()

    def add(text: str) -> None:
        t = normalize_ws(text)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            instructions.append(t)

    for item in report.get("revision_instructions") or []:
        add(str(item))
    for claim in report.get("claims") or []:
        status = claim.get("status")
        if status and status != "VERIFIED":
            fix = claim.get("suggested_fix") or claim.get("explanation") or "Revise or remove this claim."
            add(f"[{status}] Claim: “{truncate(claim.get('claim', ''), 220)}” — {fix}")
    for issue in report.get("citation_issues") or []:
        details = issue.get("details", "")
        fix = issue.get("suggested_fix", "")
        add(f"[{issue.get('issue_type', 'citation_issue')}] {details} {fix}")
    for r in report.get("invalid_citations") or []:
        add(f"Remove or replace citation [{r}] because no source with that number exists in the research corpus.")
    return instructions


class WriterAgent(BaseAgent):
    name = "writer"
    label = "Writer"

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
    ) -> AgentResult:
        corpus = state.get("research_corpus")
        outline = state.get("outline")
        critical = state.get("critical_analysis")
        if not corpus or not outline or not critical:
            raise LLMValidationError("Writer requires research corpus, outline and critical analysis.")

        topic = state["user_topic"]
        audience = state.get("target_audience", "Software developers")
        target_words = int(state.get("target_word_count", 1500))
        style = state.get("writing_style", "Professional and analytical")
        previous = state.get("current_draft")
        report = state.get("fact_check_report") or {}
        human_feedback = normalize_ws(state.get("human_feedback", ""))
        previous_drafts = list(state.get("previous_drafts") or [])
        draft_version = int(state.get("draft_version", 0)) + 1
        valid = set(valid_refs(corpus))

        revision_instructions: list[str] = []
        if human_feedback:
            revision_reason = "human_feedback"
            revision_count = 0
        elif previous and report and not report.get("approved", False):
            revision_reason = "fact_check"
            revision_count = int(state.get("revision_count", 0)) + 1
            revision_instructions = collect_revision_instructions(report)
        else:
            revision_reason = "initial"
            revision_count = int(state.get("revision_count", 0))

        if previous:
            previous_drafts.append(previous)

        if progress:
            if revision_reason == "initial":
                await progress(f"Writing the initial draft (~{target_words} words) with inline citations…", {})
            elif revision_reason == "fact_check":
                await progress(
                    f"Revising draft (revision {revision_count}/{state.get('max_revisions', 3)}) to address fact-check feedback…",
                    {"revision_count": revision_count},
                )
            else:
                await progress("Rewriting the article to address human reviewer feedback…", {})

        result = await self.llm.complete_json(
            system_prompt=WRITER_SYSTEM,
            user_prompt=build_writer_user_prompt(
                topic=topic,
                audience=audience,
                target_word_count=target_words,
                writing_style=style,
                corpus=corpus,
                outline=outline,
                critical_analysis=critical,
                draft_version=draft_version,
                previous_draft=previous if revision_reason != "initial" else None,
                revision_instructions=revision_instructions if revision_reason == "fact_check" else None,
                human_feedback=human_feedback if revision_reason == "human_feedback" else None,
            ),
            schema=WriterOutput,
            purpose="write_article",
            tracer=tracer,
            run_id=state.get("run_id", ""),
        )

        default_title = (previous or {}).get("title") or outline.get("title") or topic
        title = normalize_ws(result.data.title or "") or default_title
        title = truncate(title, 180)
        markdown = strip_references_section(_strip_leading_h1(result.data.markdown))
        if len(markdown) < 200 or len(normalize_ws(markdown).split()) < 60:
            raise LLMValidationError("Writer returned an article body that is too short to be a complete draft.")

        citations = extract_citation_numbers(markdown)
        invalid = [n for n in unique_in_order(citations) if n not in valid]
        word_count = count_words(markdown)
        feedback_text = human_feedback if revision_reason == "human_feedback" else (
            "; ".join(revision_instructions[:4]) if revision_reason == "fact_check" else ""
        )
        draft = {
            "version": draft_version,
            "title": title,
            "markdown": markdown,
            "word_count": word_count,
            "revision_reason": revision_reason,
            "feedback": truncate(feedback_text, 2000),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        if revision_reason == "initial":
            summary = f"Wrote draft v{draft_version} “{title}” ({word_count} words, {len(set(citations))} cited source(s))."
        elif revision_reason == "fact_check":
            summary = (
                f"Revised draft v{draft_version} after fact-check feedback (revision {revision_count}/"
                f"{state.get('max_revisions', 3)}; {word_count} words)."
            )
        else:
            summary = f"Rewrote draft v{draft_version} addressing human reviewer feedback ({word_count} words)."

        details = {
            "draft_version": draft_version,
            "word_count": word_count,
            "target_word_count": target_words,
            "revision_reason": revision_reason,
            "revision_count": revision_count,
            "cited_source_refs": unique_in_order(citations),
            "invalid_citation_refs": invalid,
            "previous_version": (previous or {}).get("version"),
        }
        updates = {
            "current_draft": draft,
            "previous_drafts": previous_drafts,
            "draft_version": draft_version,
            "revision_count": revision_count,
            "human_feedback": "",
            "approval_status": "pending",
            "pipeline_status": "running",
            "editor_notes": [],
            "edited_article": None,
            "final_article": None,
        }
        return AgentResult(
            updates=updates,
            summary=summary,
            details=details,
            artifacts=[("draft", draft)],
        )
