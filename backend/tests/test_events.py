from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import Base, Event
from app.services.events import log_event


def test_log_event_persists():
    eng = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(eng)
    with Session(eng) as s:
        ev = log_event(s, type="bot_started", message="hi", level="info")
        assert ev.id is not None
        assert s.query(Event).one().type == "bot_started"
