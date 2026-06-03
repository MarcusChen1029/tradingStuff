# Trading ML Studio — Plan 1: Backend Core & ML Pipeline

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a tested Python library that can generate/load market bars, engineer features, train an XGBoost up/down classifier, and run an honest walk-forward backtest with costs and a buy-and-hold benchmark — all runnable offline with no network or Alpaca account.

**Architecture:** A `backend/app` package split by responsibility (`db`, `features`, `ml`, `data`, `backtest`), each unit a focused module with a clear interface. Pure functions for indicators and metrics make the math trivially testable. The backtest engine ties features → labels → model → out-of-sample equity together while strictly preventing look-ahead bias.

**Tech Stack:** Python 3.11, pandas, numpy, scikit-learn, XGBoost, SQLAlchemy 2.0, FastAPI (health stub only in this plan), pytest. Spec: [docs/superpowers/specs/2026-06-03-trading-ml-studio-design.md](../specs/2026-06-03-trading-ml-studio-design.md).

---

## File Structure

Created in this plan (all under `backend/`):

- `pyproject.toml` — project metadata, deps, pytest config
- `app/__init__.py`, `app/config.py` — package + settings
- `app/main.py` — FastAPI app with `/health` (server fleshed out in Plan 2)
- `app/db/__init__.py`, `app/db/models.py`, `app/db/session.py` — full SQLAlchemy schema + engine/session helpers
- `app/features/__init__.py`, `app/features/indicators.py` — pure technical-indicator functions
- `app/features/registry.py` — feature metadata + builders
- `app/features/pipeline.py` — assemble the feature matrix (no look-ahead)
- `app/ml/__init__.py`, `app/ml/target.py` — label construction
- `app/ml/train.py` — XGBoost training + prediction + position decision
- `app/ml/model_store.py` — save/load trained models with config (versioned)
- `app/data/__init__.py`, `app/data/source.py` — `MarketDataSource` interface
- `app/data/fake_source.py` — deterministic synthetic bar generator
- `app/backtest/__init__.py`, `app/backtest/metrics.py` — performance metrics
- `app/backtest/engine.py` — walk-forward backtest
- `tests/…` — one test module per unit

**Conventions:**
- Bars are a pandas `DataFrame` with a tz-aware `DatetimeIndex` and columns `open, high, low, close, volume`.
- All commands run from the `backend/` directory unless stated otherwise.
- The user is on Windows; commands are shown for PowerShell. Use `python -m pytest …`.

**One-time environment setup (do this before Task 1):**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
New-Item -ItemType Directory -Force backend | Out-Null
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

(You'll install the project itself in Task 1 once `pyproject.toml` exists.)

---

### Task 1: Project scaffold + config + health endpoint

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/app/main.py`
- Create: `backend/tests/__init__.py`
- Test: `backend/tests/test_health.py`

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "trading-ml-studio-backend"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.110",
  "uvicorn[standard]>=0.29",
  "pydantic>=2.6",
  "pydantic-settings>=2.2",
  "sqlalchemy>=2.0",
  "pandas>=2.2",
  "numpy>=1.26",
  "scikit-learn>=1.4",
  "xgboost>=2.0",
  "joblib>=1.3",
  "python-dotenv>=1.0",
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "httpx>=0.27"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["app*"]

[tool.pytest.ini_options]
addopts = "-q"
testpaths = ["tests"]
```

- [ ] **Step 2: Install the project (editable) with dev extras**

Run (from `backend/`, venv active):
```powershell
python -m pip install -e ".[dev]"
```
Expected: installs FastAPI, pandas, xgboost, pytest, etc. (first run downloads wheels).

- [ ] **Step 3: Create the package, config, and empty test package**

`app/__init__.py`:
```python
```
(empty file)

`app/config.py`:
```python
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_source: str = "fake"          # "fake" | "alpaca"
    trading_mode: str = "paper"        # "paper" | "live"
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_paper_endpoint: str = "https://paper-api.alpaca.markets"
    db_path: str = "data/trading.db"


settings = Settings()
```

`tests/__init__.py`:
```python
```
(empty file)

- [ ] **Step 4: Write the failing test**

`tests/test_health.py`:
```python
from fastapi.testclient import TestClient

from app.main import app


def test_health_ok():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
```

- [ ] **Step 5: Run the test to verify it fails**

Run: `python -m pytest tests/test_health.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.main'`.

- [ ] **Step 6: Create the FastAPI app**

`app/main.py`:
```python
from fastapi import FastAPI

app = FastAPI(title="Trading ML Studio")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `python -m pytest tests/test_health.py -v`
Expected: PASS (1 passed).

- [ ] **Step 8: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/pyproject.toml backend/app backend/tests
git commit -m "feat(backend): scaffold FastAPI app with health endpoint

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 2: Database schema + session helpers

**Files:**
- Create: `backend/app/db/__init__.py`
- Create: `backend/app/db/models.py`
- Create: `backend/app/db/session.py`
- Test: `backend/tests/test_db.py`

- [ ] **Step 1: Write the failing test**

`tests/test_db.py`:
```python
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import Base, Model, TrainingRun


def _engine():
    eng = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(eng)
    return eng


def test_create_and_read_model_with_defaults():
    eng = _engine()
    with Session(eng) as s:
        m = Model(name="TSLA Momentum", ticker="TSLA", bar_resolution="15Min")
        s.add(m)
        s.commit()
        got = s.query(Model).one()
        assert got.id is not None
        assert got.status == "draft"
        assert got.threshold == 0.5
        assert got.position_mode == "long_flat"
        assert got.feature_config == {}


def test_training_run_links_to_model():
    eng = _engine()
    with Session(eng) as s:
        m = Model(name="m", ticker="SPY", bar_resolution="30Min")
        s.add(m)
        s.commit()
        run = TrainingRun(model_id=m.id, version=1, status="running")
        s.add(run)
        s.commit()
        assert s.query(TrainingRun).one().model_id == m.id
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_db.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.db.models'`.

- [ ] **Step 3: Create the ORM models**

`app/db/__init__.py`:
```python
```
(empty file)

`app/db/models.py`:
```python
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy import JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Model(Base):
    __tablename__ = "models"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    ticker: Mapped[str] = mapped_column(String(16))
    bar_resolution: Mapped[str] = mapped_column(String(8))  # e.g. "15Min"
    target: Mapped[str] = mapped_column(String(32), default="direction")
    position_mode: Mapped[str] = mapped_column(String(16), default="long_flat")
    model_type: Mapped[str] = mapped_column(String(32), default="xgboost")
    feature_config: Mapped[dict] = mapped_column(JSON, default=dict)
    hyperparams: Mapped[dict] = mapped_column(JSON, default=dict)
    risk_config: Mapped[dict] = mapped_column(JSON, default=dict)
    threshold: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    current_version: Mapped[int] = mapped_column(Integer, default=0)
    model_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class TrainingRun(Base):
    __tablename__ = "training_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    version: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running")
    train_window: Mapped[str | None] = mapped_column(String(64), nullable=True)
    walkforward_config: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)


class BacktestResult(Base):
    __tablename__ = "backtest_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    training_run_id: Mapped[int] = mapped_column(ForeignKey("training_runs.id"))
    period_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    total_return: Mapped[float] = mapped_column(Float, default=0.0)
    benchmark_return: Mapped[float] = mapped_column(Float, default=0.0)
    sharpe: Mapped[float] = mapped_column(Float, default=0.0)
    max_drawdown: Mapped[float] = mapped_column(Float, default=0.0)
    win_rate: Mapped[float] = mapped_column(Float, default=0.0)
    num_trades: Mapped[int] = mapped_column(Integer, default=0)
    costs_config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LiveSession(Base):
    __tablename__ = "live_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="live")
    starting_cash: Mapped[float] = mapped_column(Float, default=100000.0)
    trading_mode: Mapped[str] = mapped_column(String(8), default="paper")


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    live_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("live_sessions.id"), nullable=True
    )
    source: Mapped[str] = mapped_column(String(8))  # "backtest" | "live"
    timestamp: Mapped[datetime] = mapped_column(DateTime)
    side: Mapped[str] = mapped_column(String(4))  # "buy" | "sell"
    qty: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    pnl: Mapped[float] = mapped_column(Float, default=0.0)


class EquityPoint(Base):
    __tablename__ = "equity_points"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    live_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("live_sessions.id"), nullable=True
    )
    source: Mapped[str] = mapped_column(String(8))
    timestamp: Mapped[datetime] = mapped_column(DateTime)
    equity: Mapped[float] = mapped_column(Float)
    benchmark_equity: Mapped[float] = mapped_column(Float, default=0.0)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("models.id"), nullable=True
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    level: Mapped[str] = mapped_column(String(8), default="info")
    type: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(String(512))
```

- [ ] **Step 4: Create the session helpers**

`app/db/session.py`:
```python
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import Base


def make_engine(db_path: str | None = None):
    path = db_path or settings.db_path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{path}", future=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db(eng=engine) -> None:
    Base.metadata.create_all(eng)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_db.py -v`
Expected: PASS (2 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/db backend/tests/test_db.py
git commit -m "feat(backend): add SQLAlchemy schema and session helpers

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 3: Technical indicators (pure functions)

**Files:**
- Create: `backend/app/features/__init__.py`
- Create: `backend/app/features/indicators.py`
- Test: `backend/tests/test_indicators.py`

- [ ] **Step 1: Write the failing test**

`tests/test_indicators.py`:
```python
import numpy as np
import pandas as pd

from app.features import indicators as ind


def test_sma_known_values():
    s = pd.Series([1.0, 2, 3, 4, 5])
    out = ind.sma(s, 3)
    assert np.isnan(out.iloc[0]) and np.isnan(out.iloc[1])
    assert out.iloc[2] == 2.0 and out.iloc[3] == 3.0 and out.iloc[4] == 4.0


def test_ema_first_value_is_seed():
    s = pd.Series([1.0, 2, 3])
    out = ind.ema(s, 2)  # alpha = 2/3
    assert out.iloc[0] == 1.0
    assert abs(out.iloc[1] - (1 + (2 / 3) * 1)) < 1e-9


def test_rsi_all_gains_is_100_and_bounded():
    s = pd.Series(np.arange(1, 30, dtype=float))  # strictly increasing
    out = ind.rsi(s, 14)
    assert abs(out.iloc[-1] - 100.0) < 1e-6
    valid = out.dropna()
    assert (valid >= 0).all() and (valid <= 100).all()


def test_macd_columns():
    s = pd.Series(np.linspace(1, 10, 60))
    out = ind.macd(s)
    assert list(out.columns) == ["macd", "macd_signal", "macd_hist"]
    assert len(out) == 60


def test_obv_direction():
    close = pd.Series([1.0, 2, 1, 1, 3])
    volume = pd.Series([10.0, 20, 30, 40, 50])
    out = ind.obv(close, volume)
    # cumulative: 0, +20, -30, 0, +50 -> 0, 20, -10, -10, 40
    assert out.iloc[-1] == 40.0
    assert out.iloc[2] == -10.0


def test_atr_non_negative():
    high = pd.Series([2.0, 3, 4, 5, 6])
    low = pd.Series([1.0, 2, 3, 4, 5])
    close = pd.Series([1.5, 2.5, 3.5, 4.5, 5.5])
    out = ind.atr(high, low, close, 3).dropna()
    assert (out >= 0).all()


def test_time_features_market_open():
    # 14:30 UTC in January == 09:30 America/New_York (EST)
    idx = pd.DatetimeIndex([pd.Timestamp("2024-01-02 14:30", tz="UTC")])
    out = ind.time_features(idx)
    assert out["minute_of_day"].iloc[0] == 9 * 60 + 30
    assert out["time_since_open"].iloc[0] == 0
    assert out["day_of_week"].iloc[0] == 1  # Tuesday
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_indicators.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.features.indicators'`.

- [ ] **Step 3: Implement the indicators**

`app/features/__init__.py`:
```python
```
(empty file)

`app/features/indicators.py`:
```python
from __future__ import annotations

import numpy as np
import pandas as pd


def returns(close: pd.Series) -> pd.Series:
    return close.pct_change()


def sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window).mean()


def ema(close: pd.Series, span: int) -> pd.Series:
    return close.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.rolling(window).mean()
    avg_loss = loss.rolling(window).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        out = 100.0 - 100.0 / (1.0 + rs)
    # When there are no losses in the window, RSI is 100 by definition.
    out = out.where(avg_loss != 0, 100.0)
    # Preserve the leading NaN warm-up region.
    out[avg_gain.isna()] = np.nan
    return out


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return pd.DataFrame(
        {"macd": macd_line, "macd_signal": signal_line, "macd_hist": hist}
    )


def bollinger(
    close: pd.Series, window: int = 20, num_std: float = 2.0
) -> pd.DataFrame:
    mid = sma(close, window)
    std = close.rolling(window).std(ddof=0)
    upper = mid + num_std * std
    lower = mid - num_std * std
    width = (upper - lower)
    pctb = (close - lower) / width
    bandwidth = width / mid
    return pd.DataFrame({"bb_pctb": pctb, "bb_bandwidth": bandwidth})


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    return pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)


def atr(
    high: pd.Series, low: pd.Series, close: pd.Series, window: int = 14
) -> pd.Series:
    return true_range(high, low, close).rolling(window).mean()


def volatility(close: pd.Series, window: int = 20) -> pd.Series:
    return returns(close).rolling(window).std(ddof=0)


def volume_change(volume: pd.Series) -> pd.Series:
    return volume.pct_change()


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    sign = np.sign(close.diff()).fillna(0.0)
    return (sign * volume).cumsum()


def vwap_distance(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    window: int = 20,
) -> pd.Series:
    typical = (high + low + close) / 3.0
    pv = (typical * volume).rolling(window).sum()
    vv = volume.rolling(window).sum()
    vwap = pv / vv
    return (close - vwap) / vwap


def stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    window: int = 14,
    smooth: int = 3,
) -> pd.DataFrame:
    lowest = low.rolling(window).min()
    highest = high.rolling(window).max()
    k = 100.0 * (close - lowest) / (highest - lowest)
    d = k.rolling(smooth).mean()
    return pd.DataFrame({"stoch_k": k, "stoch_d": d})


def roc(close: pd.Series, window: int = 10) -> pd.Series:
    return 100.0 * (close / close.shift(window) - 1.0)


def lagged_returns(close: pd.Series, lags: tuple[int, ...] = (1, 2, 3)) -> pd.DataFrame:
    r = returns(close)
    # lag 1 = most recent completed return at this bar; lag k = k-1 bars earlier
    return pd.DataFrame({f"ret_lag_{lag}": r.shift(lag - 1) for lag in lags})


def gap_from_prev_close(open_: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    return (open_ - prev_close) / prev_close


def candle_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    return (high - low) / close


def time_features(
    index: pd.DatetimeIndex, tz: str = "America/New_York"
) -> pd.DataFrame:
    if index.tz is None:
        local = index.tz_localize("UTC").tz_convert(tz)
    else:
        local = index.tz_convert(tz)
    minute_of_day = local.hour * 60 + local.minute
    time_since_open = np.clip(minute_of_day - (9 * 60 + 30), 0, None)
    return pd.DataFrame(
        {
            "minute_of_day": minute_of_day,
            "time_since_open": time_since_open,
            "day_of_week": local.dayofweek,
        },
        index=index,
    )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_indicators.py -v`
Expected: PASS (7 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/features/__init__.py backend/app/features/indicators.py backend/tests/test_indicators.py
git commit -m "feat(features): add pure technical-indicator functions

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 4: Market data source (interface + deterministic fake) + shared test fixture

**Files:**
- Create: `backend/app/data/__init__.py`
- Create: `backend/app/data/source.py`
- Create: `backend/app/data/fake_source.py`
- Create: `backend/tests/conftest.py`
- Test: `backend/tests/test_fake_source.py`

This task introduces `make_bars()` (a deterministic OHLCV generator) and a shared
`sample_bars` pytest fixture reused by later tasks (pipeline, target, training,
backtest).

- [ ] **Step 1: Write the failing test**

`tests/test_fake_source.py`:
```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_fake_source.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.data.fake_source'`.

- [ ] **Step 3: Create the data source interface**

`app/data/__init__.py`:
```python
```
(empty file)

`app/data/source.py`:
```python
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
```

- [ ] **Step 4: Create the fake data source**

`app/data/fake_source.py`:
```python
from __future__ import annotations

import numpy as np
import pandas as pd

from app.data.source import MarketDataSource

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

    def get_bars(self, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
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
```

- [ ] **Step 5: Create the shared fixture**

`tests/conftest.py`:
```python
import pytest

from app.data.fake_source import make_bars


@pytest.fixture
def sample_bars():
    """~400 deterministic 15-minute bars for feature/training/backtest tests."""
    return make_bars(n=400, freq="15min", seed=42, start_price=200.0)
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `python -m pytest tests/test_fake_source.py -v`
Expected: PASS (4 passed).

- [ ] **Step 7: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/data backend/tests/conftest.py backend/tests/test_fake_source.py
git commit -m "feat(data): add MarketDataSource interface and deterministic fake source

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 5: Feature registry + assembly pipeline

**Files:**
- Create: `backend/app/features/registry.py`
- Create: `backend/app/features/pipeline.py`
- Test: `backend/tests/test_pipeline.py`

The registry maps each feature key to metadata + a builder that turns bars into
one or more (stationary, scale-reasonable) columns. The pipeline assembles only
the enabled features and guarantees no look-ahead (each row depends only on data
up to that row).

- [ ] **Step 1: Write the failing test**

`tests/test_pipeline.py`:
```python
import pandas as pd
import pytest

from app.features.pipeline import build_features
from app.features.registry import FEATURES, default_features, feature_metadata


def test_default_features_subset_of_registry():
    assert len(default_features()) > 0
    assert set(default_features()).issubset(FEATURES.keys())


def test_build_features_columns(sample_bars):
    X = build_features(sample_bars, default_features())
    assert len(X) == len(sample_bars)
    assert "rsi_14" in X.columns
    assert any(c.startswith("ret_lag_") for c in X.columns)


def test_no_lookahead(sample_bars):
    enabled = default_features()
    full = build_features(sample_bars, enabled)
    trunc = build_features(sample_bars.iloc[:60], enabled)
    pd.testing.assert_frame_equal(full.iloc[:60], trunc)


def test_unknown_feature_raises(sample_bars):
    with pytest.raises(KeyError):
        build_features(sample_bars, ["does_not_exist"])


def test_feature_metadata_shape():
    md = feature_metadata()
    assert md and all({"key", "label", "group", "default_on"} <= set(d) for d in md)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_pipeline.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.features.registry'`.

- [ ] **Step 3: Create the registry**

`app/features/registry.py`:
```python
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
```

- [ ] **Step 4: Create the pipeline**

`app/features/pipeline.py`:
```python
from __future__ import annotations

import pandas as pd

from app.features.registry import FEATURES


def build_features(bars: pd.DataFrame, enabled: list[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for key in enabled:
        if key not in FEATURES:
            raise KeyError(f"Unknown feature: {key}")
        frames.append(FEATURES[key].builder(bars))
    if not frames:
        return pd.DataFrame(index=bars.index)
    return pd.concat(frames, axis=1)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_pipeline.py -v`
Expected: PASS (5 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/features/registry.py backend/app/features/pipeline.py backend/tests/test_pipeline.py
git commit -m "feat(features): add feature registry and no-lookahead assembly pipeline

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 6: Prediction target (labels)

**Files:**
- Create: `backend/app/ml/__init__.py`
- Create: `backend/app/ml/target.py`
- Test: `backend/tests/test_target.py`

- [ ] **Step 1: Write the failing test**

`tests/test_target.py`:
```python
import numpy as np
import pandas as pd

from app.ml.target import build_labels


def test_labels_known():
    bars = pd.DataFrame({"close": [10.0, 11, 10.5, 12, 12]})
    y = build_labels(bars)
    assert y.iloc[0] == 1.0  # 11 > 10
    assert y.iloc[1] == 0.0  # 10.5 < 11
    assert y.iloc[2] == 1.0  # 12 > 10.5
    assert y.iloc[3] == 0.0  # 12 is not > 12
    assert np.isnan(y.iloc[4])  # no next bar


def test_labels_length_matches(sample_bars):
    y = build_labels(sample_bars)
    assert len(y) == len(sample_bars)
    assert y.iloc[:-1].isin([0.0, 1.0]).all()
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_target.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ml.target'`.

- [ ] **Step 3: Implement the labels**

`app/ml/__init__.py`:
```python
```
(empty file)

`app/ml/target.py`:
```python
from __future__ import annotations

import pandas as pd


def build_labels(bars: pd.DataFrame) -> pd.Series:
    """Label for bar t is 1 if the *next* bar closes higher than bar t's close,
    else 0. The final bar has no successor, so its label is NaN."""
    nxt = bars["close"].shift(-1)
    label = (nxt > bars["close"]).astype("float")
    return label.where(nxt.notna())
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_target.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/ml/__init__.py backend/app/ml/target.py backend/tests/test_target.py
git commit -m "feat(ml): add next-bar direction labels

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 7: XGBoost training, prediction, and position decision

**Files:**
- Create: `backend/app/ml/train.py`
- Test: `backend/tests/test_train.py`

- [ ] **Step 1: Write the failing test**

`tests/test_train.py`:
```python
import numpy as np
import pandas as pd

from app.ml.train import decide_position, predict_proba_up, train_xgb


def test_training_learns_separable_signal():
    rng = np.random.default_rng(0)
    n = 500
    f = rng.normal(size=n)
    X = pd.DataFrame({"f": f, "noise": rng.normal(size=n)})
    y = pd.Series((f > 0).astype(float))  # label fully determined by f
    model = train_xgb(X, y, hyperparams={"n_estimators": 50})
    pos = decide_position(predict_proba_up(model, X), model.threshold)
    acc = (pos.values == y.values).mean()
    assert acc > 0.9
    assert set(pos.unique()).issubset({0, 1})


def test_predict_handles_nan_warmup_rows():
    X = pd.DataFrame(
        {"f": [np.nan, 1.0, -1.0, np.nan, 2.0], "noise": [0.0, 0.1, -0.1, 0.2, 0.3]}
    )
    y = pd.Series([np.nan, 1.0, 0.0, np.nan, 1.0])
    model = train_xgb(X, y)
    prob = predict_proba_up(model, X)  # XGBoost treats NaN as missing; must not raise
    assert len(prob) == len(X)
    assert prob.between(0, 1).all()


def test_feature_names_recorded():
    X = pd.DataFrame({"a": [0.1, 0.2, 0.3, 0.4], "b": [1.0, 0.0, 1.0, 0.0]})
    y = pd.Series([1.0, 0.0, 1.0, 0.0])
    model = train_xgb(X, y)
    assert model.feature_names == ["a", "b"]
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_train.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ml.train'`.

- [ ] **Step 3: Implement training**

`app/ml/train.py`:
```python
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from xgboost import XGBClassifier

DEFAULT_HYPERPARAMS: dict = {
    "n_estimators": 200,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.9,
    "colsample_bytree": 0.9,
    "eval_metric": "logloss",
    "random_state": 0,
}


@dataclass
class TrainedModel:
    clf: XGBClassifier
    feature_names: list[str]
    threshold: float = 0.5


def _clean(X: pd.DataFrame, y: pd.Series) -> tuple[pd.DataFrame, pd.Series]:
    df = X.copy()
    df["__y__"] = y
    df = df.dropna()
    return df.drop(columns="__y__"), df["__y__"].astype(int)


def train_xgb(
    X: pd.DataFrame,
    y: pd.Series,
    hyperparams: dict | None = None,
    threshold: float = 0.5,
) -> TrainedModel:
    Xc, yc = _clean(X, y)
    params = {**DEFAULT_HYPERPARAMS, **(hyperparams or {})}
    clf = XGBClassifier(**params)
    clf.fit(Xc, yc)
    return TrainedModel(clf=clf, feature_names=list(Xc.columns), threshold=threshold)


def predict_proba_up(model: TrainedModel, X: pd.DataFrame) -> pd.Series:
    Xc = X[model.feature_names]
    proba = model.clf.predict_proba(Xc)[:, 1]
    return pd.Series(proba, index=X.index)


def decide_position(prob_up: pd.Series, threshold: float) -> pd.Series:
    """long/flat: 1 when probability of 'up' exceeds threshold, else 0."""
    return (prob_up > threshold).astype(int)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_train.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/ml/train.py backend/tests/test_train.py
git commit -m "feat(ml): add XGBoost training, probability prediction, position decision

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 8: Model store (save/load with config, versioned)

**Files:**
- Create: `backend/app/ml/model_store.py`
- Test: `backend/tests/test_model_store.py`

- [ ] **Step 1: Write the failing test**

`tests/test_model_store.py`:
```python
import pandas as pd

from app.ml.model_store import load_config, load_model, save_model
from app.ml.train import predict_proba_up, train_xgb


def test_save_load_roundtrip(tmp_path):
    X = pd.DataFrame({"f": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6], "g": [1.0, 0, 1, 0, 1, 0]})
    y = pd.Series([1.0, 0, 1, 0, 1, 0])
    model = train_xgb(X, y, hyperparams={"n_estimators": 20})
    cfg = {"features": ["f", "g"], "threshold": 0.5, "ticker": "TSLA"}

    save_model(model, model_id=1, version=1, config=cfg, base_dir=str(tmp_path))
    loaded = load_model(1, 1, base_dir=str(tmp_path))

    pd.testing.assert_series_equal(
        predict_proba_up(model, X), predict_proba_up(loaded, X)
    )
    assert loaded.feature_names == model.feature_names
    assert load_config(1, 1, base_dir=str(tmp_path))["ticker"] == "TSLA"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_model_store.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ml.model_store'`.

- [ ] **Step 3: Implement the model store**

`app/ml/model_store.py`:
```python
from __future__ import annotations

import json
from pathlib import Path

import joblib

from app.ml.train import TrainedModel


def model_dir(model_id: int, version: int, base_dir: str = "data/models") -> Path:
    return Path(base_dir) / str(model_id) / f"v{version}"


def save_model(
    trained: TrainedModel,
    model_id: int,
    version: int,
    config: dict,
    base_dir: str = "data/models",
) -> str:
    d = model_dir(model_id, version, base_dir)
    d.mkdir(parents=True, exist_ok=True)
    joblib.dump(trained, d / "model.joblib")
    (d / "config.json").write_text(json.dumps(config, indent=2, default=str))
    return str(d)


def load_model(
    model_id: int, version: int, base_dir: str = "data/models"
) -> TrainedModel:
    return joblib.load(model_dir(model_id, version, base_dir) / "model.joblib")


def load_config(model_id: int, version: int, base_dir: str = "data/models") -> dict:
    return json.loads(
        (model_dir(model_id, version, base_dir) / "config.json").read_text()
    )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_model_store.py -v`
Expected: PASS (1 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/ml/model_store.py backend/tests/test_model_store.py
git commit -m "feat(ml): add versioned model store (save/load + config)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 9: Backtest performance metrics

**Files:**
- Create: `backend/app/backtest/__init__.py`
- Create: `backend/app/backtest/metrics.py`
- Test: `backend/tests/test_metrics.py`

Equity series are treated as growth multiples with implicit starting capital
1.0, so `total_return = equity[-1] - 1`.

- [ ] **Step 1: Write the failing test**

`tests/test_metrics.py`:
```python
import numpy as np
import pandas as pd

from app.backtest.metrics import (
    equity_from_returns,
    max_drawdown,
    periods_per_year,
    sharpe,
    total_return,
)


def test_equity_and_total_return():
    r = pd.Series([0.1, -0.1, 0.05])
    eq = equity_from_returns(r)
    assert abs(eq.iloc[-1] - (1.1 * 0.9 * 1.05)) < 1e-9
    assert abs(total_return(eq) - (1.1 * 0.9 * 1.05 - 1)) < 1e-9


def test_sharpe_zero_when_flat():
    assert sharpe(pd.Series([0.0, 0.0, 0.0]), 100) == 0.0


def test_sharpe_positive_for_positive_drift():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.001, 0.01, 500))
    assert sharpe(r, 252) > 0


def test_max_drawdown_value():
    eq = pd.Series([1.0, 1.2, 0.9, 1.1])
    assert abs(max_drawdown(eq) - (0.9 / 1.2 - 1)) < 1e-9  # -0.25


def test_periods_per_year_15min():
    assert periods_per_year("15Min") == 252 * 26
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_metrics.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.backtest.metrics'`.

- [ ] **Step 3: Implement the metrics**

`app/backtest/__init__.py`:
```python
```
(empty file)

`app/backtest/metrics.py`:
```python
from __future__ import annotations

import numpy as np
import pandas as pd

# Approx number of intraday bars per trading year, by resolution.
_BARS_PER_DAY = {"5Min": 78, "15Min": 26, "30Min": 13, "60Min": 7}


def periods_per_year(resolution: str) -> int:
    return 252 * _BARS_PER_DAY.get(resolution, 1)


def equity_from_returns(strategy_returns: pd.Series) -> pd.Series:
    return (1.0 + strategy_returns.fillna(0.0)).cumprod()


def total_return(equity: pd.Series) -> float:
    if len(equity) == 0:
        return 0.0
    return float(equity.iloc[-1] - 1.0)


def sharpe(strategy_returns: pd.Series, ppy: int) -> float:
    r = strategy_returns.dropna()
    sd = r.std(ddof=0)
    if len(r) < 2 or sd == 0:
        return 0.0
    return float((r.mean() / sd) * np.sqrt(ppy))


def max_drawdown(equity: pd.Series) -> float:
    if len(equity) == 0:
        return 0.0
    peak = equity.cummax()
    return float((equity / peak - 1.0).min())
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_metrics.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/backtest/__init__.py backend/app/backtest/metrics.py backend/tests/test_metrics.py
git commit -m "feat(backtest): add performance metrics (return, Sharpe, drawdown)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 10: Walk-forward backtest engine (the capstone)

**Files:**
- Create: `backend/app/backtest/engine.py`
- Test: `backend/tests/test_backtest.py`

**Timing convention (prevents look-ahead):** position `p_t` is decided at the
*close* of bar `t` from features known at `t`, and is *held during bar t+1*. The
return realized while holding during bar `t` is `held_t * r_t` where
`held_t = p_{t-1}` and `r_t` is the asset return during bar `t`. Slippage is
charged whenever the held position changes. Walk-forward trains on an expanding
window and only ever predicts on the next, unseen fold.

- [ ] **Step 1: Write the failing test**

`tests/test_backtest.py`:
```python
import numpy as np
import pandas as pd
import pytest

from app.backtest.engine import walk_forward_backtest
from app.data.fake_source import make_bars
from app.features.registry import default_features


def test_backtest_runs_and_reports(sample_bars):
    res = walk_forward_backtest(
        sample_bars,
        default_features(),
        hyperparams={"n_estimators": 30, "n_jobs": 1},
        n_splits=4,
        resolution="15Min",
    )
    assert len(res.equity) == len(res.benchmark_equity)
    assert res.equity.index.equals(res.benchmark_equity.index)
    assert set(res.positions.unique()).issubset({0, 1})
    for key in [
        "total_return",
        "benchmark_return",
        "sharpe",
        "max_drawdown",
        "win_rate",
        "num_trades",
    ]:
        assert key in res.metrics
    assert 0.0 <= res.metrics["win_rate"] <= 1.0
    assert res.metrics["num_trades"] >= 0
    assert np.isfinite(res.metrics["sharpe"])


def test_backtest_requires_enough_data():
    small = make_bars(n=20, seed=1)
    with pytest.raises(ValueError):
        walk_forward_backtest(small, default_features(), n_splits=5)


def test_backtest_deterministic(sample_bars):
    kw = dict(
        hyperparams={"n_estimators": 30, "n_jobs": 1}, n_splits=4, resolution="15Min"
    )
    a = walk_forward_backtest(sample_bars, default_features(), **kw)
    b = walk_forward_backtest(sample_bars, default_features(), **kw)
    pd.testing.assert_series_equal(a.equity, b.equity)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_backtest.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.backtest.engine'`.

- [ ] **Step 3: Implement the engine**

`app/backtest/engine.py`:
```python
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.backtest.metrics import (
    equity_from_returns,
    max_drawdown,
    periods_per_year,
    sharpe,
    total_return,
)
from app.features.indicators import returns
from app.features.pipeline import build_features
from app.ml.target import build_labels
from app.ml.train import decide_position, predict_proba_up, train_xgb


@dataclass
class BacktestResult:
    equity: pd.Series
    benchmark_equity: pd.Series
    positions: pd.Series
    trades: pd.DataFrame
    metrics: dict


def _trade_stats(held: pd.Series, net: pd.Series) -> tuple[pd.DataFrame, int, float]:
    """Group consecutive held==1 runs into round-trip trades (net of costs)."""
    rows: list[dict] = []
    in_pos = False
    start = None
    cum = 1.0
    for t in held.index:
        h = held.loc[t]
        if h == 1 and not in_pos:
            in_pos, start, cum = True, t, 1.0
        if in_pos:
            cum *= 1.0 + net.loc[t]
        if h == 0 and in_pos:
            in_pos = False
            rows.append({"entry_time": start, "exit_time": t, "return": cum - 1.0})
    if in_pos:
        rows.append(
            {"entry_time": start, "exit_time": held.index[-1], "return": cum - 1.0}
        )
    df = pd.DataFrame(rows, columns=["entry_time", "exit_time", "return"])
    num = len(df)
    win = float((df["return"] > 0).mean()) if num else 0.0
    return df, num, win


def walk_forward_backtest(
    bars: pd.DataFrame,
    enabled_features: list[str],
    hyperparams: dict | None = None,
    threshold: float = 0.5,
    n_splits: int = 5,
    slippage_bps: float = 2.0,
    resolution: str = "15Min",
) -> BacktestResult:
    X = build_features(bars, enabled_features)
    feat_cols = list(X.columns)
    data = X.copy()
    data["__y__"] = build_labels(bars)
    data["__r__"] = returns(bars["close"])

    mask = (
        data[feat_cols].notna().all(axis=1)
        & data["__y__"].notna()
        & data["__r__"].notna()
    )
    usable = data[mask]
    if len(usable) < (n_splits + 1) * 10:
        raise ValueError(
            f"Not enough data for walk-forward backtest: {len(usable)} usable rows"
        )

    folds = np.array_split(np.arange(len(usable)), n_splits + 1)
    positions = pd.Series(0, index=usable.index, dtype=int)
    for k in range(1, n_splits + 1):
        tr = np.concatenate(folds[:k])
        te = folds[k]
        model = train_xgb(
            usable.iloc[tr][feat_cols],
            usable.iloc[tr]["__y__"].astype(int),
            hyperparams,
            threshold,
        )
        prob = predict_proba_up(model, usable.iloc[te][feat_cols])
        positions.iloc[te] = decide_position(prob, threshold).values

    oos = usable.index[folds[1][0]:]
    pos = positions.loc[oos]
    asset_ret = usable.loc[oos, "__r__"]
    held = pos.shift(1).fillna(0).astype(int)
    gross = held * asset_ret
    cost = held.diff().abs().fillna(float(held.iloc[0])) * (slippage_bps / 1e4)
    net = gross - cost

    equity = equity_from_returns(net)
    benchmark = equity_from_returns(asset_ret)
    trades_df, num_trades, win = _trade_stats(held, net)
    ppy = periods_per_year(resolution)

    metrics = {
        "total_return": total_return(equity),
        "benchmark_return": total_return(benchmark),
        "sharpe": sharpe(net, ppy),
        "max_drawdown": max_drawdown(equity),
        "win_rate": win,
        "num_trades": int(num_trades),
        "periods_per_year": ppy,
    }
    return BacktestResult(
        equity=equity,
        benchmark_equity=benchmark,
        positions=pos,
        trades=trades_df,
        metrics=metrics,
    )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_backtest.py -v`
Expected: PASS (3 passed). (XGBoost training a few folds may take a few seconds.)

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/backtest/engine.py backend/tests/test_backtest.py
git commit -m "feat(backtest): add walk-forward engine with costs and buy-and-hold benchmark

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 11: Housekeeping — env example, README, full green suite

**Files:**
- Create: `backend/.env.example`
- Create: `backend/README.md`

- [ ] **Step 1: Create `backend/.env.example`**

```dotenv
# Copy to .env and fill in to use real Alpaca data (Plan 2). Defaults run offline.
DATA_SOURCE=fake
TRADING_MODE=paper
ALPACA_API_KEY=
ALPACA_SECRET_KEY=
ALPACA_PAPER_ENDPOINT=https://paper-api.alpaca.markets
DB_PATH=data/trading.db
```

- [ ] **Step 2: Create `backend/README.md`**

````markdown
# Trading ML Studio — Backend

Phase-1 backend core: data → features → XGBoost → honest walk-forward backtest.

## Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Test
```powershell
python -m pytest -v
```

## Quick demo (offline, fake data)
```python
from app.data.fake_source import make_bars
from app.features.registry import default_features
from app.backtest.engine import walk_forward_backtest

bars = make_bars(n=600, freq="15min", seed=1)
res = walk_forward_backtest(bars, default_features(), resolution="15Min")
print(res.metrics)
```
Runs with no network and no Alpaca account. Live data + trading arrive in Plan 2.
````

- [ ] **Step 3: Run the FULL test suite — everything must be green**

Run: `python -m pytest -v`
Expected: PASS — all tests across `test_health`, `test_db`, `test_indicators`,
`test_fake_source`, `test_pipeline`, `test_target`, `test_train`,
`test_model_store`, `test_metrics`, `test_backtest`.

- [ ] **Step 4: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/.env.example backend/README.md
git commit -m "docs(backend): add env example and README for Plan 1 core

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Definition of Done (Plan 1)

- `python -m pytest -v` is fully green from `backend/`.
- The quick demo in `backend/README.md` prints a metrics dict including
  `total_return`, `benchmark_return`, `sharpe`, `max_drawdown`, `win_rate`,
  `num_trades` — entirely offline.
- The codebase exposes clean, tested seams the next plan builds on:
  `MarketDataSource`, the feature registry/pipeline, `train_xgb` /
  `predict_proba_up` / `decide_position`, the versioned model store, and
  `walk_forward_backtest`.

## What's Next (Plan 2 — Live Engine & API)

Plan 2 adds: the `Broker` interface + `FakeBroker` + `AlpacaBroker`, the
`RiskManager`, the live decision loop (`live/bot.py`) reusing
`predict_proba_up` / `decide_position`, the market-hours scheduler, model-service
orchestration (persisting training runs, backtests, trades, equity to the DB),
and the REST + WebSocket API. Plan 3 then builds the React frontend.

