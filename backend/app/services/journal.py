"""Persistence operations for the pipeline (runs, executions, artifacts, drafts, approvals)."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.agents import AGENT_NAMES
from app.database.models import (
    AgentExecution,
    Approval,
    Artifact,
    Draft,
    FactCheckRecord,
    PipelineEvent,
    ResearchRun,
    ResearchSource,
)
from app.services.events import EventBus, iso_utc, serialize_event


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


@dataclass
class ExecutionHandle:
    exec_id: int
    attempt: int


class Journal:
    def __init__(self, session_factory: Callable[[], Session] | sessionmaker[Session], events: EventBus):
        self._sf = session_factory
        self.events = events

    def _session(self) -> Session:
        return self._sf()

    # ------------------------------------------------------------------ runs
    def get_run(self, run_id: str) -> ResearchRun | None:
        db = self._session()
        try:
            return db.get(ResearchRun, run_id)
        finally:
            db.close()

    def set_run_stage(self, run_id: str, stage: str, status: str | None = None) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            run.current_stage = stage
            if status:
                run.status = status
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    def mark_running(self, run_id: str, stage: str | None = None) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            run.status = "running"
            run.error_message = None
            if stage:
                run.current_stage = stage
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    def mark_awaiting_approval(self, run_id: str) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            run.status = "awaiting_approval"
            run.approval_status = "pending"
            run.current_stage = "human_approval"
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    def claim_awaiting_run(self, run_id: str) -> bool:
        """Atomically transition awaiting_approval -> running for a human decision.

        Returns False when the run is not awaiting approval (prevents duplicate decisions).
        """
        db = self._session()
        try:
            result = db.execute(
                ResearchRun.__table__.update()
                .where(ResearchRun.id == run_id, ResearchRun.status == "awaiting_approval")
                .values(status="running", current_stage="human_approval", updated_at=datetime.now(timezone.utc))
            )
            db.commit()
            return bool(result.rowcount == 1)
        finally:
            db.close()

    def mark_approved(self, run_id: str) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            now = datetime.now(timezone.utc)
            run.status = "approved"
            run.approval_status = "approved"
            run.current_stage = "completed"
            run.approved_at = now
            run.updated_at = now
            db.commit()
        finally:
            db.close()

    def mark_failed(self, run_id: str, error: str, agent: str | None = None) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            run.status = "failed"
            run.error_message = error[:4000]
            if agent:
                run.current_stage = agent
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    def update_counters(
        self,
        run_id: str,
        *,
        revision_count: int | None = None,
        human_revision_count: int | None = None,
        approval_status: str | None = None,
    ) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            if revision_count is not None:
                run.revision_count = int(revision_count)
            if human_revision_count is not None:
                run.human_revision_count = int(human_revision_count)
            if approval_status is not None:
                run.approval_status = approval_status
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    def apply_state_updates(self, run_id: str, updates: dict[str, Any]) -> None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if not run:
                return
            if "revision_count" in updates and updates["revision_count"] is not None:
                run.revision_count = int(updates["revision_count"])
            if "human_revision_count" in updates and updates["human_revision_count"] is not None:
                run.human_revision_count = int(updates["human_revision_count"])
            report = updates.get("fact_check_report")
            if isinstance(report, dict):
                run.fact_check_status = report.get("overall_status")
                run.fact_check_approved = bool(report.get("approved"))
            if isinstance(updates.get("final_article"), dict):
                fa = updates["final_article"]
                run.article_title = fa.get("title") or run.article_title
                run.final_word_count = int(fa.get("word_count") or 0)
            if isinstance(updates.get("seo_metadata"), dict):
                seo = updates["seo_metadata"]
                run.seo_slug = seo.get("slug") or run.seo_slug
                run.seo_title = seo.get("seo_title") or run.seo_title
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    # ------------------------------------------------------------ executions
    def start_execution(self, run_id: str, agent: str) -> ExecutionHandle:
        db = self._session()
        try:
            max_attempt = db.execute(
                select(func.max(AgentExecution.attempt)).where(
                    AgentExecution.run_id == run_id, AgentExecution.agent == agent
                )
            ).scalar_one_or_none()
            attempt = int(max_attempt or 0) + 1
            row = AgentExecution(
                run_id=run_id,
                agent=agent,
                attempt=attempt,
                status="running",
                started_at=datetime.now(timezone.utc),
                details={},
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return ExecutionHandle(exec_id=row.id, attempt=attempt)
        finally:
            db.close()

    def finish_execution(
        self,
        exec_id: int,
        status: str,
        duration_ms: int,
        summary: str,
        details: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        db = self._session()
        try:
            row = db.get(AgentExecution, exec_id)
            if not row:
                return
            row.status = status
            row.duration_ms = duration_ms
            row.summary = summary[:4000]
            row.details = _jsonable(details or {})
            row.error = error
            row.completed_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    # -------------------------------------------------------------- artifacts
    def save_artifact(self, run_id: str, kind: str, payload: dict[str, Any], *, replace: bool = True, version: int | None = None) -> None:
        db = self._session()
        try:
            data = _jsonable(payload)
            existing = (
                db.execute(
                    select(Artifact).where(Artifact.run_id == run_id, Artifact.kind == kind).order_by(Artifact.version.desc(), Artifact.id.desc())
                )
                .scalars()
                .first()
            )
            if existing is not None and replace:
                existing.payload = data
                existing.updated_at = datetime.now(timezone.utc)
            else:
                next_version = version
                if next_version is None:
                    max_v = db.execute(
                        select(func.max(Artifact.version)).where(Artifact.run_id == run_id, Artifact.kind == kind)
                    ).scalar_one_or_none()
                    next_version = int(max_v or 0) + 1
                db.add(Artifact(run_id=run_id, kind=kind, version=next_version, payload=data))
            db.commit()
        finally:
            db.close()

    def get_artifact(self, run_id: str, kind: str) -> dict[str, Any] | None:
        db = self._session()
        try:
            row = (
                db.execute(
                    select(Artifact).where(Artifact.run_id == run_id, Artifact.kind == kind).order_by(Artifact.version.desc(), Artifact.id.desc())
                )
                .scalars()
                .first()
            )
            if row is None:
                return None
            return {"kind": row.kind, "version": row.version, "payload": row.payload, "updated_at": iso_utc(row.updated_at)}
        finally:
            db.close()

    # ---------------------------------------------------------------- sources
    def save_sources(self, run_id: str, sources: list[dict[str, Any]]) -> None:
        db = self._session()
        try:
            existing = db.execute(select(ResearchSource).where(ResearchSource.run_id == run_id)).scalars().all()
            for row in existing:
                db.delete(row)
            db.flush()
            for s in sources:
                db.add(
                    ResearchSource(
                        run_id=run_id,
                        ref=int(s["ref"]),
                        title=s.get("title", "")[:1000],
                        url=s.get("url", ""),
                        domain=s.get("domain", ""),
                        publication_date=s.get("publication_date"),
                        description=s.get("description", ""),
                        source_type=s.get("source_type", "other"),
                        credibility_score=int(s.get("credibility_score", 50)),
                        credibility_level=s.get("credibility_level", "low"),
                        relevance_score=float(s.get("relevance_score", 0.0)),
                        retrieved_at=_parse_dt(s.get("retrieved_at")),
                        excerpt=s.get("excerpt", ""),
                        findings=_jsonable(s.get("findings", [])),
                    )
                )
            db.commit()
        finally:
            db.close()

    # ----------------------------------------------------------------- drafts
    def save_draft(self, run_id: str, draft: dict[str, Any]) -> None:
        db = self._session()
        try:
            version = int(draft["version"])
            existing = db.execute(
                select(Draft).where(Draft.run_id == run_id, Draft.version == version)
            ).scalar_one_or_none()
            if existing is not None:
                existing.title = draft.get("title", "")
                existing.markdown = draft.get("markdown", "")
                existing.word_count = int(draft.get("word_count", 0))
                existing.revision_reason = draft.get("revision_reason", "initial")
                existing.feedback = draft.get("feedback", "")
            else:
                db.add(
                    Draft(
                        run_id=run_id,
                        version=version,
                        title=draft.get("title", ""),
                        markdown=draft.get("markdown", ""),
                        word_count=int(draft.get("word_count", 0)),
                        origin="writer",
                        revision_reason=draft.get("revision_reason", "initial"),
                        feedback=draft.get("feedback", ""),
                        created_at=_parse_dt(draft.get("created_at")),
                    )
                )
            db.commit()
        finally:
            db.close()

    def list_drafts(self, run_id: str) -> list[Draft]:
        db = self._session()
        try:
            return list(
                db.execute(select(Draft).where(Draft.run_id == run_id).order_by(Draft.version.asc())).scalars().all()
            )
        finally:
            db.close()

    def list_approvals(self, run_id: str) -> list[Approval]:
        db = self._session()
        try:
            return list(
                db.execute(select(Approval).where(Approval.run_id == run_id).order_by(Approval.id.asc())).scalars().all()
            )
        finally:
            db.close()

    # ------------------------------------------------------------ fact checks
    def save_fact_check(self, run_id: str, report: dict[str, Any]) -> None:
        db = self._session()
        try:
            db.add(
                FactCheckRecord(
                    run_id=run_id,
                    draft_version=int(report.get("draft_version", 1)),
                    approved=bool(report.get("approved", False)),
                    overall_status=report.get("overall_status", "requires_revision"),
                    payload=_jsonable(report),
                    created_at=_parse_dt(report.get("checked_at")),
                )
            )
            db.commit()
        finally:
            db.close()

    def list_fact_checks(self, run_id: str) -> list[FactCheckRecord]:
        db = self._session()
        try:
            return list(
                db.execute(
                    select(FactCheckRecord).where(FactCheckRecord.run_id == run_id).order_by(FactCheckRecord.id.asc())
                )
                .scalars()
                .all()
            )
        finally:
            db.close()

    # --------------------------------------------------------------- approval
    def ensure_approval_gate(self, run_id: str, cycle: int, payload: dict[str, Any] | None = None) -> bool:
        """Create the human_approval execution once per cycle; returns True if newly created."""
        db = self._session()
        try:
            attempt = cycle + 1
            existing = db.execute(
                select(AgentExecution).where(
                    AgentExecution.run_id == run_id,
                    AgentExecution.agent == "human_approval",
                    AgentExecution.attempt == attempt,
                )
            ).scalar_one_or_none()
            created = existing is None
            if created:
                db.add(
                    AgentExecution(
                        run_id=run_id,
                        agent="human_approval",
                        attempt=attempt,
                        status="awaiting_approval",
                        started_at=datetime.now(timezone.utc),
                        summary="Waiting for human approval",
                        details=_jsonable(payload or {}),
                    )
                )
            run = db.get(ResearchRun, run_id)
            if created and run:
                run.status = "awaiting_approval"
                run.approval_status = "pending"
                run.current_stage = "human_approval"
                run.updated_at = datetime.now(timezone.utc)
            db.commit()
            return created
        finally:
            db.close()

    def complete_approval_gate(self, run_id: str, cycle: int, decision: str, feedback: str, summary: str) -> None:
        db = self._session()
        try:
            attempt = cycle + 1
            existing = db.execute(
                select(AgentExecution).where(
                    AgentExecution.run_id == run_id,
                    AgentExecution.agent == "human_approval",
                    AgentExecution.attempt == attempt,
                )
            ).scalar_one_or_none()
            now = datetime.now(timezone.utc)
            if existing is None:
                existing = AgentExecution(
                    run_id=run_id,
                    agent="human_approval",
                    attempt=attempt,
                    status="completed",
                    started_at=now,
                    details={},
                )
                db.add(existing)
            existing.status = "completed"
            existing.completed_at = now
            if existing.started_at is not None:
                started = existing.started_at
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                existing.duration_ms = max(0, int((now - started).total_seconds() * 1000))
            existing.summary = summary[:4000]
            existing.details = _jsonable({"decision": decision, "feedback": feedback, "cycle": cycle})
            db.add(
                Approval(
                    run_id=run_id,
                    decision="approved" if decision == "approve" else "changes_requested",
                    feedback=feedback or "",
                    created_at=now,
                )
            )
            run = db.get(ResearchRun, run_id)
            if run:
                run.approval_status = "approved" if decision == "approve" else "changes_requested"
                if decision == "approve":
                    run.approved_at = now
                run.updated_at = now
            db.commit()
        finally:
            db.close()

    # ---------------------------------------------------------------- reading
    def status_snapshot(self, run_id: str) -> dict[str, Any] | None:
        db = self._session()
        try:
            run = db.get(ResearchRun, run_id)
            if run is None:
                return None
            executions = list(
                db.execute(
                    select(AgentExecution).where(AgentExecution.run_id == run_id).order_by(AgentExecution.id.asc())
                )
                .scalars()
                .all()
            )
            events = list(
                db.execute(
                    select(PipelineEvent).where(PipelineEvent.run_id == run_id).order_by(PipelineEvent.id.desc()).limit(40)
                )
                .scalars()
                .all()
            )
            approvals = list(
                db.execute(select(Approval).where(Approval.run_id == run_id).order_by(Approval.id.asc())).scalars().all()
            )
            return {
                "run": run,
                "executions": executions,
                "events": [serialize_event(e) for e in reversed(events)],
                "approvals": approvals,
            }
        finally:
            db.close()


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(timezone.utc)
