# Trading ML Studio — Design Spec

**Date:** 2026-06-03
**Status:** Approved (Phase 1 scope)

## Overview

A local-first web application where the user creates machine-learning models,
trains them on TSLA and S&P 500 (SPY) intraday data, backtests them honestly,
and runs them as automated **paper-trading** bots that are monitored in real
time. The architecture is built so that enabling real **live trading** later is
a configuration change, not a rewrite.

**Goal (Phase 1):** A complete, working vertical slice — create a model → train
it → backtest it honestly → run it as a live paper-trading bot → monitor and
control it from a dashboard.

## Users & Context

- **Single user**, semi-technical (can read code and tweak config, learning ML
  as they go). The UI guides with smart defaults but exposes real knobs.
- Runs **locally** (`localhost`) to start; must stay container-friendly so it
  can be deployed later.
- The user wants an automated bot they watch perform over time, starting on
  paper, with a clear path to live trading.

## Design Principles

1. **Honesty over hype.** Backtest results and real forward (paper) results are
   always shown separately, every model is benchmarked against buy-and-hold, and
   the system warns when a backtest wildly outperforms live results (overfitting
   signal). No look-ahead bias, ever.
2. **Safety first.** Hard risk limits (position cap, max daily loss, optional
   stop-loss) and an always-available kill switch. These exist now because they
   are prerequisites for safe live trading later.
3. **Paper → live is one seam.** All order execution flows through a single
   `Broker` interface. Alpaca paper today; Alpaca live later by swapping
   credentials/endpoint. No trading logic changes.
4. **Testable offline.** A "fake" data source and broker let the entire system
   run and be tested without network access or an Alpaca account.
5. **Reproducibility.** Every trained model is stored with its exact
   configuration and metrics so any result can be reproduced and audited.

## Scope

### In scope (Phase 1)

- Tickers: **TSLA** and **SPY** only.
- Intraday bars at a **configurable resolution** (5, 15, 30, or 60 minutes).
- Prediction target: **next-bar direction (up/down)**.
- Position mode: **long/flat** (hold the stock on "up", hold cash on "down").
- Model type: **XGBoost** only.
- Feature library (starter set, see Feature Engine).
- Honest **walk-forward backtest** with fees + slippage and a buy-and-hold
  benchmark.
- **Live paper-trading bot** with a market-hours scheduler.
- **Risk Manager** (position cap, max daily loss, optional stop-loss, max trades
  per day) and **kill switch**.
- **Dashboard**: model leaderboard + per-model live monitor with a real-time
  equity curve.
- Model **versioning** and an **event log**.
- **Alpaca** integration (paper) + **fake** offline mode.

### Out of scope (later phases, not built now)

- **Phase 2:** RandomForest, LSTM, MLP model types; auto-tuning; feature-
  importance explainability; alerts/notifications; periodic auto-retraining;
  export.
- **Phase 3:** Real live trading (the Alpaca flip) with extra confirmations;
  cloud deployment; authentication/multi-user; secrets management; premium data
  feed.

These are deliberately excluded from Phase 1. The broker seam and risk controls
are built now so Phase 3 is a flip, not a rebuild.

## Architecture

Four layers (see `architecture.html` mockup):

1. **Frontend (React + Vite + TypeScript):** create-model wizard, dashboard/
   leaderboard, live monitor. Talks to the backend over REST (actions) and a
   WebSocket (live updates).
2. **Backend (Python + FastAPI):** Data Service, Feature Engine, Training
   Service, Backtest Engine, Live Trading Bot, Risk Manager, Execution/Broker
   Adapter.
3. **Local storage:** SQLite (models, runs, trades, equity, events) + trained
   model files on disk (each with its config).
4. **External — Alpaca:** market data API (historical + real-time-ish intraday
   bars) and paper trading API (simulated orders/fills; → live later).

**Live loop:** scheduler wakes during market hours → Data Service pulls latest
bars → Feature Engine builds inputs → model predicts up/down → Risk Manager
checks limits → Execution places paper order to reach the target position →
trade + equity stream to the Live Monitor over WebSocket.

## Components

### Data Service (`backend/app/data/`)

- `MarketDataSource` interface: `get_bars(symbol, timeframe, start, end)` →
  pandas DataFrame of OHLCV; `get_latest_bars(symbol, timeframe, lookback)`.
- `AlpacaDataSource`: implements the interface via `alpaca-py`.
- `FakeDataSource`: replays bars from a bundled CSV / synthetic generator for
  offline dev and tests.
- `cache.py`: on-disk cache of fetched bars to respect Alpaca rate limits and
  speed up repeated training.
- Selected by config: `DATA_SOURCE=alpaca|fake`.

### Feature Engine (`backend/app/features/`)

- `indicators.py`: pure functions, each `(df) -> Series/DataFrame`, unit-tested
  in isolation. Starter set:
  - **Momentum:** RSI(14), MACD(12,26,9), Stochastic, Rate-of-Change
  - **Trend:** SMA(20), SMA(50), EMA(12), EMA(26)
  - **Volatility:** rolling return std(20), Bollinger %B/bandwidth(20,2),
    ATR(14)
  - **Volume:** volume % change, OBV, VWAP distance
  - **Price action:** lagged returns (1,2,3 bars), gap from prior close, candle
    range `(high-low)/close`
  - **Time (intraday):** minute-of-day, time-since-open, day-of-week
- `registry.py`: metadata describing each feature (key, label, group, params,
  default-on) — drives the wizard's feature step and the `GET /api/features`
  endpoint.
- `pipeline.py`: `build_features(bars, feature_config) -> DataFrame`. Assembles
  only the enabled features. Guarantees each row uses only data up to and
  including that bar (no look-ahead).

### ML / Training (`backend/app/ml/`)

- `target.py`: `build_labels(bars)` → label is `1` if next bar's close >
  current close, else `0`. Strictly uses bar `t+1` for the label of row `t`.
- `train.py`: trains an XGBoost classifier; outputs predicted probability of
  "up". Supports a confidence threshold (default 0.5) for the long/flat
  decision.
- `model_store.py`: saves the trained model (`joblib`) plus a JSON sidecar with
  the full config (features, hyperparams, ticker, resolution, training window,
  metrics) under `data/models/<model_id>/v<version>/`. Loads by id+version.
  Reproducible.

### Backtest Engine (`backend/app/backtest/`)

- `engine.py`: **walk-forward** backtest. Data is split into sequential folds;
  the model trains on a window and predicts on the next (out-of-sample) window,
  rolling forward. Concatenated out-of-sample predictions form the backtest
  equity curve. No fold ever sees future data.
- **Execution model:** the signal computed at the close of bar `t` sets the
  position held during bar `t+1`; the strategy realizes bar `t+1`'s return. This
  prevents look-ahead.
- **Costs:** configurable slippage in basis points (default 2 bps) applied on
  every position change; commission set to $0 (Alpaca stocks) but configurable.
- `metrics.py`: total return, annualized return, annualized Sharpe ratio, max
  drawdown, win rate, number of trades, market exposure, and the **buy-and-hold
  benchmark** over the identical period.

### Live Trading Bot (`backend/app/live/`)

- `bot.py`: the decision logic, written to be pure and unit-testable —
  `decide_and_execute(model, data_source, broker, risk)`:
  1. fetch latest bars (enough lookback for the longest feature window),
  2. build features for the latest **completed** bar,
  3. predict probability of "up",
  4. compute target position (long if `prob > threshold`, else flat),
  5. ask Risk Manager to validate/clamp,
  6. submit order(s) through the Broker to reach the target position,
  7. record trade + equity point, emit a WebSocket event.
- `scheduler.py`: APScheduler job firing every bar interval **only when the
  market is open** (checked via the broker's clock). Handles startup, pause,
  resume, stop.
- `risk.py`: `RiskManager` enforcing: max position size (% of equity), max daily
  loss (stops trading + flattens for the day when hit), optional stop-loss per
  position, optional max trades per day. Pure, unit-tested against scenarios.

### Execution / Broker Adapter (`backend/app/broker/`)

- `base.py`: `Broker` interface — `get_account()`, `get_position(symbol)`,
  `submit_order(symbol, side, qty)`, `get_clock()` (is_open, next_open,
  next_close).
- `alpaca_broker.py`: Alpaca paper implementation via `alpaca-py`. Live mode is
  the same class with live credentials/endpoint (Phase 3 flip; gated by
  `TRADING_MODE=paper|live`, defaulting to `paper`).
- `fake_broker.py`: in-memory simulator — fills at the current bar price plus
  modeled slippage, tracks cash and positions. Used for offline dev and tests.

### Persistence (`backend/app/db/`)

SQLite via SQLAlchemy. Tables:

- `models`: id, name, ticker, bar_resolution, target, position_mode,
  feature_config (JSON), model_type, hyperparams (JSON), risk_config (JSON),
  threshold, status, current_version, model_path, created_at, updated_at.
- `training_runs`: id, model_id, version, started_at, finished_at, status,
  train_window, walkforward_config (JSON), metrics (JSON), error.
- `backtest_results`: id, model_id, training_run_id, period_start, period_end,
  total_return, benchmark_return, sharpe, max_drawdown, win_rate, num_trades,
  costs_config (JSON), created_at.
- `live_sessions`: id, model_id, started_at, stopped_at, status, starting_cash,
  trading_mode.
- `trades`: id, model_id, live_session_id (nullable), source (`backtest`|
  `live`), timestamp, side (`buy`|`sell`), qty, price, pnl.
- `equity_points`: id, model_id, live_session_id (nullable), source, timestamp,
  equity, benchmark_equity.
- `events`: id, model_id (nullable), timestamp, level (`info`|`warning`|
  `error`), type, message.

### Model lifecycle (status field)

`draft` (created, not trained) → `trained` (has a trained model + backtest) →
`live` (paper bot running) ↔ `paused` → `stopped` (kill switch; position
flattened). `error` if the bot halts on repeated failures. Going live requires
status `trained`.

### API (`backend/app/api/`)

REST:
- `GET /api/models`, `POST /api/models`, `GET/PATCH/DELETE /api/models/{id}`
- `POST /api/models/{id}/train` — kick off training + walk-forward backtest
- `GET /api/models/{id}/training-runs`, `GET /api/models/{id}/backtest`
- `POST /api/models/{id}/live/start|pause|resume|stop`
- `GET /api/models/{id}/trades?source=`, `GET /api/models/{id}/equity?source=`
- `GET /api/events`
- `GET /api/features` — feature registry for the wizard
- `GET /api/market/clock` — proxied broker clock

WebSocket:
- `/ws` — server pushes `{type: trade|equity|status|event, ...}` for live
  updates to the dashboard.

### Frontend (`frontend/src/`)

- `CreateModelWizard` — 5 steps (Basics → Features → Model → Strategy & Risk →
  Review & Train) with smart defaults and a plain-English "this model…" summary
  banner that updates live (see `wizard.html`).
- `ModelsPage` — dashboard: summary cards + leaderboard table with separate
  **Backtest** and **Live (paper)** columns, Sharpe, max drawdown, win %,
  overfit warning, and per-row actions (see `dashboard.html`).
- `ModelDetailPage` — backtest report + **live monitor**: equity curve vs
  buy-and-hold, today's P&L, daily-loss-limit gauge, recent trades feed,
  Pause/Kill controls.
- Reusable: `EquityChart` (Recharts), `LeaderboardTable`, `LiveMonitor`,
  `RiskGauge`, `TradesFeed`. Live data via a `useLiveUpdates` WebSocket hook.

## Key User Flows

1. **Create & train:** wizard → `POST /api/models` (draft) →
   `POST /api/models/{id}/train` → training + walk-forward backtest run →
   results appear (status `trained`).
2. **Go live (paper):** from a `trained` model → `POST .../live/start` → bot
   scheduled; status `live`; live monitor streams updates.
3. **Monitor:** dashboard leaderboard + live monitor update over WebSocket.
4. **Control:** Pause/Resume; **Kill switch** flattens the position and sets
   `stopped`. Works even if the data feed is down.

## Error Handling

- Alpaca/API failures: retry with exponential backoff. Repeated failure
  **pauses the bot and logs an `error` event** rather than crashing.
- Market closed / data gap: scheduler checks the clock and skips when closed.
- Training failures (e.g., insufficient data): caught, surfaced as a failed
  `training_run` with a message; the model stays `draft`.
- Insufficient history for the chosen window/resolution: validated before
  training with a clear message.
- Kill switch: always available; attempts to flatten via the broker and records
  the outcome even on partial failure.

## Testing Strategy

- **Backend (pytest):**
  - Pure unit tests for every indicator (`indicators.py`) against known values.
  - Feature pipeline: assert no look-ahead (a row's features are unchanged when
    future rows are appended).
  - Backtest engine: deterministic synthetic series with a known optimal
    signal; assert metrics and that walk-forward never leaks future data.
  - Risk Manager: scenario tests (position cap clamps size, daily-loss stop
    triggers, stop-loss fires, max-trades blocks).
  - Broker: `FakeBroker` fill/slippage math; order-to-target-position logic.
  - API: FastAPI `TestClient` with a temp SQLite DB; full create→train→start→
    stop flow using `FakeDataSource` + `FakeBroker`.
  - Time-dependent logic tested with `freezegun`.
- **Frontend (Vitest + React Testing Library):** wizard step validation and
  summary banner, leaderboard rendering (incl. overfit flag), live-monitor
  updates from mocked WebSocket messages.
- **All tests run offline** via fake data/broker — no network, no Alpaca
  account required.

## Tech Stack & Dependencies

- **Backend:** Python 3.11, FastAPI, Uvicorn, Pydantic, SQLAlchemy, `alpaca-py`,
  XGBoost, scikit-learn, pandas, numpy, APScheduler, python-dotenv. Tests:
  pytest, httpx, freezegun.
- **Frontend:** React, Vite, TypeScript, Recharts, TanStack Query, native
  WebSocket. Tests: Vitest, @testing-library/react.
- **Storage:** SQLite (file under `data/`), model artifacts on disk.

## Configuration & Secrets

- `.env` (gitignored) with `.env.example` committed:
  `DATA_SOURCE=fake|alpaca`, `TRADING_MODE=paper|live` (default `paper`),
  `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, `ALPACA_PAPER_ENDPOINT`.
- Defaults to **fake** data + **paper** mode so the app runs with zero setup.

## Project Structure

```
trading stuff/
  backend/
    app/
      main.py            # FastAPI app, route wiring, WebSocket
      config.py          # settings/env
      db/                # models.py (ORM), session.py
      features/          # indicators.py, pipeline.py, registry.py
      ml/                # target.py, train.py, model_store.py
      backtest/          # engine.py, metrics.py
      data/              # source.py, alpaca_source.py, fake_source.py, cache.py
      broker/            # base.py, alpaca_broker.py, fake_broker.py
      live/              # bot.py, scheduler.py, risk.py
      api/               # models_routes.py, live_routes.py, market_routes.py,
                         # events_routes.py, ws.py
      services/          # model_service.py (orchestration)
    tests/
    requirements.txt
    pyproject.toml
  frontend/
    src/
      api/client.ts
      ws/useLiveUpdates.ts
      pages/             # ModelsPage, CreateModelWizard, ModelDetailPage
      components/        # wizard/*, charts/EquityChart, LeaderboardTable,
                         # LiveMonitor, RiskGauge, TradesFeed
    package.json, vite.config.ts
  data/                  # gitignored: sqlite db, model files, bar cache
  docs/superpowers/specs/
  .env.example, .gitignore, README.md
```

## Assumptions

- Alpaca free tier (IEX intraday data + paper trading) is sufficient for an MVP;
  data quality/latency limits are acceptable for paper trading.
- The user will create a free Alpaca account and provide API keys to use real
  data; until then, `fake` mode works end-to-end.
- Daily-bar history available via Alpaca/IEX intraday is sufficient to train a
  basic XGBoost model at the chosen resolution; the app validates and warns when
  history is too short.

## Disclaimers

This is an educational/experimental tool. Markets are hard to predict; most
ML trading models that look good on historical data fail on new data. Phase 1
is **paper trading only** (no real money). Any future live trading is entirely
at the user's own risk.
```
