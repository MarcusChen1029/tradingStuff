import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.data.fake_source import FakeDataSource
from app.db.models import Base, BacktestResult, EquityPoint, Model, TrainingRun
from app.services.model_service import create_model, train_model


def _session(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/t.db", future=True)
    Base.metadata.create_all(eng)
    return Session(eng)


def test_create_model_has_defaults(tmp_path):
    s = _session(tmp_path)
    m = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min")
    assert m.status == "draft"
    assert "enabled" in m.feature_config


def test_train_model_persists_results(tmp_path):
    s = _session(tmp_path)
    m = create_model(
        s,
        name="t",
        ticker="TSLA",
        bar_resolution="15Min",
        hyperparams={"n_estimators": 20, "n_jobs": 1},
    )
    run = train_model(
        s, m.id, FakeDataSource(seed=1), history=600, n_splits=4, base_dir=str(tmp_path)
    )
    assert run.status == "finished"
    assert "total_return" in run.metrics

    refreshed = s.get(Model, m.id)
    assert refreshed.status == "trained"
    assert refreshed.current_version == 1
    assert refreshed.model_path is not None
    assert s.query(BacktestResult).count() == 1
    assert s.query(EquityPoint).filter_by(source="backtest").count() > 0


def test_train_failure_marks_run_failed(tmp_path):
    s = _session(tmp_path)
    m = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min")
    with pytest.raises(ValueError):
        train_model(
            s, m.id, FakeDataSource(seed=1), history=20, n_splits=5, base_dir=str(tmp_path)
        )
    assert s.query(TrainingRun).first().status == "failed"
    assert s.get(Model, m.id).status == "draft"
