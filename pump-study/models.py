"""Is there a pattern that holds on data it has never seen?   python models.py a:pump60 | a:crash60 | a:rest | b:win55 | ... , then   python models.py merge
one process per question, one thread each (OMP_NUM_THREADS=1): on a busy machine many threads wait for each other
a: at an ordinary minute, will a pump (or a crash) start within 60 minutes?     b: at a trigger, does it go on, does it make the board?
Fit on discovery (before 2026-07-01), scored once on the sealed half year."""
import json, sys, time
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier as HGB
from sklearn.metrics import roc_auc_score
from lib import *
from analyze import boot, read
XA = [b for b in BEFORE] + ["h_up3", "h_dn3", "btc1h", "btc24h", "breadth1h", "others1h", "fund8h", "age_d", "tv24", "hour", "dow"]
XB = XA + ["move", "rv_trig", "last_min", "up_mins", "btc_w", "rank0", "r24_0", "others15"]
gbm = lambda: HGB(max_iter=200, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0, random_state=0)


def fit(tr, te, X, y):
    """inner check on the last fifth of discovery, then refit on all of it and score the sealed part"""
    cut = np.quantile(tr.t, .8); a, b = tr[tr.t < cut - DAY], tr[tr.t >= cut]
    inner = roc_auc_score(b[y], gbm().fit(a[X], a[y]).predict_proba(b[X])[:, 1]); m = gbm().fit(tr[X], tr[y]); p = m.predict_proba(te[X])[:, 1]
    return m, p, round(float(inner), 3), round(float(roc_auc_score(te[y], p)), 3)


def dayauc(y, p, day, B=100):
    rng = np.random.default_rng(3); u = np.unique(day); g = {d: np.flatnonzero(day == d) for d in u}; o = []
    for _ in range(B):
        k = np.concatenate([g[d] for d in rng.choice(u, len(u))])
        if 0 < y[k].mean() < 1: o.append(roc_auc_score(y[k], p[k]))
    return [round(float(z), 3) for z in np.percentile(o, [2.5, 97.5])]


def draw(cols, n_disc=700_000, n_sealed=900_000):
    """a random share of the 6.8M ordinary minutes, read in pieces so that memory stays small"""
    import pyarrow.parquet as pq
    rng = np.random.default_rng(0); pf = pq.ParquetFile(DATA / "sample.parquet"); keep = []
    for x in pf.iter_batches(400_000, columns=cols):
        x = x.to_pandas(); u = rng.random(len(x)); s = x.t >= SPLIT
        keep.append(x[(x.t // DAY != 292) & np.where(s, u < n_sealed / 1.385e6, u < n_disc / 5.4e6)])
    return pd.concat(keep, ignore_index=True)


def save(name, x): json.dump(x, open(DATA / f"part_{name}.json", "w"), indent=1)


def a(what):
    f = draw(["sym", "t", "pump60", "crash60", "f60", "f1440"] + XA); tr, te = f[f.t < SPLIT - 1500], f[f.t >= SPLIT]; out = {}
    print("fit on", len(tr), "sealed", len(te), flush=True); P = {}
    for y in ([what] if what != "rest" else []):
        t = time.time(); m, p, inner, sealed = fit(tr, te, XA, y); P[y] = p; base = float(te[y].mean()); rows = []
        for q in (.1, .01, .001):
            k = p >= np.quantile(p, 1 - q); z = te[k]
            rows.append({"top": q, "n": int(k.sum()), "pump": round(float(z.pump60.mean()), 4), "crash": round(float(z.crash60.mean()), 4), "days": int((z.t // DAY).nunique()), "coins": int(z.sym.nunique()),
                         "ret60": [round(float(z.f60.mean()), 5), *map(float, boot(z.f60, z.t // DAY))], "ret1440": [round(float(z.f1440.mean()), 5), *map(float, boot(z.f1440, z.t // DAY))]})
        out[y] = {"base": round(base, 5), "auc_inner": inner, "auc_sealed": sealed, "top": rows}; print(y, json.dumps(out[y]), f"{time.time()-t:.0f}s", flush=True)
    if what != "rest": return save("a_" + what, out)
    # single states: how often a pump starts within the hour, by tenth of the state (discovery and sealed)
    out["one"] = {}
    for x in ("rv5", "rv60", "vol1h_24h", "vol24h", "r60", "r1440", "pos24", "h_since_pump", "pumps7d", "others1h", "fund8h", "btc1h"):
        e = np.unique(np.nanquantile(tr[x], np.linspace(0, 1, 11))); o = []
        for z in (tr, te):
            g = z.groupby(pd.cut(z[x], e, include_lowest=True, labels=False)); o.append([[round(float(v), 5) for v in g[y].mean()] for y in ("pump60", "crash60")])
        out["one"][x] = {"edges": [float(v) for v in e], "disc": o[0], "sealed": o[1]}
    # up or down, given that something starts
    s = f[(f.pump60 ^ f.crash60)]; m, p, i, q = fit(s[s.t < SPLIT - 1500], s[s.t >= SPLIT], XA, "pump60"); z = s[s.t >= SPLIT]; out["direction"] = {"auc_inner": i, "auc_sealed": q, "ci": dayauc(z.pump60.to_numpy(), p, (z.t // DAY).to_numpy()), "n": len(z)}; print("direction", out["direction"])
    save("a_rest", out)


def b(what):
    f = read("main"); f = f[(f.kind == 1) & f.full].copy(); out = {}
    f["win55"] = f.touch5_5 == 1; f["win1010"] = f.touch10_10 == 1; f["up60"] = f.ret60 > 0; f["up1440"] = f.ret1440 > 0; f["top10"] = f.best_rank <= 10; f["dayend10"] = f.day_rank <= 10; f["run20"] = f.mfe >= .20
    for y in [what]:
        g = f[f.touch5_5 != 0] if y == "win55" else f[f.touch10_10 != 0] if y == "win1010" else f[(f.rank0 > 10) & (f.best_rank < 9999)] if y in ("top10", "dayend10") else f
        tr, te = g[g.t < SPLIT - 1500], g[g.t >= SPLIT]; m, p, i, q = fit(tr, te, XB, y); d = (te.t // DAY).to_numpy(); r = []
        for lo, hi, n in ((0, .2, "lowest fifth"), (.2, .8, "middle"), (.8, 1.01, "highest fifth"), (.95, 1.01, "highest 5%")):
            k = (p >= np.quantile(p, lo)) & (p <= np.quantile(p, min(hi, 1))); z = te[k]; r.append({"part": n, "n": int(k.sum()), "hit": [round(float(z[y].mean()), 4), *map(float, boot(z[y].astype(float), d[k]))], "ret60": round(float(z.ret60.mean()), 5), "ret1440": round(float(z.ret1440.mean()), 5)})
        out[y] = {"n": len(te), "base": round(float(te[y].mean()), 4), "auc_inner": i, "auc_sealed": q, "ci": dayauc(te[y].to_numpy(), p, d), "parts": r}; print(y, json.dumps(out[y]), flush=True)
    save("b_" + what, out)


def merge():
    for k, names in (("a", ("pump60", "crash60", "rest")), ("b", ("win55", "win1010", "up60", "up1440", "top10", "dayend10", "run20"))):
        o = {}
        for n in names: o.update(json.load(open(DATA / f"part_{k}_{n}.json")))
        json.dump(o, open(DATA / f"model_{k}.json", "w"), indent=1)


if __name__ == "__main__":
    k, _, w = sys.argv[1].partition(":"); merge() if k == "merge" else {"a": a, "b": b}[k](w)
