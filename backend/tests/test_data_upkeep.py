import sqlite3
import time

from sqlalchemy import select, text

from app.config import settings
from app.db.database import db_session, engine, migrate
from app.db.models import LLMCache, Version
from app.llm import cache
from app.main import app
from app.realtime.session import manager
from tests.helpers import OwnerClient


def test_sqlite_runs_with_foreign_keys_and_wal():
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_a_database_from_before_migrations_keeps_its_data(tmp_path):
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.execute("create table projects (id text primary key, name text)")
    connection.execute("insert into projects values ('a', 'Old site')")
    connection.commit()
    connection.close()

    migrate(f"sqlite:///{path.as_posix()}")

    connection = sqlite3.connect(path)
    assert connection.execute("select name from projects").fetchone() == ("Old site",)
    assert connection.execute("select version_num from alembic_version").fetchone()[0]
    connection.close()


def test_a_new_database_gets_every_table(tmp_path):
    path = tmp_path / "new.db"
    migrate(f"sqlite:///{path.as_posix()}")
    connection = sqlite3.connect(path)
    tables = {row[0] for row in connection.execute("select name from sqlite_master where type='table'")}
    connection.close()
    assert {"projects", "versions", "site_orders", "project_order_keys", "published_sites"} <= tables


def test_idle_sessions_leave_memory_and_keep_unsaved_drawing():
    shape = {"id": "a", "kind": "text", "x": 0, "y": 0, "w": 100, "h": 20, "text": "Kept after closing"}
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        with client.websocket_connect(f"/ws/projects/{pid}") as ws:
            ws.receive_json()
            ws.send_json({"type": "shapes.snapshot", "seq": 1, "shapes": [shape]})
            ws.receive_json()
        for _ in range(100):
            if pid not in manager._sessions:
                break
            time.sleep(0.02)
        assert pid not in manager._sessions
        assert "Kept after closing" in client.get(f"/api/projects/{pid}").json()["html"]


def test_oldest_idle_session_is_evicted_when_memory_is_full(monkeypatch):
    monkeypatch.setattr(settings, "max_sessions", 2)
    with OwnerClient(app) as client:
        ids = [client.post("/api/projects", json={}).json()["id"] for _ in range(3)]
        for pid in ids:
            manager.get(pid)
        assert ids[0] not in manager._sessions and ids[2] in manager._sessions


def test_old_versions_are_trimmed_but_important_ones_stay(monkeypatch):
    monkeypatch.setattr(settings, "max_versions_per_project", 3)
    with OwnerClient(app) as client:
        pid = client.post("/api/projects", json={}).json()["id"]
        approved = client.post(f"/api/projects/{pid}/approve").json()["id"]
        client.post(f"/api/projects/{pid}/publish", json={"site_name": "trim-versions"})
        for index in range(8):
            client.post(f"/api/projects/{pid}/versions", json={"label": f"v{index}"})
        with db_session() as db:
            ids = set(db.scalars(select(Version.id).where(Version.project_id == pid)).all())
        assert len(ids) == 4 and approved in ids
        assert client.get("/sites/trim-versions/").status_code == 200


def test_model_cache_stays_within_its_limit(monkeypatch):
    monkeypatch.setattr(settings, "llm_cache_rows", 3)
    for index in range(6):
        cache.put(f"trim-{index}", "chat", "reply", "model")
    with db_session() as db:
        count = len(db.scalars(select(LLMCache.key)).all())
    assert count == 3
    assert cache.get("trim-5") is not None
