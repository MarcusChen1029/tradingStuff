import pytest

from app.config import settings as _settings
from app.data.fake_source import make_bars


@pytest.fixture(autouse=True)
def _disable_live_rehydration():
    """Tests must not trigger startup rehydration (would start a real
    APScheduler and read live models out of the dev DB)."""
    prev = _settings.rehydrate_on_startup
    _settings.rehydrate_on_startup = False
    yield
    _settings.rehydrate_on_startup = prev


@pytest.fixture
def sample_bars():
    """~400 deterministic 15-minute bars for feature/training/backtest tests."""
    return make_bars(n=400, freq="15min", seed=42, start_price=200.0)
