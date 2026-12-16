# Data contract changes from branch feat/audit-fixes

Hand-over note for the page work. Only new or changed fields; everything else in stats.js,
record.js and bars.js keeps its old shape.

## record.js (window.KRECORD)

| field | type | meaning | example |
|---|---|---|---|
| `written` | int, ms UTC | when record.step last wrote the prediction log successfully. record.js is only rewritten after a successful write, so an old value means the log has stopped (warn if older than about 20 minutes). | `1797408356896` |
| `late` | [int, int, int] | rows written more than 120 s after their candle opened (after a restart or a missed cycle): [rows, scored candles that moved, right guesses]. These rows are NOT in `groups`. | `[55, 38, 23]` |
| `groups` (changed meaning) | as before | now counts only rows written at most 120 s after the open (a row may also be written up to 20 minutes before the open). Shape unchanged. | |

`kept`, `since`, `last` are unchanged (`last` still lists late rows too).

A row's `made` (in data/predictions.db) is now the time analyze.run() read the bars the row was made
from, not the moment the row was inserted: in the first cycle of a UTC day the model refit (about 35 s)
runs between the two, and nothing after the reading goes into the row. So the 120 s on-time limit
measures how old the information was, and the refit no longer pushes 00:00 UTC rows past it.

## stats.js (window.KSTATS)

| field | type | meaning | example |
|---|---|---|---|
| `since15` | int, ms UTC, or null | open time of the oldest 15m candle behind the 15m forming-candle tables (the 5-minute history is short). The 365/180/90-day and 全部 15m forming tables all start here. | `1789620300000` (2026-09-17 04:45 UTC) |
| `inside_block` | {market: {"1h"/"4h"/"1d": string}} | which part of the trading day the `inside` table of that parent covers. `全天` = every block; `紐約 09:30–13:30` = only that block; `不含紐約 14:00–17:00` = every block except that one. Times are New York for us/cme markets, UTC for BTC. | `{"NVDA": {"1h": "不含紐約 15:30–16:00", "4h": "紐約 09:30–13:30", "1d": "全天"}}` |
| `luck[d].sim` (changed meaning) | float | expected number of 70% cells if the past said nothing: the sum over cells of the exact binomial chance of reaching 70% (cell's cases, the green share of its timeframe and session in that window). Was: the mean of 100 shuffles. | `1303.8` |
| `luck[d].lo`, `luck[d].hi` (changed meaning) | int | 5th and 95th percentile of that count (exact Poisson-binomial). Was: shuffle percentiles. | `1250`, `1358` |
| `luck[d].real`, `luck[d].tested` (changed meaning) | int | now counted on the session-split tables the page shows (15m and 1h split by the next candle's session), so the numbers are larger than before. | `1347`, `20946` |
| `forming[7/15/30]` (changed values) | as before | each row pulled toward the 全部 table (`progress`): 200 cases at its chance and return for the row's u. Shape unchanged. | |
| `forming[*]` and `progress` rows (changed values) | as before | the first and last row get 20 cases at the next row's rate (no 0% / 100%); open-ended end rows sit at the median u of their cases; the candles column (index 4) of a joined row counts each candle once. | |
| `corr` (changed values) | as before | each pair uses returns between consecutive days on which both markets have a close. | |

The page text for the luck table still says 打亂後平均 / 打亂 90% 範圍; it should read
「隨機時的期望」/「隨機時 90% 範圍」 (binomial expectation, not a shuffle).

## data/update.log (new file, not read by the page)

One line per update cycle, newest last, trimmed to the newest 2,000 lines when it passes 2,200:

    2026-12-16T03:30:11Z  fetch 8s  analysis 12s  not updated: -  prediction log: written 7s after the bars were read
    2026-12-16T03:45:09Z  cycle failed: RuntimeError: kept failing: https://...

`prediction log:` is `written N s after the bars were read` or `error <type>: <text>` (`not written` would mean record.step was never
called in the cycle; with the current run() that does not happen).

## Holidays (web/core.js US_CLOSED, CME_CLOSED)

Both lists now start on 2026-01-01 (they reach 2028-12-31). US_CLOSED is exactly the NYSE full closures from
the rules. CME_CLOSED is the rule days (New Year's Day, Good Friday, Christmas Day, observed) plus 2026-05-25
and 2026-09-07: Memorial Day and Labor Day 2026 had no Yahoo bars for any of the six cme markets, so training
already left them out. 2024-2025 Memorial and Labor Days did have bars, so later years are not added; if 2027
shows the same gap, add those days by hand. test_fixes.py checks both lists against the rules.
