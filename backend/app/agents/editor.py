"""Agent 5 — Editor: improves writing quality while preserving facts and citations."""
from __future__ import annotations

from datetime import datetime, timezone

from app.agents.base import AgentResult, BaseAgent, ProgressFn
from app.agents.fact_checker import FactCheckerAgent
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
from app.prompts.editor import EDITOR_SYSTEM, build_editor_user_prompt
from app.schemas.article import EditorLLMOutput, EditorialResult, FinalArticle, QualityAssessment
from app.services.article import compose_final_markdown
from app.services.tracing import Tracer


class EditorAgent(BaseAgent):
    name = "editor"
    label = "Editor"

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def _edit_once(
        self,
        *,
        state: PipelineState,
        draft: dict,
        extra_instruction: str,
        tracer: Tracer | None,
    ) -> EditorLLMOutput:
        user_prompt = build_editor_user_prompt(
            topic=state["user_topic"],
            audience=state.get("target_audience", "Software developers"),
            target_word_count=int(state.get("target_word_count", 1500)),
            writing_style=state.get("writing_style", "Professional and analytical"),
            title=draft.get("title", ""),
            markdown=draft.get("markdown", ""),
            fact_check_report=state.get("fact_check_report"),
            word_count=int(draft.get("word_count", 0)),
        )
        if extra_instruction:
            user_prompt += "\n\nIMPORTANT CORRECTION REQUIRED:\n" + extra_instruction
        result = await self.llm.complete_json(
            system_prompt=EDITOR_SYSTEM,
            user_prompt=user_prompt,
            schema=EditorLLMOutput,
            purpose="edit_article",
            tracer=tracer,
            run_id=state.get("run_id", ""),
        )
        return result.data

    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
    ) -> AgentResult:
        draft = state.get("current_draft")
        corpus = state.get("research_corpus")
        if not draft or not corpus:
            raise LLMValidationError("Editor requires a draft and the research corpus.")
        target_words = int(state.get("target_word_count", 1500))
        original_body = strip_references_section(draft.get("markdown", ""))
        before_citations = set(extract_citation_numbers(original_body))

        if progress:
            await progress("Editing for clarity, flow and structure while preserving citations…", {})

        output = await self._edit_once(state=state, draft=draft, extra_instruction="", tracer=tracer)
        edited_body = strip_references_section(output.edited_markdown)
        after_citations = set(extract_citation_numbers(edited_body))
        missing = sorted(before_citations - after_citations)
        citations_preserved = not missing
        fallback_used = False

        if missing:
            if progress:
                await progress(
                    f"Editor dropped citation(s) {missing}; requesting a corrected edit…",
                    {"missing_citations": missing},
                )
            extra = (
                f"Your previous edit removed these citation markers: {missing}. "
                "Rewrite the article again and preserve EVERY citation marker from the input draft in the same claim. "
                "Do not remove or renumber any citation."
            )
            output2 = await self._edit_once(state=state, draft=draft, extra_instruction=extra, tracer=tracer)
            edited_body2 = strip_references_section(output2.edited_markdown)
            missing2 = sorted(before_citations - set(extract_citation_numbers(edited_body2)))
            if not missing2:
                output = output2
                edited_body = edited_body2
                missing = []
                citations_preserved = True
            else:
                # Safety net: never publish an edit that lost citations/facts. Keep the fact-checked draft body.
                fallback_used = True
                missing = missing2
                citations_preserved = False

        if fallback_used or len(normalize_ws(edited_body).split()) < 60:
            fallback_used = True
            edited_body = original_body
            citations_preserved = True if not (before_citations - set(extract_citation_numbers(original_body))) else False

        # Post-Editor verification: the edited body must pass a real fact-check against the
        # corpus before it can be published as verified. If verification fails, keep the
        # original fact-checked draft body instead of the unsupported edit.
        post_edit_status = "skipped"
        post_edit_report: dict | None = None
        post_edit_fallback = False
        original_approved = bool((state.get("fact_check_report") or {}).get("approved", False))
        if not fallback_used and original_approved:
            checker = FactCheckerAgent(self.llm)
            check_draft = {
                **draft,
                "markdown": edited_body,
                "word_count": count_words(edited_body),
            }
            if progress:
                await progress(
                    "Running independent post-edit fact-check on the edited article against the research corpus…",
                    {},
                )
            check_result = await checker.run(
                state,
                tracer=tracer,
                progress=progress,
                draft_override=check_draft,
                purpose="post_edit_fact_check",
            )
            post_edit_report = check_result.updates.get("fact_check_report") or {}
            if post_edit_report.get("approved"):
                post_edit_status = "passed"
            else:
                post_edit_status = "rejected_fallback"
                post_edit_fallback = True
                edited_body = original_body
                citations_preserved = True if not (before_citations - set(extract_citation_numbers(original_body))) else False
                if progress:
                    await progress(
                        "Post-edit fact-check rejected the edited version; reverting to the fact-checked draft body.",
                        {"post_edit_approved": False, "post_edit_issue_count": len(post_edit_report.get("citation_issues") or [])},
                    )
        elif not original_approved:
            post_edit_status = "skipped_unverified_draft"

        if post_edit_fallback:
            title = normalize_ws(draft.get("title") or "") or state.get("outline", {}).get("title", "")
        else:
            title = normalize_ws(output.title or "") or draft.get("title") or state.get("outline", {}).get("title", "")
        title = truncate(title, 180)
        word_count = count_words(edited_body)
        notes = [normalize_ws(n) for n in output.editorial_notes if normalize_ws(n)][:15]
        if fallback_used:
            notes.append(
                "Editorial safety net applied: the model edit did not preserve all citations (or was too short), so the fact-checked draft body was kept."
            )
        if post_edit_fallback:
            notes.append(
                "Post-edit fact-check rejected the edited version (unsupported or unresolved claims); the fact-checked draft body was kept."
            )
        elif post_edit_status == "passed":
            notes.append("Post-edit fact-check passed on the edited article against the research corpus.")
        ratio = word_count / target_words if target_words else 1.0
        if ratio < 0.8:
            notes.append(
                f"Length note: {word_count} words is below the {target_words}-word target (80% threshold)."
            )
        elif ratio > 1.25:
            notes.append(
                f"Length note: {word_count} words exceeds the {target_words}-word target (125% threshold)."
            )

        quality_data = output.quality_assessment
        quality = QualityAssessment(
            clarity=quality_data.clarity,
            structure=quality_data.structure,
            readability=quality_data.readability,
            audience_fit=quality_data.audience_fit,
            citation_integrity=10 if citations_preserved else 4,
            overall=(
                quality_data.overall
                if citations_preserved and not post_edit_fallback
                else "needs_improvement"
            ),
            summary=normalize_ws(quality_data.summary),
        )
        changes_summary = normalize_ws(output.changes_summary)
        if post_edit_fallback:
            changes_summary = (
                "Post-edit fact-check rejected the edited version; the fact-checked draft body was retained unchanged."
            )
        editorial = EditorialResult(
            title=title,
            edited_markdown=edited_body,
            editorial_notes=notes,
            changes_summary=changes_summary,
            word_count=word_count,
            quality_assessment=quality,
            citations_preserved=citations_preserved,
        )
        final_markdown = compose_final_markdown(edited_body, corpus)
        final = FinalArticle(
            title=title,
            markdown=final_markdown,
            word_count=word_count,
            draft_version=int(draft.get("version", 1)),
            human_edited=False,
            updated_at=datetime.now(timezone.utc),
        )
        editorial_payload = editorial.model_dump(mode="json")
        final_payload = final.model_dump(mode="json")

        post_edit_note = ""
        if post_edit_status == "passed":
            post_edit_note = " Post-edit fact-check passed."
        elif post_edit_status == "rejected_fallback":
            post_edit_note = " Post-edit fact-check rejected the edit; fact-checked draft body retained."
        elif post_edit_status == "skipped_unverified_draft":
            post_edit_note = " Post-edit fact-check skipped because the pre-editor draft was not approved."
        summary = (
            f"Edited draft v{final.draft_version} “{title}” ({word_count} words; target {target_words}); "
            f"citations preserved: {'yes' if citations_preserved else 'NO (safety fallback)'}.{post_edit_note}"
        )
        details = {
            "draft_version": final.draft_version,
            "word_count": word_count,
            "target_word_count": target_words,
            "citations_preserved": citations_preserved,
            "editorial_safety_fallback": fallback_used,
            "post_edit_fact_check": post_edit_status,
            "post_edit_fallback": post_edit_fallback,
            "post_edit_approved": bool(post_edit_report.get("approved")) if post_edit_report else None,
            "cited_source_refs": unique_in_order(extract_citation_numbers(edited_body)),
            "quality_overall": quality.overall,
            "changes_summary": truncate(editorial.changes_summary, 300),
            "notes_count": len(notes),
        }
        artifacts = [("editorial_result", editorial_payload), ("final_article", final_payload)]
        if post_edit_report is not None:
            artifacts.append(("post_edit_fact_check", post_edit_report))
        return AgentResult(
            updates={
                "edited_article": editorial_payload,
                "editor_notes": notes,
                "final_article": final_payload,
                "pipeline_status": "running",
            },
            summary=summary,
            details=details,
            artifacts=artifacts,
        )
