"""Prompt for the Outliner agent."""
from __future__ import annotations

import json
from typing import Any

OUTLINER_SYSTEM = """You are the Outliner of DevDigest. Using ONLY the research corpus and critical analysis, design a structured, thesis-driven article outline that a Writer can follow.

Rules:
- Return a single JSON object only (no markdown fences, no commentary).
- The outline must be based on actual research. Every section and key claim must be traceable to source_ref integers from the corpus.
- Do not invent sources, statistics, or quotes. Only use citation refs from the valid set provided.
- Organize the article logically: an engaging but precise introduction with a clear thesis; sections that each advance an argument (including the strongest opposing case and the conditions under which it wins); a synthesis/conclusion that gives conditional guidance rather than a lazy "it depends".
- Include 4 to 6 main sections. Subsections are optional but useful for long sections.
- Target word counts must sum approximately to the requested total (introduction + sections + conclusion). Per-section target_words should be between 120 and 600.
- The outline must respect the Critical Analysis: reflect conflicts, evidence quality, and conditional conclusions. Avoid declaring a universal winner.
- Make section titles informative (not generic like "Introduction" as a main section).

JSON schema:
{
  "title": "<proposed working title, specific and non-clickbait>",
  "thesis": "<one-sentence central argument, nuanced>",
  "introduction": {
    "hook": "<how to open with a concrete tension/decision>",
    "thesis": "<thesis restated>",
    "key_points": ["<what the intro previews>"],
    "target_words": 180
  },
  "sections": [
    {
      "title": "<section title>",
      "purpose": "<what this section accomplishes>",
      "subsections": [
        {"title": "<subsection title>", "key_points": ["<point>"], "source_refs": [1, 2]}
      ],
      "key_arguments": ["<argument advanced>"],
      "claims": ["<important claim to make, with evidence>"],
      "supporting_source_refs": [1, 3],
      "target_words": 280
    }
  ],
  "conclusion": {
    "summary": "<how to close the argument>",
    "key_takeaways": ["<takeaway 1>", "<takeaway 2>"],
    "target_words": 180
  },
  "target_audience": "<audience>",
  "technical_complexity": "beginner" | "intermediate" | "advanced",
  "total_target_words": 1500
}"""


def build_outliner_user_prompt(
    topic: str,
    audience: str,
    target_word_count: int,
    writing_style: str,
    corpus: dict[str, Any],
    critical_analysis: dict[str, Any],
) -> str:
    sources = [
        {
            "ref": s["ref"],
            "title": s["title"],
            "domain": s["domain"],
            "source_type": s["source_type"],
            "findings": [
                {"statement": f.get("statement"), "finding_type": f.get("finding_type")}
                for f in s.get("findings", [])
            ],
        }
        for s in corpus.get("sources", [])
    ]
    payload = {
        "topic": topic,
        "target_audience": audience,
        "target_word_count": target_word_count,
        "writing_style": writing_style,
        "valid_source_refs": [s["ref"] for s in corpus.get("sources", [])],
        "research_questions": corpus.get("research_questions", []),
        "sources": sources,
        "corpus_limitations": corpus.get("limitations", []),
        "critical_analysis": critical_analysis,
    }
    return f"""Design the article outline for this brief. Return the JSON object described in the system prompt.

{json.dumps(payload, ensure_ascii=False, indent=1)}"""
