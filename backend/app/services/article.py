"""Helpers for composing the final article Markdown with a canonical reference list."""
from __future__ import annotations

from typing import Any

from app.core.text import extract_citation_numbers, strip_references_section, unique_in_order

SOURCE_TYPE_LABELS = {
    "official_docs": "Official documentation",
    "academic": "Academic paper",
    "engineering_blog": "Engineering blog",
    "tech_publication": "Technology publication",
    "community": "Community discussion",
    "reference": "Reference",
    "other": "Other source",
}


def _escape_link_text(text: str) -> str:
    return (text or "Untitled source").replace("[", "(").replace("]", ")").replace("\n", " ").strip()


def build_references_markdown(corpus: dict[str, Any]) -> str:
    sources = sorted(corpus.get("sources", []), key=lambda s: int(s.get("ref", 0)))
    lines = ["## References", ""]
    for src in sources:
        title = _escape_link_text(src.get("title") or src.get("url") or "Source")
        url = (src.get("url") or "").strip()
        label = SOURCE_TYPE_LABELS.get(src.get("source_type", "other"), "Source")
        meta_parts = [label]
        if src.get("publication_date"):
            meta_parts.append(str(src["publication_date"]))
        lines.append(f"{int(src['ref'])}. [{title}](<{url}>) — {src.get('domain', '')} ({', '.join(meta_parts)})")
    return "\n".join(lines).strip()


def compose_final_markdown(body: str, corpus: dict[str, Any]) -> str:
    """Attach a reference list containing only sources actually cited in the article body.

    Uncited or irrelevant sources remain in the research corpus (visible on the Sources tab)
    but must not appear as article references.
    """
    clean_body = strip_references_section((body or "").replace("\r\n", "\n")).strip()
    cited_refs = set(unique_in_order(extract_citation_numbers(clean_body)))
    cited_sources = [
        src for src in corpus.get("sources", []) if int(src.get("ref", -1)) in cited_refs
    ]
    if not cited_sources:
        return f"{clean_body}\n"
    references = build_references_markdown({"sources": cited_sources})
    return f"{clean_body}\n\n{references}\n"
