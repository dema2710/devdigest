"""FastAPI dependencies and application runtime container."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Generator

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.services.events import EventBus
from app.services.journal import Journal
from app.services.pipeline import PipelineService


@dataclass
class AppRuntime:
    settings: Settings
    session_factory: sessionmaker[Session]
    events: EventBus
    journal: Journal
    pipeline: PipelineService
    checkpointer: Any = None
    saver_context: Any = None
    require_llm_key: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


def get_runtime(request: Request) -> AppRuntime:
    return request.app.state.runtime


def get_db(request: Request) -> Generator[Session, None, None]:
    runtime: AppRuntime = request.app.state.runtime
    db = runtime.session_factory()
    try:
        yield db
    finally:
        db.close()
