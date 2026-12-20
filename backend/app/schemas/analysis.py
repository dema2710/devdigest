"""Schema for the Critical Analysis stage."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EvidenceStrength = Literal["strong", "moderate", "weak"]


class Argument(BaseModel):
    model_config = ConfigDict(extra="ignore")

    claim: str
    reasoning: str
    source_refs: list[int] = Field(default_factory=list)
    evidence_strength: EvidenceStrength = "moderate"
    evidence_type: str = ""


class PositionAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str
    summary: str
    best_case: str = ""
    arguments: list[Argument] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    source_refs: list[int] = Field(default_factory=list)


class Conflict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    issue: str
    position_a: str
    position_b: str
    source_refs: list[int] = Field(default_factory=list)
    assessment: str = ""
    possible_resolution: str = ""


class EvidenceQuality(BaseModel):
    model_config = ConfigDict(extra="ignore")

    overall: Literal["strong", "moderate", "weak", "mixed"] = "moderate"
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class FactOpinionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    statement: str
    classification: Literal["fact", "opinion", "benchmark", "prediction"]
    source_refs: list[int] = Field(default_factory=list)
    note: str = ""


class ConditionalConclusion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    condition: str
    conclusion: str
    source_refs: list[int] = Field(default_factory=list)


class CriticalAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")

    topic: str
    positions: list[PositionAnalysis] = Field(default_factory=list)
    agreements: list[str] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    evidence_quality: EvidenceQuality = Field(default_factory=EvidenceQuality)
    limitations: list[str] = Field(default_factory=list)
    fact_vs_opinion: list[FactOpinionItem] = Field(default_factory=list)
    conditional_conclusions: list[ConditionalConclusion] = Field(default_factory=list)
    synthesis: str = ""
