"""Internal dataclasses for the research subsystem."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    provider: str = ""
    published_date: str | None = None
    hint_source_type: str | None = None
    hint_credibility: int | None = None
    hint_relevance: float | None = None
    query: str = ""


@dataclass
class Candidate:
    title: str
    url: str
    canonical_url: str
    snippet: str
    provider: str
    query: str
    published_date: str | None = None
    source_type: str = "other"
    credibility_score: int = 50
    credibility_level: str = "low"
    relevance_score: float = 0.0
    rank_score: float = 0.0
    hint_source_type: str | None = None
    hint_credibility: int | None = None
    hint_relevance: float | None = None
    providers: list[str] = field(default_factory=list)


@dataclass
class FetchedSource:
    title: str
    url: str
    canonical_url: str
    domain: str
    publication_date: str | None
    description: str
    source_type: str
    credibility_score: int
    credibility_level: str
    relevance_score: float
    retrieved_at: datetime
    excerpt: str
    provider: str = ""
    query: str = ""
    ref: int = 0
    rank_score: float = 0.0
    findings: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "title": self.title,
            "url": self.url,
            "domain": self.domain,
            "publication_date": self.publication_date,
            "description": self.description,
            "source_type": self.source_type,
            "credibility_score": self.credibility_score,
            "credibility_level": self.credibility_level,
            "relevance_score": round(self.relevance_score, 3),
            "retrieved_at": self.retrieved_at.astimezone(timezone.utc).isoformat(),
            "excerpt": self.excerpt,
            "findings": self.findings,
        }


class ResearchUnavailableError(RuntimeError):
    """Raised when no usable external sources could be retrieved."""
