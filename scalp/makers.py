"""Family L of SPEC.md: limit order fades with a limit target. Run: python scalp/makers.py [null]"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import pandas as pd
import scalp as S
from numba import njit


@njit(cache=True)
def run(o, h, l, c, t, s, ok, k, back, wait, stop, half, late=0, thru=2e-5):
    """One position at a time. Returns entry candle, signal candle, net % return, exit kind (0 target, 1 time, 2 stop)."""
    ent = [0 for _ in range(0)]; src = [0 for _ in range(0)]; net = [0. for _ in range(0)]; kind = [0 for _ in range(0)]
    i, n = 0, len(c)
    while i < n - 70:
        if (t[i] + 60) % 300 or not ok[i] or t[i + 5] - t[i] != 300:
            i += 1
            continue
        dn = up = False
        w = k * s[i] * 5 ** .5
        b, a, f = c[i] * (1 - w), c[i] * (1 + w), -1
        for j in range(i + 1 + late, i + 6):
            dn, up = l[j] < b * (1 - thru), h[j] > a * (1 + thru)
            if dn or up:
                f = j
                break
        if f < 0:
            i += 5
            continue
        if dn and up:                                               # both sides in one minute: a loss of the full way across
            ent.append(f); src.append(i); net.append(-200 * w); kind.append(2)
            i = f + 1
            continue
        d = 1. if dn else -1.
        px = b if dn else a                                         # no better price than the order, even through a gap
        tg = px + back * (c[i] - px)
        st = px * (1 - d * w)
        r, q, x = 0., -1, f
        while True:
            if stop and ((d > 0 and l[x] <= st) or (d < 0 and h[x] >= st)):
                p = st if x == f else (min(st, o[x]) if d > 0 else max(st, o[x]))
                r, q = d * (p / px - 1) * 100 - half, 2
                break
            if x > f and ((d > 0 and h[x] > tg * (1 + thru)) or (d < 0 and l[x] < tg * (1 - thru))):
                r, q = d * (tg / px - 1) * 100, 0
                break
            if x + 1 >= n or t[x + 1] - t[f] > wait * 60 or t[x + 1] - t[x] > 300:
                r, q = d * (c[x] / px - 1) * 100 - half, 1
                break
            x += 1
        ent.append(f); src.append(i); net.append(r); kind.append(q)
        i = x + 1
    return np.array(ent), np.array(src), np.array(net), np.array(kind)


def cells(K, mult=1.):
    for k in (3, 4, 5, 6):
        for back in (.5, 1.):
            for wait in (15, 30, 60):
                for stop in (False, True):
                    for sn in ["All day"] + S.SESS:
                        ok = K.sess >= 0 if sn == "All day" else K.sess == S.SESS.index(sn)
                        e, src, net, kind = run(K.o, K.h, K.l, K.c, K.t, K.s, ok, float(k), back, wait, stop, mult * S.COST[K.m] / 2)
                        if len(e):
                            yield f"L k{k} back{back} {wait}m {'stop' if stop else 'nostop'} | {sn}", e, net, kind


def main(mode=""):
    rows = []
    for m in S.COST:
        K = S.Market(m, S.P[m][2], mode)
        for name, e, net, kind in cells(K):
            a, b, _ = S.splits(m, K.t[e])
            x, y = S.tstat(net[a], K.day[e][a]), S.tstat(net[b], K.day[e][b])
            rows.append(dict(market=m, cell=name, n1=x["n"], mean1=x["mean"], t1=x["t"], win1=x["win"], n2=y["n"], mean2=y["mean"], t2=y["t"], win2=y["win"], worst=net.min(), target=(kind == 0).mean()))
        print(m, flush=True)
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(HERE, "makers_null.csv" if mode else "makers.csv"), index=False, float_format="%.5f")
    p1 = (d.n1 >= 100) & (d.mean1 > 0) & (d.t1 >= 2.5)
    p2 = p1 & (d.n2 >= 50) & (d.mean2 > 0) & (d.t2 >= 1.5)
    k = d[(d.n1 >= 100) & (d.n2 >= 50)]
    print(f"{mode or 'real'}: cells {len(d)}, pass search {p1.sum()}, positive in check {(p1 & (d.mean2 > 0)).sum()}, pass both {p2.sum()}; mean t search {k.t1.mean():+.2f}, check {k.t2.mean():+.2f}")
    print(k.groupby("market")[["mean1", "t1", "mean2", "t2"]].median().round(3).to_string())
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
    if p2.any():
        print(d[p2].groupby("market").size().to_dict())
        print(d[p2].sort_values("t2", ascending=False).round(4).groupby("market").head(6).to_string())


if __name__ == "__main__":
    main(*sys.argv[1:])
