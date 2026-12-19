# 叮懶SNR strategy as objective rules

Source: his 7 long videos (transcripts and chart frames, read 2026-12-19) and 7 Shorts.
Evidence lines are video id + mm:ss. Reports from the reading agents:
`scratchpad/snr/report_L*.md` (not in the repo).

## What he says, in one paragraph

He trades one setup: a **trend pullback on the 15-minute chart** of micro futures (gold
MGC/GC, Nasdaq MNQ/NQ, crude MCL/CL, sometimes 6E). He reads the day's direction from that
day's structure (higher highs and higher lows), draws a Fibonacci on the day's move, and
places a **limit order at a fresh SNR level inside the discount half (below 0.5) for longs,
premium half for shorts**. The stop goes one level further ("one floor lower") or beyond a
1-hour level, the target is the **day's high (long) or low (short)**. He moves the stop to
break-even before the London open (16:00 Taiwan) and before major news, does not open
trades after 00:00 Taiwan, does not hold overnight, skips chop and US bank holidays. Risk is
a fixed USD 500 per trade. He says his hand-replay backtest over 12 years won 70.42% of
trades (AsR8dccWdR0 3:25), and that reward:risk is usually 1-1.6 because "the system
pursues win rate" (AsR8dccWdR0 5:23).

## Rules as coded (backtest.py)

| # | Rule | He says / shows | Coded as | Varied |
|---|---|---|---|---|
| 1 | Chart | 15m for levels and entry, 1h for stop protection | 15m candles built from 5m data | - |
| 2 | SNR level | a bearish + bullish candle pair where price turned (1c2Fh 17:20, AsR8 1:25) | support = close of a bearish candle followed by a bullish one; resistance = close of a bullish candle followed by a bearish one (the body junction, as in "Malaysian SnR") | - |
| 3 | Fresh | untouched by a wick since it formed (1c2Fh 19:38) | a level is usable until a later wick reaches it | - |
| 4 | Flip | broken support becomes resistance after a strong candle (AsR8 1:25, XRyt 13:40) | a resistance whose level a candle body closes above becomes a fresh support (and the reverse) | on / off |
| 5 | Day | intraday direction, Asia morning sets the bias (AsR8 0:58) | trading day = CME session, 18:00 New York to 17:00 New York | - |
| 6 | Trend | HH/HL; skip chop (2SRs 1:08, 2:58) | long bias when the day's high came after the day's low, and the move from low to high is at least K x ATR(14, 15m); the reverse for shorts | K = 2, 3, 4 |
| 7 | Fib zone | longs only below 0.5 of the day's move, shorts only above (CwLq 7:25, AsR8 6:26) | entry level must lie between the day's low and the 0.5 of low-to-high | 0.5, 0.382 |
| 8 | Entry | limit at a fresh level; moves the order up to a nearer level as the trend runs (CwLq 3:54) | after each 15m close, a buy limit at the highest fresh support inside the zone that formed after the day's low; replaced every candle | fill on touch / on a tick through |
| 9 | Stop | one level further, or beyond a 1h level; extra buffer (AsR8 2:32, 11:45); his shown stops sit near the leg start (1c2Fh 11/02 gold: entry 3906.8, stop 3890.9) | default: the day's low (the leg start) minus 0.1 x ATR; variants: the next 1-hour support below entry, or the next 15-minute support | leg, h1, m15 |
| 10 | Target | day's high / low (1c2Fh 13:27, XRyt 10:43) | the day's high at the moment of entry (long) | - |
| 11 | Minimum R:R | takes 1:1 to 1.6 | skip if target / risk < 1.0 | 1.0, 0.5 |
| 12 | Break-even | candle before 16:00 TW London open, before NY open, before news (bCtl 5:08, 10:10; 1c2Fh 23:35) | if a trade is open at the close of the 15m candle before London 08:00, New York 09:30 or FOMC 14:00 New York: in profit, its stop moves to entry; not in profit, it is closed at that close ("exits on news", 1c2Fh; a stop above the price for a long would fill at once anyway). Pending orders are cancelled across those candles | on / off; daily 08:30 New York as news |
| 13 | Late | no new trade after 00:00 TW, no overnight (AsR8 13:51, 2SRs 4:38) | entries 08:00-24:00 Taiwan; anything open at 00:00 Taiwan is closed at that candle's open | - |
| 14 | Days off | US bank holidays, first-Friday payrolls (CwLq 12:23, AsR8 0:41) | no trading on NYSE holidays and on the first Friday of each month | - |
| 15 | Frequency | 1-2 trades a day (XRyt 5:37) | at most 2 trades per day per market | - |
| 16 | Risk | USD 500 a trade (1c2Fh 22:37) | results in R (1 R = entry to stop); costs subtracted in R | - |
| 17 | Costs | micro futures | 1 tick of slippage on every stop and market exit, plus USD 1.5 a contract round trip, with contracts = floor(500 / risk per contract) | 0 and 2x |

Within a candle the stop is assumed hit before the target when both are in range
(the pessimistic order), and a fill and a stop in the same candle count as a loss.

## What cannot be coded (his own discretion)

Which leg is "followable", which line is "strong" or "classic", where exactly to put the
stop buffer, when to lower the target, which news counts. The variants above bracket these
choices; a result that holds across them does not depend on one lucky reading.
