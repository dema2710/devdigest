"""Schemas for the Fact-checker agent and verification reports."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClaimStatus(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    CONTRADICTED = "CONTRADICTED"


IssueType = Literal[
    "none",
    "missing_citation",
    "incorrect_citation",
    "unsupported",
    "contradicted",
    "outdated",
    "misleading",
    "overstated",
    "claim_not_in_draft",
    "claim_coverage_gap",
]

CitationIssueType = Literal[
    "missing_citation",
    "incorrect_citation",
    "unresolvable_citation",
    "claim_not_in_draft",
    "claim_coverage_gap",
]


class ClaimVerification(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = "C1"
    claim: str
    section: str = ""
    cited_source_refs: list[int] = Field(default_factory=list)
    supporting_source_refs: list[int] = Field(default_factory=list)
    status: ClaimStatus = ClaimStatus.PARTIALLY_SUPPORTED
    explanation: str = ""
    issue_type: IssueType = "none"
    suggested_fix: str = ""


class CitationIssue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    claim_id: str | None = None
    claim: str = ""
    issue_type: CitationIssueType
    cited_source_refs: list[int] = Field(default_factory=list)
    details: str
    suggested_fix: str = ""


class FactCheckLLMOutput(BaseModel):
    """Structured output returned by the Fact-checker LLM call."""

    model_config = ConfigDict(extra="ignore")

    claims: list[ClaimVerification] = Field(default_factory=list)
    citation_issues: list[CitationIssue] = Field(default_factory=list)
    revision_instructions: list[str] = Field(default_factory=list)
    summary: str = ""


class FactCheckReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    draft_version: int = 1
    checked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_claims: int = 0
    verified: int = 0
    partially_supported: int = 0
    unsupported: int = 0
    contradicted: int = 0
    claims: list[ClaimVerification] = Field(default_factory=list)
    citation_issues: list[CitationIssue] = Field(default_factory=list)
    revision_instructions: list[str] = Field(default_factory=list)
    overall_status: Literal["verified", "verified_with_caveats", "requires_revision"] = "requires_revision"
    approved: bool = False
    summary: str = ""
    citation_map: dict[str, int] = Field(default_factory=dict)
    invalid_citations: list[int] = Field(default_factory=list)
    # Deterministic coverage diagnostics (see FactCheckerAgent).
    dropped_claims: int = 0
    claim_coverage: float = 1.0
    covered_claim_sentences: int = 0
    total_claim_sentences: int = 0
    uncovered_claim_sentences: list[str] = Field(default_factory=list)
