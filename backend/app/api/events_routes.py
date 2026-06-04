from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.models import Event
from app.deps import get_session

router = APIRouter(prefix="/api", tags=["events"])


@router.get("/events")
def list_events(s: Session = Depends(get_session)):
    evs = s.query(Event).order_by(Event.id.desc()).limit(100).all()
    return [
        {
            "timestamp": e.timestamp.isoformat(),
            "level": e.level,
            "type": e.type,
            "message": e.message,
            "model_id": e.model_id,
        }
        for e in evs
    ]
