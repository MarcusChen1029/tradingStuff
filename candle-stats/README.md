# Candle stats

How often is the next candle green, given what the candles look like now? Ten markets
(BTC, gold, copper, oil, natural gas, US500, JP225, NVDA, TSLA, TLT), four timeframes
(15m, 1h, 4h, 1d) and six periods (1 year down to 1 week), plus a live view of the
current candles.

**Open it:** double-click `start.bat`. It opens the page and starts `update.py` in a
minimised window. Close that window to stop updating. The first run downloads the history
and takes a few minutes; after that it only catches up.

| What | How often |
|---|---|
| Prices and the live odds | pushed by OKX, redrawn up to four times a second |
| Statistics | about 10 seconds after every 15-minute candle closes |
| Luck checks and the model | once a day (08:00 Taipei), about 100 seconds |

`web/index.html` alone also works: live prices, with the statistics of the last update.
Everything uses public endpoints: no key, no orders.

## Files

| File | Job |
|---|---|
| `markets.json` | The ten markets, their OKX and Yahoo symbols, and trading hours |
| `web/guide.html` | User guide with screenshots (Chinese), linked from the page |
| `start.bat`, `update.py` | Open the page and keep the statistics current |
| `fetch.py` | 15m and 5m candles from OKX, 1h candles from Yahoo (about 2 years) |
| `stats.py` | Candles, shapes, patterns, streaks, timeframe combinations |
| `record.py` | Writes every next-candle prediction to `data/predictions.db` before the candle closes and scores it afterwards |
| `analyze.py` | Tables, luck checks, the live model, `web/stats.js`. Running it alone redoes everything |
| `web/core.js` | The same candle code for the browser; `test_core.py` checks it matches `stats.py` |
| `web/app.js` | The page |

Tests: `python -m pytest` (the comparison with `core.js` needs node and `data/`).

## Trading sessions

Asia is Tokyo's open to Hong Kong's close (00:00-08:00 UTC), Europe is London 8:00-16:30,
New York is 9:30-16:00, with daylight saving but without exchange holidays. A 15m or 1h
candle belongs to the session at its middle. 4h and daily candles span several sessions and
are not split.

As of 2026-12-16, for BTC 15m and 1h the model beats chance in New York hours, in the
weekday hours when all three are closed, and at weekends. It does not in Asia, Europe or
the Europe/New York overlap, so the live table shows the market's plain rate there, in grey.

## Prediction record

About a minute after a candle opens, `record.py` stores what the page shows for it (period:
all data), for every market and timeframe, with the session. The row never changes; only the
closing colour is added later. Nothing is recorded while the updater is off, and gaps are not
filled in afterwards. The 準確率 tab compares the share of right guesses with what the odds
promised, per session. `data/` is not in git, so `data/predictions.db` is the only copy.

## What to know before trusting a number

- Every condition uses only candles that were finished when the next one opened.
- Conditions are found on the newer half of the data and confirmed on the older half,
  with a false discovery rate of 10%.
- The "next candle" model is trained on older data and scored on the newest part. Where it
  does not beat chance by three standard errors, the page says so and shows the plain rate.
  As of 2026-12-16 only BTC 15m, 1h and 4h pass. The check is repeated every day.
- The chance that the *current* candle closes green mostly reflects the move already made.
  It depends on the session: the same lead is turned around more often in the overlap.
  For 15m it is measured on 90 days of 5m candles; on held-out weeks it was within about
  6 points.
- Market holidays are listed in `web/core.js` through 2027. Half days are not.
- Returns exclude fees, slippage and funding. An OKX taker round trip is about 10 bp.
