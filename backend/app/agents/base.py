"""Shared agent contracts and small helpers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.graph.state import PipelineState
from app.services.tracing import Tracer

ProgressFn = Callable[[str, dict[str, Any]], Awaitable[None]]


@dataclass
class AgentResult:
    """What an agent returns to the workflow wrapper for persistence/events."""

    updates: dict[str, Any]
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    artifacts: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


class BaseAgent(ABC):
    name: str = "agent"
    label: str = "Agent"

    @abstractmethod
    async def run(
        self,
        state: PipelineState,
        *,
        tracer: Tracer | None = None,
        progress: ProgressFn | None = None,
    ) -> AgentResult:
        raise NotImplementedError


def valid_refs(corpus: dict[str, Any] | None) -> list[int]:
    if not corpus:
        return []
    return [int(s["ref"]) for s in corpus.get("sources", []) if isinstance(s, dict) and "ref" in s]


def sanitize_refs(refs: list[int] | None, valid: set[int]) -> list[int]:
    out: list[int] = []
    for r in refs or []:
        try:
            value = int(r)
        except (TypeError, ValueError):
            continue
        if value in valid and value not in out:
            out.append(value)
    return out
