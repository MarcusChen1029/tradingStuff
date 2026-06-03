import pytest

from app.data.fake_source import make_bars


@pytest.fixture
def sample_bars():
    """~400 deterministic 15-minute bars for feature/training/backtest tests."""
    return make_bars(n=400, freq="15min", seed=42, start_price=200.0)
