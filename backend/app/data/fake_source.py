from __future__ import annotations

import numpy as np
import pandas as pd

from app.data.source import DateLike, MarketDataSource

_OHLCV = ["open", "high", "low", "close", "volume"]


def _session_index(n: int, freq: str, start: str) -> pd.DatetimeIndex:
    step = pd.Timedelta(freq)
    minutes = int(step.total_seconds() // 60)
    per_day = max(1, (6 * 60 + 30) // minutes)  # 09:30..16:00 == 390 minutes
    days = pd.bdate_range(
        pd.Timestamp(start).normalize(),
        periods=(n // per_day) + 2,
        tz="America/New_York",
    )
    stamps: list[pd.Timestamp] = []
    for d in days:
        base = d.replace(hour=9, minute=30)
        for i in range(per_day):
            stamps.append(base + i * step)
            if len(stamps) >= n:
                break
        if len(stamps) >= n:
            break
    return pd.DatetimeIndex(stamps[:n]).tz_convert("UTC")


def make_bars(
    n: int = 400,
    freq: str = "15min",
    seed: int = 0,
    start: str = "2024-01-02 09:30",
    start_price: float = 100.0,
) -> pd.DataFrame:
    """Deterministic synthetic OHLCV via a seeded geometric random walk."""
    rng = np.random.default_rng(seed)
    idx = _session_index(n, freq, start)
    rets = rng.normal(0.0, 0.002, size=n)
    close = start_price * np.exp(np.cumsum(rets))
    open_ = np.concatenate([[start_price], close[:-1]])
    high = np.maximum(open_, close) * (1.0 + np.abs(rng.normal(0, 0.001, n)))
    low = np.minimum(open_, close) * (1.0 - np.abs(rng.normal(0, 0.001, n)))
    volume = rng.integers(1_000, 10_000, n).astype(float)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=idx,
    )


class FakeDataSource(MarketDataSource):
    def __init__(self, seed: int = 0, start_price: float = 100.0):
        self.seed = seed
        self.start_price = start_price

    def get_bars(
        self, symbol: str, timeframe: str, start: DateLike, end: DateLike
    ) -> pd.DataFrame:
        """Return bars in [start, end]. NOTE: `symbol` is ignored — every symbol
        returns the same deterministic series. Coverage is ~2000 bars from the
        series start; wider ranges truncate. The live pipeline uses
        get_latest_bars, not this method."""
        freq = timeframe.replace("Min", "min")
        bars = make_bars(n=2000, freq=freq, seed=self.seed, start_price=self.start_price)
        return bars.loc[(bars.index >= start) & (bars.index <= end)]

    def get_latest_bars(
        self, symbol: str, timeframe: str, lookback: int
    ) -> pd.DataFrame:
        freq = timeframe.replace("Min", "min")
        bars = make_bars(
            n=lookback, freq=freq, seed=self.seed, start_price=self.start_price
        )
        return bars[_OHLCV]
