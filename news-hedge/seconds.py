"""How far is the 1-minute answer from a 1-second replay? Last three months: 1-second candles to 28 minutes after the news, 1-minute after that."""
import sys
from pathlib import Path

import numpy as np

import fetch_prices
import sim

DATA = Path(__file__).parent / "data"
tot = {}
for m in sys.argv[1:] or ("XAU", "BTC", "QQQ"):
    z, q = np.load(DATA / f"{m}.npz"), np.load(DATA / f"{m}_1s.npz")
    ts, x, ts1, x1 = z["ts"], z["x"], q["ts"], q["x"]
    for t in fetch_prices.news(m):
        if t < ts1[0]:
            continue
        w, a = sim.window(ts, x, t), sim.atr15(ts, x, t - sim.MIN)
        i, j = np.searchsorted(ts1, [t - sim.MIN, t + 28 * sim.MIN])
        if w is None or not a or j - i != 29 * 60:
            continue
        fine = np.vstack([x1[i:j, :4], w[29:]])
        for k in (.5, 1, 2):
            for n in sim.NS:
                for name, f in (("A", sim.hedge), ("B", sim.breakout)):
                    tot.setdefault((m, name, k), []).append((f(w, k * a, n)[0], f(fine, k * a, n)[0], f(fine, k * a, n, True)[0], f(w, k * a, n, True)[0]))
for key, v in tot.items():
    v = np.array(v)
    print(key, len(v) // len(sim.NS), "news times; mean R: 1-minute careful %.3f | 1-second careful %.3f, best %.3f | 1-minute best %.3f" % tuple(v.mean(0)),
          "| same result in %.1f%%" % (100 * (np.abs(v[:, 0] - v[:, 1]) < .02).mean()))
