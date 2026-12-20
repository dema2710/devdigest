"""DevDigest REST API endpoints."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AppRuntime, get_db, get_runtime
from app.core.text import slugify, truncate
from app.database.models import Artifact, Approval, FactCheckRecord, ResearchRun
from app.schemas.api import (
    AgentInfo,
    ApprovalRequest,
    ApprovalResponse,
    ArticleResponse,
    ArticleUpdateRequest,
    ChangeRequest,
    ChangeRequestResponse,
    FactCheckResponse,
    HealthResponse,
    ResearchCreateRequest,
    ResearchCreateResponse,
    RunDetail,
    RunListResponse,
    RunSummary,
    SEORecordResponse,
    SourcesResponse,
    StatusResponse,
)
from app.schemas.article import FinalArticle
from app.schemas.factcheck import FactCheckReport
from app.schemas.seo import SEOResult
from app.services.events import TERMINAL_EVENTS, format_sse
from app.services.read_models import (
    article_response,
    fact_check_response,
    latest_artifact,
    run_detail,
    run_summary,
    sources_response,
    status_response,
)
from app.core.text import count_words

router = APIRouter(prefix="/api", tags=["research"])

ACTIVE_STATUSES = ("queued", "running", "awaiting_approval")


def _get_run_or_404(db: Session, run_id: str) -> ResearchRun:
    run = db.get(ResearchRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Research run '{run_id}' was not found.")
    return run


def _normalize_topic(topic: str) -> str:
    return " ".join(topic.lower().split())


@router.get("/health", response_model=HealthResponse)
def health(runtime: AppRuntime = Depends(get_runtime)) -> dict[str, Any]:
    s = runtime.settings
    return {
        "status": "ok",
        "app": s.app_name,
        "version": "1.0.0",
        "llm_configured": bool(s.llm_configured or not runtime.require_llm_key),
        "llm_model": s.llm_model,
        "llm_base_url": s.llm_base_url,
        "tracing_mode": s.langsmith_mode,
        "langsmith_enabled": s.langsmith_enabled,
        "max_revisions": s.max_revisions,
        "database": "sqlite",
    }


@router.post("/research", response_model=ResearchCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_research(
    payload: ResearchCreateRequest,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict[str, Any]:
    settings = runtime.settings
    if runtime.require_llm_key and not settings.llm_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "DEEPSEEK_API_KEY is not configured. Copy .env.example to .env, add your DeepSeek API key, "
                "and restart the backend. Only a DeepSeek key is required."
            ),
        )

    normalized = _normalize_topic(payload.topic)
    existing = (
        db.execute(
            select(ResearchRun)
            .where(ResearchRun.normalized_topic == normalized, ResearchRun.status.in_(ACTIVE_STATUSES))
            .order_by(ResearchRun.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A research run for this exact topic is already active (status: {existing.status}). "
                f"Open run {existing.id} instead of starting a duplicate."
            ),
            headers={"X-Existing-Run-Id": existing.id},
        )

    now = datetime.now(timezone.utc)
    run = ResearchRun(
        id=str(uuid.uuid4()),
        topic=payload.topic,
        normalized_topic=normalized,
        target_audience=payload.target_audience,
        target_word_count=payload.target_word_count,
        writing_style=payload.writing_style,
        status="queued",
        current_stage="queued",
        approval_status="pending",
        revision_count=0,
        human_revision_count=0,
        max_revisions=settings.max_revisions,
        max_human_revisions=settings.max_human_revisions,
        execution_mode="live",
        is_demo=False,
        created_at=now,
        updated_at=now,
    )
    db.add(run)
    db.commit()
    run_id = run.id
    created_at = now.isoformat()

    await runtime.pipeline.start_run(run_id)
    return {
        "run_id": run_id,
        "status": "queued",
        "topic": payload.topic,
        "created_at": created_at,
        "execution_mode": "live",
    }


@router.get("/research", response_model=RunListResponse)
def list_research(
    db: Session = Depends(get_db),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    query = select(ResearchRun)
    count_query = select(func.count(ResearchRun.id))
    if status_filter:
        query = query.where(ResearchRun.status == status_filter)
        count_query = count_query.where(ResearchRun.status == status_filter)
    rows = (
        db.execute(query.order_by(ResearchRun.created_at.desc()).limit(limit)).scalars().all()
    )
    total = int(db.execute(count_query).scalar_one() or 0)
    return {"runs": [run_summary(db, r) for r in rows], "total": total}


@router.get("/research/{run_id}", response_model=RunDetail)
def get_research(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    return run_detail(db, run)


@router.get("/research/{run_id}/status", response_model=StatusResponse)
def get_status(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    return status_response(db, run)


@router.get("/research/{run_id}/events")
async def stream_events(
    run_id: str,
    request: Request,
    follow: bool = Query(default=True, description="Keep the SSE stream open for live events"),
    after_id: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    runtime: AppRuntime = Depends(get_runtime),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    _get_run_or_404(db, run_id)
    db.close()
    bus = runtime.events

    async def event_generator() -> AsyncIterator[str]:
        start_after = after_id
        if last_event_id:
            try:
                start_after = max(start_after, int(last_event_id))
            except ValueError:
                pass

        if not follow:
            for ev in bus.fetch_backlog(run_id, after_id=start_after):
                yield format_sse(ev)
            return

        queue = bus.subscribe(run_id)
        last_id = start_after
        try:
            backlog = bus.fetch_backlog(run_id, after_id=start_after)
            for ev in backlog:
                if ev["id"] <= last_id:
                    continue
                yield format_sse(ev)
                last_id = ev["id"]
            if any(ev["type"] in TERMINAL_EVENTS for ev in backlog):
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if ev["id"] <= last_id:
                    continue
                yield format_sse(ev)
                last_id = ev["id"]
                if ev["type"] in TERMINAL_EVENTS:
                    break
        except asyncio.CancelledError:
            raise
        finally:
            bus.unsubscribe(run_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/research/{run_id}/sources", response_model=SourcesResponse)
def get_sources(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    return sources_response(db, run)


@router.get("/research/{run_id}/article", response_model=ArticleResponse)
def get_article(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    data = article_response(db, run)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The article has not been generated yet. Wait for the Editor stage to finish.",
        )
    return data


@router.put("/research/{run_id}/article", response_model=ArticleResponse)
async def update_article(
    run_id: str,
    payload: ArticleUpdateRequest,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    if run.status != "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"The article can only be edited while the run is awaiting approval (current status: {run.status}). "
                "Approved articles are locked."
            ),
        )
    artifact = latest_artifact(db, run_id, "final_article")
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No article exists yet for this run.")
    final = FinalArticle.model_validate(artifact.payload)
    markdown = payload.markdown.replace("\r\n", "\n").strip()
    if len(markdown) < 100:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Article Markdown is too short.")
    title = (payload.title or "").strip() or final.title
    final.title = truncate(title, 200)
    final.markdown = markdown
    final.word_count = count_words(markdown)
    final.human_edited = True
    final.updated_at = datetime.now(timezone.utc)

    runtime.journal.save_artifact(run_id, "final_article", final.model_dump(mode="json"), replace=True)
    run.article_title = final.title
    run.final_word_count = final.word_count
    run.updated_at = datetime.now(timezone.utc)
    db.commit()

    await runtime.events.publish(
        run_id,
        "article_edited",
        message="Human editor saved changes to the article Markdown.",
        data={"title": final.title, "word_count": final.word_count, "draft_version": final.draft_version},
    )
    db.expire_all()
    refreshed = _get_run_or_404(db, run_id)
    data = article_response(db, refreshed)
    if data is None:  # pragma: no cover - artifact exists
        raise HTTPException(status_code=500, detail="Failed to reload the saved article.")
    return data


@router.get("/research/{run_id}/fact-check", response_model=FactCheckResponse)
def get_fact_check(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    return fact_check_response(db, run)


@router.get("/research/{run_id}/seo", response_model=SEORecordResponse)
def get_seo(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    artifact = latest_artifact(db, run_id, "seo_metadata")
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SEO metadata is not available yet.")
    seo = SEOResult.model_validate(artifact.payload)
    return {"run_id": run.id, **seo.model_dump(mode="json")}


def _approval_acknowledgement_reason(db: Session, run_id: str) -> str | None:
    """Return why an explicit unverified acknowledgement is required, or None.

    Approval is gated when the article was modified after the latest fact-check,
    when the report refers to a different draft, when no report exists, or when
    the latest fact-check did not approve the draft.
    """
    artifact = latest_artifact(db, run_id, "final_article")
    if artifact is None:
        return "No final article exists for this run."
    final = FinalArticle.model_validate(artifact.payload)
    fc_record = (
        db.execute(
            select(FactCheckRecord).where(FactCheckRecord.run_id == run_id).order_by(FactCheckRecord.id.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    reasons: list[str] = []
    if final.human_edited:
        reasons.append("the article was edited manually after the latest fact-check")
    if fc_record is None:
        reasons.append("no fact-check report exists for this article")
    else:
        report = FactCheckReport.model_validate(fc_record.payload)
        if not report.approved:
            reasons.append("the automated fact-check did not approve the draft")
        if report.draft_version != final.draft_version:
            reasons.append("the fact-check report refers to a different draft version")
    if not reasons:
        return None
    return "; ".join(reasons)


@router.post("/research/{run_id}/approve", response_model=ApprovalResponse)
async def approve_research(
    run_id: str,
    payload: ApprovalRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    if run.status != "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only runs awaiting approval can be approved (current status: {run.status}).",
        )
    ack_reason = _approval_acknowledgement_reason(db, run_id)
    if ack_reason and not (payload and payload.acknowledge_unverified):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Explicit acknowledgement is required before approving: "
                f'{ack_reason}. Resend with {{"acknowledge_unverified": true}} to confirm.'
            ),
        )
    db.close()
    await runtime.pipeline.resume_run(run_id, {"decision": "approve"}, wait=True)

    fresh = runtime.journal.get_run(run_id)
    if fresh is None:
        raise HTTPException(status_code=500, detail="Run disappeared during approval.")
    if fresh.status == "failed":
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Approval could not be completed: {fresh.error_message or 'pipeline error'}",
        )
    if fresh.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Run was not awaiting approval when the decision was processed (current status: {fresh.status}).",
        )
    approved_at = fresh.approved_at.isoformat() if fresh.approved_at else None
    return {
        "run_id": run_id,
        "status": "approved",
        "approval_status": "approved",
        "message": "Article approved and finalized. It is now marked as approved in DevDigest.",
        "approved_at": approved_at,
    }


@router.post("/research/{run_id}/request-changes", response_model=ChangeRequestResponse)
async def request_changes(
    run_id: str,
    payload: ChangeRequest,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict[str, Any]:
    run = _get_run_or_404(db, run_id)
    if run.status != "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Changes can only be requested while the run is awaiting approval (current status: {run.status}).",
        )
    if int(run.human_revision_count or 0) >= int(run.max_human_revisions or 3):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Maximum human revision rounds ({run.max_human_revisions}) reached for this run. "
                "Approve the article or start a new research run with a refined topic."
            ),
        )
    next_cycle = int(run.human_revision_count or 0) + 1
    db.close()
    task = await runtime.pipeline.resume_run(
        run_id, {"decision": "request_changes", "feedback": payload.feedback}, wait=False
    )
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This run is no longer awaiting approval (it may already be processing another decision).",
        )
    return {
        "run_id": run_id,
        "status": "running",
        "approval_status": "changes_requested",
        "message": "Feedback recorded. The Writer will revise the article and it will be fact-checked and edited again before returning for approval.",
        "human_revision_count": next_cycle,
    }


@router.get("/research/{run_id}/export")
def export_markdown(run_id: str, db: Session = Depends(get_db)) -> Response:
    run = _get_run_or_404(db, run_id)
    artifact = latest_artifact(db, run_id, "final_article")
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No article is available to export yet.")
    final = FinalArticle.model_validate(artifact.payload)
    markdown = final.markdown
    if not markdown.lstrip().startswith("# "):
        markdown = f"# {final.title}\n\n{markdown}"
    markdown = markdown.rstrip() + "\n"
    filename = slugify(run.seo_slug or final.title or run.id, max_length=70) + ".md"
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
