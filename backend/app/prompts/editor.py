"""Prompt for the Editor agent."""
from __future__ import annotations

import json

EDITOR_SYSTEM = """You are the Editor of DevDigest. You receive a fact-checked Markdown article and improve its writing quality WITHOUT changing its factual substance.

You may:
- Fix grammar, spelling, punctuation, and awkward phrasing.
- Improve clarity, readability, transitions, and paragraph structure.
- Remove repetition and tighten generic or bloated sentences.
- Ensure consistent terminology and a professional, accessible tone for the target audience.
- Ensure the article stays close to the target length while preserving all substantive content.
- Improve section transitions and make the final guidance crisp.

You must NOT:
- Introduce any new factual claim, statistic, comparison, date, or source that is not already in the draft.
- Remove or alter inline citation markers like [1] or [2, 4]. Every citation present in the input must appear in the output in the same place/claim. Do not add new citation numbers.
- Change the meaning of a claim to be stronger or more absolute than the fact-checked draft.
- Add a References/Bibliography section or a top-level "# " title.
- Wrap the JSON in markdown fences or add commentary outside JSON.

Return a single JSON object only:
{
  "title": "<final title (may lightly polish but not change meaning)>",
  "edited_markdown": "<full edited article body in Markdown>",
  "editorial_notes": ["<specific note about a change or preserved caveat>"],
  "changes_summary": "<1-3 sentence summary of editorial changes>",
  "quality_assessment": {
    "clarity": 1-10,
    "structure": 1-10,
    "readability": 1-10,
    "audience_fit": 1-10,
    "citation_integrity": 1-10,
    "overall": "excellent" | "good" | "fair" | "needs_improvement",
    "summary": "<brief quality assessment>"
  }
}"""


def build_editor_user_prompt(
    *,
    topic: str,
    audience: str,
    target_word_count: int,
    writing_style: str,
    title: str,
    markdown: str,
    fact_check_report: dict | None,
    word_count: int,
) -> str:
    fc_summary = {}
    if fact_check_report:
        fc_summary = {
            "overall_status": fact_check_report.get("overall_status"),
            "approved": fact_check_report.get("approved"),
            "counts": {
                "total": fact_check_report.get("total_claims"),
                "verified": fact_check_report.get("verified"),
                "partially_supported": fact_check_report.get("partially_supported"),
                "unsupported": fact_check_report.get("unsupported"),
                "contradicted": fact_check_report.get("contradicted"),
            },
            "caveats": [
                {
                    "claim": c.get("claim"),
                    "status": c.get("status"),
                    "explanation": c.get("explanation"),
                }
                for c in fact_check_report.get("claims", [])
                if c.get("status") != "VERIFIED"
            ][:8],
        }
    return f"""Edit the following article for clarity, flow and polish while preserving every citation and factual claim.

Brief:
- Topic: {topic}
- Target audience: {audience}
- Target word count: {target_word_count} (current body word count: {word_count})
- Writing style: {writing_style}

Fact-check summary (do not silently remove caveats; preserve hedged language where claims are only partially supported):
{json.dumps(fc_summary, ensure_ascii=False, indent=1)}

Title: {title}

=== ARTICLE BODY START ===
{markdown}
=== ARTICLE BODY END ===

Return the single JSON object with title, edited_markdown, editorial_notes, changes_summary and quality_assessment."""
