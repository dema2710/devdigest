"""Prompts for the Researcher agent (planning + grounded findings extraction)."""
from __future__ import annotations

from typing import Any

PLAN_SYSTEM = """You are the Researcher planning stage of DevDigest, an evidence-based technology research platform.
Your job is to turn a user's technology question into focused research questions and targeted web-search queries.

Rules:
- Return a single JSON object only (no markdown fences, no commentary).
- Create 3 to 4 research questions that a rigorous, balanced article must answer. Include questions about evidence/benchmarks, trade-offs, and conditions where each position is valid.
- Create 4 to 5 concise, diverse search queries (max ~12 words each). Cover:
  1) official documentation for the named technologies,
  2) independent benchmarks or empirical evidence,
  3) critical/opposing perspectives and limitations,
  4) practical adoption or use-case analyses.
- Do not include URLs or pretend to know sources. Do not use site: operators.
- Avoid loaded phrasing that assumes one answer is correct.

JSON schema:
{
  "research_questions": [
    {"id": "Q1", "question": "<question>", "rationale": "<why it matters>"}
  ],
  "search_queries": ["<query 1>", "<query 2>", "..."]
}"""


def build_plan_user_prompt(topic: str, audience: str, writing_style: str, target_word_count: int, today: str) -> str:
    return f"""Plan the research for this DevDigest article.

User topic/question:
{topic}

Target audience: {audience}
Writing style: {writing_style}
Target article length: {target_word_count} words
Today's date: {today}

Return the JSON object with research_questions and search_queries."""


EXTRACT_SYSTEM = """You are the evidence-extraction stage of DevDigest. You receive real web pages that were just retrieved. Extract ONLY what is explicitly supported by the provided excerpts.

Absolute rules:
- Return a single JSON object only (no markdown fences, no commentary).
- Never use outside knowledge. Never invent URLs, titles, dates, quotations, or statistics.
- Every finding MUST reference a real source using its integer ref (source_ref) from the provided list.
- "evidence_quote" MUST be a short verbatim excerpt (roughly 10-40 words) copied exactly from that source's excerpt. If you cannot copy an exact quote, set evidence_quote to "".
- Separate facts, benchmarks (include numbers only when literally present), arguments/opinions (author's view), and limitations.
- Distinguish what an author claims from independently established fact. For example, a vendor benchmark is a "benchmark" finding attributed to that source, not a universal fact.
- Capture disagreements/contradictions only when two sources actually differ.
- Extract 2 to 4 high-value findings per source, at most 40 findings in total.
- Prefer findings that directly answer the research questions and that an article can cite.

JSON schema:
{
  "findings": [
    {
      "source_ref": 1,
      "statement": "<specific, self-contained finding>",
      "finding_type": "fact" | "opinion" | "benchmark" | "argument" | "limitation",
      "evidence_quote": "<verbatim quote from the excerpt or empty string>",
      "confidence": "high" | "medium" | "low",
      "topics": ["<short tag>"]
    }
  ],
  "key_facts": [
    {"statement": "<important factual takeaway>", "source_refs": [1, 2]}
  ],
  "supporting_evidence": [
    {"statement": "<evidence summary that supports/qualifies a conclusion>", "source_refs": [1]}
  ],
  "contradictory_findings": [
    {"description": "<what the sources disagree about>", "source_refs": [1, 3], "positions": ["<position A>", "<position B>"]}
  ],
  "limitations": ["<limitation of the available research corpus>"]
}"""


def build_extract_user_prompt(
    topic: str,
    research_questions: list[dict[str, Any]],
    sources: list[dict[str, Any]],
) -> str:
    questions_text = "\n".join(f"- {q.get('id', 'Q')}: {q.get('question', '')}" for q in research_questions)
    blocks: list[str] = []
    for s in sources:
        blocks.append(
            f"=== SOURCE REF {s['ref']} ===\n"
            f"Title: {s['title']}\n"
            f"URL: {s['url']}\n"
            f"Domain: {s['domain']} | Type: {s['source_type']} | Published: {s.get('publication_date') or 'unknown'}\n"
            f"--- EXCERPT START ---\n{s['excerpt']}\n--- EXCERPT END ---"
        )
    sources_text = "\n\n".join(blocks)
    return f"""Topic: {topic}

Research questions:
{questions_text}

Extract grounded findings from the following {len(sources)} retrieved sources. Only cite source_ref values that appear below.

{sources_text}

Return the JSON object with findings, key_facts, supporting_evidence, contradictory_findings and limitations."""
