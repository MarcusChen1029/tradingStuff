"""The box rules on Vest's own NAS100 (NDX-USD-PERP) candles. Public endpoint, read only.
Run: python box-orb/vest_backtest.py [--fetch]
1) original rule on 5-minute candles (Vest keeps about a month)
2) approximation: first 15-minute close outside the box (Vest keeps about 120 days); the box itself is exact"""
import os
import sys
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)
from backtest import run  # noqa: E402
from check_video import START, nq1, stats, to5  # noqa: E402

URL = "https://api-gateway.hz.vestmarkets.com/v2/klines/history"
PATH = os.path.join(HERE, "data", "vest_{}_{}.csv")


def fetch(iv, minutes, sym="NDX-USD-PERP", name="ndx"):
    rows, end, now = {}, int(time.time() * 1000), int(time.time() * 1000)
    while True:
        r = requests.get(URL, params={"symbol": sym, "interval": iv, "endTime": end, "limit": 1000}, timeout=30)
        r.raise_for_status()
        j = [x for x in r.json()["data"] if x[0] not in rows] if isinstance(r.json(), dict) else [x for x in r.json() if x[0] not in rows]
        if not j:
            break
        rows.update({x[0]: [float(v) for v in x[1:6]] for x in j})
        end = min(rows)
        time.sleep(0.4)
    d = pd.DataFrame.from_dict(rows, orient="index", columns=list("ohlcv")).sort_index()
    d[d.index + minutes * 60_000 <= now].to_csv(PATH.format(name, iv), index_label="ms")


def load(iv, name="ndx"):
    d = pd.read_csv(PATH.format(name, iv))
    d.index = pd.to_datetime(d.pop("ms"), unit="ms", utc=True)
    return d


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch("5m", 5)
        fetch("15m", 15)
    m5, m15 = load("5m"), load("15m")
    for n, d in (("5m", m5), ("15m", m15)):
        ny = d.index.tz_convert("America/New_York")
        k = (ny.hour * 60 + ny.minute >= 540) & (ny.hour * 60 + ny.minute < 960) & (ny.dayofweek < 5)
        cnt = pd.Series(1, index=ny.date)[k].groupby(level=0).sum()
        full = 420 // int(n[:-1])
        print(f"{n}: {ny[0]:%Y-%m-%d %H:%M} to {ny[-1]:%Y-%m-%d %H:%M} NY, {len(d)} candles, {len(cnt)} weekdays, incomplete 9:00-16:00: "
              f"{ {str(a): int(b) for a, b in cnt[cnt < full].items()} }, flat candles in session {(d.h == d.l)[k].sum()}, zero volume {(d.v == 0)[k].sum()}")
    both = m5.c.resample("15min").last().dropna().to_frame("a").join(m15.c.rename("b"), how="inner").iloc[:-1]
    print("5m against 15m closes, biggest difference:", (both.a - both.b).abs().max())
    for c in (0.01, 0.03):
        cost = lambda t: c / 100 * t.entry
        print(f"\nround trip cost {c}%")
        for ema in (True, False):
            ma = "EMA" if ema else "SMA"
            stats(f"1) 5m rule, {ma}", run(m5, ema=ema, c15=m15.c), cost)
            stats(f"2) 15m version, {ma}", run(m15, ema=ema, step=15), cost)
        stats("1) 5m rule, no filter", run(m5, use_ma=False), cost)
        stats("2) 15m version, no filter", run(m15, use_ma=False, step=15), cost)
    for ema in (True, False):
        t = run(m5, ema=ema, c15=m15.c)
        print("\n" + ("EMA" if ema else "SMA") + ", 5m rule, trade by trade, before cost")
        print(t.assign(t=t.t.dt.strftime("%m-%d %H:%M")).round(2).to_string())
    t = run(m15, ema=True, step=15)
    print("\n15m version EMA by month:", {str(k): f"{x.sum():+.1f}R/{len(x)}" for k, x in t.r.groupby(t.t.dt.strftime('%Y-%m'))})
    q = to5(nq1())
    q15 = q.resample("15min").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    t = run(q15, ema=True, step=15)
    print("\nDoes the 15m version stand for the rule? NQ 2016 to July 2025:")
    stats("NQ 15m version, EMA", t[t.t >= pd.Timestamp(START, tz="America/New_York")].reset_index(drop=True), lambda x: 0.0001 * x.entry)
