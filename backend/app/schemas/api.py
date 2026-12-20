"""Pydantic request/response schemas for the REST API."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.article import FinalArticle
from app.schemas.factcheck import FactCheckReport
from app.schemas.seo import SEOResult


class ResearchCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    topic: str = Field(min_length=10, max_length=500, description="Technology question or topic to research")
    target_audience: str = Field(default="Software developers", min_length=2, max_length=250)
    target_word_count: int = Field(default=1500, ge=600, le=3500)
    writing_style: str = Field(default="Professional and analytical", min_length=2, max_length=250)

    @field_validator("topic", "target_audience", "writing_style")
    @classmethod
    def _collapse_ws(cls, value: str) -> str:
        return " ".join(value.split())


class ResearchCreateResponse(BaseModel):
    run_id: str
    status: str
    topic: str
    created_at: str
    execution_mode: str = "live"


class AgentInfo(BaseModel):
    name: str
    label: str
    description: str
    status: str
    attempts: int = 0
    duration_ms: int | None = None
    summary: str = ""
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class PendingApprovalInfo(BaseModel):
    title: str = ""
    word_count: int = 0
    fact_check_status: str | None = None
    fact_check_approved: bool | None = None
    unresolved_issues: list[str] = Field(default_factory=list)
    cycle: int = 0
    human_revision_count: int = 0
    max_human_revisions: int = 3


class RunSummary(BaseModel):
    run_id: str
    topic: str
    target_audience: str
    target_word_count: int
    writing_style: str
    status: str
    current_stage: str
    approval_status: str
    created_at: str
    updated_at: str
    progress_percent: int = 0
    source_count: int = 0
    word_count: int = 0
    article_title: str | None = None
    fact_check_status: str | None = None
    fact_check_approved: bool | None = None
    seo_title: str | None = None
    seo_slug: str | None = None
    error_message: str | None = None
    execution_mode: str = "live"
    is_demo: bool = False
    revision_count: int = 0
    human_revision_count: int = 0
    max_revisions: int = 3
    agents_completed: int = 0
    agents_total: int = 8
    is_awaiting_approval: bool = False


class RunDetail(RunSummary):
    agents: list[AgentInfo] = Field(default_factory=list)
    pending_approval: PendingApprovalInfo | None = None
    approved_at: str | None = None
    revision_count: int = 0
    human_revision_count: int = 0
    max_revisions: int = 3
    max_human_revisions: int = 3


class StatusResponse(BaseModel):
    run_id: str
    status: str
    current_stage: str
    approval_status: str
    revision_count: int
    human_revision_count: int
    max_revisions: int
    max_human_revisions: int
    progress_percent: int
    agents: list[AgentInfo]
    pending_approval: PendingApprovalInfo | None = None
    error_message: str | None = None
    fact_check_status: str | None = None
    fact_check_approved: bool | None = None
    updated_at: str
    is_awaiting_approval: bool = False


class SourceFindingOut(BaseModel):
    id: str = ""
    source_ref: int = 0
    statement: str = ""
    finding_type: str = "fact"
    evidence_quote: str = ""
    confidence: str = "medium"
    topics: list[str] = Field(default_factory=list)


class SourceOut(BaseModel):
    ref: int
    title: str
    url: str
    domain: str
    publication_date: str | None = None
    description: str = ""
    source_type: str = "other"
    credibility_score: int = 50
    credibility_level: str = "low"
    relevance_score: float = 0.0
    retrieved_at: str | None = None
    findings: list[SourceFindingOut] = Field(default_factory=list)


class SourcesResponse(BaseModel):
    run_id: str
    topic: str
    total: int
    sources: list[SourceOut]
    research_questions: list[dict[str, Any]] = Field(default_factory=list)
    key_facts: list[dict[str, Any]] = Field(default_factory=list)
    supporting_evidence: list[dict[str, Any]] = Field(default_factory=list)
    contradictory_findings: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    research_diagnostics: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)


class ReferenceOut(BaseModel):
    ref: int
    title: str
    url: str
    domain: str
    source_type: str


class FactCheckSummaryOut(BaseModel):
    draft_version: int | None = None
    overall_status: str | None = None
    approved: bool | None = None
    total_claims: int = 0
    verified: int = 0
    partially_supported: int = 0
    unsupported: int = 0
    contradicted: int = 0
    citation_issues: int = 0
    checked_draft_matches_article: bool = True


class ArticleResponse(BaseModel):
    run_id: str
    title: str
    markdown: str
    word_count: int
    draft_version: int
    is_human_edited: bool = False
    updated_at: str | None = None
    approval_status: str
    run_status: str
    can_edit: bool = False
    seo: SEOResult | None = None
    fact_check_summary: FactCheckSummaryOut | None = None
    references: list[ReferenceOut] = Field(default_factory=list)
    citations_used: list[int] = Field(default_factory=list)
    source_count: int = 0
    target_word_count: int = 0


class ArticleUpdateRequest(BaseModel):
    markdown: str = Field(min_length=100, max_length=300_000)
    title: str | None = Field(default=None, max_length=220)


class ApprovalRequest(BaseModel):
    """Optional approval confirmation payload.

    ``acknowledge_unverified`` must be true when the article was edited after the
    latest fact-check, or when the latest fact-check did not approve it.
    """

    acknowledge_unverified: bool = False


class ApprovalResponse(BaseModel):
    run_id: str
    status: str
    approval_status: str
    message: str
    approved_at: str | None = None


class ChangeRequest(BaseModel):
    feedback: str = Field(min_length=5, max_length=3000)

    @field_validator("feedback")
    @classmethod
    def _strip_feedback(cls, value: str) -> str:
        return value.strip()


class ChangeRequestResponse(BaseModel):
    run_id: str
    status: str
    approval_status: str
    message: str
    human_revision_count: int


class FactCheckResponse(BaseModel):
    run_id: str
    latest: FactCheckReport | None = None
    history: list[FactCheckReport] = Field(default_factory=list)
    revision_history: list[dict[str, Any]] = Field(default_factory=list)
    approvals: list[dict[str, Any]] = Field(default_factory=list)
    total_revisions: int = 0
    max_revisions: int = 3
    human_revision_count: int = 0
    max_human_revisions: int = 3


class SEORecordResponse(SEOResult):
    run_id: str


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    llm_configured: bool
    llm_model: str
    llm_base_url: str
    tracing_mode: str
    langsmith_enabled: bool
    max_revisions: int
    database: str


class RunListResponse(BaseModel):
    runs: list[RunSummary]
    total: int


class ErrorResponse(BaseModel):
    detail: str
    code: str | None = None
