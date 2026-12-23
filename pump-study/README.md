# pump-study: sudden rises and falls of OKX swaps

What a coin looks like before it moves 3% in 5 minutes, how often that start ends on the daily gainers board, and how
often it goes on. 399 USDT swaps (111 of them delisted), 1-minute candles, 2024-12-23 to 2026-12-22.
Read `report.html` (Traditional Chinese). Definitions, written before the results: `SPEC.md`.

## Main results (discovery / sealed half year)
| | after a pump | any minute, same coin | other coins, same minute |
|---|---|---|---|
| higher than the entry after 1 h | 43.2% / 42.2% | 48.2% / 48.2% | 49.5% / 48.1% |
| higher than the entry after 24 h | 43.2% / 39.8% | 45.3% / 45.2% | 48.9% / 46.2% |
| +5% before -5% | 48.9% / 46.9% | 49.2% / 50.4% | |
| not on the board yet: touches the top 10 within 24 h | 37.4% / 42.6% | 25.5% / 28.5% | |
| not on the board yet: top 10 at the day's close | 11.2% / 11.9% | 6.1% / 6.4% | |

The clearest pattern: a coin that moved 3% in 5 minutes within the last 4 h starts another rise within the hour in
12.2% / 13.6% of minutes, against 0.7% / 0.6% for a coin that did not. Another fall: 11.4% / 14.0% against
0.5% / 0.7%. Turnover and volatility also rise before pumps and before crashes alike. All of this says that something
will move, not which way.
Falls of 5-8% in 5 minutes are followed by a rise more often than other coins at the same minute, for about an hour, in
both periods; the difference is gone after 24 h.

**Bought at market after such a fall and sold an hour later, it does not survive** (1,000 USDT, prices from the trade
files, taker 0.05% a side, funding; average per trade, discovery / sealed):

| fall in 5 minutes | before costs | after costs | 95% error bar, sealed |
|---|---|---|---|
| 3-5% | +0.29% / -0.06% | +0.21% / -0.16% | -0.49 to +0.11 |
| 5-8% | +1.34% / -0.08% | +1.09% / -0.26% | -0.95 to +0.51 |
| 8% and more | +1.93% / +1.04% | +1.35% / +0.65% | -3.63 to +3.24 (74 falls) |

Selling short after a rise by the same rules does not survive either. Closest is a rise of 8% and more: +1.14% / +2.25%
a trade, but the discovery error bar runs from -0.53 to +2.55 (313 / 103 rises), and the worst hour lost 167%.

About 78% of the discovery profit of the 5-8% cell came from 28 days on which 20 or more coins fell together.
All other numbers leave out fees, slippage and funding. Research on past data, not advice.

## Run it again
Data goes to `PUMP_DATA` (about 7 GB, not in git). On a busy machine set `OMP_NUM_THREADS=1` for `models.py`.

    python test_lib.py                       # checks on made-up data
    python fetch.py && python fetch.py funding && python fetch_oi.py
    python build.py market && python build.py coins && python build.py context
    python analyze.py disc && python analyze.py sealed && python extra.py
    python ladder_table.py disc && python ladder_table.py sealed
    python conditions.py && python summary.py && python oi.py
    python tape.py 700 && python tape_table.py
    python models.py a:pump60                # also a:crash60 a:rest b:win55 b:win1010 b:up60 b:up1440 b:top10 b:dayend10 b:run20
    python fills.py -1 && python fills.py 1      # trade files, about 20 minutes each on a 100 Mbit line
    python costs.py -1 && python costs.py 1
    python models.py merge && python page.py
