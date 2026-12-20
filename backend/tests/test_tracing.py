"""Observability tests: always-on local JSONL traces and optional LangSmith mirroring."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import tracing as tracing_module
from app.services.tracing import Tracer, read_local_trace
from tests.fakes import make_settings


async def test_local_trace_records_nested_spans_durations_and_outputs(tmp_path):
    settings = make_settings(tmp_path)
    tracer = Tracer("run-local-1", settings)
    async with tracer.span("agent:demo", "chain", inputs={"topic": "x"}, metadata={"agent": "demo"}) as parent:
        async with tracer.span("llm:demo", "llm", inputs={"messages": ["hi"]}) as child:
            child.set_outputs({"parsed": {"ok": True}})
        parent.set_outputs({"summary": "done"})

    path = settings.resolved_traces_dir / "runs" / "run-local-1.jsonl"
    assert path.exists()
    spans = read_local_trace(path)
    assert len(spans) == 2
    child, parent_span = spans[0], spans[1]
    assert child["name"] == "llm:demo" and parent_span["name"] == "agent:demo"
    assert child["parent_id"] == parent_span["id"]
    assert parent_span["parent_id"] is None
    assert child["run_type"] == "llm"
    assert child["outputs"] == {"parsed": {"ok": True}}
    assert parent_span["outputs"] == {"summary": "done"}
    assert parent_span["status"] == "success" and parent_span["error"] is None
    assert parent_span["duration_ms"] >= 0
    assert parent_span["provider"] == "local"
    assert parent_span["trace_id"] == "run-local-1"
    assert parent_span["metadata"]["agent"] == "demo"
    assert parent_span["ls_run_id"] is None


async def test_local_trace_records_errors_without_losing_span(tmp_path):
    settings = make_settings(tmp_path)
    tracer = Tracer("run-local-error", settings)
    with pytest.raises(RuntimeError):
        async with tracer.span("agent:boom", "chain", inputs={"a": 1}) as span:
            raise RuntimeError("boom failure")
    spans = read_local_trace(settings.resolved_traces_dir / "runs" / "run-local-error.jsonl")
    assert len(spans) == 1
    assert spans[0]["status"] == "error"
    assert "boom failure" in spans[0]["error"]


async def test_langsmith_failure_does_not_break_pipeline_and_is_recorded(tmp_path, monkeypatch):
    settings = make_settings(
        tmp_path, langchain_api_key="lsv2_fake_key", langchain_tracing_v2=True, langchain_project="devdigest-test"
    )
    assert settings.langsmith_enabled is True

    def _boom(*args, **kwargs):
        raise RuntimeError("langsmith unavailable")

    monkeypatch.setattr(tracing_module, "_langsmith_client", _boom)
    tracer = Tracer("run-ls-fail", settings)
    async with tracer.span("agent:resilient", "chain", inputs={"x": 1}) as span:
        span.set_outputs({"ok": True})
    spans = read_local_trace(settings.resolved_traces_dir / "runs" / "run-ls-fail.jsonl")
    assert len(spans) == 1
    assert spans[0]["status"] == "success"
    assert spans[0]["provider"] == "local"
    assert "langsmith unavailable" in (spans[0]["langsmith_error"] or "")


async def test_langsmith_mirroring_uses_run_tree_when_enabled(tmp_path, monkeypatch):
    settings = make_settings(
        tmp_path, langchain_api_key="lsv2_fake_key", langchain_tracing_v2=True, langchain_project="devdigest-test"
    )
    created: list["FakeRunTree"] = []

    class FakeRunTree:
        _counter = 0

        def __init__(self, **kwargs):
            FakeRunTree._counter += 1
            self.id = f"00000000-0000-0000-0000-{FakeRunTree._counter:012d}"
            self.kwargs = kwargs
            self.name = kwargs.get("name")
            self.children: list[FakeRunTree] = []
            self.posted = False
            self.patched = False
            self.ended = False
            self.outputs = None
            self.error = None
            created.append(self)

        def post(self, exclude_child_runs=True):
            self.posted = True

        def create_child(self, **kwargs):
            child = FakeRunTree(**kwargs)
            child.parent = self
            self.children.append(child)
            return child

        def end(self, outputs=None, error=None, end_time=None, **kwargs):
            self.ended = True
            self.outputs = outputs
            self.error = error

        def patch(self):
            self.patched = True

        def get_url(self):
            return f"https://smith.example/runs/{self.id}"

    monkeypatch.setattr(tracing_module, "_langsmith_client", lambda *a, **k: object())
    import langsmith

    monkeypatch.setattr(langsmith, "RunTree", FakeRunTree)

    tracer = Tracer("run-ls-ok", settings)
    async with tracer.span("agent:root", "chain", inputs={"step": 1}, tags=["t1"]) as parent:
        async with tracer.span("llm:child", "llm", inputs={"messages": ["x"]}) as child:
            child.set_outputs({"parsed": {"ok": True}})
        parent.set_outputs({"summary": "root done"})

    spans = read_local_trace(settings.resolved_traces_dir / "runs" / "run-ls-ok.jsonl")
    assert len(spans) == 2
    assert all(s["provider"] == "langsmith+local" for s in spans)
    assert all(s["ls_run_id"] and s["ls_url"].startswith("https://smith.example/runs/") for s in spans)
    assert all(s["langsmith_error"] is None for s in spans)
    # Parent and child both posted/patched, child was created from the parent RunTree
    assert len(created) == 2
    assert created[0].children == [created[1]]
    assert all(r.posted and r.patched and r.ended for r in created)
    assert created[0].kwargs["project_name"] == "devdigest-test"
    assert created[1].error is None


def test_trace_file_is_json_lines(tmp_path):
    settings = make_settings(tmp_path)
    tracer = Tracer("run-jsonl", settings)

    async def _run():
        async with tracer.span("one", "chain", inputs={"a": 1}):
            pass

    import asyncio

    asyncio.run(_run())
    path: Path = settings.resolved_traces_dir / "runs" / "run-jsonl.jsonl"
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["name"] == "one"
