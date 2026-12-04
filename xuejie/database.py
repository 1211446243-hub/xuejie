from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def make_engine(database_path: Path):
    database_path.parent.mkdir(parents=True, exist_ok=True)
    url = URL.create("sqlite", database=str(database_path))
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def ensure_schema(engine) -> None:
    Base.metadata.create_all(engine)
    _add_columns(
        engine,
        "users",
        {"role": "VARCHAR(16) NOT NULL DEFAULT ''"},
    )
    _add_columns(
        engine,
        "practices",
        {
            "kind": "VARCHAR(16) NOT NULL DEFAULT 'practice'",
            "variant": "VARCHAR(80) NOT NULL DEFAULT ''",
            "region": "VARCHAR(80) NOT NULL DEFAULT ''",
            "exam_type": "VARCHAR(80) NOT NULL DEFAULT ''",
            "structure_json": "TEXT NOT NULL DEFAULT ''",
            "practice_status": "VARCHAR(32) NOT NULL DEFAULT ''",
            "share_status": "VARCHAR(16) NOT NULL DEFAULT 'private'",
            "share_token": "VARCHAR(64) NOT NULL DEFAULT ''",
            "parent_id": "INTEGER",
            "published_json": "TEXT NOT NULL DEFAULT ''",
            "swap_json": "TEXT NOT NULL DEFAULT ''",
        },
    )


def _add_columns(engine, table: str, columns: dict[str, str]) -> None:
    with engine.begin() as connection:
        existing = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")}
        for name, declaration in columns.items():
            if name not in existing:
                connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
