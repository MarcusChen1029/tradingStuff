"""The unchanged box rules on SPX and gold: Vest candles and local Dukascopy history 2021-2026.
Run: python box-orb/other_markets.py [--fetch]   Costs = Vest round trip for $10k read on 2026-12-29 about 11:10 New York."""
import glob
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)
from backtest import BS, run, to5  # noqa: E402
from check_video import minute_exit, stats  # noqa: E402
from vest_backtest import fetch, load  # noqa: E402

NY = "America/New_York"


def history(folder):
    parts = []
    for f in sorted(glob.glob(os.path.join(BS, "bars", folder, "*.npz"))):
        z = np.load(f)
        k = z["v"] > 0
        parts.append(pd.DataFrame({x: z[x][k] for x in "ohlc"}, index=pd.to_datetime(z["t"][k], unit="s", utc=True)))
    return pd.concat(parts).sort_index()


for title, sym, name, folder, cost in (("SPX", "SPX-USD-PERP", "spx", "USA500", 0.015), ("GOLD", "GC-PERP", "gc", "XAUUSD", 0.019)):
    if "--fetch" in sys.argv:
        fetch("5m", 5, sym, name)
        fetch("15m", 15, sym, name)
    fee = lambda t: cost / 100 * t.entry
    m5, m15 = load("5m", name), load("15m", name)
    print(f"\n===== {title}, round trip {cost}%")
    for n, d in (("5m", m5), ("15m", m15)):
        ny = d.index.tz_convert(NY)
        k = (ny.hour * 60 + ny.minute >= 540) & (ny.hour * 60 + ny.minute < 960) & (ny.dayofweek < 5)
        c = pd.Series(1, index=ny.date)[k].groupby(level=0).sum()
        print(f"Vest {n}: {ny[0]:%Y-%m-%d} to {ny[-1]:%Y-%m-%d}, {len(c)} weekdays, incomplete {(c < 420 // int(n[:-1])).sum()}, flat candles {(d.h == d.l)[k].sum()}")
    m = history(folder)
    h5 = to5(m)
    ny = h5.index.tz_convert(NY)
    b = (ny.hour * 60 + ny.minute >= 540) & (ny.hour * 60 + ny.minute < 630) & (ny.dayofweek < 5)
    print(f"History: {ny[0]:%Y-%m-%d} to {ny[-1]:%Y-%m-%d}, weekdays with 9:00-10:30 candles {len(set(ny[b].date))} of {len(pd.bdate_range(ny[0].date(), ny[-1].date()))}")
    for lab, kw in (("EMA", {"ema": True}), ("SMA", {}), ("no filter", {"use_ma": False})):
        stats(f"Vest 5m rule, {lab}", run(m5, c15=m15.c, **kw), fee)
        stats(f"Vest 15m version, {lab}", run(m15, step=15, **kw), fee)
        t = run(h5, **kw)
        r = stats(f"HISTORY 5m rule, {lab}", t, fee)
        print("   by year", {int(y): f"{x.sum():+.1f}/{len(x)}" for y, x in r.groupby(t.t.dt.year)},
              "| buy/sell", {k: f"{x.mean():+.3f}/{len(x)}" for k, x in r.groupby(t.pos)},
              f"| 1m replay {minute_exit(m, t).mean():+.3f}, stop {100 * (t.risk / t.entry).median():.2f}%, break-even {100 * t.r.mean() / (t.entry / t.risk).mean():.4f}%")
    a, z = run(m5, c15=m15.c, ema=True), None
    print(a.assign(t=a.t.dt.strftime("%m-%d %H:%M"))[["t", "pos", "entry", "stop", "exit", "kind", "r"]].round(2).to_string())
