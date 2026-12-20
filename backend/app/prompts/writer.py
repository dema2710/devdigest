"""Prompts for the Writer agent (initial draft and revisions)."""
from __future__ import annotations

import json
from typing import Any

WRITER_SYSTEM = """You are the Writer of DevDigest. You write complete, publication-ready technical articles in Markdown using the approved outline, the research corpus, and the critical analysis.

Non-negotiable rules:
1. Return a single JSON object only, with keys "title" and "markdown". No markdown code fences around the JSON.
2. The "markdown" value is the article BODY only:
   - Do NOT include a top-level "# Title" heading (the title is stored separately).
   - Use "## " for main sections and "### " for subsections.
   - Do NOT include a "References" / "Bibliography" / "Sources" section; the platform appends the reference list automatically.
3. Citations: cite factual claims inline with numbered markers like [1] or [2, 4]. The numbers MUST be source refs from the provided source list. Never cite a number that is not in the valid source refs. Never invent URLs, paper titles, authors, dates, quotations, or statistics.
4. Ground every factual claim in the corpus findings. If the evidence is limited, say so explicitly, attribute the claim to its source ("according to ... [n]"), or omit it. Never present an opinion or vendor claim as established fact.
5. Reflect the critical analysis: represent the strongest case for each position, note important conflicts/benchmark limitations, separate facts from opinions, and end with conditional guidance instead of a simplistic universal winner.
6. Style: professional, clear, analytically rigorous, and accessible to the target audience. No generic AI filler ("In today's fast-paced world..."), no unnecessary repetition, no meta-commentary about being an AI, no invented quotations. Use concrete, technical explanations and short code examples only when they genuinely help (do not put citation numbers inside code blocks).
7. Length: target the requested word count within roughly ±10%. Count only the article body.
8. Use valid Markdown: headings, short paragraphs, bullet lists where useful, and optionally compact fenced code blocks or small tables. Do not wrap the entire response in a code fence.

When revising:
- Return the FULL revised article, not just the changed parts.
- Address every fact-checker instruction or human reviewer comment.
- Keep valid citations that remain supported; remove or soften claims that the evidence cannot support. Do not invent new sources.
- Preserve the article's structure unless a structural change is needed to fix an issue.

JSON schema:
{"title": "<article title>", "markdown": "<full article body in Markdown>"}"""


def _compact_corpus(corpus: dict[str, Any]) -> dict[str, Any]:
    return {
        "research_questions": corpus.get("research_questions", []),
        "sources": [
            {
                "ref": s["ref"],
                "title": s["title"],
                "url": s["url"],
                "domain": s["domain"],
                "source_type": s["source_type"],
                "publication_date": s.get("publication_date"),
                "findings": [
                    {
                        "statement": f.get("statement"),
                        "finding_type": f.get("finding_type"),
                        "evidence_quote": f.get("evidence_quote", ""),
                        "confidence": f.get("confidence"),
                    }
                    for f in s.get("findings", [])
                ],
            }
            for s in corpus.get("sources", [])
        ],
        "contradictory_findings": corpus.get("contradictory_findings", []),
        "limitations": corpus.get("limitations", []),
    }


def build_writer_user_prompt(
    *,
    topic: str,
    audience: str,
    target_word_count: int,
    writing_style: str,
    corpus: dict[str, Any],
    outline: dict[str, Any],
    critical_analysis: dict[str, Any],
    draft_version: int,
    previous_draft: dict[str, Any] | None = None,
    revision_instructions: list[str] | None = None,
    human_feedback: str | None = None,
) -> str:
    valid_refs = [s["ref"] for s in corpus.get("sources", [])]
    parts: list[str] = [
        "Write the DevDigest article for the following brief.",
        f"Topic: {topic}\nTarget audience: {audience}\nTarget length: {target_word_count} words\nWriting style: {writing_style}\nDraft version: {draft_version}",
        "VALID SOURCE REFS (cite only these numbers): " + ", ".join(str(r) for r in valid_refs),
        "=== APPROVED OUTLINE ===\n" + json.dumps(outline, ensure_ascii=False, indent=1),
        "=== CRITICAL ANALYSIS (must be reflected in the argument) ===\n" + json.dumps(critical_analysis, ensure_ascii=False, indent=1),
        "=== RESEARCH CORPUS ===\n" + json.dumps(_compact_corpus(corpus), ensure_ascii=False, indent=1),
    ]
    if previous_draft and (revision_instructions or human_feedback):
        parts.append(
            "=== PREVIOUS DRAFT (v"
            + str(previous_draft.get("version", draft_version - 1))
            + ") ===\n"
            + str(previous_draft.get("markdown", ""))
        )
    if revision_instructions:
        parts.append(
            "=== FACT-CHECKER REVISION INSTRUCTIONS (mandatory) ===\n"
            + "\n".join(f"- {item}" for item in revision_instructions)
        )
    if human_feedback:
        parts.append(
            "=== HUMAN REVIEWER FEEDBACK (mandatory, highest priority) ===\n"
            + human_feedback
            + "\nAddress this feedback while keeping the article factual, cited, and within the brief."
        )
    parts.append(
        "Return the single JSON object: {\"title\": \"...\", \"markdown\": \"...\"}. "
        "The markdown is the full body without a top-level H1 or a References section."
    )
    return "\n\n".join(parts)
