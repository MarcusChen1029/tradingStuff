from types import SimpleNamespace

import numpy as np

from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.live.bot import run_tick
from app.live.risk import RiskManager


class _Clf:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        return np.tile([1 - self.p, self.p], (len(X), 1))


def _stub_model(p):
    return SimpleNamespace(clf=_Clf(p), feature_names=["rsi_14"], threshold=0.5)


def _kwargs(model, broker, risk):
    return dict(
        model=model,
        symbol="TSLA",
        resolution="15Min",
        data_source=FakeDataSource(seed=1),
        broker=broker,
        risk=risk,
        enabled_features=["rsi_14"],
        lookback=60,
    )


def test_tick_buys_on_up_signal():
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    risk = RiskManager({"max_position_pct": 0.5}, starting_equity=10000.0)
    res = run_tick(**_kwargs(_stub_model(0.9), broker, risk))
    assert res.action == "buy"
    assert res.target_position == 1
    assert broker.get_position("TSLA") is not None


def test_tick_sells_on_down_after_holding():
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    risk = RiskManager({"max_position_pct": 0.5}, 10000.0)
    run_tick(**_kwargs(_stub_model(0.9), broker, risk))  # enter long
    res = run_tick(**_kwargs(_stub_model(0.1), broker, risk))  # exit to flat
    assert res.action == "sell"
    assert broker.get_position("TSLA") is None


def test_tick_halts_on_daily_loss():
    broker = FakeBroker(cash=100.0, slippage_bps=0.0)  # equity ~100
    risk = RiskManager({"max_daily_loss": 1.0}, starting_equity=10000.0)
    res = run_tick(**_kwargs(_stub_model(0.9), broker, risk))
    assert res.action == "halt"
    assert risk.halted is True


class _BrokenBroker(FakeBroker):
    def get_position(self, symbol):
        raise RuntimeError("transient API error")


def test_tick_skips_on_broker_read_error_instead_of_trading():
    """A transient broker/data failure must NOT be read as 'flat' (which could
    trigger a wrong re-buy). The tick is skipped and no order is placed."""
    broker = _BrokenBroker(cash=10000.0, slippage_bps=0.0)
    risk = RiskManager({"max_position_pct": 0.5}, starting_equity=10000.0)
    res = run_tick(**_kwargs(_stub_model(0.9), broker, risk))
    assert res.action == "skip"
    assert broker.get_account().equity == 10000.0  # untouched — no order placed
