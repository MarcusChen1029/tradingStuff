from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import Base


def make_engine(db_path: str | None = None):
    path = db_path or settings.db_path
    return create_engine(f"sqlite:///{path}", future=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


# Lightweight additive migrations: SQLAlchemy's create_all only creates missing
# TABLES, never new columns on existing tables. For our single-file SQLite DB we
# just ALTER in any columns added after a table first shipped.
_ADDED_COLUMNS = {
    "models": {
        "alpaca_api_key": "VARCHAR(128)",
        "alpaca_secret_key": "VARCHAR(128)",
    },
}


def _apply_additive_migrations(eng) -> None:
    insp = inspect(eng)
    existing_tables = set(insp.get_table_names())
    for table, columns in _ADDED_COLUMNS.items():
        if table not in existing_tables:
            continue
        present = {c["name"] for c in insp.get_columns(table)}
        with eng.begin() as conn:
            for col, ddl in columns.items():
                if col not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


def init_db(eng=None) -> None:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    target = eng or engine
    Base.metadata.create_all(target)
    _apply_additive_migrations(target)
