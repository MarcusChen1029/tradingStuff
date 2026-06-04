from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from app.data.source import MarketDataSource


class AlpacaDataSource(MarketDataSource):
    def __init__(self, api_key: str, secret_key: str, client=None, feed: str = "iex"):
        # feed="iex" is the free real-time feed; "sip" requires a paid subscription.
        if client is None:
            from alpaca.data.historical import StockHistoricalDataClient

            client = StockHistoricalDataClient(api_key, secret_key)
        self._client = client
        self._feed = feed

    def _timeframe(self, resolution: str):
        from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

        amount = int(resolution.replace("Min", ""))
        return TimeFrame(amount, TimeFrameUnit.Minute)

    def _to_df(self, bars, symbol: str) -> pd.DataFrame:
        df = bars.df
        if isinstance(df.index, pd.MultiIndex):
            df = df.xs(symbol, level=0)
        df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
        df.index = pd.to_datetime(df.index, utc=True)
        return df

    def get_bars(self, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockBarsRequest

        req = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=self._timeframe(timeframe),
            start=start,
            end=end,
            feed=DataFeed(self._feed),
        )
        return self._to_df(self._client.get_stock_bars(req), symbol)

    def get_latest_bars(
        self, symbol: str, timeframe: str, lookback: int
    ) -> pd.DataFrame:
        minutes = int(timeframe.replace("Min", ""))
        # generous window so we still have `lookback` bars outside market hours
        start = datetime.now(timezone.utc) - timedelta(
            minutes=minutes * lookback * 4 + 60 * 24 * 7
        )
        df = self.get_bars(symbol, timeframe, start, datetime.now(timezone.utc))
        return df.tail(lookback)
