from __future__ import annotations

import numpy as np
import pandas as pd


def returns(close: pd.Series) -> pd.Series:
    return close.pct_change()


def sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window).mean()


def ema(close: pd.Series, span: int) -> pd.Series:
    return close.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.rolling(window).mean()
    avg_loss = loss.rolling(window).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        out = 100.0 - 100.0 / (1.0 + rs)
    # When there are no losses in the window, RSI is 100 by definition.
    out = out.where(avg_loss != 0, 100.0)
    # Preserve the leading NaN warm-up region.
    out[avg_gain.isna()] = np.nan
    return out


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return pd.DataFrame(
        {"macd": macd_line, "macd_signal": signal_line, "macd_hist": hist}
    )


def bollinger(
    close: pd.Series, window: int = 20, num_std: float = 2.0
) -> pd.DataFrame:
    mid = sma(close, window)
    std = close.rolling(window).std(ddof=0)
    upper = mid + num_std * std
    lower = mid - num_std * std
    width = (upper - lower)
    # Guard flat/halted windows (width == 0) so %B yields NaN, not inf
    # (inf would crash XGBoost on real data; NaN is treated as missing).
    pctb = (close - lower) / width.replace(0, np.nan)
    bandwidth = width / mid
    return pd.DataFrame({"bb_pctb": pctb, "bb_bandwidth": bandwidth})


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    return pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)


def atr(
    high: pd.Series, low: pd.Series, close: pd.Series, window: int = 14
) -> pd.Series:
    return true_range(high, low, close).rolling(window).mean()


def volatility(close: pd.Series, window: int = 20) -> pd.Series:
    return returns(close).rolling(window).std(ddof=0)


def volume_change(volume: pd.Series) -> pd.Series:
    return volume.pct_change()


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    sign = np.sign(close.diff()).fillna(0.0)
    return (sign * volume).cumsum()


def vwap_distance(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    window: int = 20,
) -> pd.Series:
    typical = (high + low + close) / 3.0
    pv = (typical * volume).rolling(window).sum()
    vv = volume.rolling(window).sum()
    vwap = pv / vv
    return (close - vwap) / vwap


def stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    window: int = 14,
    smooth: int = 3,
) -> pd.DataFrame:
    lowest = low.rolling(window).min()
    highest = high.rolling(window).max()
    # Guard flat windows (highest == lowest) so %K yields NaN, not inf
    # (inf would survive the notna() mask and crash XGBoost on real data).
    k = 100.0 * (close - lowest) / (highest - lowest).replace(0, np.nan)
    d = k.rolling(smooth).mean()
    return pd.DataFrame({"stoch_k": k, "stoch_d": d})


def roc(close: pd.Series, window: int = 10) -> pd.Series:
    return 100.0 * (close / close.shift(window) - 1.0)


def lagged_returns(close: pd.Series, lags: tuple[int, ...] = (1, 2, 3)) -> pd.DataFrame:
    r = returns(close)
    # ret_lag_k is the return k bars ago (conventional): ret_lag_1 at bar t == return[t-1].
    return pd.DataFrame({f"ret_lag_{lag}": r.shift(lag) for lag in lags})


def gap_from_prev_close(open_: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    return (open_ - prev_close) / prev_close


def candle_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    return (high - low) / close


def time_features(
    index: pd.DatetimeIndex, tz: str = "America/New_York"
) -> pd.DataFrame:
    if index.tz is None:
        local = index.tz_localize("UTC").tz_convert(tz)
    else:
        local = index.tz_convert(tz)
    minute_of_day = local.hour * 60 + local.minute
    time_since_open = np.clip(minute_of_day - (9 * 60 + 30), 0, None)
    return pd.DataFrame(
        {
            "minute_of_day": minute_of_day,
            "time_since_open": time_since_open,
            "day_of_week": local.dayofweek,
        },
        index=index,
    )
