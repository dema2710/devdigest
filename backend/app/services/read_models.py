"""Build API response models from persisted runs and artifacts."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.agents import AGENT_SPECS
from app.core.text import extract_citation_numbers, unique_in_order
from app.database.models import (
    AgentExecution,
    Approval,
    Artifact,
    Draft,
    FactCheckRecord,
    ResearchRun,
    ResearchSource,
)
from app.schemas.article import FinalArticle
from app.schemas.factcheck import FactCheckReport
from app.schemas.seo import SEOResult
from app.services.events import iso_utc


def latest_artifact(db: Session, run_id: str, kind: str) -> Artifact | None:
    return (
        db.execute(
            select(Artifact)
            .where(Artifact.run_id == run_id, Artifact.kind == kind)
            .order_by(Artifact.version.desc(), Artifact.id.desc())
        )
        .scalars()
        .first()
    )


def _executions(db: Session, run_id: str) -> list[AgentExecution]:
    return list(
        db.execute(select(AgentExecution).where(AgentExecution.run_id == run_id).order_by(AgentExecution.id.asc()))
        .scalars()
        .all()
    )


def build_agent_infos(run: ResearchRun, executions: list[AgentExecution]) -> list[dict[str, Any]]:
    by_agent: dict[str, list[AgentExecution]] = defaultdict(list)
    for execution in executions:
        by_agent[execution.agent].append(execution)
    fc_latest = by_agent["fact_checker"][-1] if by_agent.get("fact_checker") else None

    infos: list[dict[str, Any]] = []
    for spec in AGENT_SPECS:
        execs = by_agent.get(spec.name, [])
        latest = execs[-1] if execs else None
        if latest is None:
            status = "waiting"
            summary = ""
            error = None
            duration_ms = None
            started_at = None
            completed_at = None
            details: dict[str, Any] = {}
        else:
            status = latest.status
            summary = latest.summary or ""
            error = latest.error
            duration_ms = latest.duration_ms
            started_at = iso_utc(latest.started_at)
            completed_at = iso_utc(latest.completed_at)
            details = dict(latest.details or {})

        if (
            spec.name == "writer"
            and latest is not None
            and fc_latest is not None
            and fc_latest.id > latest.id
            and fc_latest.status == "needs_revision"
            and run.revision_count < run.max_revisions
            and run.status == "running"
        ):
            status = "needs_revision"
            summary = "Queued to revise the draft using fact-checker feedback."

        if spec.name == "human_approval" and latest is not None and latest.status == "awaiting_approval" and run.status == "approved":
            status = "completed"

        infos.append(
            {
                "name": spec.name,
                "label": spec.label,
                "description": spec.description,
                "status": status,
                "attempts": len(execs),
                "duration_ms": duration_ms,
                "summary": summary,
                "error": error,
                "started_at": started_at,
                "completed_at": completed_at,
                "details": details,
            }
        )
    return infos


def compute_progress(run: ResearchRun, agents: list[dict[str, Any]]) -> int:
    if run.status == "approved":
        return 100
    by_name = {a["name"]: a for a in agents}
    if by_name["human_approval"]["status"] == "awaiting_approval":
        return 97
    if by_name["seo_agent"]["attempts"] > 0:
        return 94
    if by_name["editor"]["attempts"] > 0:
        return 86
    if by_name["fact_checker"]["attempts"] > 0:
        return 68
    if by_name["writer"]["attempts"] > 0:
        return 45 if by_name["writer"]["status"] != "running" else 42
    if by_name["outliner"]["attempts"] > 0:
        return 35
    if by_name["critical_analysis"]["attempts"] > 0:
        return 25
    if by_name["researcher"]["attempts"] > 0:
        return 12
    return 0


def build_pending_approval(run: ResearchRun, db: Session) -> dict[str, Any] | None:
    if run.status != "awaiting_approval":
        return None
    final_artifact = latest_artifact(db, run.id, "final_article")
    final_payload = final_artifact.payload if final_artifact else {}
    fc_record = (
        db.execute(
            select(FactCheckRecord).where(FactCheckRecord.run_id == run.id).order_by(FactCheckRecord.id.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    report = fc_record.payload if fc_record else {}
    issues: list[str] = []
    if report and not report.get("approved", False):
        for item in (report.get("revision_instructions") or [])[:6]:
            issues.append(str(item))
        if not issues:
            for claim in report.get("claims") or []:
                if claim.get("status") != "VERIFIED":
                    issues.append(f"[{claim.get('status')}] {claim.get('claim', '')}")
    elif report:
        for claim in report.get("claims") or []:
            if claim.get("status") == "PARTIALLY_SUPPORTED":
                issues.append(f"[Caveat — partially supported] {claim.get('claim', '')}")
    return {
        "title": final_payload.get("title") or run.article_title or "",
        "word_count": int(final_payload.get("word_count") or run.final_word_count or 0),
        "fact_check_status": report.get("overall_status") or run.fact_check_status,
        "fact_check_approved": report.get("approved") if report else run.fact_check_approved,
        "unresolved_issues": issues[:8],
        "cycle": int(run.human_revision_count),
        "human_revision_count": int(run.human_revision_count),
        "max_human_revisions": int(run.max_human_revisions),
    }


def _summary_base(db: Session, run: ResearchRun, agents: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    source_count = int(
        db.execute(select(func.count(ResearchSource.id)).where(ResearchSource.run_id == run.id)).scalar_one() or 0
    )
    if agents is None:
        agents = build_agent_infos(run, _executions(db, run.id))
    completed = sum(1 for a in agents if a["status"] == "completed")
    return {
        "run_id": run.id,
        "topic": run.topic,
        "target_audience": run.target_audience,
        "target_word_count": run.target_word_count,
        "writing_style": run.writing_style,
        "status": run.status,
        "current_stage": run.current_stage,
        "approval_status": run.approval_status,
        "created_at": iso_utc(run.created_at),
        "updated_at": iso_utc(run.updated_at),
        "progress_percent": compute_progress(run, agents),
        "source_count": source_count,
        "word_count": int(run.final_word_count or 0),
        "article_title": run.article_title,
        "fact_check_status": run.fact_check_status,
        "fact_check_approved": run.fact_check_approved,
        "seo_title": run.seo_title,
        "seo_slug": run.seo_slug,
        "error_message": run.error_message,
        "execution_mode": run.execution_mode,
        "is_demo": bool(run.is_demo),
        "revision_count": int(run.revision_count or 0),
        "human_revision_count": int(run.human_revision_count or 0),
        "max_revisions": int(run.max_revisions or 3),
        "agents_completed": completed,
        "agents_total": len(AGENT_SPECS),
        "is_awaiting_approval": run.status == "awaiting_approval",
    }


def run_summary(db: Session, run: ResearchRun) -> dict[str, Any]:
    return _summary_base(db, run)


def run_detail(db: Session, run: ResearchRun) -> dict[str, Any]:
    agents = build_agent_infos(run, _executions(db, run.id))
    data = _summary_base(db, run, agents)
    data.update(
        {
            "agents": agents,
            "pending_approval": build_pending_approval(run, db),
            "approved_at": iso_utc(run.approved_at),
            "max_human_revisions": int(run.max_human_revisions or 3),
        }
    )
    return data


def status_response(db: Session, run: ResearchRun) -> dict[str, Any]:
    detail = run_detail(db, run)
    return {
        "run_id": detail["run_id"],
        "status": detail["status"],
        "current_stage": detail["current_stage"],
        "approval_status": detail["approval_status"],
        "revision_count": detail["revision_count"],
        "human_revision_count": detail["human_revision_count"],
        "max_revisions": detail["max_revisions"],
        "max_human_revisions": detail["max_human_revisions"],
        "progress_percent": detail["progress_percent"],
        "agents": detail["agents"],
        "pending_approval": detail["pending_approval"],
        "error_message": detail["error_message"],
        "fact_check_status": detail["fact_check_status"],
        "fact_check_approved": detail["fact_check_approved"],
        "updated_at": detail["updated_at"],
        "is_awaiting_approval": detail["status"] == "awaiting_approval",
    }


def sources_response(db: Session, run: ResearchRun) -> dict[str, Any]:
    rows = list(
        db.execute(select(ResearchSource).where(ResearchSource.run_id == run.id).order_by(ResearchSource.ref.asc()))
        .scalars()
        .all()
    )
    corpus_artifact = latest_artifact(db, run.id, "research_corpus")
    corpus = corpus_artifact.payload if corpus_artifact else {}
    sources = [
        {
            "ref": row.ref,
            "title": row.title,
            "url": row.url,
            "domain": row.domain,
            "publication_date": row.publication_date,
            "description": row.description,
            "source_type": row.source_type,
            "credibility_score": row.credibility_score,
            "credibility_level": row.credibility_level,
            "relevance_score": row.relevance_score,
            "retrieved_at": iso_utc(row.retrieved_at),
            "findings": row.findings or [],
        }
        for row in rows
    ]
    return {
        "run_id": run.id,
        "topic": run.topic,
        "total": len(sources),
        "sources": sources,
        "research_questions": corpus.get("research_questions", []),
        "key_facts": corpus.get("key_facts", []),
        "supporting_evidence": corpus.get("supporting_evidence", []),
        "contradictory_findings": corpus.get("contradictory_findings", []),
        "limitations": corpus.get("limitations", []),
        "research_diagnostics": corpus.get("research_diagnostics", []),
        "search_queries": corpus.get("search_queries", []),
    }


def article_response(db: Session, run: ResearchRun) -> dict[str, Any] | None:
    final_artifact = latest_artifact(db, run.id, "final_article")
    if final_artifact is None:
        return None
    final = FinalArticle.model_validate(final_artifact.payload)
    seo_artifact = latest_artifact(db, run.id, "seo_metadata")
    seo = SEOResult.model_validate(seo_artifact.payload) if seo_artifact else None
    fc_record = (
        db.execute(
            select(FactCheckRecord).where(FactCheckRecord.run_id == run.id).order_by(FactCheckRecord.id.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    fc_summary = None
    if fc_record is not None:
        report = FactCheckReport.model_validate(fc_record.payload)
        fc_summary = {
            "draft_version": report.draft_version,
            "overall_status": report.overall_status,
            "approved": report.approved,
            "total_claims": report.total_claims,
            "verified": report.verified,
            "partially_supported": report.partially_supported,
            "unsupported": report.unsupported,
            "contradicted": report.contradicted,
            "citation_issues": len(report.citation_issues),
            "checked_draft_matches_article": (not final.human_edited) and report.draft_version == final.draft_version,
        }
    rows = list(
        db.execute(select(ResearchSource).where(ResearchSource.run_id == run.id).order_by(ResearchSource.ref.asc()))
        .scalars()
        .all()
    )
    citations_used = unique_in_order(extract_citation_numbers(final.markdown))
    cited_refs = set(citations_used)
    references = [
        {
            "ref": row.ref,
            "title": row.title,
            "url": row.url,
            "domain": row.domain,
            "source_type": row.source_type,
        }
        for row in rows
        if row.ref in cited_refs
    ]
    return {
        "run_id": run.id,
        "title": final.title,
        "markdown": final.markdown,
        "word_count": final.word_count,
        "draft_version": final.draft_version,
        "is_human_edited": final.human_edited,
        "updated_at": iso_utc(final.updated_at or final_artifact.updated_at),
        "approval_status": run.approval_status,
        "run_status": run.status,
        "can_edit": run.status == "awaiting_approval",
        "seo": seo.model_dump(mode="json") if seo else None,
        "fact_check_summary": fc_summary,
        "references": references,
        "citations_used": citations_used,
        "source_count": len(rows),
        "target_word_count": run.target_word_count,
    }


def fact_check_response(db: Session, run: ResearchRun) -> dict[str, Any]:
    records = list(
        db.execute(select(FactCheckRecord).where(FactCheckRecord.run_id == run.id).order_by(FactCheckRecord.id.asc()))
        .scalars()
        .all()
    )
    history = [FactCheckReport.model_validate(rec.payload).model_dump(mode="json") for rec in records]
    drafts = list(
        db.execute(select(Draft).where(Draft.run_id == run.id).order_by(Draft.version.asc())).scalars().all()
    )
    approvals = list(
        db.execute(select(Approval).where(Approval.run_id == run.id).order_by(Approval.id.asc())).scalars().all()
    )
    revision_history = [
        {
            "version": d.version,
            "title": d.title,
            "word_count": d.word_count,
            "origin": d.origin,
            "revision_reason": d.revision_reason,
            "feedback": d.feedback,
            "created_at": iso_utc(d.created_at),
        }
        for d in drafts
    ]
    approval_history = [
        {"decision": a.decision, "feedback": a.feedback, "created_at": iso_utc(a.created_at)} for a in approvals
    ]
    return {
        "run_id": run.id,
        "latest": history[-1] if history else None,
        "history": history,
        "revision_history": revision_history,
        "approvals": approval_history,
        "total_revisions": max(0, len(drafts) - 1),
        "max_revisions": int(run.max_revisions or 3),
        "human_revision_count": int(run.human_revision_count or 0),
        "max_human_revisions": int(run.max_human_revisions or 3),
    }
