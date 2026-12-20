"""Schemas for SEO metadata."""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field


class SEODraft(BaseModel):
    """Structured output returned by the SEO Agent LLM call."""

    model_config = ConfigDict(extra="ignore")

    seo_title: str
    meta_description: str
    primary_keyword: str
    secondary_keywords: list[str] = Field(default_factory=list)
    slug: str
    tags: list[str] = Field(default_factory=list)
    excerpt: str = ""


class SEOResult(SEODraft):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
