"""Observability: always-on local JSONL tracing with optional LangSmith mirroring.

Local traces are written for every span regardless of configuration. When
LANGCHAIN_API_KEY and LANGCHAIN_TRACING_V2=true are set, spans are additionally
posted to LangSmith using the official RunTree API. LangSmith failures never
break the pipeline; they are recorded as ``langsmith_error`` on the local span.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, AsyncIterator

from app.core.config import Settings

_current_span_id: ContextVar[str | None] = ContextVar("devdigest_current_span_id", default=None)
_current_ls_run: ContextVar[Any | None] = ContextVar("devdigest_current_ls_run", default=None)
_file_locks: dict[str, asyncio.Lock] = {}


def _lock_for(path: Path) -> asyncio.Lock:
    key = str(path)
    lock = _file_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _file_locks[key] = lock
    return lock


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return json.loads(json.dumps(value, default=str))


@lru_cache(maxsize=4)
def _langsmith_client(api_key: str, api_url: str) -> Any:
    from langsmith import Client

    return Client(api_url=api_url, api_key=api_key)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


@dataclass
class _SpanState:
    span_id: str
    name: str
    run_type: str
    start: datetime
    inputs: Any
    metadata: dict[str, Any]
    tags: list[str]
    parent_id: str | None
    ls_run: Any | None = None
    ls_error: str | None = None
    outputs: Any = None
    error: str | None = None


class Span:
    """Handle yielded by ``Tracer.span``; set ``outputs`` / ``error`` inside the block."""

    def __init__(self, tracer: "Tracer", state: _SpanState):
        self._tracer = tracer
        self._state = state
        self.outputs: Any = None
        self.error: str | None = None
        self.metadata: dict[str, Any] = {}

    @property
    def span_id(self) -> str:
        return self._state.span_id

    def set_outputs(self, outputs: Any) -> None:
        self.outputs = outputs

    def add_metadata(self, **kwargs: Any) -> None:
        self.metadata.update(kwargs)


class Tracer:
    def __init__(self, run_id: str, settings: Settings, trace_file: Path | None = None):
        self.run_id = run_id
        self.settings = settings
        self.trace_file: Path = trace_file or (settings.resolved_traces_dir / "runs" / f"{run_id}.jsonl")
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        self.langsmith_enabled = settings.langsmith_enabled

    @asynccontextmanager
    async def span(
        self,
        name: str,
        run_type: str = "chain",
        *,
        inputs: Any = None,
        metadata: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> AsyncIterator[Span]:
        parent_id = _current_span_id.get()
        ls_parent = _current_ls_run.get()
        start = datetime.now(timezone.utc)
        state = _SpanState(
            span_id=str(uuid.uuid4()),
            name=name,
            run_type=run_type,
            start=start,
            inputs=_jsonable(inputs),
            metadata=_jsonable(metadata or {}),
            tags=list(tags or []),
            parent_id=parent_id,
        )
        span = Span(self, state)

        if self.langsmith_enabled:
            await self._start_langsmith(state, ls_parent, tags or [])

        token_span = _current_span_id.set(state.span_id)
        token_ls = _current_ls_run.set(state.ls_run)
        try:
            yield span
        except BaseException as exc:  # noqa: BLE001 - re-raised after recording
            if span.error is None:
                span.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            _current_span_id.reset(token_span)
            _current_ls_run.reset(token_ls)
            await self._finish(state, span)

    async def _start_langsmith(self, state: _SpanState, ls_parent: Any | None, tags: list[str]) -> None:
        try:
            from langsmith import RunTree

            client = _langsmith_client(self.settings.langchain_api_key, self.settings.langchain_endpoint)
            kwargs: dict[str, Any] = dict(
                name=state.name,
                run_type=state.run_type,
                inputs=state.inputs if isinstance(state.inputs, dict) else {"input": state.inputs},
                tags=tags,
                extra={"metadata": state.metadata},
                start_time=state.start,
            )
            if ls_parent is not None:
                ls_run = ls_parent.create_child(**kwargs)
            else:
                ls_run = RunTree(
                    **kwargs,
                    project_name=self.settings.langchain_project,
                    ls_client=client,
                )
            state.ls_run = ls_run
            await asyncio.to_thread(ls_run.post)
        except Exception as exc:  # noqa: BLE001 - tracing must never break the pipeline
            state.ls_error = f"{type(exc).__name__}: {exc}"
            state.ls_run = None

    async def _finish(self, state: _SpanState, span: Span) -> None:
        end = datetime.now(timezone.utc)
        duration_ms = int((end - state.start).total_seconds() * 1000)
        outputs = _jsonable(span.outputs)
        metadata = {**state.metadata, **span.metadata}
        ls_error = state.ls_error
        ls_run_id: str | None = None
        ls_url: str | None = None

        if state.ls_run is not None:
            try:
                state.ls_run.end(outputs=outputs if isinstance(outputs, dict) else {"output": outputs}, error=span.error, end_time=end)
                await asyncio.to_thread(state.ls_run.patch)
                ls_run_id = str(state.ls_run.id)
                try:
                    ls_url = state.ls_run.get_url()
                except Exception:  # noqa: BLE001
                    ls_url = None
            except Exception as exc:  # noqa: BLE001
                ls_error = f"{type(exc).__name__}: {exc}"

        record: dict[str, Any] = {
            "id": state.span_id,
            "trace_id": self.run_id,
            "parent_id": state.parent_id,
            "name": state.name,
            "run_type": state.run_type,
            "provider": "langsmith+local" if state.ls_run is not None else "local",
            "start_time": _iso(state.start),
            "end_time": _iso(end),
            "duration_ms": duration_ms,
            "status": "error" if span.error else "success",
            "error": span.error,
            "inputs": state.inputs,
            "outputs": outputs,
            "tags": state.tags,
            "metadata": metadata,
            "ls_run_id": ls_run_id,
            "ls_url": ls_url,
            "langsmith_error": ls_error,
        }
        line = json.dumps(record, ensure_ascii=False, default=str)
        async with _lock_for(self.trace_file):
            with open(self.trace_file, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")


def read_local_trace(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    spans: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                spans.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return spans
