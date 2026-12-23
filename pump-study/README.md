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
Fees, slippage and funding are not included. Research on past data, not advice.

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
    python models.py merge && python page.py
