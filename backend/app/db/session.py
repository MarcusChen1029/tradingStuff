from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import Base


def make_engine(db_path: str | None = None):
    path = db_path or settings.db_path
    return create_engine(f"sqlite:///{path}", future=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db(eng=None) -> None:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(eng or engine)
