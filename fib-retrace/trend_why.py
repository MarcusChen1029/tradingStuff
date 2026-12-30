"""Why waiting for the zone costs money: results of trends that never gave the 38.2-61.8% pullback against those that did. Before cost."""
import numpy as np
import pandas as pd

import trend as T
from fib import atr, scan

rows = []
for ms in T.A.values():
    for m in ms:
        c, _ = T.futures(m)
        x, d = c.to_numpy(float), c.diff().to_numpy()
        sd = c.diff().ewm(span=33, min_periods=33).std().to_numpy()
        at = atr(x, x, x)
        for k in T.SPEEDS:
            for w in (1, -1):
                st, ev, _ = scan(w * x, w * x, w * x, at, T.EDGES, k)
                on = np.r_[False, st, False]
                a, b = np.flatnonzero(on[1:] & ~on[:-1]), np.flatnonzero(~on[1:] & on[:-1])
                z = ev[ev[:, 1] == 1, 0].astype(int)
                for i, j in zip(a, b):
                    if i < T.WARM or j + 1 >= len(x):
                        continue
                    q = z[(z >= i) & (z < j)]
                    pay = lambda s: float(np.nansum(w * d[s + 2:j + 2] / sd[s:j]))       # daily risk units, traded one close late
                    rows.append((m, k, w, c.index[i], len(q) > 0, j - i, pay(i), pay(q[0]) if len(q) else 0.0))
r = pd.DataFrame(rows, columns=["market", "speed", "dir", "start", "zone", "days", "all", "after"])
for nm, g in (("before 2010", r[r.start < T.SPLIT]), ("2010 on", r[r.start >= T.SPLIT])):
    print(nm, "trends", len(g))
    print(g.groupby("zone").agg(trends=("all", "size"), days=("days", "mean"), sum_from_start=("all", "sum"), mean_from_start=("all", "mean"),
                                sum_from_zone=("after", "sum"), won=("all", lambda v: (v > 0).mean())).round(2).to_string())
r.groupby([r.start >= T.SPLIT, "market", "zone"])[["all", "after"]].agg(["size", "sum", "mean"]).round(3).to_csv(f"{T.HERE}/trend_why.csv")
