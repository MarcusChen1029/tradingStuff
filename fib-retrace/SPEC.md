# Fibonacci retracement inside big and small trends

Fixed on 2026-12-30, before any result was read.

**Question.** In a trend, when price has pulled back into a Fibonacci zone, how often does the trend
go on, how often does it break, and how often does it go sideways? Asked for big trends, and for the small
trends that make up a big trend.

**Swings.** ATR(14, Wilder). A swing high is confirmed once price is 2 x ATR below it, a swing low once price is
2 x ATR above it.

**Trend.** Up = the last confirmed low A is above the low before it, and a candle has closed above the last confirmed
high. Down is the mirror image. The trend ends when a candle closes beyond A, a swing beyond A is confirmed, or a
lower high is confirmed (an inside swing = range).

**Retracement.** 0% = B, the furthest price since A; 100% = A. B moves when price makes a new extreme, and the zones
start again. Event = the FIRST candle that CLOSES in a zone (23.6-38.2, 38.2-50, 50-61.8, 61.8-78.6, 78.6-100) for
that A and B. Everything is known at that close. No event while A and B are on the same candle, because
their order is unknown. (Both this and the restart after a candle beyond both ends were added by the tests, before any
result was read.)

**Result**, from the next candle on, closes only:
- continue: a close beyond B
- break: a close beyond A
- range: neither within max(10, candles from A to B) candles. For these, the side that breaks later is kept too.

**Big and small.** Three pairs: 1D/1H, 4H/15m, 1H/5m. The small trend uses the same rules on its own candles and is
labelled by the big trend at the last CLOSED big candle: with it, against it, or no big trend.

**Markets, each on its own.** BTC ETH SOL BNB XRP DOGE (Binance perpetuals, 2021-12 to 2026-12), NQ futures (2015-01 to
2025-07), SPX CFD and spot gold (Dukascopy, 2021-09 to 2026-11).

**Comparison.** 200 fake histories per market: every 5-minute candle keeps its size and time but its direction is a coin
flip. All candles are rebuilt from those and go through the same code. z = (real - fake mean) / fake spread.
A cell counts as different from chance only with |z| >= 3, at least 100 events, and the same sign in both halves.

## Return to the last high (up) or last low (down), added 2026-12-30 before any of its results was read

**Question.** After a pullback into a zone, how often does price come back to the last high of an up trend, or the last
low of a down trend: to its body, and to the tip of its wick? Up and down trends are counted apart.

- Same trends, zones and events as above. Tip = B. Body = the highest candle body (open or close) from A to the event.
- Counted from the next candle until a candle CLOSES beyond A (trend broken, not returned) or beyond B:
  1. price reaches the body level (a wick is enough), 2. a candle closes beyond the body level,
  3. price reaches the tip (a wick is enough), 4. a candle closes beyond the tip.
- A touch on the candle that closes beyond A counts, because the close is the last price of a candle.
- 1 and 2 leave out events whose own close is already the highest body (nothing to return to).
- Also counted with the time limit max(10, candles from A to B). Events still open at the end of the data are left out.
- Comparison and pass rule as above: 200 coin-flip histories, |z| >= 3, n >= 100, same sign in both halves.

## How deep each pullback goes, added 2026-12-30 before any of its results was read

**Question.** How often does each zone turn up, and how often is there no pullback at all?

- Same trends, A and B as above. Deepest pullback = the lowest CLOSE between a high B and its end, as a share of A to B.
  The end is the first candle that trades above B (a wick is enough) or closes beyond A.
- Seven groups that add up to 100%: none (under 23.6%), the five zones, broken (closed beyond A).
- Counted in two ways:
  1. per new high: every time the trend makes a new extreme B. Answers "price has just made a new high, what comes now?"
  2. per leg: all highs that share one A together, deepest of them. Answers "does this leg ever give a pullback
     that deep?" The pullback that ends the leg belongs to it.
- Per leg, direction, context and half are taken at its first high. A high, or a leg with a high, that is still open at the
  end of the data is left out. A high on the same candle as A is left out, as above.
- Up and down apart. Comparison and pass rule as above: 200 coin-flip histories, |z| >= 3, n >= 100, same sign in both halves.

## Can the odds be traded? Added 2026-12-30 before any of its results was read

The odds above were already known, so this is not an unseen exam; it asks whether any rule built from them makes money.

- **Entry** at the close of the event candle (first close in a zone), trend and context as above. One position at a time per cell.
- **Rules, 5 zones each:**
  - `body`: with the trend, target the body level (limit, price must trade through it), out at the first close beyond A.
  - `tip`: with the trend, target B (limit, trade through), out at the first close beyond A.
  - `close`: with the trend, out at the first close beyond B or beyond A.
  - `fade`: against the trend, target A (limit, trade through), out at the first close beyond B.
- **One more rule, no zone:** `trend`: enter at the close that starts a trend, out at the first close at which the trend is no longer in force.
- If a candle trades through the target and closes beyond the stop, the stop counts. Trades open at the end of the data are dropped.
- **Cells:** 9 markets, big 1D / 4H / 1H, small 1H / 15m / 5m with and against the big trend, up and down apart.
- **Result** = per cent of the entry price per trade, after cost. Round trip 0.02% (Vest fee, spread not included, so generous) and 0.10%
  (taker fee on a big exchange). Funding is not included.
- **Pass:** at 0.02%, first half of the candles n >= 50, mean > 0, t >= 2; and the second half n >= 50, mean > 0, t >= 2.
  Cells picked in the first half are also reported together, whatever the second half says.
- **Chance:** the same selection on 50 coin-flip histories per market gives the number of passes that luck alone produces.
- For passes: the same at 0.10%, and after taking off the market's own drift over the time held.

## The same strategies on more markets and unused months. Added 2026-12-30 before any of its results was read

Rules, costs and pass mark unchanged. None of these candles was used in this study before.

| Name | What | Period |
|---|---|---|
| WTI | OKX oil perpetual, 5m, futures hours only | 2026-03 to 2026-12 |
| WTI_1H | front-month oil future, 1H, contract changes not removed; scales of 1H and up only | 2024-07 to 2026-12 |
| NAS_2026 | OKX QQQ perpetual, 5m, futures hours only, stands in for the Nasdaq 100 | 2026-03 to 2026-12 |
| EURUSD | 1m quotes | 2021-01 to 2026-11 |
| BTC_EARLY, ETH_EARLY, SOL_EARLY | Binance perpetuals, the months before the first study | 2020-01 (SOL 2020-09) to 2021-12 |

1. **New search:** every cell, first half picks, second half checks, compared with 50 coin-flip histories.
2. **Exam for the 15 cells picked in the first study**, where the same market has unused months: BTC on BTC_EARLY, SOL on SOL_EARLY,
   NQ on NAS_2026. The whole new period counts at once. Pass: n >= 30, mean > 0 at 0.02%, t >= 2. Fewer than 30 trades = no verdict.
   XRP and gold have no unused months here.
