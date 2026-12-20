"""Unit tests for each specialized agent (mocked DeepSeek + fake research)."""
from __future__ import annotations

import copy

import pytest

from app.agents.critical_analyst import CriticalAnalystAgent
from app.agents.editor import EditorAgent
from app.agents.fact_checker import FactCheckerAgent
from app.agents.outliner import OutlinerAgent
from app.agents.researcher import ResearcherAgent
from app.agents.seo_agent import SEOAgent
from app.agents.writer import WriterAgent
from app.core.text import count_words, extract_citation_numbers
from app.services.article import compose_final_markdown
from app.graph.state import initial_state
from app.llm.client import LLMValidationError
from app.services.research.service import ResearchService
from app.services.research.types import ResearchUnavailableError
from tests.fakes import (
    DEFAULT_TOPIC,
    FakeFetcher,
    FakeSearchProvider,
    ScriptedLLM,
    critical_analysis_payload,
    editor_payload,
    extraction_payload,
    fact_check_approved_payload,
    fact_check_rejected_payload,
    make_settings,
    outline_payload,
    research_plan_payload,
    seo_payload,
    standard_responses,
    state_through_outline,
    writer_initial_payload,
    writer_revised_payload,
)


def _base_state() -> dict:
    return dict(
        initial_state(
            run_id="agent-unit",
            user_topic=DEFAULT_TOPIC,
            target_audience="Software developers",
            target_word_count=1500,
            writing_style="Professional and analytical",
            max_revisions=3,
        )
    )


async def _state_after_researcher(tmp_path, llm):
    settings = make_settings(tmp_path)
    agent = ResearcherAgent(
        llm, settings, ResearchService(settings, provider_factory=lambda t, c: [FakeSearchProvider()], fetcher=FakeFetcher())
    )
    state = _base_state()
    result = await agent.run(state)
    state.update(result.updates)
    return state, settings


# ------------------------------------------------------------------ Researcher
async def test_researcher_agent_builds_grounded_corpus(tmp_path):
    llm = ScriptedLLM({"research_plan": [research_plan_payload()], "extract_findings": [extraction_payload()]})
    state, settings = await _state_after_researcher(tmp_path, llm)
    corpus = state["research_corpus"]
    assert corpus["topic"] == DEFAULT_TOPIC
    assert len(corpus["sources"]) == 4
    assert [s["ref"] for s in corpus["sources"]] == [1, 2, 3, 4]
    assert corpus["sources"][0]["source_type"] == "official_docs"
    assert len(corpus["research_questions"]) == 3
    assert len(corpus["search_queries"]) == 4
    findings = [f for s in corpus["sources"] for f in s["findings"]]
    assert len(findings) == 7
    assert [f["id"] for f in findings] == [f"F{i}" for i in range(1, 8)]
    valid_refs = {s["ref"] for s in corpus["sources"]}
    assert all(f["source_ref"] in valid_refs for f in findings)
    assert all(f["evidence_quote"] for f in findings)
    # Every verbatim quote really occurs in its source's excerpt
    by_ref = {s["ref"]: s["excerpt"] for s in corpus["sources"]}
    for finding in findings:
        assert finding["evidence_quote"] in by_ref[finding["source_ref"]]
    assert corpus["contradictory_findings"] and corpus["limitations"]
    assert "research_diagnostics" in state["execution_metadata"]
    # The plan prompt is separate from extraction prompt
    assert llm.calls_for("research_plan")[0]["system_prompt"] != llm.calls_for("extract_findings")[0]["system_prompt"]


async def test_researcher_discards_invalid_refs_and_ungrounded_quotes(tmp_path):
    extraction = extraction_payload()
    extraction["findings"].append(
        {
            "source_ref": 99,
            "statement": "This finding cites a source that does not exist.",
            "finding_type": "fact",
            "evidence_quote": "",
            "confidence": "high",
        }
    )
    extraction["findings"].append(
        {
            "source_ref": 1,
            "statement": "FastAPI is one hundred times faster than every alternative.",
            "finding_type": "benchmark",
            "evidence_quote": "FastAPI is 100x faster than every alternative framework on earth.",
            "confidence": "high",
        }
    )
    extraction["key_facts"].append({"statement": "Hallucinated key fact", "source_refs": [99]})
    llm = ScriptedLLM({"research_plan": [research_plan_payload()], "extract_findings": [extraction]})
    state, _ = await _state_after_researcher(tmp_path, llm)
    corpus = state["research_corpus"]
    findings = [f for s in corpus["sources"] for f in s["findings"]]
    assert all(f["source_ref"] != 99 for f in findings)
    bad = next(f for f in findings if "one hundred times" in f["statement"])
    assert bad["evidence_quote"] == ""  # ungrounded quote removed
    assert bad["confidence"] == "medium"  # high downgraded without a verified quote
    assert all(kf["statement"] != "Hallucinated key fact" for kf in corpus["key_facts"])
    assert any("discarded 1 finding" in lim for lim in corpus["limitations"])
    assert state["execution_metadata"]["ungrounded_quotes_removed"] == 1
    assert state["execution_metadata"]["invalid_ref_findings_dropped"] == 1


async def test_researcher_fails_honestly_when_no_sources_available(tmp_path):
    settings = make_settings(tmp_path)
    service = ResearchService(
        settings, provider_factory=lambda t, c: [FakeSearchProvider(urls=[])], fetcher=FakeFetcher()
    )
    llm = ScriptedLLM({"research_plan": [research_plan_payload()]})
    agent = ResearcherAgent(llm, settings, service)
    with pytest.raises(ResearchUnavailableError):
        await agent.run(_base_state())  # type: ignore[arg-type]
    assert len(llm.calls_for("extract_findings")) == 0


async def test_researcher_raises_when_extraction_has_no_valid_findings(tmp_path):
    extraction = extraction_payload()
    for finding in extraction["findings"]:
        finding["source_ref"] = 99  # everything invalid
    llm = ScriptedLLM({"research_plan": [research_plan_payload()], "extract_findings": [extraction]})
    settings = make_settings(tmp_path)
    agent = ResearcherAgent(
        llm, settings, ResearchService(settings, provider_factory=lambda t, c: [FakeSearchProvider()], fetcher=FakeFetcher())
    )
    with pytest.raises(LLMValidationError) as exc_info:
        await agent.run(_base_state())  # type: ignore[arg-type]
    assert "refusing to fabricate" in str(exc_info.value).lower()


# ------------------------------------------------------------- Critical Analyst
async def test_critical_analyst_sanitizes_unsupported_refs(tmp_path):
    critical = copy.deepcopy(critical_analysis_payload())
    critical["positions"][0]["arguments"].append(
        {"claim": "Uncited argument", "reasoning": "No source.", "source_refs": [99], "evidence_strength": "strong", "evidence_type": "opinion"}
    )
    critical["conflicts"].append(
        {"issue": "Untraceable conflict", "position_a": "A", "position_b": "B", "source_refs": [77], "assessment": "", "possible_resolution": ""}
    )
    critical["conditional_conclusions"].append(
        {"condition": "never", "conclusion": "invalid", "source_refs": [55]}
    )
    llm = ScriptedLLM(
        {
            "research_plan": [research_plan_payload()],
            "extract_findings": [extraction_payload()],
            "critical_analysis": [critical],
        }
    )
    state, _ = await _state_after_researcher(tmp_path, llm)
    result = await CriticalAnalystAgent(llm).run(state)  # type: ignore[arg-type]
    analysis = result.updates["critical_analysis"]
    assert analysis["topic"] == DEFAULT_TOPIC
    all_refs = set()
    for pos in analysis["positions"]:
        all_refs.update(pos["source_refs"])
        for arg in pos["arguments"]:
            all_refs.update(arg["source_refs"])
            assert arg["claim"] != "Uncited argument"
    for c in analysis["conflicts"]:
        assert "Untraceable conflict" not in c["issue"]
        all_refs.update(c["source_refs"])
    for cc in analysis["conditional_conclusions"]:
        all_refs.update(cc["source_refs"])
        assert cc["condition"] != "never"
    assert all_refs <= {1, 2, 3, 4}
    assert len(analysis["positions"]) == 2
    assert len(analysis["conditional_conclusions"]) >= 2
    assert result.details["dropped_uncited_arguments"] == 1


# --------------------------------------------------------------------- Outliner
async def test_outliner_requires_at_least_two_sections(tmp_path):
    bad_outline = copy.deepcopy(outline_payload())
    bad_outline["sections"] = bad_outline["sections"][:2]
    bad_outline["sections"][1]["title"] = "   "  # skipped during sanitization -> fewer than two valid sections
    llm = ScriptedLLM(
        {
            "research_plan": [research_plan_payload()],
            "extract_findings": [extraction_payload()],
            "critical_analysis": [critical_analysis_payload()],
            "outline": [bad_outline],
        }
    )
    state, _ = await _state_after_researcher(tmp_path, llm)
    r2 = await CriticalAnalystAgent(llm).run(state)  # type: ignore[arg-type]
    state.update(r2.updates)
    with pytest.raises(LLMValidationError):
        await OutlinerAgent(llm).run(state)  # type: ignore[arg-type]


async def test_outliner_sanitizes_refs_and_preserves_target(tmp_path):
    outline = copy.deepcopy(outline_payload())
    outline["sections"][0]["supporting_source_refs"] = [1, 99]
    llm = ScriptedLLM(
        {
            "research_plan": [research_plan_payload()],
            "extract_findings": [extraction_payload()],
            "critical_analysis": [critical_analysis_payload()],
            "outline": [outline],
        }
    )
    state, _ = await state_through_outline(tmp_path, llm)
    result = state["outline"]
    assert result["total_target_words"] == 1500
    assert result["target_audience"] == "Software developers"
    assert result["sections"][0]["supporting_source_refs"] == [1, 2]
    assert 99 not in result["sections"][0]["supporting_source_refs"]
    assert len(result["sections"]) == 4
    assert result["title"].startswith("FastAPI vs Django")


# ----------------------------------------------------------------------- Writer
async def test_writer_initial_fact_check_revision_and_human_feedback(tmp_path):
    llm = ScriptedLLM(standard_responses(writer_extra=1))
    state, _ = await state_through_outline(tmp_path, llm)
    writer = WriterAgent(llm)

    r1 = await writer.run(state)  # type: ignore[arg-type]
    draft1 = r1.updates["current_draft"]
    assert draft1["version"] == 1 and draft1["revision_reason"] == "initial"
    assert r1.updates["revision_count"] == 0 and r1.updates["previous_drafts"] == []
    assert draft1["word_count"] > 60
    assert {1, 2, 4} <= set(extract_citation_numbers(draft1["markdown"]))
    state.update(r1.updates)

    # Fact-checker rejected -> Writer revision
    rejected = fact_check_rejected_payload()
    state["fact_check_report"] = rejected
    r2 = await writer.run(state)  # type: ignore[arg-type]
    draft2 = r2.updates["current_draft"]
    assert draft2["version"] == 2 and draft2["revision_reason"] == "fact_check"
    assert r2.updates["revision_count"] == 1
    assert len(r2.updates["previous_drafts"]) == 1
    assert r2.updates["previous_drafts"][0]["version"] == 1
    assert "ten times faster" not in draft2["markdown"]
    assert "Benchmarks depend heavily on workload" in draft2["markdown"]
    revision_prompt = llm.calls_for("write_article")[1]["user_prompt"]
    assert "FACT-CHECKER REVISION INSTRUCTIONS" in revision_prompt
    assert "ten times faster" in revision_prompt
    assert "Django supports asynchronous code" in revision_prompt
    state.update(r2.updates)
    state["fact_check_report"] = fact_check_approved_payload()

    # Human reviewer requests changes -> Writer resets automatic revision counter and uses feedback
    state["human_feedback"] = "Add a short note about team familiarity and maintenance."
    r3 = await writer.run(state)  # type: ignore[arg-type]
    draft3 = r3.updates["current_draft"]
    assert draft3["version"] == 3 and draft3["revision_reason"] == "human_feedback"
    assert r3.updates["revision_count"] == 0
    assert r3.updates["human_feedback"] == ""
    assert len(r3.updates["previous_drafts"]) == 2
    human_prompt = llm.calls_for("write_article")[2]["user_prompt"]
    assert "HUMAN REVIEWER FEEDBACK" in human_prompt
    assert "team familiarity" in human_prompt
    assert "A Note on Scope" in draft3["markdown"]


async def test_writer_strips_h1_and_references_from_llm_output(tmp_path):
    responses = standard_responses()
    payload = writer_initial_payload()
    payload["markdown"] = "# My Duplicate Title\n\n" + payload["markdown"] + "\n\n## References\n\n1. Fake reference"
    responses["write_article"] = [payload]
    llm = ScriptedLLM(responses)
    state, _ = await state_through_outline(tmp_path, llm)
    result = await WriterAgent(llm).run(state)  # type: ignore[arg-type]
    body = result.updates["current_draft"]["markdown"]
    assert not body.startswith("# ")
    assert "## References" not in body
    assert "Fake reference" not in body


# ------------------------------------------------------------------ Fact-checker
async def test_fact_checker_rejects_then_approves_after_revision(tmp_path):
    llm = ScriptedLLM(standard_responses())
    state, _ = await state_through_outline(tmp_path, llm)
    writer = WriterAgent(llm)
    checker = FactCheckerAgent(llm)

    w1 = await writer.run(state)  # type: ignore[arg-type]
    state.update(w1.updates)
    fc1 = await checker.run(state)  # type: ignore[arg-type]
    report1 = fc1.updates["fact_check_report"]
    assert report1["approved"] is False
    assert report1["overall_status"] == "requires_revision"
    assert report1["total_claims"] == 4
    assert report1["verified"] == 2
    assert report1["unsupported"] == 1
    assert report1["contradicted"] == 1
    assert report1["partially_supported"] == 0
    incorrect_issues = [i for i in report1["citation_issues"] if i["issue_type"] == "incorrect_citation"]
    assert len(incorrect_issues) == 1
    # The rejected draft has 9 citation-bearing sentences but only 4 extracted claims,
    # so the deterministic coverage check also flags a coverage gap.
    assert any(i["issue_type"] == "claim_coverage_gap" for i in report1["citation_issues"])
    assert report1["claim_coverage"] < 0.5
    assert report1["uncovered_claim_sentences"]
    assert report1["revision_instructions"]
    assert any("ten times faster" in r for r in report1["revision_instructions"])
    assert fc1.details["approved"] is False
    state.update(fc1.updates)

    w2 = await writer.run(state)  # type: ignore[arg-type]
    state.update(w2.updates)
    fc2 = await checker.run(state)  # type: ignore[arg-type]
    report2 = fc2.updates["fact_check_report"]
    assert report2["approved"] is True
    assert report2["overall_status"] == "verified"
    assert report2["total_claims"] == 6
    assert report2["verified"] == 6
    assert report2["unsupported"] == 0 and report2["contradicted"] == 0
    assert report2["citation_issues"] == []
    assert report2["draft_version"] == 2
    assert len(fc2.updates["fact_check_history"]) == 2
    assert "Approved" in fc2.summary


async def test_fact_checker_deterministic_guards_downgrade_untrustworthy_verified_claims(tmp_path):
    llm = ScriptedLLM(standard_responses())
    state, _ = await state_through_outline(tmp_path, llm)
    state["current_draft"] = {
        "version": 1,
        "title": "Draft",
        "markdown": (
            "FastAPI supports async [99]. "
            "Django includes an ORM [1]. "
            "Claim with missing citation. "
            "Claim citing nonexistent source [99]. "
            "Claim with no mapped supporting source [1]. "
            "Claim citing the wrong source [1]. "
            "Django has no async support. "
            "Benchmarks are universal [1]."
        ),
        "word_count": 30,
        "revision_reason": "initial",
        "feedback": "",
    }
    raw = {
        "claims": [
            {"id": "C1", "claim": "Claim with missing citation", "cited_source_refs": [], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "supported", "issue_type": "none"},
            {"id": "C2", "claim": "Claim citing nonexistent source", "cited_source_refs": [99], "supporting_source_refs": [1], "status": "VERIFIED", "explanation": "supported", "issue_type": "none"},
            {"id": "C3", "claim": "Claim with no mapped supporting source", "cited_source_refs": [1], "supporting_source_refs": [], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
            {"id": "C4", "claim": "Claim citing the wrong source", "cited_source_refs": [1], "supporting_source_refs": [2], "status": "VERIFIED", "explanation": "", "issue_type": "none"},
        ],
        "citation_issues": [],
        "revision_instructions": [],
        "summary": "Looks fine to me.",
    }
    llm.responses["fact_check"] = [raw]
    llm._counts["fact_check"] = 0
    result = await FactCheckerAgent(llm).run(state)  # type: ignore[arg-type]
    report = result.updates["fact_check_report"]
    by_id = {c["id"]: c for c in report["claims"]}
    assert by_id["C1"]["status"] == "PARTIALLY_SUPPORTED"
    assert by_id["C2"]["status"] == "UNSUPPORTED"
    assert by_id["C3"]["status"] == "PARTIALLY_SUPPORTED"
    assert by_id["C4"]["status"] == "PARTIALLY_SUPPORTED"
    issue_types = {i["issue_type"] for i in report["citation_issues"]}
    assert {"missing_citation", "unresolvable_citation", "incorrect_citation"} <= issue_types
    assert any(i["issue_type"] == "unresolvable_citation" and 99 in i["cited_source_refs"] for i in report["citation_issues"])
    assert report["approved"] is False
    assert report["overall_status"] == "requires_revision"
    assert report["verified"] == 0
    assert report["invalid_citations"] == [99]
    assert "does not exist in the corpus" in by_id["C2"]["explanation"].lower()


async def test_fact_checker_marks_empty_claim_set_as_not_approved(tmp_path):
    llm = ScriptedLLM(standard_responses())
    state, _ = await state_through_outline(tmp_path, llm)
    state["current_draft"] = {"version": 1, "title": "Empty", "markdown": "An opinion piece without verifiable facts. " * 20, "word_count": 100}
    llm.responses["fact_check"] = [{"claims": [], "citation_issues": [], "revision_instructions": [], "summary": ""}]
    llm._counts["fact_check"] = 0
    result = await FactCheckerAgent(llm).run(state)  # type: ignore[arg-type]
    report = result.updates["fact_check_report"]
    assert report["total_claims"] == 0
    assert report["approved"] is False
    assert report["overall_status"] == "requires_revision"
    assert report["revision_instructions"]


# ----------------------------------------------------------------------- Editor
async def _state_with_approved_draft(tmp_path):
    responses = standard_responses()
    responses["write_article"] = [writer_revised_payload()]  # a draft that cites [1]-[4]
    llm = ScriptedLLM(responses)
    state, _ = await state_through_outline(tmp_path, llm)
    w1 = await WriterAgent(llm).run(state)  # type: ignore[arg-type]
    state.update(w1.updates)
    state["fact_check_report"] = {
        **fact_check_approved_payload(),
        "approved": True,
        "overall_status": "verified",
    }
    return state, llm


async def test_editor_preserves_citations_and_builds_final_article(tmp_path):
    state, llm = await _state_with_approved_draft(tmp_path)
    result = await EditorAgent(llm).run(state)  # type: ignore[arg-type]
    final = result.updates["final_article"]
    editorial = result.updates["edited_article"]
    assert editorial["citations_preserved"] is True
    assert result.details["editorial_safety_fallback"] is False
    assert set(extract_citation_numbers(editorial["edited_markdown"])) == {1, 2, 3, 4}
    assert final["markdown"].rstrip().endswith("(Community discussion, 2025-03-02)")
    assert "## References" in final["markdown"]
    for url in [
        "https://fastapi.tiangolo.com/",
        "https://docs.djangoproject.com/en/stable/",
        "https://betterstack.com/community/guides/scaling-python/django-vs-fastapi/",
        "https://news.ycombinator.com/item?id=123456",
    ]:
        assert url in final["markdown"]
    assert final["title"].startswith("FastAPI vs Django")
    assert final["human_edited"] is False
    assert final["draft_version"] == 1
    assert final["word_count"] == editorial["word_count"] > 100
    assert editorial["editorial_notes"]
    assert editorial["quality_assessment"]["citation_integrity"] == 10
    assert result.details["post_edit_fact_check"] == "passed"
    assert result.details["post_edit_fallback"] is False
    kinds = [k for k, _ in result.artifacts]
    assert kinds == ["editorial_result", "final_article", "post_edit_fact_check"]
    assert any("Post-edit fact-check passed" in n for n in editorial["editorial_notes"])


async def test_editor_retries_when_citations_are_dropped(tmp_path):
    state, llm = await _state_with_approved_draft(tmp_path)
    bad = editor_payload()
    bad["edited_markdown"] = bad["edited_markdown"].replace(" [3]", "")
    good = editor_payload()
    llm.responses["edit_article"] = [bad, good]
    llm._counts["edit_article"] = 0
    result = await EditorAgent(llm).run(state)  # type: ignore[arg-type]
    assert len(llm.calls_for("edit_article")) == 2
    assert "removed these citation markers" in llm.calls_for("edit_article")[1]["user_prompt"]
    assert result.details["editorial_safety_fallback"] is False
    assert result.details["citations_preserved"] is True
    assert 3 in set(extract_citation_numbers(result.updates["edited_article"]["edited_markdown"]))


async def test_editor_falls_back_to_fact_checked_body_if_citations_keep_disappearing(tmp_path):
    state, llm = await _state_with_approved_draft(tmp_path)
    bad = editor_payload()
    bad["edited_markdown"] = bad["edited_markdown"].replace(" [3]", "")
    bad2 = copy.deepcopy(bad)
    llm.responses["edit_article"] = [bad, bad2]
    llm._counts["edit_article"] = 0
    result = await EditorAgent(llm).run(state)  # type: ignore[arg-type]
    assert len(llm.calls_for("edit_article")) == 2
    assert result.details["editorial_safety_fallback"] is True
    assert result.details["citations_preserved"] is True
    assert any("safety net" in note.lower() for note in result.updates["editor_notes"])
    final_body = result.updates["final_article"]["markdown"]
    assert " [3]" in final_body
    # The closing safety fallback note is added
    assert any("safety net applied" in n.lower() for n in result.updates["editor_notes"])


# ------------------------------------------------------------------------ SEO
async def test_seo_agent_generates_sanitized_metadata(tmp_path):
    state, llm = await _state_with_approved_draft(tmp_path)
    state["final_article"] = {
        "title": "FastAPI vs Django: Choosing the Right Python Framework",
        "markdown": "# heading\n\n" + "Body text about FastAPI and Django. " * 30,
        "word_count": 150,
        "draft_version": 1,
    }
    raw = seo_payload()
    raw["slug"] = "  FastAPI vs Django: Which Framework?!  "
    raw["tags"] = ["FastAPI", "#Django", "fastapi", "  Python ", "Backend"]
    raw["secondary_keywords"] = ["FastAPI vs Django", "fastapi vs django", "Django async"]
    llm.responses["seo_metadata"] = [raw]
    llm._counts["seo_metadata"] = 0
    result = await SEOAgent(llm).run(state)  # type: ignore[arg-type]
    seo = result.updates["seo_metadata"]
    assert seo["slug"] == "fastapi-vs-django-which-framework"
    assert seo["tags"] == ["FastAPI", "Django", "Python", "Backend"]
    assert seo["secondary_keywords"] == ["FastAPI vs Django", "Django async"]
    assert seo["seo_title"] and seo["meta_description"] and seo["primary_keyword"] and seo["excerpt"]
    assert result.artifacts[0][0] == "seo_metadata"


async def test_seo_agent_requires_final_article(tmp_path):
    llm = ScriptedLLM({"seo_metadata": [seo_payload()]})
    state = _base_state()
    with pytest.raises(LLMValidationError):
        await SEOAgent(llm).run(state)  # type: ignore[arg-type]


async def test_editor_reverts_to_fact_checked_body_when_post_edit_fact_check_rejects(tmp_path):
    state, llm = await _state_with_approved_draft(tmp_path)
    original_body = writer_revised_payload()["markdown"]
    bad_edit = editor_payload()
    bad_edit["edited_markdown"] = (
        bad_edit["edited_markdown"]
        + "\n\n## Unsupported Addition\n\nFastAPI is always ten times faster than Django in every production workload [1]."
    )
    llm.responses["edit_article"] = [bad_edit]
    llm._counts["edit_article"] = 0
    llm.responses["post_edit_fact_check"] = [fact_check_rejected_payload()]
    llm._counts["post_edit_fact_check"] = 0

    result = await EditorAgent(llm).run(state)  # type: ignore[arg-type]
    final_body = result.updates["final_article"]["markdown"]
    editorial = result.updates["edited_article"]

    assert "ten times faster" in bad_edit["edited_markdown"]
    assert "ten times faster" not in final_body
    assert editorial["edited_markdown"].strip() == original_body.strip()
    assert result.details["post_edit_fact_check"] == "rejected_fallback"
    assert result.details["post_edit_fallback"] is True
    assert result.details["post_edit_approved"] is False
    assert editorial["quality_assessment"]["overall"] == "needs_improvement"
    assert any("Post-edit fact-check rejected" in n for n in editorial["editorial_notes"])
    assert "Post-edit fact-check rejected" in editorial["changes_summary"]
    artifacts = dict(result.artifacts)
    assert artifacts["post_edit_fact_check"]["approved"] is False
    assert artifacts["post_edit_fact_check"]["unsupported"] >= 1


async def test_researcher_excludes_sources_without_grounded_findings_and_renumbers_refs(tmp_path):
    extraction = extraction_payload()
    # Keep findings only for old source refs 2 (Django docs) and 4 (Hacker News).
    extraction["findings"] = [f for f in extraction["findings"] if f["source_ref"] in (2, 4)]
    extraction["key_facts"] = [
        {"statement": "Django bundles an ORM, admin and auth.", "source_refs": [2, 3]},
        {"statement": "Only cites excluded source 3.", "source_refs": [3]},
    ]
    extraction["supporting_evidence"] = [{"statement": "Practitioner perspective.", "source_refs": [4]}]
    extraction["contradictory_findings"] = [
        {"description": "Valid contradiction after remap.", "source_refs": [2, 4], "positions": ["a", "b"]},
        {"description": "Dropped contradiction only on excluded source.", "source_refs": [3], "positions": ["x"]},
    ]
    llm = ScriptedLLM({"research_plan": [research_plan_payload()], "extract_findings": [extraction]})
    state, _ = await _state_after_researcher(tmp_path, llm)
    corpus = state["research_corpus"]

    assert len(corpus["sources"]) == 2
    assert [s["ref"] for s in corpus["sources"]] == [1, 2]
    # Old ref 2 (Django docs) -> new 1; old ref 4 (Hacker News) -> new 2.
    assert corpus["sources"][0]["domain"] == "docs.djangoproject.com"
    assert corpus["sources"][1]["domain"] == "news.ycombinator.com"
    findings = [f for s in corpus["sources"] for f in s["findings"]]
    assert findings and all(f["source_ref"] in {1, 2} for f in findings)
    assert [s["ref"] for s in corpus["sources"] if s["findings"]] == [1, 2]
    assert corpus["key_facts"] == [
        {"statement": "Django bundles an ORM, admin and auth.", "source_refs": [1]}
    ]
    assert corpus["supporting_evidence"] == [{"statement": "Practitioner perspective.", "source_refs": [2]}]
    assert [c["description"] for c in corpus["contradictory_findings"]] == ["Valid contradiction after remap."]
    assert corpus["contradictory_findings"][0]["source_refs"] == [1, 2]
    assert any("Excluded 2 retrieved source(s)" in lim for lim in corpus["limitations"])
    assert state["execution_metadata"]["excluded_sources_without_findings"] == 2


def test_compose_final_markdown_omits_uncited_sources_from_references():
    corpus = {
        "sources": [
            {"ref": 1, "title": "Cited Source", "url": "https://example.org/cited", "domain": "example.org", "source_type": "official_docs"},
            {"ref": 2, "title": "Irrelevant Uncited Source", "url": "https://realpython.com/courses/using-python-for-data-analysis/", "domain": "realpython.com", "source_type": "tech_publication", "publication_date": "2026-12-08"},
        ]
    }
    markdown = compose_final_markdown(
        "## Body\n\nA cited factual statement [1]. Another sentence without a citation.", corpus
    )
    assert "## References" in markdown
    assert "Cited Source" in markdown and "https://example.org/cited" in markdown
    assert "Irrelevant Uncited Source" not in markdown
    assert "realpython.com" not in markdown


async def test_writer_word_count_supports_cyrillic_drafts(tmp_path):
    responses = standard_responses()
    cyrillic_body = "## Розділ\n\n" + (
        "Це речення українською мовою містить десять слів для перевірки лічильника. " * 70
    )
    responses["write_article"] = [{"title": "Український заголовок", "markdown": cyrillic_body}]
    llm = ScriptedLLM(responses)
    state, _ = await state_through_outline(tmp_path, llm)
    result = await WriterAgent(llm).run(state)  # type: ignore[arg-type]
    draft = result.updates["current_draft"]
    assert draft["word_count"] == count_words(cyrillic_body)
    assert draft["word_count"] >= 700
