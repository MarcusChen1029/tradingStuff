"""Tables from counts.npz. Run: python report.py   Writes cells.csv."""
import os

import numpy as np
import pandas as pd

from fib import HERE, MARKETS, PAIRS, ZONES

SCALE = [f"big {b}" for b, _ in PAIRS] + [f"small {s} in {b}" for b, s in PAIRS]
CTX = ["with", "against", "no big trend"]


def rates(x):
    """x[..., 7] counts -> continue, break, range, continue first or later among finished."""
    n = np.where(x[..., 0] > 0, x[..., 0], np.nan)
    done = x[..., 1] + x[..., 2] + x[..., 4] + x[..., 5]
    return np.stack([x[..., 1] / n, x[..., 2] / n, x[..., 3] / n, (x[..., 1] + x[..., 4]) / np.where(done > 0, done, np.nan)], -1)


def build(f):
    rows = []
    for m in MARKETS:
        R, F = f[m], f[m + "_fake"]
        for dname, sel in (("both", [0, 1]), ("up", [0]), ("down", [1])):
            r, k = R[:, sel].sum(1), F[:, :, sel].sum(2)          # scale, ctx, zone, half, 7
            q, qk = rates(r.sum(3)), rates(k.sum(4))
            h, hk = rates(r), rates(k)
            for s in range(6):
                for c in range(3 if s >= 3 else 1):
                    for z in range(5):
                        x = r[s, c, z].sum(0)
                        row = dict(market=m, scale=SCALE[s], context=CTX[c] if s >= 3 else "-", direction=dname, zone=ZONES[z], n=int(x[0]))
                        for j, nm in enumerate(("cont", "brk", "rng", "final_cont")):
                            mu, sd = np.nanmean(qk[:, s, c, z, j]), np.nanstd(qk[:, s, c, z, j], ddof=1)
                            row |= {nm: q[s, c, z, j], nm + "_fake": mu, nm + "_z": (q[s, c, z, j] - mu) / sd if sd else np.nan}
                            d = [h[s, c, z, t, j] - np.nanmean(hk[:, s, c, z, t, j]) for t in (0, 1)]
                            row |= {nm + "_d1": d[0], nm + "_d2": d[1]}
                        row["theory"] = x[6] / x[0] if x[0] else np.nan
                        rows.append(row)
    d = pd.DataFrame(rows)
    for nm in ("cont", "brk", "rng", "final_cont"):
        d[nm + "_pass"] = (d[nm + "_z"].abs() >= 3) & (d.n >= 100) & (np.sign(d[nm + "_d1"]) == np.sign(d[nm + "_d2"]))
    return d


if __name__ == "__main__":
    f = np.load(os.path.join(HERE, "counts.npz"))
    d = build(f)
    d.round(4).to_csv(os.path.join(HERE, "cells.csv"), index=False)
    b = d[d.direction == "both"]
    pc = lambda v: "  -  " if np.isnan(v) else f"{100 * v:5.1f}"
    for s in SCALE:
        for c in b[b.scale == s].context.unique():
            print(f"\n== {s} | {c}   continue/break/range % (fake)  n  [z cont, brk, rng]")
            for m in MARKETS:
                for _, x in b[(b.scale == s) & (b.context == c) & (b.market == m)].iterrows():
                    print(f"{m:5}{x.zone:>10} {pc(x.cont)}/{pc(x.brk)}/{pc(x.rng)} ({pc(x.cont_fake)}/{pc(x.brk_fake)}/{pc(x.rng_fake)}) n={x.n:6} "
                          f"[{x.cont_z:+.1f} {x.brk_z:+.1f} {x.rng_z:+.1f}] final {pc(x.final_cont)} ({pc(x.final_cont_fake)}) {'*' if x.cont_pass or x.brk_pass or x.rng_pass else ''}")
    print("\nCells passing, all zones, both directions; and how many a fake history passes")
    one = lambda i: build({k: (f[k[:]] if k.endswith("_fake") else f[k + "_fake"][i]) for k in f.files})
    for nm in ("cont", "brk", "rng", "final_cont"):
        ok = b[b.n >= 100]
        print(nm, int(ok[nm + "_pass"].sum()), "of", len(ok), "| up:", int((ok[nm + "_pass"] & (ok[nm + "_z"] > 0)).sum()))
    fk = [one(i) for i in range(3)]
    for nm in ("cont", "brk", "rng", "final_cont"):
        print("fake", nm, [int(x[x.direction == "both"][nm + "_pass"].sum()) for x in fk])
