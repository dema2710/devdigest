"""Schema for the article outline."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class OutlineSubsection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    key_points: list[str] = Field(default_factory=list)
    source_refs: list[int] = Field(default_factory=list)


class OutlineSection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    purpose: str = ""
    subsections: list[OutlineSubsection] = Field(default_factory=list)
    key_arguments: list[str] = Field(default_factory=list)
    claims: list[str] = Field(default_factory=list)
    supporting_source_refs: list[int] = Field(default_factory=list)
    target_words: int = Field(default=250, ge=40, le=1500)


class OutlineIntroduction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    hook: str = ""
    thesis: str = ""
    key_points: list[str] = Field(default_factory=list)
    target_words: int = Field(default=180, ge=40, le=600)


class OutlineConclusion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = ""
    key_takeaways: list[str] = Field(default_factory=list)
    target_words: int = Field(default=180, ge=40, le=600)


class ArticleOutline(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    thesis: str
    introduction: OutlineIntroduction = Field(default_factory=OutlineIntroduction)
    sections: list[OutlineSection] = Field(min_length=2)
    conclusion: OutlineConclusion = Field(default_factory=OutlineConclusion)
    target_audience: str = ""
    technical_complexity: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    total_target_words: int = Field(default=1500, ge=400, le=6000)
