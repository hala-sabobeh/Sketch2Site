from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BACKEND_DIR, settings

BASELINE_REVISION = "0001"


class Base(DeclarativeBase):
    pass


def _configure_sqlite(connection, _record) -> None:
    cursor = connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def _make_engine(url: str):
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        made = create_engine(url, connect_args={"check_same_thread": False})
        event.listen(made, "connect", _configure_sqlite)
        return made
    return create_engine(url, pool_pre_ping=True)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def migrate(url: str = settings.database_url) -> None:
    from app.db import models  # noqa: F401

    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    target = engine if url == settings.database_url else _make_engine(url)
    tables = set(inspect(target).get_table_names())
    if "projects" in tables and "alembic_version" not in tables:
        Base.metadata.create_all(target)
        command.stamp(config, BASELINE_REVISION)
    command.upgrade(config, "head")


def init_db() -> None:
    migrate()


@contextmanager
def db_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    with db_session() as session:
        yield session
