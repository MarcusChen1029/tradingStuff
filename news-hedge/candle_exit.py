"""Third round (SPEC.md): enter 20 or 60 seconds before the news, close everything when the news candle ends.

python candle_exit.py    -> data/candle_exit.csv and the tables
"""
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

import numpy as np

import fetch_ticks
import sim
import ticks

LEADS, HOLDS = (20, 60), (1, 5, 15)                          # seconds before the news, minutes after it
MODES = ("spread", "real")
NONE = np.empty((0, 4))


def cut(q, start, end):
    """The quotes from start to end; the first one is the quote that stands at start."""
    a, b = q.at(start), int(np.searchsorted(q.t, end, "right"))
    t = q.t[a:b].copy()
    t[0] = max(t[0], start)
    return ticks.Quotes(t, q.bid[a:b], q.ask[a:b], NONE, NONE)


def one(job):
    pair, t, kinds = job
    got = ticks.load(pair, t)
    if isinstance(got, str):
        return [], []
    q, atr = got
    day = datetime.fromtimestamp(t / 1000, ticks.NY).date().isoformat()
    rows = []
    for lead in LEADS:
        for hold in HOLDS:
            for mode in MODES:
                delay, better, cost = ticks.MODES[mode]
                c = cut(q, t - lead * 1000, t + hold * ticks.MIN + delay)
                for k in ticks.SIZES:
                    s = k * atr
                    fee = cost * (c.bid[0] + c.ask[0]) / 2 / s
                    for n in sim.NS:
                        (a, ax), (b, bx) = ticks.hedge(c, s, n, delay, better), ticks.breakout(c, s, n, delay, better)
                        rows.append([pair, t, day, kinds, lead, hold, mode, k, n, round(a - 2 * fee, 5), ax, round(b - fee * (bx != "none"), 5), bx])
    sp = q.ask - q.bid
    spreads = [pair] + [sp[q.at(t + x * 1000)] / atr for x in (-60, -20, -5, 0, 1, 5, 60, 300, 900)]
    return rows, spreads


def main():
    ev = json.loads((ticks.DATA / "events.json").read_text(encoding="utf-8"))
    use = set(fetch_ticks.news())
    jobs = [(p, e["ts"], "+".join(e["kinds"])) for p in ticks.POINT for e in ev if e["ts"] in use]
    with ProcessPoolExecutor(6) as pool:
        got = list(pool.map(one, jobs, chunksize=20))
    rows = [r for x, _ in got for r in x]
    with open(ticks.DATA / "candle_exit.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow("pair ts day kinds lead hold mode k n a a_exit b b_exit".split())
        w.writerows(rows)
    import pandas as pd
    d = pd.DataFrame(rows, columns="pair ts day kinds lead hold mode k n a a_exit b b_exit".split()).sort_values("ts", kind="stable")
    sp = pd.DataFrame([s for _, s in got if s], columns=["pair", "-60s", "-20s", "-5s", "0", "+1s", "+5s", "+1m", "+5m", "+15m"])
    print("median spread, % of 1 ATR\n", (100 * sp.groupby("pair").median()).round(1).to_string())
    print("90th percentile\n", (100 * sp.groupby("pair").quantile(.9)).round(1).to_string())
    cells = []
    for key, g in d.groupby(["pair", "lead", "hold", "mode", "k", "n"]):
        for way in "ab":
            r = g[way].to_numpy()
            m, se = sim.clustered(r, g["day"].to_numpy())
            h = len(r) // 2
            cells.append([way, *key, len(r), m, se, r[:h].mean(), r[h:].mean(), m > 1.96 * se and r[:h].mean() > 0 and r[h:].mean() > 0])
    c = pd.DataFrame(cells, columns="way pair lead hold mode k n events mean se h1 h2 ok".split())
    c.to_csv(ticks.DATA / "candle_exit_cells.csv", index=False)
    c["txt"] = c["mean"].map("{:+.2f}".format)
    for mode in MODES:
        x = c[c["mode"] == mode]
        print(f"\n== {mode}: mean R per news\n", x.pivot(index=["way", "pair", "k", "hold", "lead"], columns="n", values="txt").to_string())
        print(mode, "pass", int(x.ok.sum()), "of", len(x))
        print(x[x.ok].drop(columns="txt").round(3).to_string())
    print("\nmain cells (real, 20 s, 15 min, 1 ATR)\n", c[(c["mode"] == "real") & (c.lead == 20) & (c.hold == 15) & (c.k == 1)].drop(columns="txt").round(3).to_string())
    m = d[(d["mode"] == "real") & (d.lead == 20) & (d.hold == 15) & (d.k == 1) & (d.n == 3)]
    for p, g in m.groupby("pair"):
        print(p, "hedge exits (long/short)", (100 * g.a_exit.value_counts(normalize=True)).round(1).to_dict(), "| breakout", (100 * g.b_exit.value_counts(normalize=True)).round(1).to_dict())


if __name__ == "__main__":
    main()
