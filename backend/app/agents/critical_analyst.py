"""Critical Analyst: compares positions, conflicts and evidence quality."""
from __future__ import annotations

from app.agents.base import AgentResult, BaseAgent, ProgressFn, sanitize_refs, valid_refs
from app.graph.state import PipelineState
from app.llm.client import LLMClient, LLMValidationError
from app.prompts.critical_analyst import CRITICAL_SYSTEM, build_critical_user_prompt
from app.schemas.analysis import (
    Argument,
    ConditionalConclusion,
    Conflict,
    CriticalAnalysis,
    FactOpinionItem,
    PositionAnalysis,
)
from app.schemas.research import ResearchCorpus
from app.services.tracing import Tracer
from app.core.text import normalize_ws, truncate


class CriticalAnalystAgent(BaseAgent):
    name = "critical_analysis"
    label = "Critical Analyst"

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
    ) -> AgentResult:
        if not state.get("research_corpus"):
            raise LLMValidationError("Critical Analyst requires a research corpus.")
        topic = state["user_topic"]
        audience = state.get("target_audience", "Software developers")
        corpus_dict = state["research_corpus"]
        corpus = ResearchCorpus.model_validate(corpus_dict)
        valid = set(valid_refs(corpus_dict))

        if progress:
            await progress("Comparing positions, conflicts and evidence quality…", {})

        result = await self.llm.complete_json(
            system_prompt=CRITICAL_SYSTEM,
            user_prompt=build_critical_user_prompt(topic, audience, corpus_dict),
            schema=CriticalAnalysis,
            purpose="critical_analysis",
            tracer=tracer,
            run_id=state.get("run_id", ""),
        )
        raw = result.data

        positions: list[PositionAnalysis] = []
        dropped_arguments = 0
        for pos in raw.positions:
            args: list[Argument] = []
            for arg in pos.arguments:
                refs = sanitize_refs(arg.source_refs, valid)
                if not refs:
                    dropped_arguments += 1
                    continue
                args.append(
                    Argument(
                        claim=normalize_ws(arg.claim),
                        reasoning=normalize_ws(arg.reasoning),
                        source_refs=refs,
                        evidence_strength=arg.evidence_strength,
                        evidence_type=truncate(normalize_ws(arg.evidence_type), 60),
                    )
                )
            pos_refs = sanitize_refs(pos.source_refs, valid)
            for arg in args:
                for r in arg.source_refs:
                    if r not in pos_refs:
                        pos_refs.append(r)
            if not pos_refs:
                continue
            positions.append(
                PositionAnalysis(
                    label=truncate(normalize_ws(pos.label), 120),
                    summary=normalize_ws(pos.summary),
                    best_case=normalize_ws(pos.best_case),
                    arguments=args,
                    weaknesses=[normalize_ws(w) for w in pos.weaknesses if normalize_ws(w)][:6],
                    source_refs=sorted(pos_refs),
                )
            )

        conflicts: list[Conflict] = []
        for c in raw.conflicts:
            refs = sanitize_refs(c.source_refs, valid)
            if not normalize_ws(c.issue):
                continue
            if not refs:
                # A conflict without traceable evidence is not useful for an evidence-based analysis.
                continue
            conflicts.append(
                Conflict(
                    issue=normalize_ws(c.issue),
                    position_a=normalize_ws(c.position_a),
                    position_b=normalize_ws(c.position_b),
                    source_refs=refs,
                    assessment=normalize_ws(c.assessment),
                    possible_resolution=normalize_ws(c.possible_resolution),
                )
            )

        fact_opinion: list[FactOpinionItem] = []
        for item in raw.fact_vs_opinion:
            refs = sanitize_refs(item.source_refs, valid)
            if not refs or not normalize_ws(item.statement):
                continue
            fact_opinion.append(
                FactOpinionItem(
                    statement=truncate(normalize_ws(item.statement), 500),
                    classification=item.classification,
                    source_refs=refs,
                    note=normalize_ws(item.note),
                )
            )

        conclusions: list[ConditionalConclusion] = []
        for cc in raw.conditional_conclusions:
            refs = sanitize_refs(cc.source_refs, valid)
            if not refs or not normalize_ws(cc.condition) or not normalize_ws(cc.conclusion):
                continue
            conclusions.append(
                ConditionalConclusion(
                    condition=normalize_ws(cc.condition),
                    conclusion=normalize_ws(cc.conclusion),
                    source_refs=refs,
                )
            )

        if not positions:
            raise LLMValidationError("Critical analysis produced no positions backed by valid sources.")
        if not conclusions:
            raise LLMValidationError("Critical analysis produced no conditional conclusions backed by valid sources.")
        if not normalize_ws(raw.synthesis):
            raise LLMValidationError("Critical analysis produced an empty synthesis.")

        analysis = CriticalAnalysis(
            topic=topic,
            positions=positions,
            agreements=[normalize_ws(a) for a in raw.agreements if normalize_ws(a)][:8],
            conflicts=conflicts[:8],
            evidence_quality=raw.evidence_quality,
            limitations=[normalize_ws(x) for x in raw.limitations if normalize_ws(x)][:8],
            fact_vs_opinion=fact_opinion[:12],
            conditional_conclusions=conclusions[:8],
            synthesis=normalize_ws(raw.synthesis),
        )
        payload = analysis.model_dump(mode="json")
        summary = (
            f"Analyzed {len(analysis.positions)} positions, {len(analysis.conflicts)} conflict(s) and "
            f"{len(analysis.conditional_conclusions)} conditional conclusion(s); evidence quality: {analysis.evidence_quality.overall}."
        )
        details = {
            "positions": [p.label for p in analysis.positions],
            "conflicts": len(analysis.conflicts),
            "conditional_conclusions": len(analysis.conditional_conclusions),
            "evidence_quality": analysis.evidence_quality.overall,
            "dropped_uncited_arguments": dropped_arguments,
        }
        return AgentResult(
            updates={"critical_analysis": payload},
            summary=summary,
            details=details,
            artifacts=[("critical_analysis", payload)],
        )
