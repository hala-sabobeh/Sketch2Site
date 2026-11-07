from __future__ import annotations

from sqlalchemy import delete, select

from app.config import settings
from app.db.database import db_session
from app.db.models import LLMCache


def get(key: str) -> tuple[str, str] | None:
    with db_session() as s:
        row = s.get(LLMCache, key)
        return (row.response, row.model) if row else None


def put(key: str, task: str, response: str, model: str) -> None:
    with db_session() as s:
        if s.get(LLMCache, key) is None:
            s.add(LLMCache(key=key, task=task, response=response, model=model))
            s.flush()
            stale = s.scalars(select(LLMCache.key).order_by(LLMCache.created_at.desc(), LLMCache.key)
                              .offset(settings.llm_cache_rows)).all()
            if stale:
                s.execute(delete(LLMCache).where(LLMCache.key.in_(stale)))
