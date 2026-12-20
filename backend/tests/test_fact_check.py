"""Fact-check report tests: citation mapping, claim statuses, counts and approval thresholds."""
from __future__ import annotations

from app.agents.fact_checker import FactCheckerAgent
from app.core.text import extract_citation_numbers, unique_in_order
from app.schemas.factcheck import ClaimStatus, FactCheckReport
from tests.fakes import ScriptedLLM, standard_responses, state_through_outline


def test_claim_status_enum_values():
    assert [s.value for s in ClaimStatus] == ["VERIFIED", "PARTIALLY_SUPPORTED", "UNSUPPORTED", "CONTRADICTED"]


def test_extract_citation_numbers_supports_groups_and_ignores_non_citations():
    text = (
        "FastAPI supports async [1]. Django bundles an ORM [2, 4] and async views [2]. "
        "See [the docs](https://example.com) and [link text][ref] and version [not a number]. "
        "Repeated citation [1] should not create a duplicate entry. Benchmark caveats [3, 1]."
    )
    numbers = extract_citation_numbers(text)
    assert numbers == [1, 2, 4, 2, 1, 3, 1]
    assert unique_in_order(numbers) == [1, 2, 4, 3]
    assert extract_citation_numbers("No citations here, just [brackets] and [v2].") == []


async def _check(tmp_path, *, draft_markdown: str, raw_report: dict):
    llm = ScriptedLLM(standard_responses())
    state, _ = await state_through_outline(tmp_path, llm)
    state["current_draft"] = {
        "version": 1,
        "title": "Draft",
        "markdown": draft_markdown,
        "word_count": len(draft_markdown.split()),
        "revision_reason": "initial",
        "feedback": "",
    }
    llm.responses["fact_check"] = [raw_report]
    llm._counts["fact_check"] = 0
    result = await FactCheckerAgent(llm).run(state)  # type: ignore[arg-type]
    return result, FactCheckReport.model_validate(result.updates["fact_check_report"])


async def test_citation_mapping_counts_and_invalid_citation_detection(tmp_path):
    draft = (
        "FastAPI supports async [1]. Django includes an ORM [2]. "
        "Django has no async support [3]. Benchmarks are universal [1, 3]. "
        "A made-up claim cites a missing source [7]."
    )
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [1], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "docs [1]", "issue_type": "none"},
            {"claim": "Django includes an ORM.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "PARTIALLY_SUPPORTED", "explanation": "docs [2] support the ORM with extra bundled features", "issue_type": "overstated", "suggested_fix": "Say Django bundles an ORM and more."},
            {"claim": "Benchmarks are universal.", "cited_source_refs": [1, 3], "supporting_source_refs": [3], "status": "UNSUPPORTED", "explanation": "Source [3] explicitly says benchmarks should not be generalized.", "issue_type": "overstated", "suggested_fix": "Remove 'universal'."},
            {"claim": "Django has no async support.", "cited_source_refs": [3], "supporting_source_refs": [2], "status": "CONTRADICTED", "explanation": "Django docs [2] state async views and middleware are supported.", "issue_type": "contradicted", "suggested_fix": "Correct the claim using [2]."},
            {"claim": "A made-up claim.", "cited_source_refs": [7], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "unsupported", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "",
    }
    result, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    # Citation map: every valid cited number maps to itself
    assert report.citation_map == {"1": 1, "3": 3, "2": 2}
    assert report.invalid_citations == [7]
    unresolvable = [i for i in report.citation_issues if i.issue_type == "unresolvable_citation"]
    assert unresolvable and 7 in unresolvable[0].cited_source_refs
    assert all(r in {1, 2, 3, 4} for c in report.claims for r in c.cited_source_refs)
    # The claim citing [7] is deterministically downgraded from VERIFIED to UNSUPPORTED
    bad_claim = next(c for c in report.claims if "made-up" in c.claim)
    assert bad_claim.status == ClaimStatus.UNSUPPORTED
    assert bad_claim.issue_type == "incorrect_citation"

    assert report.total_claims == 5
    assert (report.verified, report.partially_supported, report.unsupported, report.contradicted) == (1, 1, 2, 1)
    assert report.approved is False
    assert report.overall_status == "requires_revision"
    assert report.revision_instructions
    assert any("Remove 'universal'" in r for r in report.revision_instructions)
    assert result.details["approved"] is False
    assert result.details["citation_issues"] == len(report.citation_issues)


async def test_approved_with_caveats_when_partially_supported_only(tmp_path):
    draft = "FastAPI supports async [1]. Django includes an ORM [2]."
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [1], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "docs [1]", "issue_type": "none"},
            {"claim": "Django includes an ORM.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "PARTIALLY_SUPPORTED", "explanation": "docs [2] list an ORM among several bundled features", "issue_type": "overstated", "suggested_fix": "Mention built-in auth and admin too."},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "Supported, with one mild caveat.",
    }
    _, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    assert report.approved is True
    assert report.overall_status == "verified_with_caveats"
    assert (report.verified, report.partially_supported, report.unsupported, report.contradicted) == (1, 1, 0, 0)
    assert report.citation_issues == []


async def test_fully_verified_report_is_approved(tmp_path):
    draft = "FastAPI supports async [1]. Django includes an ORM, admin and auth [2]."
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [1], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "docs [1]", "issue_type": "none"},
            {"claim": "Django includes an ORM, admin and auth.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "docs [2]", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "All claims verified.",
    }
    result, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    assert report.approved is True
    assert report.overall_status == "verified"
    assert report.citation_map == {"1": 1, "2": 2}
    assert report.invalid_citations == []
    assert report.revision_instructions == []
    assert result.summary.startswith("Approved draft v1")


async def test_claim_not_in_draft_is_flagged_and_cannot_be_verified(tmp_path):
    draft = "FastAPI supports async [1]. Django includes an ORM [2]."
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [1], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
            {"claim": "Django bundles a built-in GraphQL server.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
            {"claim": "Django includes an ORM.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "",
    }
    _, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    by_claim = {c.claim: c for c in report.claims}
    fabricated = by_claim["Django bundles a built-in GraphQL server."]
    assert fabricated.status == ClaimStatus.UNSUPPORTED
    assert fabricated.issue_type == "claim_not_in_draft"
    assert any(i.issue_type == "claim_not_in_draft" for i in report.citation_issues)
    assert report.approved is False
    assert report.overall_status == "requires_revision"


async def test_citation_mapping_mismatch_with_draft_sentence_is_flagged(tmp_path):
    draft = "FastAPI supports async [1]. Django includes an ORM [2]."
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
            {"claim": "Django includes an ORM.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "",
    }
    _, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    first = report.claims[0]
    assert first.status == ClaimStatus.PARTIALLY_SUPPORTED
    assert first.issue_type == "incorrect_citation"
    mismatch = [i for i in report.citation_issues if i.issue_type == "incorrect_citation"]
    assert mismatch and "[1]" in mismatch[0].details and "[2]" in mismatch[0].details
    assert report.approved is False


async def test_claim_mapped_to_citation_when_sentence_has_no_citation_is_flagged(tmp_path):
    draft = "FastAPI supports async. Django includes an ORM [2]."
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [1], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
            {"claim": "Django includes an ORM.", "cited_source_refs": [2], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "",
    }
    _, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    first = report.claims[0]
    assert first.status == ClaimStatus.PARTIALLY_SUPPORTED
    assert first.issue_type == "incorrect_citation"
    assert any(
        i.issue_type == "incorrect_citation" and "no inline citation" in i.details
        for i in report.citation_issues
    )
    assert report.approved is False


async def test_claim_coverage_gap_blocks_approval(tmp_path):
    draft = (
        "FastAPI supports async [1]. Django includes an ORM [2]. "
        "Rust enforces memory safety [3]. Kubernetes orchestrates container workloads [4]."
    )
    raw = {
        "claims": [
            {"claim": "FastAPI supports async.", "cited_source_refs": [1], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "",
    }
    _, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    assert report.total_claim_sentences == 4
    assert report.covered_claim_sentences == 1
    assert report.claim_coverage == 0.25
    assert len(report.uncovered_claim_sentences) == 3
    gap = [i for i in report.citation_issues if i.issue_type == "claim_coverage_gap"]
    assert gap and gap[0].suggested_fix
    assert report.approved is False
    assert report.overall_status == "requires_revision"


async def test_claim_limit_excess_is_disclosed(tmp_path):
    draft = "FastAPI supports async [1]."
    claim = {
        "claim": "FastAPI supports async.",
        "cited_source_refs": [1],
        "supporting_source_refs": [1],
        "status": "VERIFIED",
        "explanation": "",
        "issue_type": "none",
    }
    raw = {
        "claims": [dict(claim) for _ in range(32)],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "",
    }
    _, report = await _check(tmp_path, draft_markdown=draft, raw_report=raw)
    assert report.total_claims == 30
    assert report.dropped_claims == 2
    assert "not checked" in report.summary
