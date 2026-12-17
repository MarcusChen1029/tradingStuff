# Candle stats

How often is the next candle green, given what the candles look like now? Ten markets
(BTC, gold, copper, oil, natural gas, US500, JP225, NVDA, TSLA, TLT), four timeframes
(15m, 1h, 4h, 1d) and seven periods (all history, then 1 year down to 1 week), plus a live view of the
current candles, a check of how far the odds can be trusted, and backtests of simple
ways to trade them.

**Open it:** double-click `start.bat`. It opens the page and starts `update.py` in a
minimised window. Close that window to stop updating. The first run downloads the history
and takes a few minutes; after that it only catches up.

**After an update of the code:** close the minimised window and double-click `start.bat`
again. Until then the old updater keeps running and writes the old statistics. The first
start after an update redoes the daily check, so the statistics take a few minutes.

**Without the laptop:** GitHub runs the same update every 15 minutes, keeps its own
prediction record in the branch `cloud-data` and puts the page at
<https://marcuschen1029.github.io/tradingStuff/>. That address is public: anyone who has it
can open the page. `CLOUD.md` says how it runs, what it costs and how to stop it.

| What | How often |
|---|---|
| Prices and the live odds | pushed by OKX, redrawn up to four times a second |
| Statistics | about 10 seconds after every 15-minute candle closes |
| Luck checks, the model and its validation, the strategy backtests | once a day (08:00 Taipei), a few minutes |

`web/index.html` alone also works: live prices, with the statistics of the last update.
Everything uses public endpoints: no key, no orders.

## The page

Five numbered tabs, in reading order: 1 即時 (live odds), 2 驗證 (validation and the prediction
record), 3 策略 (backtests), 4 統計 (streaks, shapes, timeframe combinations, sessions, the
forming candle) and 5 資料 (updates, the words the page uses, markets). `web/guide.html` is
the user guide for outsiders: what the page is and is not, each tab with a marked picture,
the three numbers of a cell, the two marks, the public copy, `start.bat`, and a table of the
page's messages with what to do.

Each live cell shows three numbers: the prediction made when the current candle opened
(fixed for the whole candle; this is what the record logs), the chance that the current
candle closes green, and a provisional chance for the next candle that moves until the
current one closes.

## Files

| File | Job |
|---|---|
| `markets.json` | The ten markets, their OKX and Yahoo symbols, and trading hours |
| `start.bat`, `update.py` | Open the page and keep the statistics current; one line per cycle in `data/update.log`. `update.py --once [--wait-max SECONDS]` runs a single cycle and exits |
| `fetch.py` | 15m and 5m candles from OKX, 1h candles from Yahoo (two to nearly three years) |
| `stats.py` | Candles, shapes, patterns, streaks, timeframe combinations |
| `analyze.py` | Tables, luck checks, the model and its validation, `web/stats.js`. Running it alone redoes everything |
| `strategy.py` | Backtests of simple trades along the model's walk-forward predictions (`D.strategy`) |
| `record.py` | Writes every prediction to `data/predictions.db` about a minute after its candle opens and scores it after the close. `record.py export DIR` and `record.py import DIR` turn the record into one file a day (`YYYY/MM/DD.csv`) and back |
| `CLOUD.md`, `../.github/workflows/candle-cloud.yml`, `requirements-cloud.txt` | The same update on GitHub every 15 minutes: one `update.py --once` cycle, the record kept as day files in the branch `cloud-data`, the page on GitHub Pages |
| `test_*.py` | Tests: `test_core`, `test_stats`, `test_analyze`, `test_record`, `test_strategy`, `test_fixes` (downloads, the log, forming tables, holidays), `test_cloud` (the single timed cycle, the day files, the cloud mark) |
| `FIELDS.md` | Every field of `web/stats.js` and `web/record.js` |
| `web/index.html` | The page. Scripts load in this order: `stats`, `bars`, `record`, `core`, `chance`, `ui`, `live`, `views`, `check`, `strat`, `app` (`.js`); `check.css` and `strat.css` style the 驗證 and 策略 additions |
| `web/core.js` | The same candle code for the browser; `test_core.py` checks it matches `stats.py` |
| `web/guide.html`, `web/guide/` | User guide with pictures (Chinese), linked from the page |
| `tools/guide_shots.js` | Makes the guide's pictures |

`web/stats.js`, `bars.js`, `record.js`, `version.js` and `data/` are generated and not in git,
so `data/predictions.db` is the only copy of the laptop's prediction record. The record GitHub
keeps is a separate one (branch `cloud-data`); neither is copied into the other.

Tests: `python -m pytest` in `candle-stats` (the comparison with `core.js` needs node and
`data/`). On 2026-12-17 all 117 pass in about a minute.

Page checks: `tools/page_checks.js` loads `web/index.html` in headless Chrome, one fresh load per
check, and checks the page's layout, wording, keyboard and phone behaviour, also with older or
missing data files (copies in `%TEMP%\candle-page-checks`; it never writes into `web/`). It needs
the four generated data files in `web/` (or `--data` pointing at a folder that has them) and the
same playwright-core as the guide pictures (see below); no server is needed:

    set NODE_PATH=%TEMP%\pw\node_modules
    node tools\page_checks.js --web web

It prints one PASS or FAIL line per check and ends with `TOTAL pass=N fail=N` (67 checks, a few
minutes; exit code 1 when one fails). `--only M07,G` runs some of them.

## Trading sessions

Asia is Tokyo's open to Hong Kong's close (00:00-08:00 UTC), Europe is London 8:00-16:30,
New York is 9:30-16:00, with daylight saving but without exchange holidays. A 15m or 1h
candle belongs to the session at its middle. 4h and daily candles span several sessions and
are not split.

## The model and how it is checked

A ridge logistic model per group (BTC alone; the other nine pooled) and timeframe. Its inputs
are the last candles' colours, shapes and sizes, the session of the next candle and the
higher or lower timeframe; for 15m and 1h also numeric inputs of size and range.

It is checked month by month: refit every 30 days on everything before, scored only on the
next 30 days it has not seen (after a 180-day warm-up). A model counts as useful when its
ranking (AUC) and its probabilities (log-loss against the plain green rate) both beat chance
by more than three standard errors; a session passes when the model is useful and the session
itself is three standard errors better. As of 2026-12-16 only BTC 15m and BTC 1h pass
(both in Asia, Europe, New York, the closed weekday hours and at weekends; neither in
the Asia-Europe or Europe-US overlaps). BTC 4h and 1d and
all other markets do not, so the page shows their plain rate in grey. The live weights are
refit once a day; the 驗證 tab shows each session's record and the newest 90 days next to the
long run.

## Strategy report

`strategy.py` replays simple trades along BTC's walk-forward predictions with OKX fees
(maker 2, taker 5 bps a side): market in and out along every mark, a limit at the open,
holding 2 to 8 candles, limit orders for trades made anyway, and direction only. As of
2026-12-16 none is positive after fees. A 15m candle moves about 16 bps from open to close on
average, so a market round trip (10 bps) needs about 81% right; marks are right about 57% of the
time (56.9% on 15m and on 1h; 55-56% in the newest 90 days). The 策略 tab shows all of it. It is a historical backtest, not investment advice.

## What to know before trusting a number

- Every condition uses only candles that were finished when the next one opened.
- Conditions are found on the newer half of the data and confirmed on the older half,
  with a false discovery rate of 10%.
- The chance that the *current* candle closes green mostly reflects the move already made.
  For 15m it is measured on about 3 months of 5m candles.
- The prediction record keeps only rows written within 120 s of the open in its hit rates;
  later rows (after a restart) are counted separately. Nothing is recorded while the updater
  is off, and gaps are not filled in afterwards.
- Market holidays are listed in `web/core.js` through 2028. Half days are not.
- Returns on the 統計 tab exclude fees, slippage and funding. An OKX taker round trip is about 10 bp.

## Guide pictures

`tools/guide_shots.js` regenerates the 14 pictures in `web/guide/` (11 on a 1440-wide desktop:
`live-top`, `live-board`, `live-detail`, `check-top`, `check-sesval`, `check-record`,
`strategy-top`, `strategy-rows`, `stats-top`, `stats-streak`, `data-top`; 3 on a 390-wide
phone: `phone-first`, `phone-board`, `phone-term`), draws numbered callouts from element
selectors and updates the image sizes in `web/guide.html`. It loads the page straight from a
folder (no server) and never asks the font host. It needs Google Chrome and playwright-core;
install playwright-core outside the repo and point `NODE_PATH` at it:

    npm install --prefix "%TEMP%\pw" playwright-core
    set NODE_PATH=%TEMP%\pw\node_modules
    node tools\guide_shots.js --dir web --cloud

`--cloud` shows the page as the public GitHub copy, the one most readers open; the guide's
pictures are taken that way. `--data <folder>` takes the four data files from another folder.
Shoot within about 10 minutes of an update, so the pictures show fresh statistics and no "not
running" notice. A missing selector stops the run and names it; `--only live-board,data-top`
makes only some pictures. Callout numbers follow the numbered lists in `guide.html`, so change
both together. Sentences the guide quotes from the page are in `<q>` elements (with
`data-in` naming the page state that shows them, e.g. `cloud+stale`): reword the page and the
guide together.
