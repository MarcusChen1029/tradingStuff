# Fields of web/stats.js and web/record.js

Reference for the page code: what `analyze.py` writes into `web/stats.js` (`window.KSTATS`) and `record.py`
into `web/record.js` (`window.KRECORD`). Both files are generated and not in git. This file replaces the two
hand-over notes of the model and audit-fix branches. Checked against the generated files of 2026-12-16
(examples are from that run); where a note and a file disagreed, the file won and the text below says so.

Notation: `D = window.KSTATS`. `g` is `"BTC"` or `"rest"` (the other nine markets pooled), `tf` one of
`"15m" "1h" "4h" "1d"`, `w` one of `"7" "15" "30" "90" "180" "365"` (JSON keys, so strings).
Sessions (index into `D.regions`): 0 asia, 1 asia_eu, 2 eu, 3 eu_ny, 4 ny, 5 none (weekday, all closed), 6 weekend.

## How the model is checked

Every verdict comes from walk-forward predictions: refit every 30 days on all rows before the refit, predict
the next 30 days; the first refit comes after a 180-day warm-up (90 if the group's history at that timeframe
is under 400 days). Nothing is scored on rows the model saw. The live weights are one fit on all rows.

## D.markets[i]

| field | type | meaning | example |
|---|---|---|---|
| `id, name, okx, session` | string | market id, Chinese name, OKX instrument, session family | `"BTC"` |
| `days15`, `days1h` | int | days of 15m and 1h history | `1101` |
| `year_move` | float | move over the past year | |
| `thin` | bool | in-session 15m bars of the newest 30 days have high == low in more than 10% of bars; the page says 成交太少 and the market is left out of the pooled rest 15m model | `true` for US500, JP225, TLT |

## D.model[g][tf]

| field | type | meaning | example (BTC 15m) |
|---|---|---|---|
| `useful` | bool | walk-forward AUC z > 3 AND log-loss gain t > 3 AND trained on OKX candles (always false for `source: "yahoo"`) | BTC 15m, 1h `true`; BTC 4h, 1d and every rest model `false` |
| `source` | `"okx"` / `"yahoo"` | where the training candles came from. rest 1h/4h/1d train on Yahoo but run live on OKX, so they are never useful | `"okx"`; rest 1h `"yahoo"` |
| `base` | float | weighted green rate over all rows | `0.4993` |
| `b0`, `coef`, `pat` | float, float[][], float[10] | live weights; `pat` is exactly the 10 pattern weights | |
| `blocks` | string[] | numeric input blocks in column order: 15m `mag shape reg rsign rm1 rs4 par`; BTC 1h `mag shape reg rsign rm1 rs4 chi`; rest 1h has no `chi` (Yahoo frames have no 15m candles); 4h/1d `[]` | |
| `num` | float[] | weights of the numeric inputs, same order as `KCore.numeric()` returns them | lengths: 15m 55, BTC 1h 46, rest 1h 43, 4h/1d 0 |
| `left_out` | string[] | thin markets left out of this model (15m only) | rest 15m `["US500","JP225","TLT"]`, BTC `[]` |
| `regions[i]` | `[n, auc, se, hit, pass]`; 7 rows for 15m/1h, `[]` for 4h/1d | walk-forward rows of session i. `pass` = model useful AND session z > 3 AND session gain > 0. A session with < 100 of either colour: `[0,0,0,0,false]` | `regions[6] = [24739, 0.5634, 0.0037, 0.5461, true]` |
| `sessions[i]` | object x 7 (15m/1h; `[]` otherwise) | `n, auc, se, z, hit, bps, gain, gain_t, pass` (same rows and pass as `regions[i]`) and `marks: {n, said, right, bps}` = rows at least 5 points from 50%: count, mean stated chance max(p, 1-p), share right, mean return along the guess (bps). Too few rows: only `{n, pass:false, marks}` | `sessions[6].marks = {n: 8567, said: 0.5814, right: 0.5869, ...}` |
| `check` | object | walk-forward scores, below | |
| `recent[w]` | object | period model: same C, learns only the last w days before each refit (refit every 30 days, every w days when w < 30). Fields `useful, regions, n, auc, se, z, hit, bps, gain, gain_t, rows` (training rows in the last w days), `C`, and when it can be fitted `b0, coef, pat, blocks, num`. `useful` also needs >= 2,000 rows in the last w days; one without `b0` is never useful | |

Note: the hand-over note gave `[24739, ...]` and `marks said .5814` as examples for session 0; in the file they
are session 6 (weekend). `regions[i][0] == sessions[i].n` and `regions[i][4] == sessions[i].pass` for every
session of BTC 15m and 1h.

### D.model[g][tf].check

| field | type | meaning | example (BTC 15m) |
|---|---|---|---|
| `n` | int | walk-forward predictions scored | `86364` |
| `auc, se, z` | float | ranking; z = (auc - .5) / se | `0.5428`, `21.77` |
| `hit, bps` | float | share right, mean return along the guess | |
| `top_n, top_hit, top_bps` | int, float, float | the same for the 10% furthest from 50% | |
| `gain` | float | mean log-loss gain per candle over the plain green rate known at each refit, x 1e4 nats | `28.93` |
| `gain_t` | float | gain / its standard error with whole UTC days as units | `9.48` |
| `C`, `C_edge` | float, bool | ridge C with the best walk-forward log-loss; `C_edge` = it is the smallest or largest of the grid | `0.01`, `false` |
| `grid` | float[6] | walk-forward gain for C = .0003 .001 .003 .01 .03 .1 | `[18.82, 24.22, 28.02, 28.93, 26.87, 23.57]` |
| `first`, `days`, `warm` | ms, int, int | open of the first walk-forward prediction; days from it to the run's end; warm-up days | `1719619200000`, `900`, `180` |
| `bins` | `[[mean p or null, n, green], ...]` x 7 | reliability bins, edges 0 .42 .46 .49 .51 .54 .58 1 | |
| `recent90` | object | the same scores on the newest 90 days: `n, auc, se, z, hit, bps, gain, gain_t, marks: {n, said, right, bps}` | `marks = {n: 1987, said: 0.5736, right: 0.5556, bps: 0.71}` |

## D.strategy

What simple trades along BTC's walk-forward predictions would have done (research only, not advice).
A figure `F` is `[n, mean, ±]` (± = standard error with whole UTC days as units; null when too little).
Returns are basis points of the traded amount; fees taker 5, maker 2 bps a side; a limit order fills only
when the price trades through it. A "mark" is a chance at least 5 points from 50% (the page calls it 訊號; the page's 標記 is the 10% false-discovery mark of the statistics tables). "quiet" = sessions none + weekend.

| path | type | meaning |
|---|---|---|
| `fees` | `{taker: 5, maker: 2}` | |
| `spans.all`, `spans.d90` | `{start, end, days}` | all walk-forward rows (900.4 days in the checked file); newest 90 days |
| `[span].cost[tf].move` | F | mean abs(open to close) in bps, every candle of the span. `cost` has all four timeframes | 15m all `[86419, 16.25, 0.27]` |
| `[span].cost[tf].even` | float[3] | break-even hit % for 10, 7, 4 bps round trip: 50 + 100 x cost / (2 x mean move) | 15m all `[80.8, 71.5, 62.3]` |
| `[span].cost["15m"/"1h"].marks` | F | share of marks whose direction was right (only 15m and 1h) | 15m all `[22077, 0.5693, 0.0033]` |
| `[span][tf]` | object | only `"15m"` and `"1h"` exist (the note's generic `tf` suggested four) | |
| `[span][tf].S1.all / .quiet` | `{n, per_day, win: F, gross: F, net: F}` | market in at the open, out at the close along every mark; net of 10; win = share with gross > 10 | 15m all `n 22077, gross [.., 1.11, 0.17], net [.., -8.89, 0.17]` |
| `[span][tf].S2.signal / .random` | `{fill: F, gross: F, net: F}` | limit at the open along the mark (random: seeded coin-flip side, same candles), market out at the close; gross/net over filled orders, net of 7 | 15m signal net `-6.64` |
| `[span][tf].S4.buy / .sell [k][lean]` | `{fill: F, cost: F}`, k `"0"` or `"0.25"`, lean `"against" "near" "with"` | someone trading anyway: limit at the open (k 0) or 0.25 usual ranges better, done by market at the close if unfilled; cost vs a market order at the open, fees in (negative = cheaper). lean = side x (p - .5): against <= -5 pts, near, with >= +5 pts | |
| `[span][tf].S6[k]` | `{gross: F, net: F}`, k `"1" "2" "4" "8"` | hold k candles along a mark, net of 10 | |
| `[span][tf].S7.all / .quiet` | `[{lo, hi, right: F, said}]` | direction only, by distance from 50% in points: 0-3, 3-5, 5-8, 8-12, 12+ (hi null) | 15m all 5-8: right `0.5588` |

## Other stats.js fields changed by the audit fixes

| field | type | meaning | example |
|---|---|---|---|
| `since15` | ms UTC or null | open of the oldest 15m candle behind the 15m forming tables (the 5-minute history is short), taken over all markets from the 365-day window. Only periods whose window starts on or before `since15` share the same 15m forming numbers (on 2026-12-16: 一年, 半年, 三個月, plus 全部); the page lists them under that table. The date moves forward with the 5-minute history (about 3 months), so the list shrinks as the history grows past a window | `1789676100000` (2026-09-17 20:15 UTC) |
| `inside_block` | `{market: {"1h"/"4h"/"1d": string}}` | which part of the trading day the `inside` table of that parent covers: `全天` every block; `紐約 09:30–13:30` only that block; `不含紐約 15:30–16:00` every block but that one. New York times for us/cme markets, UTC for BTC | NVDA `{"1h": "不含紐約 15:30–16:00", "4h": "紐約 09:30–13:30", "1d": "全天"}` |
| `luck[w].real, .tested` | int | 70% cells found / tested, counted on the session-split tables the page shows (15m and 1h split by the next candle's session) | 365: `1347`, `20946` |
| `luck[w].sim` | float | expected number of 70% cells if the past said nothing: sum over cells of the exact binomial chance of reaching 70% (cell's cases, the green share of its timeframe and session in that window). Not a shuffle any more | 365: `1303.9` |
| `luck[w].lo, .hi` | int | 5th and 95th percentile of that count (exact Poisson-binomial) | 365: `1250`, `1358` |
| `forming[7/15/30]` | as before | each row pulled toward the 全部 table (`progress`): 200 cases at its chance and return for the row's u | |
| `forming[*]`, `progress` | as before | first and last row get 20 cases at the next row's rate (no 0% / 100%); open-ended end rows sit at the median u of their cases; the candles column (index 4) of a joined row counts each candle once | |
| `corr` | as before | each pair uses returns between consecutive days on which both markets have a close | |
| `cloud` | `true`, or absent | present only in the copy GitHub keeps current (`CANDLE_CLOUD=1`, see `CLOUD.md`). The page then words its notes about updating for a schedule instead of `start.bat`, checks for new files every 60 s instead of 10, and warns about a quiet record after 40 minutes instead of 20 | `true` |

Other top-level keys, unchanged in shape: `end, windows, regions, markets, win, inside, range, handoff, forming,
progress, checked, walk, rules, model, corr, code, built`.

## record.js (window.KRECORD)

| field | type | meaning | example |
|---|---|---|---|
| `since` | ms UTC | first row of the log | |
| `written` | ms UTC | when record.step last wrote the log successfully. record.js is only rewritten after a successful write, so an old value means the log has stopped (warn if older than about 20 minutes; 40 on the GitHub copy) | `1797417933053` |
| `groups` | array | counts only rows written at most 120 s after the open (a row may also be written up to 20 minutes before the open): [market, timeframe, session, signal, marked, candles, right, right if the odds are exact, return, flat]. signal 1 = counted under 通過驗證 on the page; marked 1 = counted under 有訊號 (訊號). Empty while nothing is scored | `["BTC", "15m", 3, 0, 0, 1, 1, 0.5, 1.2, 0]` |
| `late` | `[rows, scored candles that moved, right]` | rows written more than 120 s after their candle opened (after a restart or a missed cycle); not in `groups` | `[67, 28, 13]` |
| `last` | array of 8-item rows: [market, timeframe, open, close, session (-1 = not split), signal, chance, colour (null = not closed yet, 0 = flat)] | newest predictions, late rows included | `["BTC", "15m", open, close, 3, 0, 0.4993, null]` |
| `kept` | as before | unchanged | `1` |

In `data/predictions.db` the `model` column is NULL (and `signal` 0) when a numeric input of the candle is still
unknown; the page shows `usual` then, so `last[].p`, `groups` and `late` never carry a null chance. A row's
`made` is the time analyze.run() read the bars the row was made from (the daily refit runs after it), so the
120 s on-time limit measures how old the information was.

## bars.js (window.KBARS)

`KBARS[id] = [half, quarter]`, rows `[t, o, h, l, c]`. `quarter` (15m bars) starts at the earlier of (a) 00:00
UTC six days before the run's day and (b) the full hour at or before the `analyze.SHIP`-th newest 15m bar inside
trading hours (holidays from core.js left out), so the page always has at least 101 in-session 15m candles plus
20 spare (SHIP = 121). `half` (30m bars) starts 45 days before the run's day and ends where `quarter` starts.

## data/update.log (not read by the page)

One line per update cycle, newest last, trimmed to the newest 2,000 lines when it passes 2,200:

    2026-12-16T03:30:11Z  fetch 8s  analysis 12s  not updated: -  prediction log: written 7s after the bars were read
    2026-12-16T03:45:09Z  cycle failed: RuntimeError: kept failing: https://...

## Page rules

- `x = KCore.numeric(frames, tf, T, next, kind, model.blocks || [])` gives the numeric inputs of the newest
  candle closed by T for the candle opening at `next`; `KCore.predict(model, f, x)` adds them. If any value of
  x is not finite, show the plain rate and no mark.
- Holidays: `web/core.js` US_CLOSED (NYSE full closures) and CME_CLOSED (rule days plus 2026-05-25 and
  2026-09-07, which had no Yahoo bars) run from 2026-01-01 to 2028-12-31; `test_fixes.py` checks them.
