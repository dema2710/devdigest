"""Agent 4 — Fact-checker: verifies claims against the corpus and can reject drafts."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone

from app.agents.base import AgentResult, BaseAgent, ProgressFn, sanitize_refs, valid_refs
from app.core.text import (
    CITATION_RE,
    extract_citation_numbers,
    normalize_for_match,
    normalize_ws,
    strip_references_section,
    truncate,
    unique_in_order,
)
from app.graph.state import PipelineState
from app.llm.client import LLMClient, LLMValidationError
from app.prompts.fact_checker import FACT_CHECK_SYSTEM, build_fact_check_user_prompt
from app.schemas.factcheck import (
    CitationIssue,
    ClaimStatus,
    ClaimVerification,
    FactCheckLLMOutput,
    FactCheckReport,
)
from app.schemas.research import ResearchCorpus
from app.services.tracing import Tracer

MAX_CLAIMS_PER_PASS = 30
MIN_CLAIM_COVERAGE_TOKENS = 3
CLAIM_MATCH_BIGRAM_THRESHOLD = 0.6
CLAIM_COVERAGE_MIN_THRESHOLD = 0.5
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+|\n+")


@dataclass
class _DraftSegment:
    text: str
    tokens: list[str]
    citations: list[int]
    sentence_indices: list[int]


def _match_text(text: str) -> str:
    """Normalize text for claim/draft comparison (citations removed, Unicode-aware)."""
    return normalize_for_match(CITATION_RE.sub(" ", text or ""))


def _match_tokens(text: str) -> list[str]:
    return [t for t in _match_text(text).split() if t]


def _score_tokens(claim_tokens: list[str], target_tokens: list[str]) -> tuple[float, float]:
    """Return (unigram coverage, bigram coverage) of claim tokens inside target tokens."""
    if not claim_tokens or not target_tokens:
        return 0.0, 0.0
    target_set = set(target_tokens)
    uni = sum(1 for t in claim_tokens if t in target_set) / len(claim_tokens)
    if len(claim_tokens) < 2:
        return uni, uni
    target_bigrams = set(zip(target_tokens, target_tokens[1:]))
    claim_bigrams = list(zip(claim_tokens, claim_tokens[1:]))
    bi = sum(1 for bg in claim_bigrams if bg in target_bigrams) / len(claim_bigrams)
    return uni, bi


def _split_draft(markdown: str) -> tuple[list[dict], list[_DraftSegment]]:
    """Split the draft into sentences and searchable single/pair segments with citations."""
    body = strip_references_section(markdown or "")
    sentences: list[dict] = []
    for raw in _SENTENCE_SPLIT_RE.split(body):
        text = normalize_ws(raw)
        if not text:
            continue
        sentences.append(
            {
                "text": text,
                "tokens": _match_tokens(text),
                "citations": unique_in_order(extract_citation_numbers(text)),
            }
        )
    segments: list[_DraftSegment] = []
    for i, sentence in enumerate(sentences):
        if sentence["tokens"]:
            segments.append(
                _DraftSegment(sentence["text"], sentence["tokens"], list(sentence["citations"]), [i])
            )
    # Claims occasionally span two adjacent sentences; allow pair segments as fallback matches.
    for i in range(len(sentences) - 1):
        first, second = sentences[i], sentences[i + 1]
        if first["tokens"] and second["tokens"]:
            segments.append(
                _DraftSegment(
                    f"{first['text']} {second['text']}",
                    first["tokens"] + second["tokens"],
                    unique_in_order(first["citations"] + second["citations"]),
                    [i, i + 1],
                )
            )
    return sentences, segments


def _locate_claim(claim_text: str, segments: list[_DraftSegment]) -> _DraftSegment | None:
    """Find the draft segment that best matches an extracted claim, or None if absent."""
    claim_tokens = _match_tokens(claim_text)
    claim_norm = _match_text(claim_text)
    if not claim_tokens:
        return None
    best: tuple[float, int, _DraftSegment] | None = None
    for segment in segments:
        if claim_norm and claim_norm in _match_text(segment.text):
            return segment
        uni, bi = _score_tokens(claim_tokens, segment.tokens)
        if bi < CLAIM_MATCH_BIGRAM_THRESHOLD and not (len(claim_tokens) <= 3 and uni == 1.0):
            continue
        score = round(0.7 * bi + 0.3 * uni, 4)
        if best is None or score > best[0] or (score == best[0] and len(segment.tokens) < best[1]):
            best = (score, len(segment.tokens), segment)
    return best[2] if best else None


class FactCheckerAgent(BaseAgent):
    name = "fact_checker"
    label = "Fact-checker"

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def _build_report(
        self,
        raw: FactCheckLLMOutput,
        *,
        draft: dict,
        corpus: ResearchCorpus,
        valid: set[int],
        cited_in_draft: list[int],
        invalid_in_draft: list[int],
    ) -> FactCheckReport:
        claims: list[ClaimVerification] = []
        citation_issues: list[CitationIssue] = []
        seen_issue_keys: set[tuple] = set()
        sentences, segments = _split_draft(draft.get("markdown", ""))
        coverage_candidates = {
            i
            for i, sentence in enumerate(sentences)
            if sentence["citations"] and len(sentence["tokens"]) >= MIN_CLAIM_COVERAGE_TOKENS
        }
        covered_indices: set[int] = set()
        dropped_claims = max(0, len(raw.claims) - MAX_CLAIMS_PER_PASS)

        def add_issue(issue: CitationIssue) -> None:
            key = (issue.claim_id, issue.issue_type, tuple(issue.cited_source_refs), issue.details.lower()[:120])
            if key in seen_issue_keys:
                return
            seen_issue_keys.add(key)
            citation_issues.append(issue)

        for index, item in enumerate(raw.claims[:MAX_CLAIMS_PER_PASS], start=1):
            claim_text = normalize_ws(item.claim)
            if len(claim_text) < 5:
                dropped_claims += 1
                continue
            claim_id = f"C{index}"
            raw_cited = [int(r) for r in item.cited_source_refs]
            invalid_cited = [r for r in raw_cited if r not in valid]
            cited = sanitize_refs(raw_cited, valid)
            support = sanitize_refs(item.supporting_source_refs, valid)
            status = item.status
            issue_type = item.issue_type
            explanation = normalize_ws(item.explanation)
            fix = normalize_ws(item.suggested_fix)
            matched = _locate_claim(claim_text, segments)
            claim_in_draft = matched is not None
            if matched is not None:
                for sentence_index in matched.sentence_indices:
                    if sentence_index in coverage_candidates:
                        covered_indices.add(sentence_index)

            if invalid_cited:
                add_issue(
                    CitationIssue(
                        claim_id=claim_id,
                        claim=claim_text,
                        issue_type="unresolvable_citation",
                        cited_source_refs=invalid_cited,
                        details=f"Citation(s) {invalid_cited} do not correspond to any source in the research corpus (valid refs: {sorted(valid)}).",
                        suggested_fix=fix or "Replace the nonexistent citation with a supporting corpus source or remove the claim.",
                    )
                )
                if status in (ClaimStatus.VERIFIED, ClaimStatus.PARTIALLY_SUPPORTED):
                    status = ClaimStatus.UNSUPPORTED
                issue_type = "incorrect_citation"
                explanation = (explanation + " The cited source number does not exist in the corpus.").strip()
                fix = fix or "Cite an existing corpus source that supports the claim, or remove it."

            if not claim_in_draft:
                # Deterministic guard: the report must not verify a claim that is not in the draft.
                add_issue(
                    CitationIssue(
                        claim_id=claim_id,
                        claim=claim_text,
                        issue_type="claim_not_in_draft",
                        cited_source_refs=cited,
                        details=(
                            "The extracted claim text could not be located in the draft: "
                            f"“{truncate(claim_text, 200)}”"
                        ),
                        suggested_fix=fix or "Remove this claim from the report or extract the exact claim text from the draft.",
                    )
                )
                status = ClaimStatus.UNSUPPORTED
                issue_type = "claim_not_in_draft"
                explanation = (explanation + " The claim text could not be located in the draft.").strip()
                fix = fix or "Only verify claims that actually appear in the draft."

            if not cited:
                add_issue(
                    CitationIssue(
                        claim_id=claim_id,
                        claim=claim_text,
                        issue_type="missing_citation",
                        cited_source_refs=[],
                        details=f"Factual claim has no inline citation: “{truncate(claim_text, 200)}”",
                        suggested_fix=fix or "Add [n] pointing to a corpus source that directly supports this claim, or soften/remove it.",
                    )
                )
                if status == ClaimStatus.VERIFIED:
                    status = ClaimStatus.PARTIALLY_SUPPORTED
                if issue_type == "none":
                    issue_type = "missing_citation"
                fix = fix or "Add an inline citation [n] to a corpus source that directly supports this claim."

            if claim_in_draft and cited and matched is not None:
                # Deterministic citation mapping: compare the report's cited refs with the
                # inline citation marker(s) actually attached to the matched draft sentence.
                nearby = matched.citations
                if nearby and not (set(cited) & set(nearby)):
                    add_issue(
                        CitationIssue(
                            claim_id=claim_id,
                            claim=claim_text,
                            issue_type="incorrect_citation",
                            cited_source_refs=cited,
                            details=(
                                f"The claim appears in the draft with citation(s) {nearby}, "
                                f"but the report maps it to {cited}."
                            ),
                            suggested_fix=fix or f"Map this claim to the inline citation(s) in the draft ({nearby}).",
                        )
                    )
                    if status == ClaimStatus.VERIFIED:
                        status = ClaimStatus.PARTIALLY_SUPPORTED
                    issue_type = "incorrect_citation"
                    fix = fix or f"Map this claim to the inline citation(s) in the draft ({nearby})."
                elif not nearby:
                    add_issue(
                        CitationIssue(
                            claim_id=claim_id,
                            claim=claim_text,
                            issue_type="incorrect_citation",
                            cited_source_refs=cited,
                            details=(
                                "The matching draft sentence contains no inline citation, "
                                f"but the report maps this claim to {cited}."
                            ),
                            suggested_fix=fix or "Add an inline citation to the draft sentence or remove this citation from the report.",
                        )
                    )
                    if status == ClaimStatus.VERIFIED:
                        status = ClaimStatus.PARTIALLY_SUPPORTED
                    issue_type = "incorrect_citation"
                    fix = fix or "Add an inline citation to the draft sentence or remove this citation from the report."

            if status == ClaimStatus.VERIFIED:
                if not support:
                    status = ClaimStatus.PARTIALLY_SUPPORTED
                    explanation = (
                        explanation + " No specific corpus finding was mapped as supporting this claim, so it cannot be marked VERIFIED."
                    ).strip()
                    if issue_type == "none":
                        issue_type = "overstated"
                    fix = fix or "Attribute the claim to a specific corpus finding or soften it to match the evidence."
                elif cited and not (set(cited) & set(support)):
                    add_issue(
                        CitationIssue(
                            claim_id=claim_id,
                            claim=claim_text,
                            issue_type="incorrect_citation",
                            cited_source_refs=cited,
                            details=f"Cited source(s) {cited} do not match the corpus source(s) {support} that support this claim.",
                            suggested_fix=fix or f"Cite {support} instead of {cited}, or revise the claim to match the cited source.",
                        )
                    )
                    status = ClaimStatus.PARTIALLY_SUPPORTED
                    issue_type = "incorrect_citation"
                    fix = fix or f"Update the inline citation to {support}."

            if status == ClaimStatus.CONTRADICTED and issue_type == "none":
                issue_type = "contradicted"
            elif status == ClaimStatus.UNSUPPORTED and issue_type == "none":
                issue_type = "unsupported"
            elif status == ClaimStatus.PARTIALLY_SUPPORTED and issue_type == "none":
                issue_type = "overstated" if not fix else issue_type

            claims.append(
                ClaimVerification(
                    id=claim_id,
                    claim=truncate(claim_text, 600),
                    section=normalize_ws(item.section)[:120],
                    cited_source_refs=cited,
                    supporting_source_refs=support,
                    status=status,
                    explanation=explanation,
                    issue_type=issue_type,
                    suggested_fix=fix,
                )
            )

        claim_ids = {c.id for c in claims}
        # Merge LLM-reported citation issues (they may catch subtle wrong-citation cases).
        for issue in raw.citation_issues[:20]:
            raw_refs = [int(r) for r in issue.cited_source_refs]
            if issue.issue_type == "unresolvable_citation":
                refs = raw_refs
            else:
                refs = sanitize_refs(raw_refs, valid)
            claim_id = issue.claim_id if issue.claim_id in claim_ids else None
            details = normalize_ws(issue.details)
            if not details:
                continue
            # Avoid duplicating the deterministic missing_citation issue for the same claim.
            if issue.issue_type == "missing_citation":
                matched = next((c for c in claims if normalize_ws(issue.claim) and normalize_ws(issue.claim).lower() in c.claim.lower()), None)
                if matched is not None and any(
                    ci.claim_id == matched.id and ci.issue_type == "missing_citation" for ci in citation_issues
                ):
                    continue
                claim_id = claim_id or (matched.id if matched else None)
            add_issue(
                CitationIssue(
                    claim_id=claim_id,
                    claim=truncate(normalize_ws(issue.claim), 400),
                    issue_type=issue.issue_type,
                    cited_source_refs=refs,
                    details=details,
                    suggested_fix=normalize_ws(issue.suggested_fix),
                )
            )

        # Any invalid citation marker anywhere in the draft is a blocking issue.
        already_flagged = {
            r for ci in citation_issues if ci.issue_type == "unresolvable_citation" for r in ci.cited_source_refs
        }
        for bad_ref in invalid_in_draft:
            if bad_ref in already_flagged:
                continue
            add_issue(
                CitationIssue(
                    claim_id=None,
                    claim="",
                    issue_type="unresolvable_citation",
                    cited_source_refs=[bad_ref],
                    details=f"The draft cites [{bad_ref}], but the corpus only contains source refs {sorted(valid)}.",
                    suggested_fix=f"Replace [{bad_ref}] with a valid source ref or remove the unsupported statement.",
                )
            )

        # Deterministic claim coverage: every citation-bearing sentence in the draft should be
        # represented by at least one extracted claim. A low ratio is a blocking issue.
        total_claim_sentences = len(coverage_candidates)
        covered_claim_sentences = len(covered_indices & coverage_candidates)
        claim_coverage = (
            covered_claim_sentences / total_claim_sentences if total_claim_sentences else 1.0
        )
        uncovered_claim_sentences = [
            truncate(sentences[i]["text"], 240)
            for i in sorted(coverage_candidates - covered_indices)
        ][:12]
        if total_claim_sentences and claim_coverage < CLAIM_COVERAGE_MIN_THRESHOLD:
            example = uncovered_claim_sentences[0] if uncovered_claim_sentences else ""
            add_issue(
                CitationIssue(
                    claim_id=None,
                    claim="",
                    issue_type="claim_coverage_gap",
                    cited_source_refs=[],
                    details=(
                        f"Draft v{int(draft.get('version', 1))}: only {covered_claim_sentences} of "
                        f"{total_claim_sentences} citation-bearing sentences are covered by extracted claims "
                        f"({claim_coverage:.0%}); e.g. “{example}”"
                    ),
                    suggested_fix=(
                        "Extract and verify the remaining cited factual claims, or remove/soften unsupported statements."
                    ),
                )
            )

        counts = Counter(c.status for c in claims)
        verified = counts.get(ClaimStatus.VERIFIED, 0)
        partial = counts.get(ClaimStatus.PARTIALLY_SUPPORTED, 0)
        unsupported = counts.get(ClaimStatus.UNSUPPORTED, 0)
        contradicted = counts.get(ClaimStatus.CONTRADICTED, 0)

        approved = len(claims) > 0 and unsupported == 0 and contradicted == 0 and len(citation_issues) == 0
        if approved and partial == 0:
            overall = "verified"
        elif approved:
            overall = "verified_with_caveats"
        else:
            overall = "requires_revision"

        instructions: list[str] = []
        seen_instructions: set[str] = set()

        def add_instruction(text: str) -> None:
            t = normalize_ws(text)
            if t and t.lower() not in seen_instructions:
                seen_instructions.add(t.lower())
                instructions.append(t)

        for item in raw.revision_instructions:
            add_instruction(str(item))
        for c in claims:
            if c.status != ClaimStatus.VERIFIED:
                add_instruction(
                    f"[{c.status.value}] “{truncate(c.claim, 200)}” — {c.suggested_fix or c.explanation or 'Revise or remove this claim.'}"
                )
        for ci in citation_issues:
            add_instruction(
                f"[{ci.issue_type}] {ci.details} {ci.suggested_fix}".strip()
            )
        if not claims:
            add_instruction(
                "The draft contained no extractable factual claims. Add verifiable, cited factual content that answers the research question."
            )

        if raw.summary:
            summary = normalize_ws(raw.summary)
        elif approved:
            summary = f"All {len(claims)} checked claims are supported by the corpus" + (
                f" ({partial} with minor caveats)." if partial else "."
            )
        else:
            summary = (
                f"{len(claims)} claims checked: {verified} verified, {partial} partially supported, "
                f"{unsupported} unsupported, {contradicted} contradicted; {len(citation_issues)} citation issue(s)."
            )
        if not approved:
            summary = (
                f"Revision required. {summary} "
                f"({verified} verified, {partial} partially supported, {unsupported} unsupported, {contradicted} contradicted, {len(citation_issues)} citation issue(s))."
            )
        if dropped_claims:
            summary = (
                f"{summary} {dropped_claims} extracted claim(s) were not checked "
                f"(per-pass limit: {MAX_CLAIMS_PER_PASS})."
            ).strip()

        return FactCheckReport(
            draft_version=int(draft.get("version", 1)),
            checked_at=datetime.now(timezone.utc),
            total_claims=len(claims),
            verified=verified,
            partially_supported=partial,
            unsupported=unsupported,
            contradicted=contradicted,
            claims=claims,
            citation_issues=citation_issues,
            revision_instructions=instructions[:30],
            overall_status=overall,
            approved=approved,
            summary=summary,
            citation_map={str(n): n for n in cited_in_draft if n in valid},
            invalid_citations=invalid_in_draft,
            dropped_claims=dropped_claims,
            claim_coverage=round(claim_coverage, 3),
            covered_claim_sentences=covered_claim_sentences,
            total_claim_sentences=total_claim_sentences,
            uncovered_claim_sentences=uncovered_claim_sentences,
        )

    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
        draft_override: dict | None = None,
        purpose: str = "fact_check",
    ) -> AgentResult:
        draft = draft_override or state.get("current_draft")
        corpus_dict = state.get("research_corpus")
        if not draft or not corpus_dict:
            raise LLMValidationError("Fact-checker requires a draft and a research corpus.")
        corpus = ResearchCorpus.model_validate(corpus_dict)
        valid = set(valid_refs(corpus_dict))
        markdown = draft.get("markdown", "")
        cited_in_draft = unique_in_order(extract_citation_numbers(markdown))
        invalid_in_draft = [n for n in cited_in_draft if n not in valid]

        if progress:
            prefix = "Post-edit fact-checking" if purpose != "fact_check" else "Fact-checking"
            await progress(
                f"{prefix} draft v{draft.get('version', 1)}: extracting claims and verifying them against {len(valid)} sources…",
                {"draft_version": draft.get("version", 1)},
            )

        result = await self.llm.complete_json(
            system_prompt=FACT_CHECK_SYSTEM,
            user_prompt=build_fact_check_user_prompt(
                topic=state["user_topic"],
                draft_version=int(draft.get("version", 1)),
                draft_markdown=markdown,
                corpus=corpus_dict,
                valid_refs=sorted(valid),
                cited_refs_in_draft=cited_in_draft,
            ),
            schema=FactCheckLLMOutput,
            purpose=purpose,
            tracer=tracer,
            run_id=state.get("run_id", ""),
        )

        report = self._build_report(
            result.data,
            draft=draft,
            corpus=corpus,
            valid=valid,
            cited_in_draft=cited_in_draft,
            invalid_in_draft=invalid_in_draft,
        )
        payload = report.model_dump(mode="json")
        history = list(state.get("fact_check_history") or [])
        history.append(payload)

        if report.approved:
            summary = (
                f"Approved draft v{report.draft_version}: {report.verified}/{report.total_claims} claims verified"
                + (f", {report.partially_supported} partially supported." if report.partially_supported else ".")
            )
        else:
            summary = (
                f"Rejected draft v{report.draft_version}: {report.verified}/{report.total_claims} verified, "
                f"{report.unsupported} unsupported, {report.contradicted} contradicted, {len(report.citation_issues)} citation issue(s)."
            )

        details = {
            "draft_version": report.draft_version,
            "approved": report.approved,
            "overall_status": report.overall_status,
            "total_claims": report.total_claims,
            "verified": report.verified,
            "partially_supported": report.partially_supported,
            "unsupported": report.unsupported,
            "contradicted": report.contradicted,
            "citation_issues": len(report.citation_issues),
            "revision_instructions": report.revision_instructions[:8],
            "invalid_citations": report.invalid_citations,
            "dropped_claims": report.dropped_claims,
            "claim_coverage": report.claim_coverage,
            "covered_claim_sentences": report.covered_claim_sentences,
            "total_claim_sentences": report.total_claim_sentences,
        }
        return AgentResult(
            updates={
                "fact_check_report": payload,
                "fact_check_history": history,
                "pipeline_status": "running",
            },
            summary=summary,
            details=details,
            artifacts=[("fact_check_report", payload)],
        )
