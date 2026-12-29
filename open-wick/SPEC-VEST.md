# Backtest on Vest Markets candles (rules written 2026-12-29, before any Vest result was seen)

- Data: Vest `/v2/klines/history`, 1-minute, 09:00-11:15 New York, every trading day the API has. The candles have prices at zero volume, so they are quote (mid) prices, not trades.
- Same rule as `ladder.py`, nothing refitted: centre = last price known at 09:29, distance = mean range of the 10 previous first candles x the published multipliers, close after 15 minutes (5 minutes as second setting), six lines.
- Vest has no stop order that opens a position. The placeable form is two accounts: long and short at 09:29, each with a market stop loss on its own line, the rest closed by hand after 15 minutes. Gross result equals the stop pair; it takes 4 market fills instead of 2.
- Cost: taker fee 0.01% per fill (index perpetuals 0.0025%), plus half the spread per fill. Results at half spreads of 0.01, 0.03, 0.05 and 0.10%, and the break-even half spread.
- New data = days before 2026-03-03, the first day of the OKX set. Main question: NBIS, CRWV, IREN (chosen on OKX), 50% line, 15 minutes, on new days only. CRCL is not listed on Vest.
- Pass for a symbol: mean > 0, t >= 2, both halves > 0. Every symbol on its own.

## Changed after the first probe, before any result (2026-12-29)
Vest keeps 1-minute candles for 30 days and 15-minute candles for 120 days, so no days before the OKX set exist. Now three tests:
1. Vest 15-minute candles, about 80 mornings, every stock, ETF, index and commodity market. The 15-minute exit needs no 1-minute data: one line touched = close minus the line, both touched = loss of twice the distance in either order. Centre = close of the 09:15 candle. First 10 mornings only build the mean range.
2. Vest against OKX on the same mornings: range, wick, result of the pair. If they agree, OKX candles stand in for Vest.
3. The OKX result (about 200 mornings) recomputed with Vest fees.
These days overlap the OKX days on which NBIS, CRWV, IREN were picked, so test 1 is a check of the venue, not new evidence for the picks.
