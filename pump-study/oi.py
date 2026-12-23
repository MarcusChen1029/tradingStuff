"""Open interest, taker buying and the long/short head count in the hours before a move (last ~60 days, live coins only).
OKX does not say whether an hourly value belongs to the start or the end of its hour, so only hours that ended before the move began are used."""
import json, sys
import numpy as np, pandas as pd
from lib import *
from analyze import auc, boot, read
f = read("main"); f = f[f.kind != 0]; K = {}
for k, col in (("oi", "oi_ccy"), ("taker", None), ("ls", "ls")):
    p = DATA / f"{k}.parquet"
    if p.exists(): K[k] = pd.read_parquet(p)
HAVE = set(K["oi"].inst.unique()); t0 = int((K["oi"].ts.min() - T0) // 60000); f = f[(f.t >= t0 + 9 * DAY) & (f.sym.isin([k for k, s in enumerate(SYM) if s in HAVE]))].copy(); f["s"] = np.where(f.kind == 2, f.t, f.t - 5); H = N // 60
def wide(d, c):
    a = np.full((len(SYM), H), np.nan); i = d.inst.map({s: k for k, s in enumerate(SYM)}); h = ((d.ts - T0) // 3600000).astype(int); ok = i.notna() & (h >= 0) & (h < H); a[i[ok].astype(int), h[ok]] = d.loc[ok, c]; return a
h = (f.s.to_numpy() + 1) // 60 - 1; i = f.sym.to_numpy()                 # last hour that had ended at s
o = wide(K["oi"], "oi_ccy"); lag = lambda a, n: a[i, np.maximum(h - n, 0)]
for n in (1, 4, 24, 168): f[f"oi_chg{n}h"] = lag(o, 0) / lag(o, n) - 1
u = wide(K["oi"], "oi_usd"); f["oi_to_turnover"] = lag(u, 0) / f.tv24
if "taker" in K:
    b, s_ = wide(K["taker"], "buy"), wide(K["taker"], "sell")
    for n in (1, 4, 24): B = sum(lag(b, q) for q in range(n)); Q = sum(lag(s_, q) for q in range(n)); f[f"buy_share{n}h"] = B / (B + Q)
if "ls" in K:
    r = wide(K["ls"], "ls"); f["ls_ratio"] = lag(r, 0); f["ls_chg24h"] = lag(r, 0) / lag(r, 24) - 1
cols = [c for c in f.columns if c.startswith(("oi_", "buy_share", "ls_"))]; out = {"n": {str(k): int(v) for k, v in f.kind.value_counts().items()}, "days": int(f.t.max() // DAY - f.t.min() // DAY + 1)}
print(out)
fr = f.fresh.astype(bool)                                                # states before: only starts with no 3% move in the 4 h before
for c in cols:
    p, q, z = (f.loc[(f.kind == k) & fr, c].replace([np.inf, -np.inf], np.nan) for k in (1, -1, 2))
    out[c] = {"pump": float(p.median()), "crash": float(q.median()), "usual": float(z.median()), "auc_pump": round(auc(p, z), 3), "auc_crash": round(auc(q, z), 3), "auc_dir": round(auc(p, q), 3)}; print(f"{c:<16}", out[c])
g = f[(f.kind == 1) & f.full]; out["after_by_oi"] = {}                    # does the pump go on more often if OI had been building?
for c in ("oi_chg4h", "oi_chg24h", "buy_share4h", "ls_ratio"):
    if c in g:
        g2 = g.dropna(subset=[c]); e = pd.qcut(g2[c], 3, labels=["low", "mid", "high"]); out["after_by_oi"][c] = {n: {"n": len(x), "touch5_5": round(float((x.touch5_5 == 1).sum() / (x.touch5_5 != 0).sum()), 3), "up60": round(float(np.nanmean(up(x.ret60))), 3), "ret1440": round(float(x.ret1440.mean()), 4)} for n, x in g2.groupby(e, observed=True)}; print(c, out["after_by_oi"][c])
json.dump(out, open(DATA / "oi_result.json", "w"), indent=1)
