"""Summarise recorded Vest spreads. Run: python box-orb/vest_cost.py"""
import glob
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ["ms", "sym", "bid", "ask", "b10", "s10", "b50", "s50", "b100", "s100"]
TAKER = {"NDX": 0.0025, "QQQ": 0.01}  # % per fill, from /v3/exchangeInfo

d = pd.concat([pd.read_csv(f, names=COLS) for f in sorted(glob.glob(os.path.join(HERE, "data", "vest", "*.csv")))], ignore_index=True)
d["t"] = pd.to_datetime(d.ms, unit="ms", utc=True).dt.tz_convert("America/New_York")
d["mid"] = (d.bid + d.ask) / 2
d["day"] = d.t.dt.date
hm = d.t.dt.hour * 60 + d.t.dt.minute
sec = (d.t.dt.minute % 5) * 60 + d.t.dt.second
WIN = {"09:30-09:35": (hm >= 570) & (hm < 575), "09:35-10:30": (hm >= 575) & (hm < 630),
       "entry moments (5 s after a 5m close)": (hm >= 575) & (hm <= 630) & (sec < 5), "10:30-16:00": (hm >= 630) & (hm < 960)}
for (day, s), g in d.groupby(["day", "sym"]):
    for w, k in WIN.items():
        x = g[k.loc[g.index]]
        if len(x) == 0:
            continue
        sp = 100 * (x.ask - x.bid) / x.mid
        line = f"{day} {s} {w:38s} n={len(x):6d} spread median {(x.ask - x.bid).median():.2f} = {sp.median():.4f}% p95 {sp.quantile(.95):.4f}% max {sp.max():.4f}%"
        for z in (10, 50, 100):
            c = 100 * np.maximum(x[f"b{z}"], x[f"s{z}"]) / x.mid
            both = 100 * (x[f"b{z}"] + x[f"s{z}"]) / x.mid
            line += f" | ${z}k round trip incl. fee {both.median() + 2 * TAKER[s]:.4f}% p95 {both.quantile(.95) + 2 * TAKER[s]:.4f}% too thin {100 * c.isna().mean():.0f}%"
        print(line)
