# Trading ML Studio — Plan 2: Live Engine & API

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Plan 1 ML library into a running backend: a broker abstraction (fake + Alpaca), a risk manager, a live paper-trading decision loop, a market-hours scheduler, DB-backed orchestration, and a REST + WebSocket API.

**Architecture:** All trade execution flows through one `Broker` interface so paper→live is a config swap. The live loop (`live/bot.py`) reuses Plan 1's `predict_proba_up`/`decide_position`. A `LiveManager` owns per-model jobs through an injectable scheduler (real APScheduler in prod, a fake in tests). A `ModelService` persists everything to SQLite. FastAPI exposes REST routes + a `/ws` stream fed by an in-process `Broadcaster`.

**Tech Stack:** Builds on Plan 1 (Python, FastAPI, SQLAlchemy, pandas, XGBoost). Adds `apscheduler` and `alpaca-py`. Spec: [docs/superpowers/specs/2026-06-03-trading-ml-studio-design.md](../specs/2026-06-03-trading-ml-studio-design.md). Prereq: **Plan 1 complete and green.**

---

## File Structure

Created/modified in this plan (under `backend/`):

- `pyproject.toml` — **modify**: add `apscheduler`, `alpaca-py` deps
- `app/broker/__init__.py`, `app/broker/base.py` — `Broker` interface + dataclasses
- `app/broker/fake_broker.py` — in-memory simulator (fills + slippage)
- `app/broker/alpaca_broker.py` — Alpaca paper/live implementation
- `app/data/alpaca_source.py` — Alpaca market data implementation
- `app/live/__init__.py`, `app/live/risk.py` — `RiskManager`
- `app/live/bot.py` — `run_tick` decision/execution + `LiveRunner`
- `app/live/manager.py` — `LiveManager` lifecycle + `JobScheduler` protocol
- `app/live/scheduler.py` — `ApschedulerJobScheduler` (real wrapper)
- `app/services/__init__.py`, `app/services/events.py` — `log_event`
- `app/services/model_service.py` — create/train/backtest/live orchestration
- `app/api/__init__.py`, `app/api/broadcaster.py` — in-process pub/sub
- `app/api/schemas.py` — Pydantic request/response models
- `app/api/models_routes.py`, `app/api/live_routes.py`, `app/api/market_routes.py`, `app/api/events_routes.py`, `app/api/ws.py`
- `app/deps.py` — dependency providers (session, data source, broker, manager, broadcaster)
- `app/main.py` — **modify**: wire routers, startup, singletons
- `tests/…`

**Conventions:** unchanged from Plan 1 (run from `backend/`, `python -m pytest`, bars are tz-aware OHLCV DataFrames).

- [ ] **Pre-task: add dependencies**

Modify `backend/pyproject.toml` — add to the `dependencies` list:
```toml
  "apscheduler>=3.10",
  "alpaca-py>=0.21",
```
Then run (from `backend/`, venv active):
```powershell
python -m pip install -e ".[dev]"
```
Expected: installs `apscheduler` and `alpaca-py`.

---

### Task 1: Broker interface + FakeBroker

**Files:**
- Create: `backend/app/broker/__init__.py`
- Create: `backend/app/broker/base.py`
- Create: `backend/app/broker/fake_broker.py`
- Test: `backend/tests/test_fake_broker.py`

- [ ] **Step 1: Write the failing test**

`tests/test_fake_broker.py`:
```python
from app.broker.fake_broker import FakeBroker


def test_buy_then_sell_updates_cash_and_position():
    b = FakeBroker(cash=10000.0, slippage_bps=0.0)
    b.submit_order("TSLA", "buy", 10, price=100.0)
    assert b.get_position("TSLA").qty == 10
    assert b.get_account().cash == 9000.0

    b.mark("TSLA", 110.0)
    assert b.get_account().equity == 10100.0  # 9000 cash + 10 * 110

    b.submit_order("TSLA", "sell", 10, price=110.0)
    assert b.get_position("TSLA") is None
    assert b.get_account().cash == 10100.0


def test_slippage_applied_to_fills():
    b = FakeBroker(cash=10000.0, slippage_bps=10.0)  # 0.10%
    buy = b.submit_order("TSLA", "buy", 1, price=100.0)
    sell = b.submit_order("TSLA", "sell", 1, price=100.0)
    assert buy.price > 100.0
    assert sell.price < 100.0


def test_clock_open_flag():
    assert FakeBroker(is_open=False).get_clock().is_open is False
    assert FakeBroker(is_open=True).get_clock().is_open is True
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_fake_broker.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.broker.fake_broker'`.

- [ ] **Step 3: Create the interface**

`app/broker/__init__.py`:
```python
```
(empty file)

`app/broker/base.py`:
```python
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Account:
    cash: float
    equity: float


@dataclass
class Position:
    symbol: str
    qty: float
    avg_price: float


@dataclass
class Clock:
    is_open: bool
    timestamp: datetime


@dataclass
class Fill:
    symbol: str
    side: str  # "buy" | "sell"
    qty: float
    price: float
    timestamp: datetime


class Broker(ABC):
    @abstractmethod
    def get_account(self) -> Account: ...

    @abstractmethod
    def get_position(self, symbol: str) -> Position | None: ...

    @abstractmethod
    def submit_order(
        self, symbol: str, side: str, qty: float, price: float | None = None
    ) -> Fill: ...

    @abstractmethod
    def get_clock(self) -> Clock: ...

    def mark(self, symbol: str, price: float) -> None:
        """Update last price for mark-to-market. No-op for real brokers
        (Alpaca reports equity directly); overridden by FakeBroker."""
        return None
```

- [ ] **Step 4: Create the FakeBroker**

`app/broker/fake_broker.py`:
```python
from __future__ import annotations

from datetime import datetime, timezone

from app.broker.base import Account, Broker, Clock, Fill, Position


class FakeBroker(Broker):
    def __init__(
        self, cash: float = 100000.0, slippage_bps: float = 2.0, is_open: bool = True
    ):
        self._cash = cash
        self._positions: dict[str, Position] = {}
        self._last: dict[str, float] = {}
        self._slip = slippage_bps / 1e4
        self._is_open = is_open

    def set_open(self, is_open: bool) -> None:
        self._is_open = is_open

    def mark(self, symbol: str, price: float) -> None:
        self._last[symbol] = price

    def get_clock(self) -> Clock:
        return Clock(is_open=self._is_open, timestamp=datetime.now(timezone.utc))

    def get_account(self) -> Account:
        holdings = sum(
            p.qty * self._last.get(s, p.avg_price) for s, p in self._positions.items()
        )
        return Account(cash=self._cash, equity=self._cash + holdings)

    def get_position(self, symbol: str) -> Position | None:
        return self._positions.get(symbol)

    def submit_order(
        self, symbol: str, side: str, qty: float, price: float | None = None
    ) -> Fill:
        if price is None:
            raise ValueError("FakeBroker requires an explicit fill price")
        fill_price = price * (1 + self._slip) if side == "buy" else price * (1 - self._slip)
        self._last[symbol] = price
        pos = self._positions.get(symbol)
        if side == "buy":
            self._cash -= fill_price * qty
            if pos:
                total = pos.qty + qty
                avg = (pos.avg_price * pos.qty + fill_price * qty) / total
                self._positions[symbol] = Position(symbol, total, avg)
            else:
                self._positions[symbol] = Position(symbol, qty, fill_price)
        else:  # sell
            self._cash += fill_price * qty
            if pos:
                remaining = pos.qty - qty
                if remaining <= 1e-9:
                    self._positions.pop(symbol, None)
                else:
                    self._positions[symbol] = Position(symbol, remaining, pos.avg_price)
        return Fill(symbol, side, qty, fill_price, datetime.now(timezone.utc))
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_fake_broker.py -v`
Expected: PASS (3 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/broker backend/tests/test_fake_broker.py backend/pyproject.toml
git commit -m "feat(broker): add Broker interface and in-memory FakeBroker

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 2: Risk Manager

**Files:**
- Create: `backend/app/live/__init__.py`
- Create: `backend/app/live/risk.py`
- Test: `backend/tests/test_risk.py`

`RiskManager` converts a target position (long/flat = 1/0) into an allowed share
quantity, enforcing: max position size (% of equity), max daily loss (halt),
optional stop-loss (force exit), optional max trades/day (hold current).

- [ ] **Step 1: Write the failing test**

`tests/test_risk.py`:
```python
from app.broker.base import Account, Position
from app.live.risk import RiskManager


def test_position_sizing_whole_shares():
    rm = RiskManager({"max_position_pct": 0.5}, starting_equity=10000.0)
    d = rm.check(1, price=100.0, account=Account(10000.0, 10000.0), position=None)
    assert d.halt is False
    assert d.target_qty == 50.0  # 0.5 * 10000 / 100


def test_flat_target_is_zero():
    rm = RiskManager({}, 10000.0)
    d = rm.check(0, 100.0, Account(10000.0, 10000.0), None)
    assert d.target_qty == 0.0
    assert d.halt is False


def test_max_daily_loss_halts():
    rm = RiskManager({"max_daily_loss": 200.0}, starting_equity=10000.0)
    d = rm.check(1, 100.0, Account(9700.0, 9700.0), None)  # down 300
    assert d.halt is True
    assert d.reason == "max_daily_loss"


def test_stop_loss_forces_exit():
    rm = RiskManager({"stop_loss_pct": 0.05}, 10000.0)
    pos = Position("TSLA", 10, 100.0)
    d = rm.check(1, price=94.0, account=Account(0.0, 940.0), position=pos)  # -6%
    assert d.target_qty == 0.0
    assert d.reason == "stop_loss"


def test_max_trades_holds_current():
    rm = RiskManager({"max_trades_per_day": 1}, 10000.0)
    rm.trades_today = 1
    d = rm.check(1, 100.0, Account(10000.0, 10000.0), None)
    assert d.reason == "max_trades_reached"
    assert d.target_qty == 0.0  # no current position -> stay flat
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_risk.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.live.risk'`.

- [ ] **Step 3: Implement the RiskManager**

`app/live/__init__.py`:
```python
```
(empty file)

`app/live/risk.py`:
```python
from __future__ import annotations

from dataclasses import dataclass

from app.broker.base import Account, Position


@dataclass
class RiskDecision:
    target_qty: float
    halt: bool
    reason: str = ""


class RiskManager:
    def __init__(self, config: dict, starting_equity: float):
        self.max_position_pct: float = config.get("max_position_pct", 0.95)
        self.max_daily_loss: float | None = config.get("max_daily_loss")
        self.stop_loss_pct: float | None = config.get("stop_loss_pct")
        self.max_trades_per_day: int | None = config.get("max_trades_per_day")
        self.day_start_equity = starting_equity
        self.trades_today = 0
        self.halted = False

    def new_day(self, equity: float) -> None:
        self.day_start_equity = equity
        self.trades_today = 0
        self.halted = False

    def target_qty_for(self, price: float, equity: float) -> float:
        if price <= 0:
            return 0.0
        budget = equity * self.max_position_pct
        return float(int(budget // price))  # whole shares

    def check(
        self,
        target_position: int,
        price: float,
        account: Account,
        position: Position | None,
    ) -> RiskDecision:
        cur_qty = position.qty if position else 0.0

        if (
            self.max_daily_loss is not None
            and (self.day_start_equity - account.equity) >= self.max_daily_loss
        ):
            return RiskDecision(target_qty=0.0, halt=True, reason="max_daily_loss")

        if (
            self.stop_loss_pct is not None
            and position is not None
            and position.qty > 0
            and (price / position.avg_price - 1.0) <= -self.stop_loss_pct
        ):
            return RiskDecision(target_qty=0.0, halt=False, reason="stop_loss")

        if (
            self.max_trades_per_day is not None
            and self.trades_today >= self.max_trades_per_day
        ):
            return RiskDecision(
                target_qty=cur_qty, halt=False, reason="max_trades_reached"
            )

        if target_position == 0:
            return RiskDecision(target_qty=0.0, halt=False)
        return RiskDecision(
            target_qty=self.target_qty_for(price, account.equity), halt=False
        )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_risk.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/live/__init__.py backend/app/live/risk.py backend/tests/test_risk.py
git commit -m "feat(live): add RiskManager (sizing, daily-loss halt, stop-loss, trade cap)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 3: Live decision loop (`run_tick` + `LiveRunner`)

**Files:**
- Create: `backend/app/live/bot.py`
- Test: `backend/tests/test_bot.py`

One tick: pull latest bars → build features → predict → decide target position →
risk check → place the order that moves current holdings to the target. Reuses
Plan 1's `predict_proba_up` / `decide_position`.

- [ ] **Step 1: Write the failing test**

`tests/test_bot.py`:
```python
from types import SimpleNamespace

import numpy as np

from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.live.bot import run_tick
from app.live.risk import RiskManager


class _Clf:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        return np.tile([1 - self.p, self.p], (len(X), 1))


def _stub_model(p):
    return SimpleNamespace(clf=_Clf(p), feature_names=["rsi_14"], threshold=0.5)


def _kwargs(model, broker, risk):
    return dict(
        model=model,
        symbol="TSLA",
        resolution="15Min",
        data_source=FakeDataSource(seed=1),
        broker=broker,
        risk=risk,
        enabled_features=["rsi_14"],
        lookback=60,
    )


def test_tick_buys_on_up_signal():
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    risk = RiskManager({"max_position_pct": 0.5}, starting_equity=10000.0)
    res = run_tick(**_kwargs(_stub_model(0.9), broker, risk))
    assert res.action == "buy"
    assert res.target_position == 1
    assert broker.get_position("TSLA") is not None


def test_tick_sells_on_down_after_holding():
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    risk = RiskManager({"max_position_pct": 0.5}, 10000.0)
    run_tick(**_kwargs(_stub_model(0.9), broker, risk))  # enter long
    res = run_tick(**_kwargs(_stub_model(0.1), broker, risk))  # exit to flat
    assert res.action == "sell"
    assert broker.get_position("TSLA") is None


def test_tick_halts_on_daily_loss():
    broker = FakeBroker(cash=100.0, slippage_bps=0.0)  # equity ~100
    risk = RiskManager({"max_daily_loss": 1.0}, starting_equity=10000.0)
    res = run_tick(**_kwargs(_stub_model(0.9), broker, risk))
    assert res.action == "halt"
    assert risk.halted is True
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_bot.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.live.bot'`.

- [ ] **Step 3: Implement the bot**

`app/live/bot.py`:
```python
from __future__ import annotations

from dataclasses import dataclass

from app.broker.base import Broker
from app.data.source import MarketDataSource
from app.features.pipeline import build_features
from app.live.risk import RiskManager
from app.ml.train import TrainedModel, decide_position, predict_proba_up


@dataclass
class TickResult:
    action: str  # "buy" | "sell" | "hold" | "halt"
    qty: float
    price: float
    equity: float
    target_position: int
    reason: str = ""


def run_tick(
    *,
    model,
    symbol: str,
    resolution: str,
    data_source: MarketDataSource,
    broker: Broker,
    risk: RiskManager,
    enabled_features: list[str],
    lookback: int = 250,
) -> TickResult:
    bars = data_source.get_latest_bars(symbol, resolution, lookback)
    price = float(bars["close"].iloc[-1])
    broker.mark(symbol, price)

    X = build_features(bars, enabled_features)
    prob = predict_proba_up(model, X)
    target_pos = int(decide_position(prob, model.threshold).iloc[-1])

    account = broker.get_account()
    position = broker.get_position(symbol)
    cur_qty = position.qty if position else 0.0

    decision = risk.check(target_pos, price, account, position)
    if decision.halt:
        if cur_qty > 0:
            broker.submit_order(symbol, "sell", cur_qty, price=price)
            risk.trades_today += 1
        risk.halted = True
        return TickResult(
            "halt", cur_qty, price, broker.get_account().equity, target_pos, decision.reason
        )

    delta = decision.target_qty - cur_qty
    if abs(delta) < 1e-9:
        return TickResult("hold", 0.0, price, account.equity, target_pos, decision.reason)

    side = "buy" if delta > 0 else "sell"
    broker.submit_order(symbol, side, abs(delta), price=price)
    risk.trades_today += 1
    return TickResult(
        side, abs(delta), price, broker.get_account().equity, target_pos, decision.reason
    )


@dataclass
class LiveRunner:
    model: TrainedModel
    symbol: str
    resolution: str
    data_source: MarketDataSource
    broker: Broker
    risk: RiskManager
    enabled_features: list[str]
    lookback: int = 250

    def tick(self) -> TickResult:
        return run_tick(
            model=self.model,
            symbol=self.symbol,
            resolution=self.resolution,
            data_source=self.data_source,
            broker=self.broker,
            risk=self.risk,
            enabled_features=self.enabled_features,
            lookback=self.lookback,
        )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_bot.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/live/bot.py backend/tests/test_bot.py
git commit -m "feat(live): add run_tick decision/execution loop and LiveRunner

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 4: Event broadcaster + event log

**Files:**
- Create: `backend/app/api/__init__.py`
- Create: `backend/app/api/broadcaster.py`
- Create: `backend/app/services/__init__.py`
- Create: `backend/app/services/events.py`
- Test: `backend/tests/test_broadcaster.py`
- Test: `backend/tests/test_events.py`

The `Broadcaster` is an in-process async pub/sub: WebSocket clients subscribe;
the live loop (running in a scheduler thread) publishes thread-safely onto the
app's event loop. `log_event` persists an `Event` row.

- [ ] **Step 1: Write the failing tests**

`tests/test_broadcaster.py`:
```python
import asyncio

from app.api.broadcaster import Broadcaster


def test_broadcaster_delivers_to_subscriber():
    async def scenario():
        b = Broadcaster()
        q = await b.subscribe()
        await b.publish({"type": "trade", "x": 1})
        return await q.get()

    assert asyncio.run(scenario()) == {"type": "trade", "x": 1}


def test_unsubscribe_stops_delivery():
    async def scenario():
        b = Broadcaster()
        q = await b.subscribe()
        b.unsubscribe(q)
        await b.publish({"a": 1})
        return b._subscribers

    assert len(asyncio.run(scenario())) == 0
```

`tests/test_events.py`:
```python
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import Base, Event
from app.services.events import log_event


def test_log_event_persists():
    eng = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(eng)
    with Session(eng) as s:
        ev = log_event(s, type="bot_started", message="hi", level="info")
        assert ev.id is not None
        assert s.query(Event).one().type == "bot_started"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_broadcaster.py tests/test_events.py -v`
Expected: FAIL — `ModuleNotFoundError` for `app.api.broadcaster` / `app.services.events`.

- [ ] **Step 3: Implement the broadcaster**

`app/api/__init__.py`:
```python
```
(empty file)

`app/api/broadcaster.py`:
```python
from __future__ import annotations

import asyncio


class Broadcaster:
    """In-process fan-out of event dicts to all subscribed async queues."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    async def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: dict) -> None:
        for q in list(self._subscribers):
            await q.put(event)

    def publish_threadsafe(self, event: dict, loop: asyncio.AbstractEventLoop) -> None:
        """Publish from a non-async thread (e.g. the scheduler) onto `loop`."""
        for q in list(self._subscribers):
            loop.call_soon_threadsafe(q.put_nowait, event)
```

- [ ] **Step 4: Implement the event log**

`app/services/__init__.py`:
```python
```
(empty file)

`app/services/events.py`:
```python
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Event


def log_event(
    session: Session,
    *,
    type: str,
    message: str,
    level: str = "info",
    model_id: int | None = None,
) -> Event:
    ev = Event(type=type, message=message, level=level, model_id=model_id)
    session.add(ev)
    session.commit()
    return ev
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tests/test_broadcaster.py tests/test_events.py -v`
Expected: PASS (3 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/api/__init__.py backend/app/api/broadcaster.py backend/app/services backend/tests/test_broadcaster.py backend/tests/test_events.py
git commit -m "feat(api): add event Broadcaster and event-log helper

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 5: Live manager (lifecycle) + scheduler wrapper

**Files:**
- Create: `backend/app/live/manager.py`
- Create: `backend/app/live/scheduler.py`
- Test: `backend/tests/test_manager.py`

`LiveManager` owns per-model bots and drives them through an injectable
`JobScheduler` (real APScheduler in prod, a fake in tests). Each tick is gated on
market hours; a risk halt pauses the job; `stop` is the kill switch (flatten +
remove job).

- [ ] **Step 1: Write the failing test**

`tests/test_manager.py`:
```python
from types import SimpleNamespace

import numpy as np

from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.live.bot import LiveRunner
from app.live.manager import LiveManager
from app.live.risk import RiskManager


class FakeScheduler:
    def __init__(self):
        self.jobs: dict = {}
        self.paused: set = set()

    def add_job(self, job_id, func, seconds):
        self.jobs[job_id] = func

    def pause_job(self, job_id):
        self.paused.add(job_id)

    def resume_job(self, job_id):
        self.paused.discard(job_id)

    def remove_job(self, job_id):
        self.jobs.pop(job_id, None)

    def has_job(self, job_id):
        return job_id in self.jobs


class _Clf:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        return np.tile([1 - self.p, self.p], (len(X), 1))


def _runner(p, broker, is_open=True):
    broker.set_open(is_open)
    return LiveRunner(
        model=SimpleNamespace(clf=_Clf(p), feature_names=["rsi_14"], threshold=0.5),
        symbol="TSLA",
        resolution="15Min",
        data_source=FakeDataSource(seed=1),
        broker=broker,
        risk=RiskManager({"max_position_pct": 0.5}, 10000.0),
        enabled_features=["rsi_14"],
        lookback=60,
    )


def test_start_registers_job_and_tick_trades():
    sched = FakeScheduler()
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    mgr.start(1, _runner(0.9, broker), interval_seconds=900)
    assert sched.has_job("model-1")
    mgr.tick_now(1)
    assert broker.get_position("TSLA") is not None
    assert mgr.status(1) == "live"


def test_tick_skipped_when_market_closed():
    sched = FakeScheduler()
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    mgr.start(1, _runner(0.9, broker, is_open=False), interval_seconds=900)
    mgr.tick_now(1)
    assert broker.get_position("TSLA") is None


def test_pause_resume_stop_kill_switch():
    sched = FakeScheduler()
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    mgr.start(1, _runner(0.9, broker), 900)
    mgr.tick_now(1)  # enters long
    mgr.pause(1)
    assert mgr.status(1) == "paused" and "model-1" in sched.paused
    mgr.resume(1)
    assert mgr.status(1) == "live"
    mgr.stop(1)
    assert mgr.status(1) == "stopped"
    assert broker.get_position("TSLA") is None  # kill switch flattened
    assert not sched.has_job("model-1")


def test_risk_halt_pauses_job():
    sched = FakeScheduler()
    broker = FakeBroker(cash=100.0, slippage_bps=0.0)
    mgr = LiveManager(sched)
    runner = _runner(0.9, broker)
    runner.risk = RiskManager({"max_daily_loss": 1.0}, 10000.0)
    mgr.start(1, runner, 900)
    mgr.tick_now(1)
    assert mgr.status(1) == "paused"
    assert "model-1" in sched.paused
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_manager.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.live.manager'`.

- [ ] **Step 3: Implement the manager**

`app/live/manager.py`:
```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from app.live.bot import LiveRunner, TickResult


class JobScheduler(Protocol):
    def add_job(self, job_id: str, func: Callable[[], None], seconds: int) -> None: ...
    def pause_job(self, job_id: str) -> None: ...
    def resume_job(self, job_id: str) -> None: ...
    def remove_job(self, job_id: str) -> None: ...
    def has_job(self, job_id: str) -> bool: ...


@dataclass
class ManagedBot:
    runner: LiveRunner
    status: str
    interval_seconds: int


class LiveManager:
    def __init__(
        self,
        scheduler: JobScheduler,
        on_tick: Callable[[int, TickResult], None] | None = None,
    ):
        self.scheduler = scheduler
        self._bots: dict[int, ManagedBot] = {}
        self._on_tick = on_tick

    @staticmethod
    def _job_id(model_id: int) -> str:
        return f"model-{model_id}"

    def start(self, model_id: int, runner: LiveRunner, interval_seconds: int) -> None:
        self._bots[model_id] = ManagedBot(runner, "live", interval_seconds)
        self.scheduler.add_job(
            self._job_id(model_id), lambda: self._tick(model_id), interval_seconds
        )

    def _tick(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if not bot or bot.status != "live":
            return
        if not bot.runner.broker.get_clock().is_open:
            return
        try:
            result = bot.runner.tick()
        except Exception:
            bot.status = "error"
            self.scheduler.pause_job(self._job_id(model_id))
            raise
        if bot.runner.risk.halted:
            bot.status = "paused"
            self.scheduler.pause_job(self._job_id(model_id))
        if self._on_tick:
            self._on_tick(model_id, result)

    def tick_now(self, model_id: int) -> None:
        self._tick(model_id)

    def pause(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if bot:
            bot.status = "paused"
            self.scheduler.pause_job(self._job_id(model_id))

    def resume(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if bot:
            bot.status = "live"
            bot.runner.risk.halted = False
            self.scheduler.resume_job(self._job_id(model_id))

    def stop(self, model_id: int) -> None:
        bot = self._bots.get(model_id)
        if not bot:
            return
        runner = bot.runner
        pos = runner.broker.get_position(runner.symbol)
        if pos and pos.qty > 0:
            bars = runner.data_source.get_latest_bars(runner.symbol, runner.resolution, 2)
            runner.broker.submit_order(
                runner.symbol, "sell", pos.qty, price=float(bars["close"].iloc[-1])
            )
        bot.status = "stopped"
        if self.scheduler.has_job(self._job_id(model_id)):
            self.scheduler.remove_job(self._job_id(model_id))

    def status(self, model_id: int) -> str | None:
        bot = self._bots.get(model_id)
        return bot.status if bot else None
```

- [ ] **Step 4: Implement the APScheduler wrapper**

`app/live/scheduler.py`:
```python
from __future__ import annotations

from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler


class ApschedulerJobScheduler:
    """Thin adapter satisfying the JobScheduler protocol."""

    def __init__(self) -> None:
        self._sched = BackgroundScheduler()
        self._sched.start()

    def add_job(self, job_id: str, func: Callable[[], None], seconds: int) -> None:
        self._sched.add_job(
            func,
            "interval",
            seconds=seconds,
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    def pause_job(self, job_id: str) -> None:
        self._sched.pause_job(job_id)

    def resume_job(self, job_id: str) -> None:
        self._sched.resume_job(job_id)

    def remove_job(self, job_id: str) -> None:
        try:
            self._sched.remove_job(job_id)
        except Exception:
            pass

    def has_job(self, job_id: str) -> bool:
        return self._sched.get_job(job_id) is not None

    def shutdown(self) -> None:
        self._sched.shutdown(wait=False)
```

- [ ] **Step 5: Add a smoke test for the wrapper**

Append to `tests/test_manager.py`:
```python
def test_apscheduler_wrapper_add_has_remove():
    from app.live.scheduler import ApschedulerJobScheduler

    s = ApschedulerJobScheduler()
    try:
        s.add_job("j1", lambda: None, seconds=3600)  # far future -> won't fire
        assert s.has_job("j1") is True
        s.remove_job("j1")
        assert s.has_job("j1") is False
    finally:
        s.shutdown()
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/test_manager.py -v`
Expected: PASS (5 passed).

- [ ] **Step 7: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/live/manager.py backend/app/live/scheduler.py backend/tests/test_manager.py
git commit -m "feat(live): add LiveManager lifecycle and APScheduler wrapper

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 6: Alpaca adapters (data + broker)

**Files:**
- Create: `backend/app/data/alpaca_source.py`
- Create: `backend/app/broker/alpaca_broker.py`
- Test: `backend/tests/test_alpaca_adapters.py`

Both wrap `alpaca-py` and accept an injected client so they're testable with no
network. `AlpacaBroker` with live credentials/endpoint is the Phase-3 flip — same
class, different keys.

- [ ] **Step 1: Write the failing test**

`tests/test_alpaca_adapters.py`:
```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_alpaca_adapters.py -v`
Expected: FAIL — `ModuleNotFoundError` for the Alpaca adapter modules.

- [ ] **Step 3: Implement the Alpaca data source**

`app/data/alpaca_source.py`:
```python
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from app.data.source import MarketDataSource


class AlpacaDataSource(MarketDataSource):
    def __init__(self, api_key: str, secret_key: str, client=None):
        if client is None:
            from alpaca.data.historical import StockHistoricalDataClient

            client = StockHistoricalDataClient(api_key, secret_key)
        self._client = client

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
        from alpaca.data.requests import StockBarsRequest

        req = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=self._timeframe(timeframe),
            start=start,
            end=end,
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
```

- [ ] **Step 4: Implement the Alpaca broker**

`app/broker/alpaca_broker.py`:
```python
from __future__ import annotations

from datetime import datetime, timezone

from app.broker.base import Account, Broker, Clock, Fill, Position


class AlpacaBroker(Broker):
    def __init__(self, api_key: str, secret_key: str, paper: bool = True, client=None):
        if client is None:
            from alpaca.trading.client import TradingClient

            client = TradingClient(api_key, secret_key, paper=paper)
        self._client = client

    def get_account(self) -> Account:
        a = self._client.get_account()
        return Account(cash=float(a.cash), equity=float(a.equity))

    def get_position(self, symbol: str) -> Position | None:
        try:
            p = self._client.get_open_position(symbol)
        except Exception:
            return None
        return Position(symbol=symbol, qty=float(p.qty), avg_price=float(p.avg_entry_price))

    def submit_order(
        self, symbol: str, side: str, qty: float, price: float | None = None
    ) -> Fill:
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        order = self._client.submit_order(
            MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
                time_in_force=TimeInForce.DAY,
            )
        )
        fill_price = float(getattr(order, "filled_avg_price", None) or price or 0.0)
        return Fill(symbol, side, qty, fill_price, datetime.now(timezone.utc))

    def get_clock(self) -> Clock:
        c = self._client.get_clock()
        return Clock(is_open=bool(c.is_open), timestamp=c.timestamp)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_alpaca_adapters.py -v`
Expected: PASS (2 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/data/alpaca_source.py backend/app/broker/alpaca_broker.py backend/tests/test_alpaca_adapters.py
git commit -m "feat(alpaca): add Alpaca data source and broker adapters (injectable client)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 7: Model service — create & train/backtest (DB-backed)

**Files:**
- Create: `backend/app/services/model_service.py`
- Test: `backend/tests/test_model_service_train.py`

`train_model` runs the Plan 1 walk-forward backtest, trains a final model on all
data for live use, saves the artifact (versioned), and persists the
`TrainingRun`, `BacktestResult`, and backtest equity curve. Failures mark the run
`failed` and leave the model `draft`.

- [ ] **Step 1: Write the failing test**

`tests/test_model_service_train.py`:
```python
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.data.fake_source import FakeDataSource
from app.db.models import Base, BacktestResult, EquityPoint, Model, TrainingRun
from app.services.model_service import create_model, train_model


def _session(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/t.db", future=True)
    Base.metadata.create_all(eng)
    return Session(eng)


def test_create_model_has_defaults(tmp_path):
    s = _session(tmp_path)
    m = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min")
    assert m.status == "draft"
    assert "enabled" in m.feature_config


def test_train_model_persists_results(tmp_path):
    s = _session(tmp_path)
    m = create_model(
        s,
        name="t",
        ticker="TSLA",
        bar_resolution="15Min",
        hyperparams={"n_estimators": 20, "n_jobs": 1},
    )
    run = train_model(
        s, m.id, FakeDataSource(seed=1), history=600, n_splits=4, base_dir=str(tmp_path)
    )
    assert run.status == "finished"
    assert "total_return" in run.metrics

    refreshed = s.get(Model, m.id)
    assert refreshed.status == "trained"
    assert refreshed.current_version == 1
    assert refreshed.model_path is not None
    assert s.query(BacktestResult).count() == 1
    assert s.query(EquityPoint).filter_by(source="backtest").count() > 0


def test_train_failure_marks_run_failed(tmp_path):
    s = _session(tmp_path)
    m = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min")
    with pytest.raises(ValueError):
        train_model(
            s, m.id, FakeDataSource(seed=1), history=20, n_splits=5, base_dir=str(tmp_path)
        )
    assert s.query(TrainingRun).first().status == "failed"
    assert s.get(Model, m.id).status == "draft"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_model_service_train.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.model_service'`.

- [ ] **Step 3: Implement the create/train service**

`app/services/model_service.py`:
```python
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.backtest.engine import walk_forward_backtest
from app.db.models import BacktestResult, EquityPoint, Model, TrainingRun
from app.features.pipeline import build_features
from app.features.registry import default_features
from app.ml.model_store import save_model
from app.ml.target import build_labels
from app.ml.train import train_xgb


def create_model(
    session: Session,
    *,
    name: str,
    ticker: str,
    bar_resolution: str,
    feature_config: dict | None = None,
    hyperparams: dict | None = None,
    risk_config: dict | None = None,
    threshold: float = 0.5,
) -> Model:
    model = Model(
        name=name,
        ticker=ticker,
        bar_resolution=bar_resolution,
        feature_config=feature_config or {"enabled": default_features()},
        hyperparams=hyperparams or {},
        risk_config=risk_config or {},
        threshold=threshold,
        status="draft",
    )
    session.add(model)
    session.commit()
    return model


def enabled_features(model: Model) -> list[str]:
    return model.feature_config.get("enabled") or default_features()


def _persist_backtest_curve(session, model_id, res, max_points: int = 500) -> None:
    session.query(EquityPoint).filter_by(model_id=model_id, source="backtest").delete()
    eq, bench = res.equity, res.benchmark_equity
    step = max(1, len(eq) // max_points)
    for i in range(0, len(eq), step):
        session.add(
            EquityPoint(
                model_id=model_id,
                source="backtest",
                timestamp=eq.index[i].to_pydatetime(),
                equity=float(eq.iloc[i]),
                benchmark_equity=float(bench.iloc[i]),
            )
        )


def train_model(
    session: Session,
    model_id: int,
    data_source,
    *,
    history: int = 2000,
    n_splits: int = 5,
    slippage_bps: float = 2.0,
    base_dir: str = "data/models",
) -> TrainingRun:
    model = session.get(Model, model_id)
    if model is None:
        raise ValueError(f"Model {model_id} not found")

    version = model.current_version + 1
    run = TrainingRun(model_id=model.id, version=version, status="running")
    session.add(run)
    session.commit()

    try:
        bars = data_source.get_latest_bars(model.ticker, model.bar_resolution, history)
        enabled = enabled_features(model)
        res = walk_forward_backtest(
            bars,
            enabled,
            hyperparams=model.hyperparams,
            threshold=model.threshold,
            n_splits=n_splits,
            slippage_bps=slippage_bps,
            resolution=model.bar_resolution,
        )
        # Final model trained on all available data, for live trading.
        trained = train_xgb(
            build_features(bars, enabled),
            build_labels(bars),
            model.hyperparams,
            model.threshold,
        )
        path = save_model(
            trained,
            model.id,
            version,
            config={
                "features": enabled,
                "feature_names": trained.feature_names,
                "ticker": model.ticker,
                "resolution": model.bar_resolution,
                "hyperparams": model.hyperparams,
                "threshold": model.threshold,
            },
            base_dir=base_dir,
        )

        run.status = "finished"
        run.finished_at = datetime.now(timezone.utc)
        run.metrics = res.metrics
        session.add(
            BacktestResult(
                model_id=model.id,
                training_run_id=run.id,
                period_start=res.equity.index[0].to_pydatetime(),
                period_end=res.equity.index[-1].to_pydatetime(),
                total_return=res.metrics["total_return"],
                benchmark_return=res.metrics["benchmark_return"],
                sharpe=res.metrics["sharpe"],
                max_drawdown=res.metrics["max_drawdown"],
                win_rate=res.metrics["win_rate"],
                num_trades=res.metrics["num_trades"],
                costs_config={"slippage_bps": slippage_bps},
            )
        )
        _persist_backtest_curve(session, model.id, res)

        model.current_version = version
        model.model_path = path
        model.status = "trained"
        session.commit()
    except Exception as exc:  # noqa: BLE001 - we record then re-raise
        run.status = "failed"
        run.finished_at = datetime.now(timezone.utc)
        run.error = str(exc)[:500]
        session.commit()
        raise
    return run
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_model_service_train.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/services/model_service.py backend/tests/test_model_service_train.py
git commit -m "feat(services): add model create + train/backtest orchestration

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 8: Model service — live start/stop + tick recording

**Files:**
- Modify: `backend/app/services/model_service.py`
- Test: `backend/tests/test_model_service_live.py`

`start_live` builds a `LiveRunner` from the saved model and registers it with the
`LiveManager`. `record_tick` is the app-level `on_tick` handler: it opens its own
session (it runs in the scheduler thread), persists an equity point + any trade,
pauses the model on a risk halt, and broadcasts the update.

- [ ] **Step 1: Write the failing test**

`tests/test_model_service_live.py`:
```python
from functools import partial

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.db.models import Base, EquityPoint, Model, Trade
from app.live.bot import TickResult
from app.live.manager import LiveManager
from app.services.model_service import (
    create_model,
    record_tick,
    start_live,
    stop_live,
    train_model,
)


class FakeScheduler:
    def __init__(self):
        self.jobs = {}
        self.paused = set()

    def add_job(self, j, f, s):
        self.jobs[j] = f

    def pause_job(self, j):
        self.paused.add(j)

    def resume_job(self, j):
        self.paused.discard(j)

    def remove_job(self, j):
        self.jobs.pop(j, None)

    def has_job(self, j):
        return j in self.jobs


def _engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/t.db", future=True)
    Base.metadata.create_all(eng)
    return eng


def test_record_tick_persists_trade_and_equity(tmp_path):
    eng = _engine(tmp_path)
    record_tick(lambda: Session(eng), None, None, 1, TickResult("buy", 5, 100.0, 10000.0, 1))
    with Session(eng) as s:
        assert s.query(Trade).count() == 1
        assert s.query(EquityPoint).filter_by(source="live").count() == 1


def test_record_tick_halt_pauses_model(tmp_path):
    eng = _engine(tmp_path)
    with Session(eng) as s:
        mid = create_model(s, name="t", ticker="TSLA", bar_resolution="15Min").id
    record_tick(
        lambda: Session(eng),
        None,
        None,
        mid,
        TickResult("halt", 0.0, 100.0, 100.0, 0, "max_daily_loss"),
    )
    with Session(eng) as s:
        assert s.get(Model, mid).status == "paused"


def test_start_and_stop_live(tmp_path):
    eng = _engine(tmp_path)
    s = Session(eng)
    m = create_model(
        s,
        name="t",
        ticker="TSLA",
        bar_resolution="15Min",
        hyperparams={"n_estimators": 20, "n_jobs": 1},
        risk_config={"max_position_pct": 0.5},
    )
    train_model(s, m.id, FakeDataSource(seed=1), history=600, n_splits=4, base_dir=str(tmp_path))

    mgr = LiveManager(
        FakeScheduler(), on_tick=partial(record_tick, lambda: Session(eng), None, None)
    )
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    start_live(s, m.id, manager=mgr, data_source=FakeDataSource(seed=1), broker=broker, base_dir=str(tmp_path))
    assert s.get(Model, m.id).status == "live"
    assert mgr.status(m.id) == "live"

    mgr.tick_now(m.id)
    with Session(eng) as s2:
        assert s2.query(EquityPoint).filter_by(source="live").count() >= 1

    stop_live(s, m.id, manager=mgr)
    assert s.get(Model, m.id).status == "stopped"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_model_service_live.py -v`
Expected: FAIL — `ImportError: cannot import name 'start_live' from 'app.services.model_service'`.

- [ ] **Step 3: Add imports to `app/services/model_service.py`**

Add these imports below the existing imports at the top of the file:
```python
from app.broker.base import Broker
from app.db.models import EquityPoint, LiveSession, Trade
from app.live.bot import LiveRunner, TickResult
from app.live.risk import RiskManager
from app.ml.model_store import load_model
from app.services.events import log_event
```
(`EquityPoint` is already imported in Task 7; keep a single import line for it —
the combined line is `from app.db.models import BacktestResult, EquityPoint, LiveSession, Model, Trade, TrainingRun`.)

- [ ] **Step 4: Append the live functions to `app/services/model_service.py`**

```python
def resolution_seconds(resolution: str) -> int:
    return int(resolution.replace("Min", "")) * 60


def start_live(
    session: Session,
    model_id: int,
    *,
    manager,
    data_source,
    broker: Broker,
    interval_seconds: int | None = None,
    base_dir: str = "data/models",
) -> LiveSession:
    model = session.get(Model, model_id)
    if model is None:
        raise ValueError(f"Model {model_id} not found")
    if model.status not in ("trained", "paused", "stopped"):
        raise ValueError("Model must be trained before going live")

    trained = load_model(model.id, model.current_version, base_dir=base_dir)
    account = broker.get_account()
    risk = RiskManager(model.risk_config or {}, starting_equity=account.equity)
    runner = LiveRunner(
        model=trained,
        symbol=model.ticker,
        resolution=model.bar_resolution,
        data_source=data_source,
        broker=broker,
        risk=risk,
        enabled_features=enabled_features(model),
    )
    sess = LiveSession(
        model_id=model.id,
        status="live",
        starting_cash=account.equity,
        trading_mode="paper",
    )
    session.add(sess)
    model.status = "live"
    session.commit()

    manager.start(
        model.id, runner, interval_seconds or resolution_seconds(model.bar_resolution)
    )
    log_event(
        session,
        type="bot_started",
        message=f"Live paper bot started for {model.name}",
        model_id=model.id,
    )
    return sess


def stop_live(session: Session, model_id: int, *, manager) -> None:
    manager.stop(model_id)
    model = session.get(Model, model_id)
    if model:
        model.status = "stopped"
    sess = (
        session.query(LiveSession)
        .filter_by(model_id=model_id, status="live")
        .order_by(LiveSession.id.desc())
        .first()
    )
    if sess:
        sess.status = "stopped"
        sess.stopped_at = datetime.now(timezone.utc)
    session.commit()
    log_event(
        session,
        type="bot_stopped",
        message="Live bot stopped (kill switch)",
        model_id=model_id,
    )


def record_tick(session_factory, broadcaster, loop, model_id: int, result: TickResult) -> None:
    """App-level on_tick handler. Runs in the scheduler thread, so it opens its
    own session."""
    s = session_factory()
    try:
        now = datetime.now(timezone.utc)
        s.add(EquityPoint(model_id=model_id, source="live", timestamp=now, equity=result.equity))
        if result.action in ("buy", "sell"):
            s.add(
                Trade(
                    model_id=model_id,
                    source="live",
                    timestamp=now,
                    side=result.action,
                    qty=result.qty,
                    price=result.price,
                )
            )
        if result.action == "halt":
            model = s.get(Model, model_id)
            if model:
                model.status = "paused"
            log_event(
                s,
                type="risk_halt",
                message=result.reason or "risk halt",
                level="warning",
                model_id=model_id,
            )
        s.commit()
        if broadcaster is not None and loop is not None:
            broadcaster.publish_threadsafe(
                {
                    "type": "tick",
                    "model_id": model_id,
                    "action": result.action,
                    "qty": result.qty,
                    "price": result.price,
                    "equity": result.equity,
                    "target_position": result.target_position,
                    "reason": result.reason,
                },
                loop,
            )
    finally:
        s.close()
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_model_service_live.py -v`
Expected: PASS (3 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/services/model_service.py backend/tests/test_model_service_live.py
git commit -m "feat(services): add live start/stop and per-tick recording

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 9: REST API — schemas, dependencies, routers, app wiring

**Files:**
- Create: `backend/app/api/schemas.py`
- Create: `backend/app/deps.py`
- Create: `backend/app/api/models_routes.py`
- Create: `backend/app/api/live_routes.py`
- Create: `backend/app/api/market_routes.py`
- Create: `backend/app/api/events_routes.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api.py`

Dependencies are provided as overridable callables so tests inject a temp DB,
fake data source/broker, and a fake-scheduler `LiveManager`. (Training runs
synchronously here — fine for the MVP and easy to background later.)

- [ ] **Step 1: Write the failing test**

`tests/test_api.py`:
```python
from functools import partial

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import deps
from app.broker.fake_broker import FakeBroker
from app.data.fake_source import FakeDataSource
from app.db.models import Base
from app.live.manager import LiveManager
from app.main import app
from app.services.model_service import record_tick


class FakeScheduler:
    def __init__(self):
        self.jobs = {}

    def add_job(self, j, f, s):
        self.jobs[j] = f

    def pause_job(self, j):
        pass

    def resume_job(self, j):
        pass

    def remove_job(self, j):
        self.jobs.pop(j, None)

    def has_job(self, j):
        return j in self.jobs


@pytest.fixture
def client(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/api.db", future=True)
    Base.metadata.create_all(eng)
    TestingSession = sessionmaker(bind=eng, expire_on_commit=False, future=True)

    def _get_session():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    ds = FakeDataSource(seed=1)
    broker = FakeBroker(cash=10000.0, slippage_bps=0.0)
    mgr = LiveManager(
        FakeScheduler(), on_tick=partial(record_tick, lambda: TestingSession(), None, None)
    )

    app.dependency_overrides[deps.get_session] = _get_session
    app.dependency_overrides[deps.get_data_source] = lambda: ds
    app.dependency_overrides[deps.get_broker] = lambda: broker
    app.dependency_overrides[deps.get_manager] = lambda: mgr
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_features_endpoint(client):
    r = client.get("/api/features")
    assert r.status_code == 200
    assert any(f["key"] == "rsi_14" for f in r.json())


def test_market_clock(client):
    assert client.get("/api/market/clock").json()["is_open"] in (True, False)


def test_full_model_flow(client):
    r = client.post(
        "/api/models",
        json={
            "name": "e2e",
            "ticker": "TSLA",
            "bar_resolution": "15Min",
            "hyperparams": {"n_estimators": 20, "n_jobs": 1},
            "risk_config": {"max_position_pct": 0.5},
        },
    )
    assert r.status_code == 200
    mid = r.json()["id"]

    assert client.get("/api/models").json()[0]["id"] == mid

    r = client.post(f"/api/models/{mid}/train")
    assert r.status_code == 200
    assert r.json()["status"] == "finished"

    assert client.get(f"/api/models/{mid}").json()["status"] == "trained"
    assert len(client.get(f"/api/models/{mid}/equity?source=backtest").json()) > 0

    assert client.post(f"/api/models/{mid}/live/start").status_code == 200
    assert client.get(f"/api/models/{mid}").json()["status"] == "live"
    assert client.post(f"/api/models/{mid}/live/pause").status_code == 200
    assert client.get(f"/api/models/{mid}").json()["status"] == "paused"
    assert client.post(f"/api/models/{mid}/live/stop").status_code == 200
    assert client.get(f"/api/models/{mid}").json()["status"] == "stopped"

    assert any(e["type"] == "bot_started" for e in client.get("/api/events").json())
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_api.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.deps'`.

- [ ] **Step 3: Create the schemas**

`app/api/schemas.py`:
```python
from __future__ import annotations

from pydantic import BaseModel


class CreateModelRequest(BaseModel):
    name: str
    ticker: str
    bar_resolution: str = "15Min"
    feature_config: dict | None = None
    hyperparams: dict | None = None
    risk_config: dict | None = None
    threshold: float = 0.5
```

- [ ] **Step 4: Create the dependency providers**

`app/deps.py`:
```python
from __future__ import annotations

from functools import lru_cache

from app.api.broadcaster import Broadcaster
from app.config import settings
from app.db.session import SessionLocal

broadcaster = Broadcaster()
_loop_holder: dict = {"loop": None}


def set_loop(loop) -> None:
    _loop_holder["loop"] = loop


def get_broadcaster() -> Broadcaster:
    return broadcaster


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@lru_cache
def get_data_source():
    if settings.data_source == "alpaca":
        from app.data.alpaca_source import AlpacaDataSource

        return AlpacaDataSource(settings.alpaca_api_key, settings.alpaca_secret_key)
    from app.data.fake_source import FakeDataSource

    return FakeDataSource(seed=1)


@lru_cache
def get_broker():
    if settings.data_source == "alpaca":
        from app.broker.alpaca_broker import AlpacaBroker

        return AlpacaBroker(
            settings.alpaca_api_key,
            settings.alpaca_secret_key,
            paper=settings.trading_mode == "paper",
        )
    from app.broker.fake_broker import FakeBroker

    return FakeBroker(cash=100000.0)


@lru_cache
def get_manager():
    from functools import partial

    from app.live.manager import LiveManager
    from app.live.scheduler import ApschedulerJobScheduler
    from app.services.model_service import record_tick

    def _on_tick(model_id, result):
        record_tick(SessionLocal, broadcaster, _loop_holder["loop"], model_id, result)

    return LiveManager(ApschedulerJobScheduler(), on_tick=_on_tick)
```

- [ ] **Step 5: Create the model routes**

`app/api/models_routes.py`:
```python
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import CreateModelRequest
from app.db.models import BacktestResult, EquityPoint, Model, Trade
from app.deps import get_data_source, get_session
from app.features.registry import feature_metadata
from app.services import model_service

router = APIRouter(prefix="/api", tags=["models"])


def _model_dict(m: Model) -> dict:
    return {
        "id": m.id,
        "name": m.name,
        "ticker": m.ticker,
        "bar_resolution": m.bar_resolution,
        "status": m.status,
        "current_version": m.current_version,
        "threshold": m.threshold,
    }


@router.get("/features")
def list_features():
    return feature_metadata()


@router.get("/models")
def list_models(s: Session = Depends(get_session)):
    return [_model_dict(m) for m in s.query(Model).order_by(Model.id.desc()).all()]


@router.post("/models")
def create_model_route(req: CreateModelRequest, s: Session = Depends(get_session)):
    m = model_service.create_model(
        s,
        name=req.name,
        ticker=req.ticker,
        bar_resolution=req.bar_resolution,
        feature_config=req.feature_config,
        hyperparams=req.hyperparams,
        risk_config=req.risk_config,
        threshold=req.threshold,
    )
    return _model_dict(m)


@router.get("/models/{model_id}")
def get_model(model_id: int, s: Session = Depends(get_session)):
    m = s.get(Model, model_id)
    if not m:
        raise HTTPException(404, "Model not found")
    bt = (
        s.query(BacktestResult)
        .filter_by(model_id=model_id)
        .order_by(BacktestResult.id.desc())
        .first()
    )
    d = _model_dict(m)
    d["backtest"] = (
        None
        if not bt
        else {
            "total_return": bt.total_return,
            "benchmark_return": bt.benchmark_return,
            "sharpe": bt.sharpe,
            "max_drawdown": bt.max_drawdown,
            "win_rate": bt.win_rate,
            "num_trades": bt.num_trades,
        }
    )
    return d


@router.post("/models/{model_id}/train")
def train_route(
    model_id: int, s: Session = Depends(get_session), ds=Depends(get_data_source)
):
    try:
        run = model_service.train_model(s, model_id, ds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"training_run_id": run.id, "status": run.status, "metrics": run.metrics}


@router.get("/models/{model_id}/equity")
def equity_route(
    model_id: int, source: str = "backtest", s: Session = Depends(get_session)
):
    pts = (
        s.query(EquityPoint)
        .filter_by(model_id=model_id, source=source)
        .order_by(EquityPoint.timestamp)
        .all()
    )
    return [
        {
            "timestamp": p.timestamp.isoformat(),
            "equity": p.equity,
            "benchmark_equity": p.benchmark_equity,
        }
        for p in pts
    ]


@router.get("/models/{model_id}/trades")
def trades_route(
    model_id: int, source: str = "live", s: Session = Depends(get_session)
):
    ts = (
        s.query(Trade)
        .filter_by(model_id=model_id, source=source)
        .order_by(Trade.timestamp)
        .all()
    )
    return [
        {
            "timestamp": t.timestamp.isoformat(),
            "side": t.side,
            "qty": t.qty,
            "price": t.price,
            "pnl": t.pnl,
        }
        for t in ts
    ]
```

- [ ] **Step 6: Create the live routes**

`app/api/live_routes.py`:
```python
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.models import Model
from app.deps import get_broker, get_data_source, get_manager, get_session
from app.services import model_service

router = APIRouter(prefix="/api", tags=["live"])


@router.post("/models/{model_id}/live/start")
def start_route(
    model_id: int,
    s: Session = Depends(get_session),
    ds=Depends(get_data_source),
    broker=Depends(get_broker),
    manager=Depends(get_manager),
):
    try:
        model_service.start_live(
            s, model_id, manager=manager, data_source=ds, broker=broker
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"status": "live"}


@router.post("/models/{model_id}/live/pause")
def pause_route(
    model_id: int, s: Session = Depends(get_session), manager=Depends(get_manager)
):
    manager.pause(model_id)
    m = s.get(Model, model_id)
    if m:
        m.status = "paused"
        s.commit()
    return {"status": "paused"}


@router.post("/models/{model_id}/live/resume")
def resume_route(
    model_id: int, s: Session = Depends(get_session), manager=Depends(get_manager)
):
    manager.resume(model_id)
    m = s.get(Model, model_id)
    if m:
        m.status = "live"
        s.commit()
    return {"status": "live"}


@router.post("/models/{model_id}/live/stop")
def stop_route(
    model_id: int, s: Session = Depends(get_session), manager=Depends(get_manager)
):
    model_service.stop_live(s, model_id, manager=manager)
    return {"status": "stopped"}
```

- [ ] **Step 7: Create the market + events routes**

`app/api/market_routes.py`:
```python
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import get_broker

router = APIRouter(prefix="/api", tags=["market"])


@router.get("/market/clock")
def clock(broker=Depends(get_broker)):
    c = broker.get_clock()
    ts = c.timestamp
    return {"is_open": c.is_open, "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else str(ts)}
```

`app/api/events_routes.py`:
```python
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.models import Event
from app.deps import get_session

router = APIRouter(prefix="/api", tags=["events"])


@router.get("/events")
def list_events(s: Session = Depends(get_session)):
    evs = s.query(Event).order_by(Event.id.desc()).limit(100).all()
    return [
        {
            "timestamp": e.timestamp.isoformat(),
            "level": e.level,
            "type": e.type,
            "message": e.message,
            "model_id": e.model_id,
        }
        for e in evs
    ]
```

- [ ] **Step 8: Wire the app in `app/main.py`** (replace the whole file)

```python
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import events_routes, live_routes, market_routes, models_routes
from app.db.session import init_db
from app.deps import set_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    set_loop(asyncio.get_event_loop())
    yield


app = FastAPI(title="Trading ML Studio", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(models_routes.router)
app.include_router(live_routes.router)
app.include_router(market_routes.router)
app.include_router(events_routes.router)
```

- [ ] **Step 9: Run the test to verify it passes**

Run: `python -m pytest tests/test_api.py -v`
Expected: PASS (3 passed). (The training call runs a real walk-forward backtest;
it may take a few seconds.)

- [ ] **Step 10: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/api backend/app/deps.py backend/app/main.py backend/tests/test_api.py
git commit -m "feat(api): add REST routes, dependency wiring, and app assembly

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 10: WebSocket live stream

**Files:**
- Create: `backend/app/api/ws.py`
- Modify: `backend/app/main.py` (include the ws router)
- Test: `backend/tests/test_ws.py`

The endpoint subscribes to the broadcaster *before* accepting (so no event is
missed between connect and subscribe), then forwards every published event.

- [ ] **Step 1: Write the failing test**

`tests/test_ws.py`:
```python
from fastapi.testclient import TestClient

from app import deps
from app.main import app


def test_websocket_delivers_broadcast_event():
    with TestClient(app) as c:
        with c.websocket_connect("/ws") as ws:
            loop = deps._loop_holder["loop"]
            assert loop is not None
            deps.broadcaster.publish_threadsafe({"type": "hello", "n": 1}, loop)
            assert ws.receive_json() == {"type": "hello", "n": 1}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_ws.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.ws'` (or 404 on `/ws`).

- [ ] **Step 3: Create the WebSocket endpoint**

`app/api/ws.py`:
```python
from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.deps import get_broadcaster

router = APIRouter()


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    b = get_broadcaster()
    q = await b.subscribe()
    await websocket.accept()
    try:
        while True:
            event = await q.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        b.unsubscribe(q)
```

- [ ] **Step 4: Include the ws router in `app/main.py`**

Add the import alongside the other route imports:
```python
from app.api import events_routes, live_routes, market_routes, models_routes, ws
```
And add this line after the other `include_router` calls:
```python
app.include_router(ws.router)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m pytest tests/test_ws.py -v`
Expected: PASS (1 passed).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/app/api/ws.py backend/app/main.py backend/tests/test_ws.py
git commit -m "feat(api): add WebSocket live-update stream

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 11: Housekeeping — run instructions + full green suite

**Files:**
- Modify: `backend/README.md`

- [ ] **Step 1: Append run + API instructions to `backend/README.md`**

````markdown

## Run the API server
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```
- Health: http://localhost:8000/health
- Interactive docs: http://localhost:8000/docs
- WebSocket live stream: ws://localhost:8000/ws

Defaults to offline **fake** data + a **paper** FakeBroker (no account needed).
To use Alpaca, copy `.env.example` to `.env`, set `DATA_SOURCE=alpaca` and your
`ALPACA_API_KEY` / `ALPACA_SECRET_KEY`, then restart.
````

- [ ] **Step 2: Run the FULL test suite — everything must be green**

Run: `python -m pytest -v`
Expected: PASS — all Plan 1 tests plus `test_fake_broker`, `test_risk`,
`test_bot`, `test_broadcaster`, `test_events`, `test_manager`,
`test_alpaca_adapters`, `test_model_service_train`, `test_model_service_live`,
`test_api`, `test_ws`.

- [ ] **Step 3: Manual smoke test (optional but recommended)**

Run the server (`uvicorn app.main:app --port 8000`), open http://localhost:8000/docs,
then via the docs UI: `POST /api/models` (name "Smoke", ticker "TSLA",
`hyperparams {"n_estimators":20}`) → `POST /api/models/{id}/train` → confirm
`GET /api/models/{id}` shows `status: "trained"` and a backtest block → `POST
/api/models/{id}/live/start` → `GET /api/models/{id}` shows `status: "live"` →
`POST /api/models/{id}/live/stop`.

- [ ] **Step 4: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add backend/README.md
git commit -m "docs(backend): add API run instructions for Plan 2

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Definition of Done (Plan 2)

- `python -m pytest -v` fully green from `backend/`.
- `uvicorn app.main:app` serves REST + `/ws`; the manual smoke test completes the
  create → train → go-live → stop flow against fake data/broker with no network.
- Trade execution is fully behind the `Broker` seam; switching to Alpaca live is a
  config change (`DATA_SOURCE=alpaca`, `TRADING_MODE=live`) — no logic changes.

## What's Next (Plan 3 — Frontend)

Plan 3 builds the React + Vite + TypeScript UI against this API: the 5-step
create-model wizard (`GET /api/features` drives the feature step), the
dashboard/leaderboard (`GET /api/models` + backtest vs live columns + overfit
flag), and the model detail / live monitor (equity chart from `GET
/api/models/{id}/equity`, trades feed, risk gauge, Pause/Kill controls, and the
`/ws` live stream).

