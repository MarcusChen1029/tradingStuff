"""Why the brokers give less than Dukascopy on EURUSD. python why.py <folder of news-hedge with data/>"""
import contextlib
import io
import json
import sys

import numpy as np
import pandas as pd

import score

sys.path.insert(0, sys.argv[1])
import candle_exit
import ticks

FEE = 0.00005

with contextlib.redirect_stdout(io.StringIO()):
    d = score.load()
miss = d[(d.side != 0) & (d.engine == 0) & (d.d0 != 0)]
print("platform engine without a trade:", len(miss), "| widest spread over 1 stop in", int((miss.wide > 1).sum()), "| smallest widest", miss.wide.min())
rest = d[(d.side != 0) & (d.engine != 0)]
print("with a trade:", len(rest), "| widest spread over 1 stop in", int((rest.wide > 1).sum()))

rows = []
for e in json.loads((ticks.DATA / "events.json").read_text(encoding="utf-8")):
    if not {"CPI", "NFP"} & set(e["kinds"]):
        continue
    got = ticks.load("EURUSD", e["ts"])
    if isinstance(got, str):
        continue
    q, atr = got
    s, t = 2 * atr, e["ts"]
    c = candle_exit.cut(q, t - 20_000, t + ticks.MIN + 250)
    z = c.at(t)
    sp = (c.ask - c.bid) / s
    mid = candle_exit.cut(q.mid(), t - 20_000, t + ticks.MIN)
    first = (c.t >= t) & (c.t < t + 5000)
    real, how = ticks.breakout(c, s, 3, 250)
    real -= FEE * (c.bid[0] + c.ask[0]) / 2 / s * (how != "none")     # the brokers' d250 has the fee too
    rows.append([pd.Timestamp(t, unit="ms").strftime("%Y-%m-%d"), sp[0], sp[z], sp[z:].max(), len(c.t), ticks.breakout(mid, s, 3, None)[0], real, int(first.sum())])
k = pd.DataFrame(rows, columns=["day", "sp20", "sp0", "wide", "ticks", "mid", "real", "first5"]).set_index("day")
print("\nEURUSD, share of the stop, median: 20 s before, at the news, widest in the minute; share of news with the widest over half a stop and over 1 stop; quotes in the window")
f = lambda x: f"{x.sp20.median():.3f} {x.sp0.median():.3f} {x.wide.median():.3f} | {(x.wide > .5).mean():.0%} {(x.wide > 1).mean():.0%} | {x.ticks.median():.0f}"
print("Dukascopy  ", f(k))
for b in ("icmarkets", "pepperstone"):
    g = d[(d.pair == "EURUSD") & (d.broker == b)].set_index("day")
    g = g.loc[g.index.intersection(k.index)]
    print(f"{b:11s}", f(g))
    j = g.join(k, rsuffix="_duka")
    diff = j.d250 - j.real
    for name, m in (("broker's widest spread up to half a stop", j.wide <= .5), ("over half a stop", j.wide > .5)):
        print("   ", name, int(m.sum()), "news: broker", f"{j.d250[m].mean():+.2f}", "Dukascopy", f"{j.real[m].mean():+.2f}", "difference in total R", f"{diff[m].sum():+.1f}")
x = pd.read_csv(ticks.DATA / "candle_exit.csv")
x = x[(x.pair == "EURUSD") & (x.lead == 20) & (x.hold == 1) & (x["mode"] == "real") & (x.k == 2) & (x.n == 3) & x.kinds.str.contains("CPI|NFP")].set_index("day")
print("check: Dukascopy here", f"{k.real.mean():+.4f}", "round 3", f"{x.b.mean():+.4f}", "largest difference", f"{(k.real - x.b).abs().max():.6f}")
print("Dukascopy at the mid price, no cost:", f"{k.mid.mean():+.3f}")
print("\nbroker results by the widest spread, mean R per news: up to half a stop, over half a stop")
for key, g in d.groupby(["pair", "broker"]):
    a, b = g[g.wide <= .5], g[g.wide > .5]
    print(*key, f"{a.d250.mean():+.2f} ({len(a)})  {b.d250.mean():+.2f} ({len(b)})")
