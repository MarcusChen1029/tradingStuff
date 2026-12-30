"""How deep each pullback goes, "none" included: per new high and per leg. Rules: SPEC.md.
Run: python depth.py [n_fake] counts into depth.npz; python depth.py report writes depth.csv."""
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

from fib import EDGES, HERE, MARKETS, TF, ZONES, events, flip, load, starts
from report import CTX, SCALE

GROUPS = ["none"] + ZONES + ["broken"]
VIEWS = ["per high", "per leg"]


@njit(cache=True)
def deepest(highs, h, c, edges):
    """Group of the deepest close after every high of an up trend: 0 none, 1-5 zones, 6 broken, -1 still open."""
    out = np.full(len(highs), -1)
    for e in range(len(highs)):
        i, A, B = int(highs[e, 0]), highs[e, 3], highs[e, 4]
        low = c[i]
        for j in range(i + 1, len(c)):
            if c[j] < A:
                out[e] = 6
                break
            if h[j] > B:
                out[e] = min(np.searchsorted(edges, (B - low) / (B - A), side="right"), 5)
                break
            low = min(low, c[j])
    return out


def legs(highs, g):
    """First row of every leg, and the group of its deepest pullback (-1 if one of its highs is still open)."""
    if not len(highs):
        return np.zeros(0, int), np.zeros(0, int)
    s = np.flatnonzero(np.r_[True, np.diff(highs[:, 1]) != 0])
    return s, np.where(np.minimum.reduceat(g, s) < 0, -1, np.maximum.reduceat(g, s))


def tables(base, grids):
    """Counts [scale, direction(up, down), context, view, half, group]."""
    out = np.zeros((6, 2, 3, 2, 2, 7))
    for scale, d, (_, h, l, c), hs, ctx, half in events(base, grids, what=2):
        g = deepest(hs, h, c, EDGES) if d == 0 else deepest(hs, -l, -c, EDGES)
        s, gl = legs(hs, g)
        for view, (x, y, q) in enumerate(((ctx, half, g), (ctx[s], half[s], gl))):
            ok = q >= 0
            np.add.at(out[scale, d], (x[ok], view, y[ok], q[ok]), 1)
    return out


def share(x):
    n = x.sum(-1, keepdims=True)
    return x / np.where(n > 0, n, np.nan)


def build(f):
    rows = []
    for m in MARKETS:
        R, F = f[m], f[m + "_fake"]
        q, qk, h, hk = share(R.sum(4)), share(F.sum(5)), share(R), share(F)
        for s in range(6):
            for d in range(2):
                for x in range(3 if s >= 3 else 1):
                    for v in range(2):
                        n = int(R[s, d, x, v].sum())
                        for g in range(7):
                            mu, sd = np.nanmean(qk[:, s, d, x, v, g]), np.nanstd(qk[:, s, d, x, v, g], ddof=1)
                            z = (q[s, d, x, v, g] - mu) / sd if sd else np.nan
                            dd = [h[s, d, x, v, t, g] - np.nanmean(hk[:, s, d, x, v, t, g]) for t in (0, 1)]
                            rows.append(dict(market=m, scale=SCALE[s], context=CTX[x] if s >= 3 else "-", direction=("up", "down")[d],
                                             view=VIEWS[v], deepest=GROUPS[g], n=n, count=int(R[s, d, x, v, :, g].sum()),
                                             share=q[s, d, x, v, g], fake=mu, z=z,
                                             differs=bool(abs(z) >= 3 and n >= 100 and np.sign(dd[0]) == np.sign(dd[1]))))
    return pd.DataFrame(rows)


def main(n):
    cells = {}
    for m in MARKETS:
        t0 = time.time()
        d = load(m)
        base = tuple(d[x].to_numpy(float) for x in "ohlc")
        grids = {tf: starts(d.index, tf, m) for tf in TF}
        cells[m] = tables(base, grids)
        cells[m + "_fake"] = np.stack([tables(flip(*base, 1000 + s), grids) for s in range(n)])
        print(f"{m}: {len(d)} 5m candles, {time.time() - t0:.0f}s", flush=True)
    np.savez_compressed(os.path.join(HERE, "depth.npz"), **cells)


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        build(np.load(os.path.join(HERE, "depth.npz"))).round(4).to_csv(os.path.join(HERE, "depth.csv"), index=False)
    else:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
