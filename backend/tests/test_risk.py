from app.broker.base import Account, Position
from app.live.risk import RiskManager


def test_position_sizing_whole_shares():
    rm = RiskManager({"max_position_pct": 0.5}, starting_equity=10000.0)
    d = rm.check(1, price=100.0, account=Account(10000.0, 10000.0), position=None)
    assert d.halt is False
    assert d.target_qty == 50.0  # 0.5 * 10000 / 100


def test_flat_target_is_zero():
    rm = RiskManager({}, 10000.0)
    d = rm.check(0, 100.0, Account(10000.0, 10000.0), None)
    assert d.target_qty == 0.0
    assert d.halt is False


def test_max_daily_loss_halts():
    rm = RiskManager({"max_daily_loss": 200.0}, starting_equity=10000.0)
    d = rm.check(1, 100.0, Account(9700.0, 9700.0), None)  # down 300
    assert d.halt is True
    assert d.reason == "max_daily_loss"


def test_stop_loss_forces_exit():
    rm = RiskManager({"stop_loss_pct": 0.05}, 10000.0)
    pos = Position("TSLA", 10, 100.0)
    d = rm.check(1, price=94.0, account=Account(0.0, 940.0), position=pos)  # -6%
    assert d.target_qty == 0.0
    assert d.reason == "stop_loss"


def test_max_trades_holds_current():
    rm = RiskManager({"max_trades_per_day": 1}, 10000.0)
    rm.trades_today = 1
    d = rm.check(1, 100.0, Account(10000.0, 10000.0), None)
    assert d.reason == "max_trades_reached"
    assert d.target_qty == 0.0  # no current position -> stay flat
