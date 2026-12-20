"""Canonical agent metadata shared by the workflow, API and tests."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentSpec:
    name: str
    label: str
    description: str
    weight: int


AGENT_SPECS: list[AgentSpec] = [
    AgentSpec(
        "researcher",
        "Researcher",
        "Plans research questions, searches public sources, fetches pages and extracts grounded findings.",
        12,
    ),
    AgentSpec(
        "critical_analysis",
        "Critical Analyst",
        "Compares positions, conflicts and evidence quality, separates facts from opinions and builds a conditional synthesis.",
        10,
    ),
    AgentSpec(
        "outliner",
        "Outliner",
        "Turns the research corpus and critical analysis into a thesis-driven article outline with source references.",
        10,
    ),
    AgentSpec(
        "writer",
        "Writer",
        "Writes and revises the full Markdown article with numbered inline citations mapped to real sources.",
        16,
    ),
    AgentSpec(
        "fact_checker",
        "Fact-checker",
        "Extracts factual claims, verifies them against the corpus and can send the draft back to the Writer.",
        14,
    ),
    AgentSpec(
        "editor",
        "Editor",
        "Improves clarity, flow and structure while preserving citations and factual accuracy.",
        12,
    ),
    AgentSpec(
        "seo_agent",
        "SEO Agent",
        "Generates non-clickbait SEO metadata: title, meta description, keywords, slug, tags and excerpt.",
        8,
    ),
    AgentSpec(
        "human_approval",
        "Human Approval",
        "Human-in-the-loop gate. The run pauses here until a person approves or requests changes.",
        18,
    ),
]

AGENT_BY_NAME: dict[str, AgentSpec] = {spec.name: spec for spec in AGENT_SPECS}
AGENT_NAMES: list[str] = [spec.name for spec in AGENT_SPECS]
STAGE_PROGRESS: dict[str, int] = {}
_cumulative = 0
for _spec in AGENT_SPECS:
    _cumulative += _spec.weight
    STAGE_PROGRESS[_spec.name] = min(100, _cumulative)
