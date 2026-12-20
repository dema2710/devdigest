"""Schemas for drafts, writer/editor structured outputs and final article."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class WriterOutput(BaseModel):
    """Structured output returned by the Writer LLM call."""

    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    markdown: str = Field(min_length=80)


class ArticleDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: int = 1
    title: str
    markdown: str
    word_count: int = 0
    revision_reason: str = "initial"
    feedback: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class QualityAssessment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    clarity: int = Field(default=7, ge=1, le=10)
    structure: int = Field(default=7, ge=1, le=10)
    readability: int = Field(default=7, ge=1, le=10)
    audience_fit: int = Field(default=7, ge=1, le=10)
    citation_integrity: int = Field(default=7, ge=1, le=10)
    overall: Literal["excellent", "good", "fair", "needs_improvement"] = "good"
    summary: str = ""


class EditorLLMOutput(BaseModel):
    """Structured output returned by the Editor LLM call."""

    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    edited_markdown: str = Field(min_length=80)
    editorial_notes: list[str] = Field(default_factory=list)
    changes_summary: str = ""
    quality_assessment: QualityAssessment = Field(default_factory=QualityAssessment)


class EditorialResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    edited_markdown: str
    editorial_notes: list[str] = Field(default_factory=list)
    changes_summary: str = ""
    word_count: int = 0
    quality_assessment: QualityAssessment = Field(default_factory=QualityAssessment)
    citations_preserved: bool = True


class FinalArticle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    markdown: str
    word_count: int = 0
    draft_version: int = 1
    human_edited: bool = False
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
