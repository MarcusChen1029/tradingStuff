"""Ten scrambles: gross result per way must be about zero, and how many cells pass by chance. Run: python flow-edges/nulls.py"""
import numpy as np
import pandas as pd

import smc
from smc import COST, P, cells, scalp, trades

rows, passed = [], []
for seed in range(1, 11):
    k = 0
    for m in COST:
        t = trades(scalp.scramble(scalp.load(m, P[m][2]), seed), m)
        rows += [dict(market=m, way=w, seed=seed, n=len(x), gross=x.net.mean() + COST[m], sd=x.net.std()) for w, x in t.groupby("way")]
        k += sum(r["n"] >= 100 and r["t"] >= 2 and r["first"] > 0 and r["second"] > 0 for r in cells(t, pd.Timestamp(P[m][1])))
    passed.append(k)
t = pd.DataFrame(rows)
g = t.groupby(["market", "way"]).gross.agg(["mean", "std"])
g["t"] = g["mean"] / g["std"] * 10 ** .5
print("gross % per trade over 10 scrambles\n", g.round(4).to_string())
print("cells passing by chance, per scramble:", passed, "average", np.mean(passed))
