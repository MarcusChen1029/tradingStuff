from __future__ import annotations

import datetime
from abc import ABC, abstractmethod

import pandas as pd

DateLike = pd.Timestamp | datetime.datetime | str


class MarketDataSource(ABC):
    """Returns OHLCV bars as a DataFrame indexed by a tz-aware (UTC) DatetimeIndex
    with columns: open, high, low, close, volume. `start`/`end` should be
    tz-aware (UTC) timestamps."""

    @abstractmethod
    def get_bars(
        self, symbol: str, timeframe: str, start: DateLike, end: DateLike
    ) -> pd.DataFrame: ...

    @abstractmethod
    def get_latest_bars(
        self, symbol: str, timeframe: str, lookback: int
    ) -> pd.DataFrame: ...
