"""What the trades themselves looked like in the 30 minutes before the move (from tape.py)."""
import json
import numpy as np, pandas as pd
from lib import *
from analyze import auc, read
d = pd.read_parquet(DATA / "tape.parquet"); d = d[d.fresh]; out = {"n": {str(k): int(v) for k, v in d.groupby("kind").ev.nunique().items()}, "series": {}, "auc": {}}
P = {c: d.pivot(index="ev", columns="k", values=c) for c in ("trades", "usd", "buy", "biggest", "px")}; K = d.groupby("ev").kind.first()
def f(a, b):
    u, y, t, g = (P[c].loc[:, a:b - 1] for c in ("usd", "buy", "trades", "biggest"))
    return pd.DataFrame({"buy_share": y.sum(axis=1) / u.sum(axis=1), "imbalance": (2 * y.sum(axis=1) - u.sum(axis=1)) / u.sum(axis=1), "per_trade": u.sum(axis=1) / t.sum(axis=1), "biggest_share": g.max(axis=1) / u.sum(axis=1)})
for a, b, n in ((-30, 0, "30 min"), (-10, 0, "10 min"), (-5, 0, "5 min"), (-2, 0, "2 min"), (0, 5, "the move")):
    x = f(a, b); r = {}
    for c in x: q = {k: x[c][K == k] for k in (1, -1, 2)}; r[c] = {"pump": round(float(q[1].median()), 4), "crash": round(float(q[-1].median()), 4), "usual": round(float(q[2].median()), 4), "auc_pump": round(float(auc(q[1], q[2])), 3), "auc_crash": round(float(auc(q[-1], q[2])), 3), "auc_dir": round(float(auc(q[1], q[-1])), 3)}
    acc = (P["trades"].loc[:, a:b - 1].sum(axis=1) + 1) / (b - a) / ((P["trades"].loc[:, -30:-16].sum(axis=1) + 1) / 15) if a > -16 else None
    if acc is not None: q = {k: acc[K == k] for k in (1, -1, 2)}; r["trades_vs_earlier"] = {"pump": round(float(q[1].median()), 3), "crash": round(float(q[-1].median()), 3), "usual": round(float(q[2].median()), 3), "auc_pump": round(float(auc(q[1], q[2])), 3), "auc_crash": round(float(auc(q[-1], q[2])), 3), "auc_dir": round(float(auc(q[1], q[-1])), 3)}
    out["auc"][n] = r; print(n); [print("  ", c, v) for c, v in r.items()]
for k, n in ((1, "pump"), (-1, "crash"), (2, "usual")):
    e = K.index[K == k]; out["series"][n] = {"buy_share": [round(float(x), 3) for x in (P["buy"].loc[e].sum() / P["usd"].loc[e].sum())], "buy_share_med": [round(float(x), 3) for x in (P["buy"].loc[e] / P["usd"].loc[e]).median()], "trades": [float(x) for x in P["trades"].loc[e].median()]}
json.dump(out, open(DATA / "tape.json", "w"), indent=1)
