import numpy as np
import pandas as pd

from app.features import indicators as ind


def test_sma_known_values():
    s = pd.Series([1.0, 2, 3, 4, 5])
    out = ind.sma(s, 3)
    assert np.isnan(out.iloc[0]) and np.isnan(out.iloc[1])
    assert out.iloc[2] == 2.0 and out.iloc[3] == 3.0 and out.iloc[4] == 4.0


def test_ema_first_value_is_seed():
    s = pd.Series([1.0, 2, 3])
    out = ind.ema(s, 2)  # alpha = 2/3
    assert out.iloc[0] == 1.0
    assert abs(out.iloc[1] - (1 + (2 / 3) * 1)) < 1e-9


def test_rsi_all_gains_is_100_and_bounded():
    s = pd.Series(np.arange(1, 30, dtype=float))  # strictly increasing
    out = ind.rsi(s, 14)
    assert abs(out.iloc[-1] - 100.0) < 1e-6
    valid = out.dropna()
    assert (valid >= 0).all() and (valid <= 100).all()


def test_macd_columns():
    s = pd.Series(np.linspace(1, 10, 60))
    out = ind.macd(s)
    assert list(out.columns) == ["macd", "macd_signal", "macd_hist"]
    assert len(out) == 60


def test_obv_direction():
    close = pd.Series([1.0, 2, 1, 1, 3])
    volume = pd.Series([10.0, 20, 30, 40, 50])
    out = ind.obv(close, volume)
    # cumulative: 0, +20, -30, 0, +50 -> 0, 20, -10, -10, 40
    assert out.iloc[-1] == 40.0
    assert out.iloc[2] == -10.0


def test_atr_non_negative():
    high = pd.Series([2.0, 3, 4, 5, 6])
    low = pd.Series([1.0, 2, 3, 4, 5])
    close = pd.Series([1.5, 2.5, 3.5, 4.5, 5.5])
    out = ind.atr(high, low, close, 3).dropna()
    assert (out >= 0).all()


def test_time_features_market_open():
    # 14:30 UTC in January == 09:30 America/New_York (EST)
    idx = pd.DatetimeIndex([pd.Timestamp("2024-01-02 14:30", tz="UTC")])
    out = ind.time_features(idx)
    assert out["minute_of_day"].iloc[0] == 9 * 60 + 30
    assert out["time_since_open"].iloc[0] == 0
    assert out["day_of_week"].iloc[0] == 1  # Tuesday


def test_lagged_returns_shift_semantics():
    close = pd.Series([10.0, 11, 12, 13, 14])
    lr = ind.lagged_returns(close, lags=(1, 2))
    # ret_lag_k at bar t is the return k bars ago
    assert abs(lr["ret_lag_1"].iloc[4] - (13 / 12 - 1)) < 1e-9  # return[t-1]
    assert abs(lr["ret_lag_2"].iloc[4] - (12 / 11 - 1)) < 1e-9  # return[t-2]
    assert np.isnan(lr["ret_lag_2"].iloc[1])  # warm-up is NaN
