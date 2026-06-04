import datetime as dt
from types import SimpleNamespace

import pandas as pd

from app.broker.alpaca_broker import AlpacaBroker
from app.data.alpaca_source import AlpacaDataSource


class _FakeBars:
    def __init__(self, df):
        self.df = df


class _FakeDataClient:
    def __init__(self, df):
        self._df = df

    def get_stock_bars(self, req):
        return _FakeBars(self._df)


def test_alpaca_source_normalizes_to_ohlcv():
    idx = pd.MultiIndex.from_product(
        [["TSLA"], pd.to_datetime(["2024-01-02 14:30", "2024-01-02 14:45"], utc=True)],
        names=["symbol", "timestamp"],
    )
    raw = pd.DataFrame(
        {
            "open": [1.0, 2],
            "high": [2.0, 3],
            "low": [0.5, 1.5],
            "close": [1.5, 2.5],
            "volume": [100.0, 200],
            "trade_count": [1, 2],
            "vwap": [1.4, 2.4],
        },
        index=idx,
    )
    src = AlpacaDataSource("k", "s", client=_FakeDataClient(raw))
    df = src.get_bars("TSLA", "15Min", "2024-01-01", "2024-01-03")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert len(df) == 2
    assert df.index.tz is not None


class _FakeTradingClient:
    def get_account(self):
        return SimpleNamespace(cash="1000.0", equity="1500.0")

    def get_open_position(self, symbol):
        return SimpleNamespace(qty="3", avg_entry_price="100.0")

    def get_clock(self):
        return SimpleNamespace(is_open=True, timestamp=dt.datetime(2024, 1, 2))


def test_alpaca_broker_reads_account_position_clock():
    b = AlpacaBroker("k", "s", client=_FakeTradingClient())
    assert b.get_account().equity == 1500.0
    pos = b.get_position("TSLA")
    assert pos.qty == 3.0 and pos.avg_price == 100.0
    assert b.get_clock().is_open is True
