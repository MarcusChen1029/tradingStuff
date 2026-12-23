# OKX altcoin pumps: definitions and tests, fixed before any result was seen (2026-12-23)

The owner's questions
1. What state is a coin in before it shoots up (or crashes)? Is there a pattern?
2. A pump is not instant: it starts with a few percent in a few minutes. Not every such start ends on the
   daily gainers board. How often does it?
3. After the start, how likely is it to keep going?

## Data
- OKX daily bulk files, 1-minute candles of every swap that traded that day, file dates 2024-12-23 to
  2026-12-22 (UTC+8 days). Delisted coins are inside, so there is no survivor bias.
- Universe: USDT perpetuals on crypto. Out: BTC, ETH, stablecoins, gold tokens, stocks, commodities, indices.
- A coin's first 3 days after listing are left out of the main numbers and shown on their own.
- A minute counts only if the coin has candles for the last 24 h (at most 5% missing).

## The event ("start of a pump")
- Trigger at minute t: close(t) / close(t-W) - 1 >= X. Main definition W = 5 minutes, X = 3%.
- Grid: W in {1, 5, 15}, X in {2, 3, 5, 8, 10}%.
- First trigger only: no trigger of the same definition in the same coin in the 4 h before it.
- Mirror event (crash): <= -X in W minutes, same rules.
- Liquid only: turnover of the last 24 h (before the move) >= 1M USDT. Results also per liquidity band.

## What can be traded
- Entry = OPEN of minute t+1 (the trigger is known only after minute t has closed).
- Costs shown apart: taker 0.05% per side, plus 0.05% slippage per side = 0.20% a round trip.

## Outcomes
- Return from entry after 5, 15, 30, 60, 240, 720, 1440 minutes: share above 0, median, mean, quartiles.
- First touch within 24 h: +A before -B for (3,3), (5,5), (10,10), (10,5), (5,3). Both in the same minute counts as a loss.
  Fair-coin reference for +A before -B with no drift: B / (A + B).
- Furthest up and furthest down within 24 h, and the time of the peak.
- Board: rank by rolling 24 h change among all crypto USDT perps (the OKX gainers list), every 5 minutes.
  "Makes the board" = in the top 10 at any time in the 24 h after the trigger. Stricter: still top 10 at the
  close of the UTC+8 day. Also: already top 10 at the trigger.

## State before the event
Measured at s = t - W, the minute BEFORE the move began, so the move itself cannot leak in.
turnover 5/15/60 min against its usual level; volatility 1 h against 24 h, 24 h against 7 d; return 15 m, 1 h, 4 h, 24 h,
7 d; place in the 24 h and 7 d range; hours since the last pump; pumps in the last 7 days; BTC 1 h and 24 h; share of
coins up in the last hour; other coins pumping in the last hour; funding; age since listing; 24 h turnover; hour of day.
- Comparison set: random minutes of the SAME coin, same month, no event within 4 h either way, 5 per event.
- A state "separates" if AUC against the comparison set is >= 0.60. It "points up" only if pumps also differ from
  crashes (AUC pump against crash >= 0.55 or <= 0.45). A state that comes before both only says "something will move".
- Open interest: OKX keeps 1 h values for about 60 days, so this part covers only the last 60 days.
- Order flow: tick files for a random sample of events against same-coin quiet times.

## Is there a pattern? (test on data not used for building)
- Discovery: 2024-12-23 to 2026-06-30. Sealed: 2026-07-01 to 2026-12-22, looked at once.
- Model A: at any minute, will a pump start in the next 60 minutes? Also the same for a crash.
- Model B: at a trigger, will +5% come before -5%? Will it make the board?
- Conditions for the "continues / dies" table are chosen on discovery, then reported on both periods side by side.
- Error bars: resample whole UTC+8 days (events cluster in time), 95%.
- A finding is called a pattern only if it has the same sign in both periods and the sealed error bar leaves out the
  reference value.

## Not in this study
No advice, no orders. Results are averages over the past and say nothing certain about the next event.

## Changes made after this file was first written
1. 2025-10-11 (UTC+8) is left out of the main tables (`analyze.read`). The whole market fell and bounced within
   minutes; that day gave 108 of the 272 "10% in 5 minutes" events and turned averages around.
2. The yardstick is "any minute" (same coin, same month, `kind` 2), not the quiet minutes described above. "No event
   within 4 h either way" uses the future, so the quiet minutes looked calmer than a real ordinary minute.
3. Model A: the move has to begin after the observed minute. Otherwise the model only sees moves already under way.
4. After an independent recount (own code, raw files, 2026-03 and 2026-09; all 3,098 events matched) three faults were
   put right and everything was computed again. (a) The 4 h rule looked at one sign only, so a start right after a move
   the other way stayed in and made "falls before pumps, rises before crashes" appear by itself; the states before
   now use only starts and ordinary minutes with no 3% move of either sign in the 4 h before (`fresh`). (b) Model A counted first
   triggers only; now every 3% move counts. (c) The rank at the trigger came from the last 5-minute step, up to 4
   minutes old; now it is the rank of that very minute. So the sealed period was computed twice; the events and the cuts
   stayed as they were. Also: an unchanged price is neither up nor down.
5. Added later, so weaker as evidence: other coins at the same minute as a second yardstick, "moved in the last 4 h",
   size of the first move, board chances compared at equal starting rank, buying after a further rise (ladder),
   buying on entry to the top 10, looking back from the coins that closed on the board.
6. Open interest covers 51 days, all inside the sealed period, so it has no second period to compare with.

## After costs: buying a sudden fall (rules written 2026-12-23, before any after-cost number was seen)
Known when this was written: falls of 5-8% in 5 minutes rise more often than other coins for about an hour, in both
periods, and the averages before costs in the page's table of definitions. So this is a check of costs, not a new discovery.
- Trade: a fall as defined above, minute t. Buy at market 2 seconds after minute t has closed, sell at market 60 minutes
  later (main) or 5, 15, 30 minutes later. No stop, no second entry. One amount per event: 1,000 USDT, and again 10,000.
- Price paid: from OKX's trade files, the average price of the trades that takers on the same side made from that moment
  on until the amount is reached (`fills.py`). Not a book simulation: my own order would push the price a little more.
- Fee: taker 0.05% of each side (regular user). Funding that falls due while the position is open is counted.
- Cells: size of the fall 3-5%, 5-8%, 8% and more, each period on its own. Of 3-5% the trade files of a random 400 per
  period are read (a slow line; set before any result); the other 3-5% falls get the average slippage of those 400. All larger falls are read.
- "Survives" = the average after costs is above zero and its 95% error bar (whole days resampled) leaves out zero, in
  BOTH periods, for 1,000 USDT and 60 minutes.
- Shown next to it: median, share of winners, worst tenth, the average without the three best days, falls alone against falls together
  with many coins, 2025-10-11 on its own.
- The mirror, selling short after a rise, by the same rules.
