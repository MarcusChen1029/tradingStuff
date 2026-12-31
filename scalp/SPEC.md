# Scalping search: rules written 2026-12-31, before any result was read

Question: is there a rule holding 5 to 30 minutes that makes money after the costs of Vest Markets? Research, not advice.

**Execution.** Signals use finished 1-minute candles only. Entry at the next minute's open, exit at the open 5, 15 or 30 minutes later.
One position at a time per cell. No stop or target in the search: a time exit shows whether there is an edge at all.
Vest funded accounts have no API, so every survivor must also stay positive when entered one minute later.

**Costs, round trip, $10k, market orders, fee included** (Vest order book, 2026-12-31 05:46 UTC spread + fee): NQ 0.0104%, SPX 0.0152%,
XAU 0.019%, EURUSD 0.0105%, BTC 0.0288%, ETH 0.0315%, SOL 0.0723%. Limit entry (family H) pays half the spread and one taker fee, i.e. half.
Today's cost is used for all years.

**Data and periods.** 1-minute candles on disk.

| Market | Search | Check | Exam (opened once) |
|---|---|---|---|
| NQ futures | 2015-2020 | 2021-2022 | 2023-01 to 2025-07 |
| SPX, XAU (Dukascopy) | 2021-09 to 2023-12 | 2024-01 to 2025-06 | 2025-07 to 2026-11 |
| EURUSD | 2021-01 to 2023-12 | 2024-01 to 2025-06 | 2025-07 to 2026-11 |
| BTC, ETH, SOL (Binance) | 2020-2022 | 2023-2024 | 2025-01 to 2026-10 |

Other studies here looked at parts of these years with other rules, so the exam is unseen for these rules, not for the markets.

**Volatility unit.** s = root of the exponential average (half-life 60 minutes) of squared 1-minute returns, taken before the move being judged.

**Families**, each both ways (follow and fade), hold 5 / 15 / 30:
- A burst: k-minute return beyond 2 or 3 x s x sqrt(k), k = 1, 5, 15.
- B stretch: distance from the 60-minute mean beyond 2 or 3 x s x sqrt(20) (sqrt(20) is the size of that distance in a random walk).
- C break of the highest high / lowest low of the last 30, 60, 240 minutes.
- D volume: 5-minute volume above 3 x its 1-day average, direction = that 5-minute return.
- E squeeze: 30-minute range below 0.6 x the size expected from s one day long, then a break of it.
- F order flow (crypto only): taker buy share over 5 or 15 minutes more than 2 standard deviations (1 day) from its mean.
- H limit fade only: every 5 minutes a limit order 2 or 3 x s x sqrt(5) away, valid 5 minutes, filled only if price trades through it by 0.002%.
- G clock: each half hour of the New York day on weekdays, hold 30: buy, sell, follow or fade the return since 18:00 New York the evening before.
- M models: ridge and boosted trees on the same quantities, one per market and hold, fitted on the search period only, trade when the forecast is larger than the cost.

Sessions, New York time, each its own cell: Asia 18:00-03:00, London 03:00-09:30, Open 09:30-11:00, Midday 11:00-14:30, Close 14:30-17:00. Nothing is pooled.

**Pass marks.** t uses whole days as units, after costs.
1. Search: n >= 100, mean > 0, t >= 2.5.
2. Check: n >= 50, mean > 0, t >= 1.5.
3. Exam: at most the 10 best by check t, at most 2 per market and family. Pass = mean > 0, t >= 2, still > 0 with entry one minute later.
If nothing gets through 1 and 2, the exam stays closed and the best near misses are reported as such.

**Sanity.** The same code on prices whose 1-minute moves get random signs must find about nothing; a planted edge must be found.
