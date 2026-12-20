"""Schemas for research planning, web sources and the research corpus."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceType = Literal[
    "official_docs",
    "academic",
    "engineering_blog",
    "tech_publication",
    "community",
    "reference",
    "other",
]
FindingType = Literal["fact", "opinion", "benchmark", "argument", "limitation"]
Confidence = Literal["high", "medium", "low"]


class ResearchQuestion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = "Q1"
    question: str
    rationale: str = ""


class ResearchPlan(BaseModel):
    """Structured output of the LLM research-planning step."""

    model_config = ConfigDict(extra="ignore")

    research_questions: list[ResearchQuestion] = Field(min_length=1)
    search_queries: list[str] = Field(min_length=1)


class Finding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    source_ref: int
    statement: str
    finding_type: FindingType = "fact"
    evidence_quote: str = ""
    confidence: Confidence = "medium"
    topics: list[str] = Field(default_factory=list)


class ExtractedFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_ref: int
    statement: str
    finding_type: FindingType = "fact"
    evidence_quote: str = ""
    confidence: Confidence = "medium"
    topics: list[str] = Field(default_factory=list)


class KeyFact(BaseModel):
    model_config = ConfigDict(extra="ignore")

    statement: str
    source_refs: list[int] = Field(default_factory=list)


class SupportingEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    statement: str
    source_refs: list[int] = Field(default_factory=list)


class Contradiction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: str
    source_refs: list[int] = Field(default_factory=list)
    positions: list[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    """Structured output of the LLM findings-extraction step."""

    model_config = ConfigDict(extra="ignore")

    findings: list[ExtractedFinding] = Field(default_factory=list)
    key_facts: list[KeyFact] = Field(default_factory=list)
    supporting_evidence: list[SupportingEvidence] = Field(default_factory=list)
    contradictory_findings: list[Contradiction] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ResearchSource(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ref: int
    title: str
    url: str
    domain: str
    publication_date: str | None = None
    description: str = ""
    source_type: SourceType = "other"
    credibility_score: int = Field(default=50, ge=0, le=100)
    credibility_level: Literal["high", "medium", "low"] = "low"
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    excerpt: str = ""
    findings: list[Finding] = Field(default_factory=list)


class ResearchCorpus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    topic: str
    research_questions: list[ResearchQuestion] = Field(default_factory=list)
    sources: list[ResearchSource] = Field(default_factory=list)
    key_facts: list[KeyFact] = Field(default_factory=list)
    supporting_evidence: list[SupportingEvidence] = Field(default_factory=list)
    contradictory_findings: list[Contradiction] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    research_diagnostics: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
