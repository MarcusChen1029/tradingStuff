import numpy as np
import pandas as pd

from app.backtest.metrics import (
    equity_from_returns,
    max_drawdown,
    periods_per_year,
    sharpe,
    total_return,
)


def test_equity_and_total_return():
    r = pd.Series([0.1, -0.1, 0.05])
    eq = equity_from_returns(r)
    assert abs(eq.iloc[-1] - (1.1 * 0.9 * 1.05)) < 1e-9
    assert abs(total_return(eq) - (1.1 * 0.9 * 1.05 - 1)) < 1e-9


def test_sharpe_zero_when_flat():
    assert sharpe(pd.Series([0.0, 0.0, 0.0]), 100) == 0.0


def test_sharpe_positive_for_positive_drift():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.001, 0.01, 500))
    assert sharpe(r, 252) > 0


def test_max_drawdown_value():
    eq = pd.Series([1.0, 1.2, 0.9, 1.1])
    assert abs(max_drawdown(eq) - (0.9 / 1.2 - 1)) < 1e-9  # -0.25


def test_periods_per_year_15min():
    assert periods_per_year("15Min") == 252 * 26
