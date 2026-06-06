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
        return SimpleNamespace(cash="1000.0", equity="1500.0", last_equity="1400.0")

    def get_open_position(self, symbol):
        return SimpleNamespace(
            qty="3",
            avg_entry_price="100.0",
            current_price="110.0",
            market_value="330.0",
            unrealized_pl="30.0",
        )

    def get_clock(self):
        return SimpleNamespace(is_open=True, timestamp=dt.datetime(2024, 1, 2))

    def get_orders(self, req):
        return [
            SimpleNamespace(
                side=SimpleNamespace(value="buy"),
                filled_qty="2",
                filled_avg_price="100.0",
                filled_at=dt.datetime(2024, 1, 2, 14, 30),
            ),
            SimpleNamespace(  # unfilled / cancelled → skipped
                side=SimpleNamespace(value="sell"),
                filled_qty="0",
                filled_avg_price=None,
                filled_at=None,
            ),
        ]


def test_alpaca_broker_reads_account_position_clock():
    b = AlpacaBroker("k", "s", client=_FakeTradingClient())
    acct = b.get_account()
    assert acct.equity == 1500.0 and acct.last_equity == 1400.0
    pos = b.get_position("TSLA")
    assert pos.qty == 3.0 and pos.avg_price == 100.0
    assert pos.current_price == 110.0 and pos.unrealized_pl == 30.0
    assert b.get_clock().is_open is True


def test_alpaca_broker_list_fills_maps_filled_orders_only():
    b = AlpacaBroker("k", "s", client=_FakeTradingClient())
    fills = b.list_fills("TSLA", limit=10)
    assert len(fills) == 1  # the unfilled order is skipped
    assert fills[0].side == "buy"
    assert fills[0].qty == 2.0 and fills[0].price == 100.0


class _NoPositionClient:
    def get_open_position(self, symbol):
        from alpaca.common.exceptions import APIError

        raise APIError('{"code":40410000,"message":"position does not exist"}')


class _FlakyClient:
    def get_open_position(self, symbol):
        raise RuntimeError("rate limited / network blip")


def test_get_position_none_when_truly_flat():
    b = AlpacaBroker("k", "s", client=_NoPositionClient())
    assert b.get_position("TSLA") is None


def test_get_position_reraises_transient_errors():
    """A transient error must NOT be swallowed as 'flat' — it should propagate
    so the bot skips the tick rather than re-buying on top of a real position."""
    import pytest

    b = AlpacaBroker("k", "s", client=_FlakyClient())
    with pytest.raises(Exception):
        b.get_position("TSLA")
