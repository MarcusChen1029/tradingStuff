import numpy as np
import pandas as pd
import pytest

from app.backtest.engine import walk_forward_backtest
from app.data.fake_source import make_bars
from app.features.registry import default_features


def test_backtest_runs_and_reports(sample_bars):
    res = walk_forward_backtest(
        sample_bars,
        default_features(),
        hyperparams={"n_estimators": 30, "n_jobs": 1},
        n_splits=4,
        resolution="15Min",
    )
    assert len(res.equity) == len(res.benchmark_equity)
    assert res.equity.index.equals(res.benchmark_equity.index)
    assert set(res.positions.unique()).issubset({0, 1})
    for key in [
        "total_return",
        "benchmark_return",
        "sharpe",
        "max_drawdown",
        "win_rate",
        "num_trades",
    ]:
        assert key in res.metrics
    assert 0.0 <= res.metrics["win_rate"] <= 1.0
    assert res.metrics["num_trades"] >= 0
    assert np.isfinite(res.metrics["sharpe"])


def test_backtest_requires_enough_data():
    small = make_bars(n=20, seed=1)
    with pytest.raises(ValueError):
        walk_forward_backtest(small, default_features(), n_splits=5)


def test_backtest_deterministic(sample_bars):
    kw = dict(
        hyperparams={"n_estimators": 30, "n_jobs": 1}, n_splits=4, resolution="15Min"
    )
    a = walk_forward_backtest(sample_bars, default_features(), **kw)
    b = walk_forward_backtest(sample_bars, default_features(), **kw)
    pd.testing.assert_series_equal(a.equity, b.equity)


def test_backtest_no_lookahead_first_oos_bar_is_flat(sample_bars):
    # Positions are shifted by one bar (pos.shift(1)), so no position is held
    # INTO the first out-of-sample bar -> it must earn exactly nothing.
    # This is a regression guard: removing the shift would break it.
    res = walk_forward_backtest(
        sample_bars,
        default_features(),
        hyperparams={"n_estimators": 30, "n_jobs": 1},
        n_splits=4,
        resolution="15Min",
    )
    assert res.equity.iloc[0] == 1.0
