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

## Improved strategy: the trend earns, the retracement only times the entry. Added 2026-12-30 before any of its prices was downloaded

**Why a new design.** In the 3,744 cells above with 30+ trades in both halves the average trade is about 0% or negative before cost,
and first-half t values rank cells almost unlike the second half (rank correlation 0.06). There is nothing to tune. Published tests also
find no profit in Fibonacci levels, but do find one in slow trends held across many markets (much weaker after 2008, net Sharpe about
0.4-0.6). So: daily closes, let winners run to the end of the trend, many markets at equal risk, Fibonacci only as entry timing, and a
direct test of whether it adds anything. I knew that literature when writing this; the first period is therefore no evidence by itself.

- **Data:** back-adjusted daily futures prices from the public pysystemtrade repository (last price of each date, no weekends).
  - Universe A, the 20 markets that Vest lists: index NASDAQ SP500 RUSSELL DOW; metals GOLD SILVER COPPER PLAT; energy CRUDE_W BRENT GAS_US;
    currencies AUD CAD CHF EUR GBP JPY NZD; crypto BITCOIN ETHEREUM.
  - Universe B, never tradable there, a second opinion on the rules: bonds US5 US10 US20 BUND BOBL OAT BTP GILT CAD10; grains CORN SOYBEAN WHEAT
    SOYMEAL SOYOIL RICE; softs COFFEE COTTON2 SUGAR11 COCOA OJ; meat LIVECOW LEANHOG FEEDCOW; foreign index AEX CAC DAX EUROSTX NIKKEI HANG;
    other currencies MXP SEK NOK.
- **Signals**, known at the close, traded at the next close. The trend is the one of `fib.scan` on closes, swings of 3, 6 and 12 ATR (three
  speeds, always averaged, never chosen).
  - `S` control: long in an up trend, short in a down trend, from its first close to its last.
  - `C` control: mean sign of the price change over 63, 126 and 252 days.
  - `F1`: as S, but only from the first close in the 38.2-61.8% zone until the trend ends (no target).
  - `F2`: half of S at once, the other half from that first close in the zone.
  - `F3`: average of F2 and C.
  - `F4`: F1, only while C has the same sign.
- **Size:** position = signal / daily volatility (exponential, span 33). Each sector the same risk, each market the same risk inside it.
  A position is changed only when it is off by more than 0.25 of a full position or the signal goes to zero.
- **Cost:** 0.03% of the amount traded per side (Vest index/commodity fee 0.0025%, others 0.01%, rest is spread). Stress: 0.10%; and longs paying
  5% a year funding.
- **Choice:** the F with the best Sharpe after cost in universe A before 2010. Only that one can pass.
- **Exam, opened once, 2010-01 to the end of the data. Pass needs all of:**
  1. universe A: mean > 0, t >= 2, both halves > 0;
  2. universe B: mean > 0, t >= 1.65;
  3. universe A still > 0 with 0.10% cost, and > 0 with 5% funding.
- **Does Fibonacci help?** F1 and F2 against S, daily difference at equal volatility, exam period, both universes: t >= 2 is yes. The same for two
  placebo zones (23.6-38.2%, 61.8-100%).
- **Sanity:** on 200 histories with the sign of every day's change decided by a coin the mean Sharpe must be at or just under 0.
- **Report** every market on its own as well.

Added after the price files were checked for gaps and outliers, before any signal was computed:
- The files end 2024-03-28. BRENT is the file BRENT_W. Costs use the real contract price from `multiple_prices_csv`, because back-adjusted prices
  are shifted. A market joins after 300 days of history.
- **Fourth pass condition, unseen recent years:** 2024-04-01 to 2026-12, universe A rebuilt from funds and spot prices (Yahoo, dividends
  included, minus the 3-month T-bill rate for funds): QQQ SPY IWM DIA; GLD SLV CPER PPLT; USO BNO UNG; FXA FXC FXF FXE FXB FXY, NZDUSD; BTC ETH.
  Mean after cost > 0. Under three years, too short for a t value.

## Second improvement, written after the 2010-2024 exam was read and before 2024-04 to 2026-12 was opened

The exam failed (F3: t 1.51 in A, 1.46 in B, below 0 with 5% funding). Waiting for the zone was worse than not waiting (F1 against S: t -2.31
in A). So Fibonacci goes, and a second source of return comes in instead of more tuning:

- `T` = average of S and C on all 20 markets (no choice between the two).
- `L` = always long the four stock indices, sized by volatility like everything else, cost included.
- `H` = half of the risk in T, half in L, each scaled with its past volatility only (span 126, two days late).
- 2010-2024 is known for the parts, so it is no exam for H. The only unseen data is 2024-04 to 2026-12. **H is kept as a candidate if** its
  Sharpe is above both T and L before 2010 and in 2010-2024, and its mean is > 0 in 2024-04 to 2026-12. This cannot prove it: a later
  forward period would have to.
- Read at the same time, once: fourth pass condition for F3, and F1 / F2 against S.

## Results of the improvements (2026-12-30)

- Coin-flip histories: mean Sharpe -0.08 to -0.24, so the code makes no profit by itself.
- Chosen before 2010: F3. Exam 2010-2024: A Sharpe 0.40, t 1.51; B t 1.46; 5% funding below 0; 2024-04 to 2026-12 t -0.04. **Failed.**
- F1 against S: t -2.31 (A), -0.83 (B), -1.09 (2024-2026). Since 2010, 133 of 1,529 trends (three speeds together) never gave the zone; they paid
  0.52 daily risk units each, the 1,396 others 0.01 from their start and less than 0 from the zone (`trend_why.txt`, before cost).
- H: Sharpe 0.82 before 2010 (T 0.90), 0.81 in 2010-2024 (L 0.95), 0.17 in 2024-2026. **Not kept**, its first condition failed.
- All periods used here are now opened. The OANDA files were not touched.

## Index plus trend: a smaller fall than holding the index, Vest costs. Added 2026-12-30 before the exam data was downloaded

The aim changed: not more profit than the index, but a smaller fall for the same swings. No Fibonacci. Nothing is tuned; the parts are those of
the section above (T = average of S and C, equal risk per sector and market, traded one close late).

- **HOLD:** the index, one unit, never touched. NAS100 and S&P 500 each on its own.
- **V:** the same index, always long, sized by its volatility. Shows how much of the gain is only sizing.
- **H20:** half of the risk in V, half in T on the 20 Vest markets. **This is the one that can pass.**
- **H4:** the same with T on four markets only (NAS100, gold, BTC, WTI), because 20 markets by hand is a lot. Reported.
- **Costs per market, measured on Vest 2026-12-30 10:45 New York (`vest_cost.csv`):** taker fee plus half the mean spread, per side.
  Funding by Vest's rule: longs in BTC and ETH pay 10.95% a year, shorts are given nothing; the other 18 have a base rate of 0%. Futures
  prices already hold the cost of financing, so this is on the careful side.
- **Stress:** three times the spread, and longs in everything pay 2% a year more.
- **Comparison:** every line is scaled by one constant to the yearly volatility HOLD had in the same period, then: yearly return, deepest fall,
  worst calendar year, longest time under water. Interest on the margin is left out for all.
- **Seen before:** US indices from 1984 on, and T everywhere. Those results describe, they do not prove.
- **Exam 1, never opened:** S&P 500 1972-1983 (Yahoo ^GSPC, minus T-bill, plus 4% a year assumed dividends), T from the markets that existed.
  Pass: deepest fall of H20 smaller than HOLD and smaller than V.
- **Exam 2, never opened:** stock index futures of other countries in the same repository that no test here has used, with 5 years or more after
  the first 300 days. Pass: deepest fall of H20 smaller than HOLD in at least 80%, smaller than V in more than half, median Sharpe above HOLD's.
  They share T and fall together, so this is far fewer independent cases than it looks.
- **Stress must hold:** NAS100 and S&P 500, all years together: H20 mean > 0 and deepest fall still smaller than HOLD.

Fixed before exam 2 was opened: files checked against Yahoo indices. OMX dropped (quarterly correlation 0.83, 2023 off by 27 points; all others
0.92 or more). Too short: MIB, SPI200, FTSEINDO, FTSETAIWAN. Left: FTSE100, IBEX, MSCISING, TOPIX, FTSECHINAA, BOVESPA, KOSPI, SMI. Foreign
indices use the S&P 500 cost. 80% of 8 means 7.

### Result (2026-12-30): not reliable

- **Exam 1 passed:** S&P 500 1972-1983, deepest fall H20 25%, HOLD 51%, V 53%. The dividends (4% a year) are assumed.
- **Exam 2 failed:** H20 fell less than HOLD in 3 of 8 indices (7 needed) and less than V in 3 of 8 (5 needed); median Sharpe gain +0.18.
  The three are those whose data hold 2008 (FTSE100, IBEX, MSCISING); all five that start in 2011 or later fell more.
- **Stress held** in the US over all years (NAS100 42% against 64%, S&P 500 37% against 69%).
- **2010-2026, Vest costs:** NAS100 HOLD +16.3% a year, fall 36%; H20 +13.9%, 31%; H4 +16.2%, 25%. S&P 500 HOLD +11.8%, 35%; H20 +9.7%, 28%;
  H4 +12.2%, 23%. Since 2024-04 H20 fell more than HOLD on both (26% against 23%, 21% against 19%).
- **H4** looked best in the US, also without BTC, but fell less than HOLD in only 4 of 8 foreign indices (run after the exam, so it only warns),
  and its four markets are known winners. A lead for new data, not a result.
- **Half the index** cuts NAS100's fall 2010-2026 from 36% to 19% and its return from 16.3% to 8.4% a year.
- **Limits:** spreads from two minutes of one morning; Vest has no public funding history; `index_trend_why.py` was written after the exams.
- About 590 position changes a year for 20 markets, 104 for four.

## Position size table (2026-12-30), no strategy

`size_table.py`: NAS100 and S&P 500 price index, sizes 25% to 5x of the account, Vest costs, funding 0% or 5% a year. Reset to the size every
month (`size_monthly.csv`), or opened once and held a year (`size_once.csv`); largest size for a given fall (`size_limit.csv`).

- Deepest fall within 20%: NAS100 50%, S&P 500 54% on 2010-2026; 14% and 27% on 1985-2026; S&P 500 12% on 1928-2026.
- 3x was wiped out in October 1987 in both, 5x in March 2020 too. 2x survived with falls of 99% (NAS100, 2002) and 86% (S&P 500, 2009).
- Daily bars hold New York hours only; Vest trades at night, so real lows can be deeper and high leverage can be closed out earlier.
- Since 2020 only (asked 2026-12-31): same falls and same largest sizes as 2010-2026, because March 2020 and 2022 hold the deepest falls.
  At 100%: NAS100 +17.7% a year, fall 37%; S&P 500 +12.4%, 35%. 5x wiped out in March 2020.
