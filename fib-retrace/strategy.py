"""Trades built from the Fibonacci odds. Rules: SPEC.md.
Run: python strategy.py [n_fake] writes strategy.csv (all cells) and strategy_chance.csv (passes per coin-flip history);
python strategy.py [n_fake] more does the markets and months added later (strategy_more*.csv)."""
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

from fib import HERE, MARKETS, MORE, PAIRS, TF, ZONES, both, context, flip, load, resample, starts
from report import CTX, SCALE

RULES = ["body", "tip", "close", "fade"]
COSTS = (0.02, 0.10)


@njit(cache=True)
def trades(ev, zone, rule, o, h, l, c):
    """Prices of an up trend (mirrored for a down trend). Rows: entry bar, exit bar, gross % of the entry price.
    Rules 0 body, 1 tip, 2 close, 3 fade. One position at a time."""
    out = np.zeros((len(ev), 3))
    n, busy = 0, -1
    for e in range(len(ev)):
        i = int(ev[e, 0])
        if ev[e, 1] != zone or i < busy:
            continue
        A, B, x = ev[e, 3], ev[e, 4], c[i]
        goal = B
        if rule == 0:
            goal = -np.inf
            for j in range(int(ev[e, 5]), i + 1):
                goal = max(goal, o[j], c[j])
            if goal <= x:                   # already at the body: nothing to aim for
                continue
        busy = len(c)
        for j in range(i + 1, len(c)):
            p = np.nan
            if rule == 3:
                if c[j] > B:
                    p = c[j]
                elif l[j] < A:
                    p = A
            elif c[j] < A:
                p = c[j]
            elif rule == 2:
                if c[j] > B:
                    p = c[j]
            elif h[j] > goal:
                p = goal
            if not np.isnan(p):
                g = 100 * (p - x) / abs(x)
                out[n, 0], out[n, 1], out[n, 2] = i, j, -g if rule == 3 else g
                n += 1
                busy = j
                break
    return out[:n]


def trend_trades(state, c, want):
    """In at the close that starts a trend, out at the close that ends it."""
    on = np.r_[False, state == want, False]
    a, b = np.flatnonzero(on[1:] & ~on[:-1]), np.flatnonzero(~on[1:] & on[:-1])
    k = b < len(c)
    a, b = a[k], b[k]
    return np.stack([a, b, want * 100 * (c[b] / c[a] - 1)], 1).astype(float)


def stats(t, drift, n):
    """Per half: count, mean gross %, spread, mean % the market itself drifted over the time held (in trade direction)."""
    out = np.full((2, 4), np.nan)
    for s in (0, 1):
        x = t[(t[:, 0] >= n // 2) == s]
        out[s, 0] = len(x)
        if len(x) > 1:
            out[s, 1:] = x[:, 2].mean(), x[:, 2].std(ddof=1), (drift[s] * (x[:, 1] - x[:, 0])).mean()
    return out


def cells(base, grids):
    """One row per cell: (scale, context, direction, zone or -1, rule or 4), and its stats by half."""
    bars = {tf: resample(*base, grids[tf][0]) for tf in grids}
    res = {tf: both(bars[tf]) for tf in grids}
    keys, rows = [], []
    for p, (big, small) in enumerate(PAIRS):
        for scale, tf in ((p, big), (p + 3, small)):
            o, h, l, c = bars[tf]
            state, close, n = res[tf][0], grids[tf][1], len(c)
            r = 100 * np.diff(np.log(c))
            up = np.array([r[:n // 2].mean(), r[n // 2:].mean()])
            for d in (0, 1):
                ev, q = res[tf][1 + d], ((o, h, l, c) if d == 0 else (-o, -l, -h, -c))
                w = 1 if d == 0 else -1
                tr = trend_trades(state, c, w)
                where = lambda i: context(res[big][0], grids[big][1], close[i], d) if scale >= 3 else np.zeros(len(i), int)
                ce, ct = where(ev[:, 0].astype(int)), where(tr[:, 0].astype(int))
                for x in range(2 if scale >= 3 else 1):
                    e = ev[ce == x]
                    for z in range(5):
                        for k in range(4):
                            keys.append((scale, x, d, z, k))
                            rows.append(stats(trades(e, z, k, *q), up * (-w if k == 3 else w), n))
                    keys.append((scale, x, d, -1, 4))
                    rows.append(stats(tr[ct == x], up * w, n))
    return keys, np.stack(rows)


def net_t(s, cost, less_drift=False):
    """Mean after cost and its t value, per cell and half."""
    m = s[..., 1] - cost - (s[..., 3] if less_drift else 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return m, m / (s[..., 2] / np.sqrt(s[..., 0]))


def picked(s, cost=COSTS[0]):
    """Good in the first half; good in both halves."""
    _, t = net_t(s, cost)
    ok = (s[..., 0] >= 50) & (t >= 2)
    return ok[..., 0], ok.all(-1)


def main(n, markets=MARKETS, name="strategy"):
    rows, chance = [], []
    for m in markets:
        t0 = time.time()
        d = load(m)
        base = tuple(d[x].to_numpy(float) for x in "ohlc")
        grids = {tf: starts(d.index, tf, m) for tf in TF}
        keys, s = cells(base, grids)
        use = np.array([m != "WTI_1H" or k[0] < 4 for k in keys])         # hourly candles: nothing below 1H
        s[~use] = np.nan
        first, passed = picked(s)
        net = {k: net_t(s, *k) for k in ((COSTS[0], False), (COSTS[1], False), (COSTS[0], True))}
        for i, (scale, x, dr, z, k) in enumerate(keys):
            if not use[i]:
                continue
            row = dict(market=m, scale=SCALE[scale], context=CTX[x] if scale >= 3 else "-", trend=("up", "down")[dr],
                       zone=ZONES[z] if z >= 0 else "-", rule=(RULES + ["trend"])[k], picked=first[i], passed=passed[i])
            for a in (0, 1):
                row |= {f"n{a + 1}": int(s[i, a, 0]), f"gross{a + 1}": s[i, a, 1]}
                for (cost, dd), (mean, t) in net.items():
                    nm = f"{'drift_' if dd else ''}{cost:.2f}_{a + 1}"
                    row |= {"net_" + nm: mean[i, a], "t_" + nm: t[i, a]}
            rows.append(row)
        for f in range(n):
            q = cells(flip(*base, 1000 + f), grids)[1]
            q[~use] = np.nan
            a, b = picked(q)
            chance.append(dict(market=m, history=f, picked=int(a.sum()), passed=int(b.sum())))
        print(f"{m}: {d.index[0]} to {d.index[-1]}, {len(d)} candles, {use.sum()} cells, picked {first.sum()}, passed {passed.sum()}, {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).round(4).to_csv(os.path.join(HERE, name + ".csv"), index=False)
    pd.DataFrame(chance).to_csv(os.path.join(HERE, name + "_chance.csv"), index=False)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 50, *((MORE, "strategy_more") if "more" in sys.argv else ()))
