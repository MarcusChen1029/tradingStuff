from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import Base, Model, TrainingRun


def _engine():
    eng = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(eng)
    return eng


def test_create_and_read_model_with_defaults():
    eng = _engine()
    with Session(eng) as s:
        m = Model(name="TSLA Momentum", ticker="TSLA", bar_resolution="15Min")
        s.add(m)
        s.commit()
        got = s.query(Model).one()
        assert got.id is not None
        assert got.status == "draft"
        assert got.threshold == 0.5
        assert got.position_mode == "long_flat"
        assert got.feature_config == {}


def test_training_run_links_to_model():
    eng = _engine()
    with Session(eng) as s:
        m = Model(name="m", ticker="SPY", bar_resolution="30Min")
        s.add(m)
        s.commit()
        run = TrainingRun(model_id=m.id, version=1, status="running")
        s.add(run)
        s.commit()
        assert s.query(TrainingRun).one().model_id == m.id
