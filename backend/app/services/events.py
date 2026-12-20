"""Persistent pipeline events and in-process pub/sub for Server-Sent Events."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.database.models import PipelineEvent

TERMINAL_EVENTS = {"run_completed", "run_failed"}


def iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def serialize_event(event: PipelineEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "run_id": event.run_id,
        "type": event.type,
        "agent": event.agent,
        "message": event.message or "",
        "data": event.data or {},
        "created_at": iso_utc(event.created_at),
    }


def format_sse(event: dict[str, Any]) -> str:
    return f"id: {event['id']}\nevent: message\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


class EventBus:
    """Stores every event in SQLite and fans out live events to SSE subscribers."""

    def __init__(self, session_factory: Callable[[], Session] | sessionmaker[Session]):
        self._session_factory = session_factory
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, run_id: str) -> asyncio.Lock:
        lock = self._locks.get(run_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[run_id] = lock
        return lock

    async def publish(
        self,
        run_id: str,
        event_type: str,
        *,
        agent: str | None = None,
        message: str = "",
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        async with self._lock(run_id):
            db = self._session_factory()
            try:
                row = PipelineEvent(
                    run_id=run_id,
                    type=event_type,
                    agent=agent,
                    message=message[:2000],
                    data=data or {},
                    created_at=datetime.now(timezone.utc),
                )
                db.add(row)
                db.commit()
                db.refresh(row)
                event = serialize_event(row)
            finally:
                db.close()
        for queue in list(self._subscribers.get(run_id, set())):
            queue.put_nowait(event)
        return event

    def subscribe(self, run_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.setdefault(run_id, set()).add(queue)
        return queue

    def unsubscribe(self, run_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(run_id)
        if subs is not None:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(run_id, None)

    def fetch_backlog(self, run_id: str, after_id: int = 0, limit: int = 2000) -> list[dict[str, Any]]:
        db = self._session_factory()
        try:
            rows = (
                db.execute(
                    select(PipelineEvent)
                    .where(PipelineEvent.run_id == run_id, PipelineEvent.id > after_id)
                    .order_by(PipelineEvent.id.asc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [serialize_event(r) for r in rows]
        finally:
            db.close()

    def latest_event_id(self, run_id: str) -> int:
        db = self._session_factory()
        try:
            row = db.execute(
                select(PipelineEvent.id).where(PipelineEvent.run_id == run_id).order_by(PipelineEvent.id.desc()).limit(1)
            ).scalar_one_or_none()
            return int(row or 0)
        finally:
            db.close()

    def has_event(self, run_id: str, event_type: str, *, agent: str | None = None, data_match: dict[str, Any] | None = None) -> bool:
        db = self._session_factory()
        try:
            rows = (
                db.execute(
                    select(PipelineEvent)
                    .where(PipelineEvent.run_id == run_id, PipelineEvent.type == event_type)
                    .order_by(PipelineEvent.id.desc())
                )
                .scalars()
                .all()
            )
            for row in rows:
                if agent is not None and row.agent != agent:
                    continue
                if data_match and any((row.data or {}).get(k) != v for k, v in data_match.items()):
                    continue
                return True
            return False
        finally:
            db.close()
