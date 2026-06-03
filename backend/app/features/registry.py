from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from app.features import indicators as ind


@dataclass(frozen=True)
class FeatureSpec:
    key: str
    label: str
    group: str
    default_on: bool
    builder: Callable[[pd.DataFrame], pd.DataFrame]


# --- builders: each returns a DataFrame of one or more columns ---

def _ret_lags(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.lagged_returns(bars["close"], lags=(1, 2, 3))


def _rsi(bars: pd.DataFrame) -> pd.DataFrame:
    return (ind.rsi(bars["close"], 14) / 100.0).to_frame("rsi_14")


def _macd(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.macd(bars["close"]).div(bars["close"], axis=0)  # normalize by price


def _stochastic(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.stochastic(bars["high"], bars["low"], bars["close"]).div(100.0)


def _roc(bars: pd.DataFrame) -> pd.DataFrame:
    return (ind.roc(bars["close"], 10) / 100.0).to_frame("roc_10")


def _sma20_ratio(bars: pd.DataFrame) -> pd.DataFrame:
    return (bars["close"] / ind.sma(bars["close"], 20) - 1.0).to_frame("sma20_ratio")


def _sma50_ratio(bars: pd.DataFrame) -> pd.DataFrame:
    return (bars["close"] / ind.sma(bars["close"], 50) - 1.0).to_frame("sma50_ratio")


def _ema_cross(bars: pd.DataFrame) -> pd.DataFrame:
    return (ind.ema(bars["close"], 12) / ind.ema(bars["close"], 26) - 1.0).to_frame(
        "ema_cross"
    )


def _volatility(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.volatility(bars["close"], 20).to_frame("volatility_20")


def _bollinger(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.bollinger(bars["close"], 20, 2.0)


def _atr(bars: pd.DataFrame) -> pd.DataFrame:
    return (ind.atr(bars["high"], bars["low"], bars["close"], 14) / bars["close"]).to_frame(
        "atr_14"
    )


def _volume_change(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.volume_change(bars["volume"]).to_frame("volume_change")


def _gap(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.gap_from_prev_close(bars["open"], bars["close"]).to_frame("gap")


def _candle_range(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.candle_range(bars["high"], bars["low"], bars["close"]).to_frame(
        "candle_range"
    )


def _time(bars: pd.DataFrame) -> pd.DataFrame:
    return ind.time_features(bars.index)


FEATURES: dict[str, FeatureSpec] = {
    f.key: f
    for f in [
        FeatureSpec("ret_lags", "Lagged returns (1-3)", "Price action", True, _ret_lags),
        FeatureSpec("rsi_14", "RSI (14)", "Momentum", True, _rsi),
        FeatureSpec("macd", "MACD", "Momentum", True, _macd),
        FeatureSpec("stochastic", "Stochastic", "Momentum", False, _stochastic),
        FeatureSpec("roc_10", "Rate of Change (10)", "Momentum", False, _roc),
        FeatureSpec("sma20_ratio", "SMA 20 ratio", "Trend", True, _sma20_ratio),
        FeatureSpec("sma50_ratio", "SMA 50 ratio", "Trend", False, _sma50_ratio),
        FeatureSpec("ema_cross", "EMA 12/26 cross", "Trend", False, _ema_cross),
        FeatureSpec("volatility_20", "Rolling volatility", "Volatility", True, _volatility),
        FeatureSpec("bollinger", "Bollinger %B / bandwidth", "Volatility", False, _bollinger),
        FeatureSpec("atr_14", "ATR (14)", "Volatility", False, _atr),
        FeatureSpec("volume_change", "Volume change", "Volume", True, _volume_change),
        FeatureSpec("gap", "Gap from prev close", "Price action", False, _gap),
        FeatureSpec("candle_range", "Candle range", "Price action", False, _candle_range),
        FeatureSpec("time", "Time of day / day of week", "Time", True, _time),
    ]
}


def default_features() -> list[str]:
    return [k for k, f in FEATURES.items() if f.default_on]


def feature_metadata() -> list[dict]:
    return [
        {"key": f.key, "label": f.label, "group": f.group, "default_on": f.default_on}
        for f in FEATURES.values()
    ]
