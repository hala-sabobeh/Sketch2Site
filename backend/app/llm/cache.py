from __future__ import annotations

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
