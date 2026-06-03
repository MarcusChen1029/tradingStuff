from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd


class MarketDataSource(ABC):
    """Returns OHLCV bars as a DataFrame indexed by a tz-aware DatetimeIndex
    with columns: open, high, low, close, volume."""

    @abstractmethod
    def get_bars(
        self, symbol: str, timeframe: str, start, end
    ) -> pd.DataFrame: ...

    @abstractmethod
    def get_latest_bars(
        self, symbol: str, timeframe: str, lookback: int
    ) -> pd.DataFrame: ...
