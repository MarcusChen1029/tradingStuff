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
