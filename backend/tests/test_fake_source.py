import pandas as pd

from app.data.fake_source import FakeDataSource, make_bars


def test_make_bars_shape_and_columns():
    bars = make_bars(n=100, freq="15min", seed=1)
    assert len(bars) == 100
    assert list(bars.columns) == ["open", "high", "low", "close", "volume"]
    assert bars.index.is_monotonic_increasing
    assert bars.index.tz is not None


def test_make_bars_ohlc_sanity():
    bars = make_bars(n=200, seed=2)
    assert (bars["high"] >= bars[["open", "close"]].max(axis=1) - 1e-9).all()
    assert (bars["low"] <= bars[["open", "close"]].min(axis=1) + 1e-9).all()
    assert (bars["volume"] > 0).all()


def test_make_bars_deterministic():
    a = make_bars(n=50, seed=7)
    b = make_bars(n=50, seed=7)
    pd.testing.assert_frame_equal(a, b)


def test_fake_source_get_latest_bars():
    src = FakeDataSource(seed=3)
    bars = src.get_latest_bars("TSLA", "15Min", lookback=30)
    assert len(bars) == 30
    assert list(bars.columns) == ["open", "high", "low", "close", "volume"]


def test_fake_source_get_bars_within_range():
    src = FakeDataSource(seed=1)
    start = pd.Timestamp("2024-01-02 14:30", tz="UTC")
    end = pd.Timestamp("2024-01-03 21:00", tz="UTC")
    df = src.get_bars("TSLA", "15Min", start, end)
    assert len(df) > 0
    assert df.index.min() >= start
    assert df.index.max() <= end
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
