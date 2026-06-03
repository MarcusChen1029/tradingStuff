from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Event


def log_event(
    session: Session,
    *,
    type: str,
    message: str,
    level: str = "info",
    model_id: int | None = None,
) -> Event:
    ev = Event(type=type, message=message, level=level, model_id=model_id)
    session.add(ev)
    session.commit()
    return ev
