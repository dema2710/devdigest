"""Agent 6 — SEO Agent: produces accurate, non-clickbait metadata."""
from __future__ import annotations

from datetime import datetime, timezone

from app.agents.base import AgentResult, BaseAgent, ProgressFn
from app.core.text import normalize_ws, slugify, truncate
from app.graph.state import PipelineState
from app.llm.client import LLMClient, LLMValidationError
from app.prompts.seo_agent import SEO_SYSTEM, build_seo_user_prompt
from app.schemas.seo import SEODraft, SEOResult
from app.services.tracing import Tracer


class SEOAgent(BaseAgent):
    name = "seo_agent"
    label = "SEO Agent"

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
    ) -> AgentResult:
        final = state.get("final_article")
        if not final or not final.get("markdown"):
            raise LLMValidationError("SEO Agent requires the edited final article.")
        title = final.get("title") or state["user_topic"]
        topic = state["user_topic"]
        audience = state.get("target_audience", "Software developers")

        if progress:
            await progress("Generating SEO title, meta description, slug and tags…", {})

        result = await self.llm.complete_json(
            system_prompt=SEO_SYSTEM,
            user_prompt=build_seo_user_prompt(topic=topic, audience=audience, title=title, markdown=final["markdown"]),
            schema=SEODraft,
            purpose="seo_metadata",
            tracer=tracer,
            run_id=state.get("run_id", ""),
        )
        raw = result.data

        slug = slugify(raw.slug or title, max_length=72)
        seo_title = truncate(normalize_ws(raw.seo_title), 140) or truncate(title, 140)
        meta_description = truncate(normalize_ws(raw.meta_description), 320)
        primary_keyword = normalize_ws(raw.primary_keyword) or "technology comparison"

        def _dedupe(items: list[str], limit: int) -> list[str]:
            out: list[str] = []
            seen: set[str] = set()
            for item in items:
                value = normalize_ws(str(item)).lstrip("#").strip()
                if not value or value.lower() in seen:
                    continue
                seen.add(value.lower())
                out.append(truncate(value, 60))
                if len(out) >= limit:
                    break
            return out

        secondary = _dedupe(raw.secondary_keywords, 6)
        tags = _dedupe(raw.tags, 8)
        if not tags:
            tags = _dedupe([primary_keyword, "software engineering", "technology"], 3)
        excerpt = normalize_ws(raw.excerpt) or truncate(normalize_ws(final["markdown"]), 240)

        seo = SEOResult(
            seo_title=seo_title,
            meta_description=meta_description,
            primary_keyword=primary_keyword,
            secondary_keywords=secondary,
            slug=slug,
            tags=tags,
            excerpt=excerpt,
            generated_at=datetime.now(timezone.utc),
        )
        payload = seo.model_dump(mode="json")
        summary = f"Generated SEO metadata: “{seo.seo_title}” (slug: {seo.slug})."
        details = {
            "seo_title": seo.seo_title,
            "meta_description": seo.meta_description,
            "primary_keyword": seo.primary_keyword,
            "slug": seo.slug,
            "tags": seo.tags,
        }
        return AgentResult(
            updates={"seo_metadata": payload},
            summary=summary,
            details=details,
            artifacts=[("seo_metadata", payload)],
        )
