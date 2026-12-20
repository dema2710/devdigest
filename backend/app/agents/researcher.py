"""Agent 1 — Researcher: plans research, retrieves public sources and extracts grounded findings."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from app.agents.base import AgentResult, BaseAgent, ProgressFn, sanitize_refs
from app.core.config import Settings
from app.core.text import normalize_ws, quote_is_grounded, truncate
from app.graph.state import PipelineState
from app.llm.client import LLMClient, LLMValidationError
from app.prompts.researcher import (
    EXTRACT_SYSTEM,
    PLAN_SYSTEM,
    build_extract_user_prompt,
    build_plan_user_prompt,
)
from app.schemas.research import (
    Contradiction,
    ExtractionResult,
    Finding,
    KeyFact,
    ResearchCorpus,
    ResearchPlan,
    ResearchQuestion,
    ResearchSource,
    SupportingEvidence,
)
from app.services.research.service import ResearchService
from app.services.research.types import FetchedSource, ResearchUnavailableError
from app.services.tracing import Tracer


class ResearcherAgent(BaseAgent):
    name = "researcher"
    label = "Researcher"

    def __init__(self, llm: LLMClient, settings: Settings, research_service: ResearchService | None = None):
        self.llm = llm
        self.settings = settings
        self.research_service = research_service or ResearchService(settings)

    def _normalize_plan(self, plan: ResearchPlan, topic: str) -> tuple[list[ResearchQuestion], list[str]]:
        questions: list[ResearchQuestion] = []
        seen_q: set[str] = set()
        for q in plan.research_questions:
            text = normalize_ws(q.question)
            if len(text) < 8 or text.lower() in seen_q:
                continue
            seen_q.add(text.lower())
            questions.append(
                ResearchQuestion(id=f"Q{len(questions) + 1}", question=text, rationale=normalize_ws(q.rationale)[:300])
            )
            if len(questions) >= 5:
                break
        if not questions:
            questions = [
                ResearchQuestion(id="Q1", question=f"What does the evidence say about: {topic}?", rationale="Core question."),
                ResearchQuestion(id="Q2", question="Which trade-offs, limitations, and conditions shape the answer?", rationale="Balance."),
            ]

        queries: list[str] = []
        seen: set[str] = set()
        for raw in plan.search_queries:
            q = normalize_ws(raw)
            iflen = len(q)
            if iflen < 3 or q.lower() in seen:
                continue
            seen.add(q.lower())
            queries.append(truncate(q, 200))
            if len(queries) >= self.settings.research_max_queries:
                break
        fallbacks = [
            f"{topic} official documentation",
            f"{topic} benchmark performance evidence",
            f"{topic} limitations criticism trade-offs",
        ]
        for fb in fallbacks:
            if len(queries) >= 3:
                break
            if fb.lower() not in seen:
                seen.add(fb.lower())
                queries.append(truncate(fb, 200))
        return questions, queries[: self.settings.research_max_queries]

    def _sanitize_extraction(
        self, extraction: ExtractionResult, fetched: list[FetchedSource]
    ) -> tuple[ResearchCorpus, dict[str, Any]]:
        valid = {s.ref for s in fetched}
        by_ref = {s.ref: s for s in fetched}
        findings: list[Finding] = []
        seen_statements: set[tuple[int, str]] = set()
        dropped_refs = 0
        ungrounded_quotes = 0
        grounded_quotes = 0

        for raw in extraction.findings:
            if raw.source_ref not in valid:
                dropped_refs += 1
                continue
            statement = normalize_ws(raw.statement)
            if len(statement) < 8:
                continue
            key = (raw.source_ref, statement.lower())
            if key in seen_statements:
                continue
            seen_statements.add(key)
            quote = normalize_ws(raw.evidence_quote)
            grounded = bool(quote) and quote_is_grounded(quote, by_ref[raw.source_ref].excerpt)
            confidence = raw.confidence
            if quote and not grounded:
                ungrounded_quotes += 1
                quote = ""
                if confidence == "high":
                    confidence = "medium"
            elif grounded:
                grounded_quotes += 1
                quote = truncate(quote, 500)
            finding = Finding(
                id=f"F{len(findings) + 1}",
                source_ref=raw.source_ref,
                statement=truncate(statement, 700),
                finding_type=raw.finding_type,
                evidence_quote=quote,
                confidence=confidence,
                topics=[truncate(t, 40) for t in raw.topics[:4]],
            )
            findings.append(finding)
            if len(findings) >= 45:
                break

        if not findings:
            raise LLMValidationError(
                "The Researcher's extraction returned no findings grounded in valid retrieved sources; refusing to fabricate research."
            )

        # Exclude retrieved sources that yielded no grounded findings (e.g. irrelevant pages).
        # Re-number the remaining sources contiguously so citation refs stay [1..N].
        used_refs = {f.source_ref for f in findings}
        kept = [src for src in fetched if src.ref in used_refs]
        excluded = [src for src in fetched if src.ref not in used_refs]
        ref_map = {src.ref: idx for idx, src in enumerate(kept, start=1)}
        for finding in findings:
            finding.source_ref = ref_map[finding.source_ref]

        def remap_refs(old_refs: list[int]) -> list[int]:
            out: list[int] = []
            for r in old_refs:
                new_ref = ref_map.get(r)
                if new_ref is not None and new_ref not in out:
                    out.append(new_ref)
            return out

        key_facts: list[KeyFact] = []
        for kf in extraction.key_facts:
            refs = remap_refs(sanitize_refs(kf.source_refs, valid))
            stmt = normalize_ws(kf.statement)
            if stmt and refs:
                key_facts.append(KeyFact(statement=truncate(stmt, 600), source_refs=refs))
        supporting: list[SupportingEvidence] = []
        for se in extraction.supporting_evidence:
            refs = remap_refs(sanitize_refs(se.source_refs, valid))
            stmt = normalize_ws(se.statement)
            if stmt and refs:
                supporting.append(SupportingEvidence(statement=truncate(stmt, 600), source_refs=refs))
        contradictions: list[Contradiction] = []
        for c in extraction.contradictory_findings:
            refs = remap_refs(sanitize_refs(c.source_refs, valid))
            desc = normalize_ws(c.description)
            if desc and refs:
                contradictions.append(
                    Contradiction(
                        description=truncate(desc, 600),
                        source_refs=refs,
                        positions=[truncate(normalize_ws(p), 300) for p in c.positions[:4] if normalize_ws(p)],
                    )
                )
        limitations = [truncate(normalize_ws(x), 400) for x in extraction.limitations if normalize_ws(x)][:8]
        if ungrounded_quotes or dropped_refs:
            limitations.append(
                f"Research validation discarded {dropped_refs} finding(s) with invalid source references and removed {ungrounded_quotes} unverifiable quote(s)."
            )
        if excluded:
            limitations.append(
                f"Excluded {len(excluded)} retrieved source(s) with no grounded findings from the source list."
            )

        sources: list[ResearchSource] = []
        for old in kept:
            new_ref = ref_map[old.ref]
            old.findings = [f.model_dump(mode="json") for f in findings if f.source_ref == new_ref]
            data = old.to_dict()
            data["ref"] = new_ref
            sources.append(ResearchSource.model_validate(data))

        corpus = ResearchCorpus(
            topic="",  # filled by caller
            sources=sources,
            key_facts=key_facts[:15],
            supporting_evidence=supporting[:15],
            contradictory_findings=contradictions[:10],
            limitations=limitations,
            generated_at=datetime.now(timezone.utc),
        )
        meta = {
            "findings_count": len(findings),
            "valid_quotes": grounded_quotes,
            "ungrounded_quotes_removed": ungrounded_quotes,
            "invalid_ref_findings_dropped": dropped_refs,
            "excluded_sources_without_findings": len(excluded),
        }
        return corpus, meta

    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
    ) -> AgentResult:
        topic = state["user_topic"]
        audience = state.get("target_audience", "Software developers")
        style = state.get("writing_style", "Professional and analytical")
        target_words = int(state.get("target_word_count", 1500))
        run_id = state.get("run_id", "")

        if progress:
            await progress("Planning research questions and search queries with DeepSeek…", {})

        plan_result = await self.llm.complete_json(
            system_prompt=PLAN_SYSTEM,
            user_prompt=build_plan_user_prompt(topic, audience, style, target_words, date.today().isoformat()),
            schema=ResearchPlan,
            purpose="research_plan",
            tracer=tracer,
            run_id=run_id,
        )
        questions, queries = self._normalize_plan(plan_result.data, topic)
        if progress:
            await progress(
                f"Research plan ready: {len(questions)} questions, {len(queries)} search queries.",
                {"questions": [q.question for q in questions], "queries": queries},
            )

        try:
            if tracer is not None:
                async with tracer.span(
                    "tool:web_research",
                    "tool",
                    inputs={"topic": topic, "queries": queries, "providers": "keyless"},
                    metadata={"max_sources": self.settings.research_max_sources},
                ) as span:
                    fetched, diagnostics = await self.research_service.collect(topic, queries, progress=progress)
                    span.set_outputs(
                        {
                            "sources": [
                                {"ref": s.ref, "title": s.title, "url": s.url, "type": s.source_type} for s in fetched
                            ],
                            "diagnostics": diagnostics,
                        }
                    )
            else:
                fetched, diagnostics = await self.research_service.collect(topic, queries, progress=progress)
        except ResearchUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ResearchUnavailableError(f"Web research failed: {type(exc).__name__}: {exc}") from exc

        if not fetched:
            raise ResearchUnavailableError("Web research returned no usable sources.")

        source_inputs: list[dict[str, Any]] = []
        for src in fetched:
            d = src.to_dict()
            d.pop("findings", None)
            source_inputs.append(d)

        if progress:
            await progress(
                f"Extracting grounded findings from {len(fetched)} retrieved sources with DeepSeek…",
                {"sources": len(fetched)},
            )

        extract_result = await self.llm.complete_json(
            system_prompt=EXTRACT_SYSTEM,
            user_prompt=build_extract_user_prompt(
                topic, [q.model_dump(mode="json") for q in questions], source_inputs
            ),
            schema=ExtractionResult,
            purpose="extract_findings",
            tracer=tracer,
            run_id=run_id,
        )

        corpus, extract_meta = self._sanitize_extraction(extract_result.data, fetched)
        corpus.topic = topic
        corpus.research_questions = questions
        corpus.search_queries = queries
        corpus.research_diagnostics = diagnostics

        corpus_dict = corpus.model_dump(mode="json")
        summary = (
            f"Collected {len(corpus.sources)} real sources from {len({s.domain for s in corpus.sources})} domains "
            f"and extracted {extract_meta['findings_count']} grounded findings ({extract_meta['valid_quotes']} with verified verbatim quotes)."
        )
        details = {
            "sources_count": len(corpus.sources),
            "domains": sorted({s.domain for s in corpus.sources}),
            "findings_count": extract_meta["findings_count"],
            "valid_quotes": extract_meta["valid_quotes"],
            "questions_count": len(questions),
            "search_queries": queries,
            "providers": "keyless public search + official docs + RSS",
        }
        return AgentResult(
            updates={
                "research_corpus": corpus_dict,
                "research_questions": [q.model_dump(mode="json") for q in questions],
                "execution_metadata": {
                    **state.get("execution_metadata", {}),
                    **extract_meta,
                    "research_diagnostics": diagnostics,
                    "sources_count": len(corpus.sources),
                    "search_queries": queries,
                },
            },
            summary=summary,
            details=details,
            artifacts=[("research_corpus", corpus_dict)],
        )
