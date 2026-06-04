from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np

from app.broker.base import Clock
from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.live.bot import LiveRunner
from app.live.manager import LiveManager
from app.live.risk import RiskManager


class _ClockBroker(FakeBroker):
    """FakeBroker with a settable clock timestamp for testing day rollover."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._now = datetime.now(timezone.utc)

    def set_now(self, now: datetime) -> None:
        self._now = now

    def get_clock(self) -> Clock:
        return Clock(is_open=self._is_open, timestamp=self._now)


class FakeScheduler:
    def __init__(self):
        self.jobs: dict = {}
        self.paused: set = set()

    def add_job(self, job_id, func, seconds):
        self.jobs[job_id] = func

    def pause_job(self, job_id):
        self.paused.add(job_id)

    def resume_job(self, job_id):
        self.paused.discard(job_id)

    def remove_job(self, job_id):
        self.jobs.pop(job_id, None)

    def has_job(self, job_id):
        return job_id in self.jobs


class _Clf:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        return np.tile([1 - self.p, self.p], (len(X), 1))


def _runner(p, broker, is_open=True):
    broker.set_open(is_open)
    return LiveRunner(
        model=SimpleNamespace(clf=_Clf(p), feature_names=["rsi_14"], threshold=0.5),
        symbol="TSLA",
        resolution="15Min",
        data_source=FakeDataSource(seed=1),
        broker=broker,
        risk=RiskManager({"max_position_pct": 0.5}, 10000.0),
        enabled_features=["rsi_14"],
        lookback=60,
    )


def test_start_registers_job_and_tick_trades():
    sched = FakeScheduler()
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    mgr.start(1, _runner(0.9, broker), interval_seconds=900)
    assert sched.has_job("model-1")
    mgr.tick_now(1)
    assert broker.get_position("TSLA") is not None
    assert mgr.status(1) == "live"


def test_tick_skipped_when_market_closed():
    sched = FakeScheduler()
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    mgr.start(1, _runner(0.9, broker, is_open=False), interval_seconds=900)
    mgr.tick_now(1)
    assert broker.get_position("TSLA") is None


def test_pause_resume_stop_kill_switch():
    sched = FakeScheduler()
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    mgr.start(1, _runner(0.9, broker), 900)
    mgr.tick_now(1)  # enters long
    mgr.pause(1)
    assert mgr.status(1) == "paused" and "model-1" in sched.paused
    mgr.resume(1)
    assert mgr.status(1) == "live"
    mgr.stop(1)
    assert mgr.status(1) == "stopped"
    assert broker.get_position("TSLA") is None  # kill switch flattened
    assert not sched.has_job("model-1")


def test_risk_halt_pauses_job():
    sched = FakeScheduler()
    broker = FakeBroker(cash=100.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    runner = _runner(0.9, broker)
    runner.risk = RiskManager({"max_daily_loss": 1.0}, 10000.0)
    mgr.start(1, runner, 900)
    mgr.tick_now(1)
    assert mgr.status(1) == "paused"
    assert "model-1" in sched.paused


def test_tick_resets_risk_on_new_utc_day():
    sched = FakeScheduler()
    broker = _ClockBroker(cash=10000.0, slippage_bps=0.0)
    broker.set_now(datetime(2026, 6, 3, 18, 0, tzinfo=timezone.utc))
    mgr = LiveManager(sched)
    runner = _runner(0.0, broker)  # stays flat; isolates the day-rollover reset
    mgr.start(1, runner, 900)

    mgr.tick_now(1)  # first tick: records the date, does not re-baseline

    # Simulate a day's worth of accumulated risk state.
    runner.risk.trades_today = 5
    runner.risk.halted = True
    runner.risk.day_start_equity = 12345.0

    # Roll the clock to the next UTC day and tick again.
    broker.set_now(datetime(2026, 6, 4, 14, 30, tzinfo=timezone.utc))
    mgr.tick_now(1)

    assert runner.risk.trades_today == 0
    assert runner.risk.halted is False
    assert runner.risk.day_start_equity == broker.get_account().equity


def test_first_tick_does_not_rebaseline_day_start_equity():
    # The constructor already sets day_start_equity at startup; the first tick
    # must not overwrite it (the daily-loss guard depends on this).
    sched = FakeScheduler()
    broker = _ClockBroker(cash=100.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    runner = _runner(0.0, broker)
    runner.risk = RiskManager({"max_daily_loss": 1.0}, 10000.0)
    mgr.start(1, runner, 900)

    mgr.tick_now(1)

    assert runner.risk.day_start_equity == 10000.0


def test_apscheduler_wrapper_add_has_remove():
    from app.live.scheduler import ApschedulerJobScheduler

    s = ApschedulerJobScheduler()
    try:
        s.add_job("j1", lambda: None, seconds=3600)  # far future -> won't fire
        assert s.has_job("j1") is True
        s.remove_job("j1")
        assert s.has_job("j1") is False
    finally:
        s.shutdown()
