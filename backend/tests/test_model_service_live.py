from functools import partial

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.db.models import Base, EquityPoint, LiveSession, Model, Trade
from app.live.bot import TickResult
from app.live.manager import LiveManager
from app.services.model_service import (
    create_model,
    record_tick,
    rehydrate_live_bots,
    start_live,
    stop_live,
    train_model,
)


class FakeScheduler:
    def __init__(self):
        self.jobs = {}
        self.paused = set()

    def add_job(self, j, f, s):
        self.jobs[j] = f

    def pause_job(self, j):
        self.paused.add(j)

    def resume_job(self, j):
        self.paused.discard(j)

    def remove_job(self, j):
        self.jobs.pop(j, None)

    def has_job(self, j):
        return j in self.jobs


def _engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/t.db", future=True)
    Base.metadata.create_all(eng)
    return eng


def test_record_tick_persists_trade_and_equity(tmp_path):
    eng = _engine(tmp_path)
    record_tick(lambda: Session(eng), None, None, 1, TickResult("buy", 5, 100.0, 10000.0, 1))
    with Session(eng) as s:
        assert s.query(Trade).count() == 1
        assert s.query(EquityPoint).filter_by(source="live").count() == 1


def test_record_tick_skip_persists_nothing(tmp_path):
    eng = _engine(tmp_path)
    record_tick(lambda: Session(eng), None, None, 1, TickResult("skip", 0.0, 0.0, 0.0, 0))
    with Session(eng) as s:
        assert s.query(Trade).count() == 0
        assert s.query(EquityPoint).count() == 0


def test_record_tick_halt_pauses_model(tmp_path):
    eng = _engine(tmp_path)
    with Session(eng) as s:
        mid = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min").id
    record_tick(
        lambda: Session(eng),
        None,
        None,
        mid,
        TickResult("halt", 0.0, 100.0, 100.0, 0, "max_daily_loss"),
    )
    with Session(eng) as s:
        assert s.get(Model, mid).status == "paused"


def test_start_and_stop_live(tmp_path):
    eng = _engine(tmp_path)
    s = Session(eng)
    m = create_model(
        s,
        name="t",
        ticker="TSLA",
        bar_resolution="15Min",
        hyperparams={"n_estimators": 20, "n_jobs": 1},
        risk_config={"max_position_pct": 0.5},
    )
    train_model(s, m.id, FakeDataSource(seed=1), history=600, n_splits=4, base_dir=str(tmp_path))

    mgr = LiveManager(
        FakeScheduler(), on_tick=partial(record_tick, lambda: Session(eng), None, None)
    )
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    start_live(s, m.id, manager=mgr, data_source=FakeDataSource(seed=1), broker=broker, base_dir=str(tmp_path))
    assert s.get(Model, m.id).status == "live"
    assert mgr.status(m.id) == "live"

    mgr.tick_now(m.id)
    with Session(eng) as s2:
        assert s2.query(EquityPoint).filter_by(source="live").count() >= 1

    stop_live(s, m.id, manager=mgr)
    assert s.get(Model, m.id).status == "stopped"


def test_record_tick_links_rows_to_live_session(tmp_path):
    eng = _engine(tmp_path)
    with Session(eng) as s:
        mid = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min").id
        sess = LiveSession(model_id=mid, status="live", starting_cash=10000.0)
        s.add(sess)
        s.commit()
        sid = sess.id
    record_tick(
        lambda: Session(eng),
        None,
        None,
        mid,
        TickResult("buy", 5, 100.0, 10000.0, 1),
        sid,
    )
    with Session(eng) as s:
        assert s.query(Trade).one().live_session_id == sid
        assert s.query(EquityPoint).filter_by(source="live").one().live_session_id == sid


def test_live_tick_links_rows_to_session(tmp_path):
    eng = _engine(tmp_path)
    s = Session(eng)
    m = create_model(
        s,
        name="t",
        ticker="TSLA",
        bar_resolution="15Min",
        hyperparams={"n_estimators": 20, "n_jobs": 1},
        risk_config={"max_position_pct": 0.5},
    )
    train_model(s, m.id, FakeDataSource(seed=1), history=600, n_splits=4, base_dir=str(tmp_path))

    mgr = LiveManager(
        FakeScheduler(), on_tick=partial(record_tick, lambda: Session(eng), None, None)
    )
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    sess = start_live(
        s, m.id, manager=mgr, data_source=FakeDataSource(seed=1), broker=broker, base_dir=str(tmp_path)
    )
    sid = sess.id

    mgr.tick_now(m.id)

    with Session(eng) as s2:
        eps = s2.query(EquityPoint).filter_by(source="live").all()
        assert eps
        assert all(ep.live_session_id == sid for ep in eps)


def test_rehydrate_live_bots_re_registers_job(tmp_path):
    eng = _engine(tmp_path)
    s = Session(eng)
    m = create_model(
        s,
        name="t",
        ticker="TSLA",
        bar_resolution="15Min",
        hyperparams={"n_estimators": 20, "n_jobs": 1},
        risk_config={"max_position_pct": 0.5},
    )
    train_model(s, m.id, FakeDataSource(seed=1), history=600, n_splits=4, base_dir=str(tmp_path))

    sched1 = FakeScheduler()
    mgr1 = LiveManager(sched1, on_tick=partial(record_tick, lambda: Session(eng), None, None))
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    start_live(
        s, m.id, manager=mgr1, data_source=FakeDataSource(seed=1),
        broker=broker, base_dir=str(tmp_path),
    )

    # Simulate a process restart — fresh scheduler, fresh manager, NO jobs.
    sched2 = FakeScheduler()
    mgr2 = LiveManager(sched2, on_tick=partial(record_tick, lambda: Session(eng), None, None))
    assert not sched2.has_job("model-1")

    ids = rehydrate_live_bots(
        s, manager=mgr2, data_source=FakeDataSource(seed=1),
        broker_factory=lambda _m: broker, base_dir=str(tmp_path),
    )
    assert ids == [m.id]
    assert sched2.has_job(f"model-{m.id}")
    assert mgr2.status(m.id) == "live"
