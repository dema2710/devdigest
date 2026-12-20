"""Agent 2 — Outliner: builds a thesis-driven, source-grounded article outline."""
from __future__ import annotations

from app.agents.base import AgentResult, BaseAgent, ProgressFn, sanitize_refs, valid_refs
from app.core.text import normalize_ws, truncate
from app.graph.state import PipelineState
from app.llm.client import LLMClient, LLMValidationError
from app.prompts.outliner import OUTLINER_SYSTEM, build_outliner_user_prompt
from app.schemas.outline import (
    ArticleOutline,
    OutlineConclusion,
    OutlineIntroduction,
    OutlineSection,
    OutlineSubsection,
)
from app.services.tracing import Tracer


class OutlinerAgent(BaseAgent):
    name = "outliner"
    label = "Outliner"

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
        critical = state.get("critical_analysis")
        if not corpus or not critical:
            raise LLMValidationError("Outliner requires both the research corpus and critical analysis.")
        topic = state["user_topic"]
        audience = state.get("target_audience", "Software developers")
        target_words = int(state.get("target_word_count", 1500))
        style = state.get("writing_style", "Professional and analytical")
        valid = set(valid_refs(corpus))

        if progress:
            await progress("Designing the article structure from research and critical analysis…", {})

        result = await self.llm.complete_json(
            system_prompt=OUTLINER_SYSTEM,
            user_prompt=build_outliner_user_prompt(topic, audience, target_words, style, corpus, critical),
            schema=ArticleOutline,
            purpose="outline",
            tracer=tracer,
            run_id=state.get("run_id", ""),
        )
        raw = result.data

        sections: list[OutlineSection] = []
        for sec in raw.sections:
            subsections: list[OutlineSubsection] = []
            for sub in sec.subsections:
                if not normalize_ws(sub.title):
                    continue
                subsections.append(
                    OutlineSubsection(
                        title=truncate(normalize_ws(sub.title), 160),
                        key_points=[normalize_ws(p) for p in sub.key_points if normalize_ws(p)][:6],
                        source_refs=sanitize_refs(sub.source_refs, valid),
                    )
                )
            if not normalize_ws(sec.title):
                continue
            refs = sanitize_refs(sec.supporting_source_refs, valid)
            for sub in subsections:
                for r in sub.source_refs:
                    if r not in refs:
                        refs.append(r)
            sections.append(
                OutlineSection(
                    title=truncate(normalize_ws(sec.title), 180),
                    purpose=normalize_ws(sec.purpose),
                    subsections=subsections,
                    key_arguments=[normalize_ws(a) for a in sec.key_arguments if normalize_ws(a)][:6],
                    claims=[truncate(normalize_ws(c), 400) for c in sec.claims if normalize_ws(c)][:8],
                    supporting_source_refs=sorted(refs),
                    target_words=max(80, min(1000, int(sec.target_words or 250))),
                )
            )
        if len(sections) < 2:
            raise LLMValidationError("Outliner returned fewer than two valid sections.")
        if not normalize_ws(raw.title) or not normalize_ws(raw.thesis):
            raise LLMValidationError("Outliner returned an empty title or thesis.")

        outline = ArticleOutline(
            title=truncate(normalize_ws(raw.title), 180),
            thesis=normalize_ws(raw.thesis),
            introduction=OutlineIntroduction(
                hook=normalize_ws(raw.introduction.hook),
                thesis=normalize_ws(raw.introduction.thesis) or normalize_ws(raw.thesis),
                key_points=[normalize_ws(p) for p in raw.introduction.key_points if normalize_ws(p)][:6],
                target_words=max(60, min(600, int(raw.introduction.target_words or 180))),
            ),
            sections=sections[:7],
            conclusion=OutlineConclusion(
                summary=normalize_ws(raw.conclusion.summary),
                key_takeaways=[normalize_ws(t) for t in raw.conclusion.key_takeaways if normalize_ws(t)][:6],
                target_words=max(60, min(600, int(raw.conclusion.target_words or 180))),
            ),
            target_audience=audience,
            technical_complexity=raw.technical_complexity,
            total_target_words=target_words,
        )
        payload = outline.model_dump(mode="json")
        summary = f"Created outline “{outline.title}” with {len(outline.sections)} sections targeting {target_words} words."
        details = {
            "title": outline.title,
            "sections": [s.title for s in outline.sections],
            "technical_complexity": outline.technical_complexity,
            "total_target_words": target_words,
        }
        return AgentResult(
            updates={"outline": payload},
            summary=summary,
            details=details,
            artifacts=[("outline", payload)],
        )
