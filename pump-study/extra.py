"""Three closer looks: the ladder (already up M%, does another +5% come before -5%?), the moment a coin enters the top 10, and the average minute-by-minute path."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from lib import *
from analyze import read
UP, DN = np.array([a / 100 for a, _ in TOUCH]), np.array([b / 100 for _, b in TOUCH]); STEPS = (3, 5, 8, 10, 15, 20, 30, 50, 75, 100); PRE, POST = 120, 240


@njit(cache=True)
def rungs(c, ts, W, steps, look=1440):
    """first minute (close) at which the coin is up steps[k] from the start price of its event, within 24 h and before it has fallen back to the start price"""
    out = np.full((len(ts), len(steps)), -1, np.int64); n = len(c)
    for a in range(len(ts)):
        p = c[ts[a] - W]; k = 0
        for t in range(ts[a], min(n, ts[a] + look)):
            if not c[t] == c[t]: continue
            if t > ts[a] and c[t] <= p: break
            while k < len(steps) and c[t] / p - 1 >= steps[k]: out[a, k] = t; k += 1
            if k == len(steps): break
    return out


def one(job):
    i, ts, kind, qt, fr = job; c, v, o, h, l = load(i); rows = []
    up = ts[kind == 1]; R = rungs(c, up, 5, np.array(STEPS) / 100)
    for k, s in enumerate(STEPS):
        ok = R[:, k] >= 0; t = R[ok, k]
        if len(t):
            e, ret, touch, tt, both, mfe, mae, mb, tp, full = outcome(c, o, h, l, t, UP, DN, np.array(HOR)); rows += [("rung", i, s, int(a), int(x), int(z), float(r[3]), float(r[6]), float(m), float(d), bool(f)) for a, x, z, r, m, d, f in zip(t, touch[:, 1], touch[:, 2], ret, mfe, mae, full)]
    rk = np.load(DATA / "rank.npy", mmap_mode="r")[i].astype(int); ok, tv = state(c, v, int(np.argmax(~np.isnan(c))))
    for K in (3, 10):                                     # enters the top K after at least 24 h outside it
        inn = rk <= K; idx = np.flatnonzero(inn); idx = idx[(idx > 288) & (np.diff(idx, prepend=-10**6) > 288)]; t = idx * G + G - 1; t = t[(t < N - 1) & ok[t] & (tv[t] >= 1e6)]
        if len(t):
            e, ret, touch, tt, both, mfe, mae, mb, tp, full = outcome(c, o, h, l, t, UP, DN, np.array(HOR)); rows += [(f"enter{K}", i, round(float(c[a] / c[a - 1440] - 1) * 100, 2), int(a), int(x), int(z), float(r[3]), float(r[6]), float(m), float(d), bool(f)) for a, x, z, r, m, d, f in zip(t, touch[:, 1], touch[:, 2], ret, mfe, mae, full)]
    paths = []
    for k, tt_ in ((1, ts[(kind == 1) & fr]), (-1, ts[(kind == -1) & fr]), (0, qt)):   # only starts with no 3% move in the 4 h before
        off = 5 if k else 0                               # minute 0 = last minute before the move
        for t in tt_:
            s = t - off
            if s - 1440 - PRE < 0 or s + POST >= N: continue
            base = np.nanmean(v[s - 1440:s - 60]); paths.append((k, t, i, (c[s - PRE:s + POST + 1] / c[s] - 1).astype("f4"), (v[s - PRE:s + POST + 1] / base).astype("f4") if base > 0 else np.full(PRE + POST + 1, np.nan, "f4")))
    return rows, paths


if __name__ == "__main__":
    f = read("main", ["sym", "t", "kind", "best_rank", "rank0", "mfe", "touch5_5", "fresh"]); f["fresh"] = f.fresh.astype(bool); jobs = []
    for i, g in f.groupby("sym"): q = g[(g.kind == 2) & g.fresh]; e = g[g.kind.abs() == 1]; jobs.append((int(i), e.t.to_numpy(), e.kind.to_numpy(), q.t.sample(min(len(q), 60), random_state=1).to_numpy(), e.fresh.to_numpy()))
    with ProcessPoolExecutor(5) as ex: Q = list(ex.map(one, jobs, chunksize=4))
    d = pd.DataFrame([r for q, _ in Q for r in q], columns=["what", "sym", "lvl", "t", "t55", "t1010", "ret60", "ret1440", "mfe", "mae", "full"]); d.to_parquet(DATA / "ladder.parquet")
    P = [p for _, q in Q for p in q]; kind, t, sym = (np.array([p[k] for p in P]) for k in range(3)); np.savez(DATA / "paths.npz", kind=kind, t=t, sym=sym, price=np.stack([p[3] for p in P]), vol=np.stack([p[4] for p in P])); print("rows", len(d), "paths", len(P))
