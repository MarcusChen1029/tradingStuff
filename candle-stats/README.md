# Candle stats

How often is the next candle green, given what the candles look like now? Ten markets
(BTC, gold, copper, oil, natural gas, US500, JP225, NVDA, TSLA, TLT), four timeframes
(15m, 1h, 4h, 1d) and six periods (1 year down to 1 week), plus a live view of the
current candles.

**Open it:** double-click `web/index.html`. Live prices come straight from OKX's public
API in the browser; no key, no server, no orders.

## Refresh the statistics

```
python fetch.py      # only downloads what is missing
python analyze.py    # writes web/stats.js, about a minute
```

## Files

| File | Job |
|---|---|
| `markets.json` | The ten markets, their OKX and Yahoo symbols, and trading hours |
| `fetch.py` | 15m candles from OKX (since listing), 1h candles from Yahoo (about 2 years) |
| `stats.py` | Candles, shapes, patterns, streaks, timeframe combinations |
| `analyze.py` | Tables, luck checks, the live model, `web/stats.js` |
| `web/core.js` | The same candle code for the browser; `test_core.py` checks it matches `stats.py` |
| `web/app.js` | The page |

Tests: `python -m pytest` (the comparison with `core.js` needs node and `data/`).

## What to know before trusting a number

- Every condition uses only candles that were finished when the next one opened.
- Conditions are found on the newer half of the data and confirmed on the older half,
  with a false discovery rate of 10%.
- The "next candle" model is trained on older data and scored on the newest part. Where it
  does not beat chance by two standard errors, the page says so and shows the plain rate.
  As of 2026-12-15 only BTC 15m, 1h and 4h pass.
- The chance that the *current* candle closes green mostly reflects the move already made.
  15m borrows the 1h table; on BTC and gold 5m candles it was within about 8 points.
- Market holidays are listed in `web/core.js` through 2027. Half days are not.
- Returns exclude fees, slippage and funding. An OKX taker round trip is about 10 bp.
