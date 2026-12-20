"""Fixture-backed LLM client used ONLY by the demo seeding script.

This is not a production LLM provider and is never wired into the FastAPI app.
It replays hand-authored, source-grounded fixture responses through the real
agents/graph and records genuine local trace spans, clearly flagged as
scripted/fixture data so the demo run is never mistaken for a DeepSeek run.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from pydantic import BaseModel

from app.llm.client import LLMResult


class FixtureLLMClient:
    def __init__(self, responses: dict[str, list[Any]]):
        self.responses = responses
        self.calls: list[dict[str, Any]] = []
        self._counts: dict[str, int] = {}

    async def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
        purpose: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tracer: Any = None,
        run_id: str | None = None,
    ) -> LLMResult[Any]:
        index = self._counts.get(purpose, 0)
        self._counts[purpose] = index + 1
        queue = self.responses.get(purpose)
        if not queue:
            raise RuntimeError(f"FixtureLLMClient has no responses for purpose '{purpose}'")
        raw = queue[min(index, len(queue) - 1)]
        if callable(raw):
            raw = raw(schema, index)
        payload = raw.model_dump(mode="json") if isinstance(raw, BaseModel) else copy.deepcopy(raw)
        data = schema.model_validate(payload)
        record = {
            "purpose": purpose,
            "index": index,
            "response_index": min(index, len(queue) - 1),
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "run_id": run_id,
            "schema": schema.__name__,
        }
        self.calls.append(record)

        if tracer is not None:
            async with tracer.span(
                f"llm:{purpose}",
                "llm",
                inputs={
                    "model": "fixture-demo (scripted, NOT DeepSeek)",
                    "purpose": purpose,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                metadata={"purpose": purpose, "scripted": True, "execution_mode": "fixture_demo"},
                tags=["devdigest", "fixture-demo"],
            ) as span:
                span.set_outputs(
                    {
                        "parsed": payload,
                        "model": "fixture-demo",
                        "scripted": True,
                        "note": "Fixture response replayed by scripts/seed_demo.py; not a DeepSeek completion.",
                    }
                )

        return LLMResult(
            data=data,
            raw_content=json.dumps(payload, ensure_ascii=False),
            usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "fixture": True},
            model="fixture-demo (scripted, not DeepSeek)",
            latency_ms=0,
            attempts=1,
        )
