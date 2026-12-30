"""How often price returns to the body and the wick tip of the last high (up trend) or low (down trend).
Rules: SPEC.md. Run: python returns.py [n_fake] counts into returns.npz; python returns.py report writes returns.csv."""
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

from fib import HERE, MARKETS, TF, ZONES, events, flip, load, starts
from report import CTX, SCALE

NAMES = ["touch_body", "close_body", "touch_tip", "close_tip"]


@njit(cache=True)
def follow(ev, o, h, l, c):
    """Per event of an up trend: body level, then candles until the first touch of the body, close beyond the body,
    touch of the tip, close beyond the tip (-1 = not before the break), and 1 if the event finished."""
    out = np.full((len(ev), 6), -1.0)
    for e in range(len(ev)):
        i, A, B, ai = int(ev[e, 0]), ev[e, 3], ev[e, 4], int(ev[e, 5])
        body = -np.inf
        for j in range(ai, i + 1):
            body = max(body, o[j], c[j])
        out[e, 0], out[e, 5] = body, 0
        for j in range(i + 1, len(c)):
            for q, hit in enumerate((h[j] >= body, c[j] > body, h[j] >= B, c[j] > B)):
                if hit and out[e, 1 + q] < 0:
                    out[e, 1 + q] = j - i
            if c[j] > B or c[j] < A:
                out[e, 5] = 1
                break
    return out


def tables(base, grids):
    """Counts [scale, direction, context, zone, half, (n, n with a body to return to, 4 returns, 4 returns in time, body depth sum)]."""
    out = np.zeros((6, 2, 3, 5, 2, 11))
    for scale, d, (o, h, l, c), ev, ctx, half in events(base, grids):
        f = follow(ev, o, h, l, c) if d == 0 else follow(ev, -o, -l, -h, -c)
        ok = f[:, 5] == 1
        ev, f, ctx, half = ev[ok], f[ok], ctx[ok], half[ok]
        x = c[ev[:, 0].astype(int)] * (1 if d == 0 else -1)
        has = f[:, 0] > x
        t, z = f[:, 1:5], ev[:, 1].astype(int)
        use = np.stack([has, has, np.ones(len(z), bool), np.ones(len(z), bool)], 1)
        cols = [np.ones(len(z)), has, *((t > 0) & use).T, *((t > 0) & (t <= ev[:, 9:10]) & use).T,
                np.where(has, (ev[:, 4] - f[:, 0]) / (ev[:, 4] - ev[:, 3]), 0)]
        for col, v in enumerate(cols):
            np.add.at(out[scale, d], (ctx, z, half, col), v)
    return out


def rates(x):
    n, b = (np.where(x[..., i] > 0, x[..., i], np.nan) for i in (0, 1))
    return np.stack([x[..., 2 + q] / (b if q % 4 < 2 else n) for q in range(8)], -1)


def build(f):
    rows = []
    for m in MARKETS:
        R, F = f[m], f[m + "_fake"]
        for dn, sel in (("up", [0]), ("down", [1]), ("both", [0, 1])):
            r, k = R[:, sel].sum(1), F[:, :, sel].sum(2)
            q, qk, h, hk = rates(r.sum(3)), rates(k.sum(4)), rates(r), rates(k)
            for s in range(6):
                for c in range(3 if s >= 3 else 1):
                    for z in range(5):
                        x = r[s, c, z].sum(0)
                        row = dict(market=m, scale=SCALE[s], context=CTX[c] if s >= 3 else "-", direction=dn, zone=ZONES[z],
                                   n=int(x[0]), n_body=int(x[1]), body_depth=x[10] / x[1] if x[1] else np.nan)
                        for j, nm in enumerate(NAMES + [a + "_intime" for a in NAMES]):
                            mu, sd = np.nanmean(qk[:, s, c, z, j]), np.nanstd(qk[:, s, c, z, j], ddof=1)
                            dd = [h[s, c, z, t, j] - np.nanmean(hk[:, s, c, z, t, j]) for t in (0, 1)]
                            zz = (q[s, c, z, j] - mu) / sd if sd else np.nan
                            nn = x[1] if j % 4 < 2 else x[0]
                            row |= {nm: q[s, c, z, j], nm + "_fake": mu, nm + "_z": zz,
                                    nm + "_pass": bool(abs(zz) >= 3 and nn >= 100 and np.sign(dd[0]) == np.sign(dd[1]))}
                        rows.append(row)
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
    np.savez_compressed(os.path.join(HERE, "returns.npz"), **cells)


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        build(np.load(os.path.join(HERE, "returns.npz"))).round(4).to_csv(os.path.join(HERE, "returns.csv"), index=False)
    else:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
