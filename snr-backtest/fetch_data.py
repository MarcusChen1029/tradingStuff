"""Download the candles the SNR backtest needs into snr-backtest/data/ (public endpoints, no key).

data/<ID>_5m.csv        OKX perpetual, 5-minute, from listing (at most 2 years): XAU, CL, US100
data/<SYM>_y5m.csv      Yahoo CME futures, 5-minute, about 60 days: GC=F, CL=F, NQ=F (cross-check)
data/<SYM>_y1h.csv      Yahoo CME futures, 1-hour, about 2 years
Columns: ts (ms, candle open, UTC), open, high, low, close.
"""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "candle-stats"))
import fetch  # noqa: E402  (reuses its rate-limited, retrying OKX pager)

DATA = HERE / "data"
DATA.mkdir(exist_ok=True)
fetch.DATA = DATA

OKX = [("XAU", "XAU-USDT-SWAP"), ("CL", "CL-USDT-SWAP"), ("US100", "US100-USDT-SWAP")]
YAHOO = ["GC=F", "CL=F", "NQ=F"]


def yahoo(sym, interval, span):
    r = fetch.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={interval}&range={span}",
                  lambda j: j["chart"]["result"][0])
    q = r["indicators"]["quote"][0]
    rows = [[t * 1000, o, h, l, c] for t, o, h, l, c in
            zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]) if None not in (o, h, l, c)]
    rows = rows[:-1]                     # the last row is the candle still forming
    path = DATA / f"{sym.replace('=F', '')}_y{interval}.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "open", "high", "low", "close"])
        w.writerows(rows)
    print(f"{path.name}: {len(rows)} candles, {(rows[-1][0] - rows[0][0]) / 86400_000:.0f} days", flush=True)


def main():
    inst = {d["instId"]: d for d in fetch.get("https://www.okx.com/api/v5/public/instruments?instType=SWAP")["data"]}
    for mid, okx_id in OKX:
        fetch.okx({"id": mid, "okx": okx_id}, 5, 730, int(inst[okx_id]["listTime"]))
    for sym in YAHOO:
        yahoo(sym, "5m", "60d")
        yahoo(sym, "1h", "730d")


if __name__ == "__main__":
    main()
