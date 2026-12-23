"""How much worse than the order price does a stop order get at the news? From 1-second candles, last three months.

Order price = 1 ATR away from the price one minute before the news. Two readings, in % of the price:
close = the last trade of the second in which the price was reached; worst = the worst trade of that second.
"""
import json
import sys
from pathlib import Path

import numpy as np

import fetch_prices
import sim

DATA = Path(__file__).parent / "data"
out = {}
for m in sys.argv[1:] or ("XAU", "BTC", "QQQ"):
    z, q = np.load(DATA / f"{m}.npz"), np.load(DATA / f"{m}_1s.npz")
    ts, x, ts1, x1 = z["ts"], z["x"], q["ts"], q["x"]
    fast, slow, atr = [], [], []
    for t in fetch_prices.news(m):
        if t < ts1[0]:
            continue
        a = sim.atr15(ts, x, t - sim.MIN)
        i, j = np.searchsorted(ts1, [t - sim.MIN, t + 28 * sim.MIN])
        if not a or j - i != 29 * 60:
            continue
        w = x1[i:j]
        p = w[0, 0]
        atr.append(100 * a / p)
        for side in (1, -1):
            far, c = (w[:, 1], w[:, 3]) if side > 0 else (-w[:, 2], -w[:, 3])
            level = side * p + a
            k = sim.first(far >= level)
            if k < len(w):
                (fast if 60 <= k < 120 else slow).append((100 * max(0, c[k] - level) / p, 100 * (far[k] - level) / p))
    for name, v in (("reached in the news minute", fast), ("reached later", slow)):
        if v:
            v = np.array(v)
            print(f"{m} {name}: {len(v)} orders | close: mean {v[:, 0].mean():.4f}% 90th {np.percentile(v[:, 0], 90):.4f}% "
                  f"| worst: mean {v[:, 1].mean():.4f}% 90th {np.percentile(v[:, 1], 90):.4f}% max {v[:, 1].max():.4f}%")
    out[m] = [round(float(np.array(v)[:, 0].mean()), 4) for v in (fast, slow)]
    print(m, "1 ATR = median %.3f%% of the price" % np.median(atr))
(DATA / "slip.json").write_text(json.dumps(out))
