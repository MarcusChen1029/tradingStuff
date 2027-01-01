"""Second version of all rules, written from SPEC.md and SPEC-BRAD.md with plain loops, long and short apart. Compares order by order on scrambled prices.
Run: python smc-full/recount.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules
import scalp

MIN, H24 = pd.Timedelta("1min"), pd.Timedelta("24h")


class Chart:
    def __init__(s, x, k):
        g = x.groupby(x.utc // (60 * k))
        b = g.agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), i0=("i", "first"), i1=("i", "last"))
        s.start, s.o, s.h, s.l, s.c, s.i0, s.i1 = (b.index * 60 * k).values, b.o.values, b.h.values, b.l.values, b.c.values, b.i0.values, b.i1.values
        pc = np.r_[s.c[0], s.c[:-1]]
        s.atr = pd.Series(np.maximum(s.h, pc) - np.minimum(s.l, pc)).rolling(14).mean().values
        n = len(s.h)
        s.top = [2 <= i < n - 2 and all(s.h[i] > s.h[i + j] for j in (-2, -1, 1, 2)) for i in range(n)]
        s.bot = [2 <= i < n - 2 and all(s.l[i] < s.l[i + j] for j in (-2, -1, 1, 2)) for i in range(n)]

    def trend(s):
        out, up, dn, st = [], None, None, 0
        for i in range(len(s.c)):
            if i > 2 and s.top[i - 3]:
                up = s.h[i - 3]
            if i > 2 and s.bot[i - 3]:
                dn = s.l[i - 3]
            if up is not None and s.c[i] > up:
                st, up = 1, None
            elif dn is not None and s.c[i] < dn:
                st, dn = -1, None
            out.append(st)
        return out


def recount(d):
    ts = pd.to_datetime(d.t.values, unit="s", utc=True).tz_convert("America/New_York").tz_localize(None)
    x = pd.DataFrame(dict(o=d.o.values, h=d.h.values, l=d.l.values, c=d.c.values, utc=d.t.values), index=ts)
    x = x[x.index.hour != 17]
    x["i"] = np.arange(len(x))
    x["day"] = (x.index + pd.Timedelta("6h")).normalize()
    O, H, L, C, U = (x[k].values for k in ("o", "h", "l", "c", "utc"))
    ch = {k: Chart(x, k) for k in (1, 5, 15, 60)}
    tr = {k: ch[k].trend() for k in (15, 60)}
    days = list(x.day.unique())
    at = lambda t: int(x.index.searchsorted(t))
    c15, c1 = ch[15], ch[1]

    def trend(k, r):
        j = np.searchsorted(ch[k].i1, r) - 1
        return tr[k][j] if j >= 0 else 0

    def go(side, r, last, stop, tp):
        for j in range(r, last + 1):
            if (L[j] <= stop) if side > 0 else (H[j] >= stop):
                return O[r], (min(stop, O[j]) if side > 0 else max(stop, O[j])), j
            if (H[j] >= tp) if side > 0 else (L[j] <= tp):
                return O[r], tp, j
        return O[r], C[last], last

    def rest(side, r, until, last, price, stop, tp):
        for j in range(r, min(until, last) + 1):
            if (L[j] < price - price * .00002) if side > 0 else (H[j] > price + price * .00002):
                if (L[j] <= stop) if side > 0 else (H[j] >= stop):
                    return price, stop, j
                if j == last:
                    return price, C[last], last
                y = go(side, j + 1, last, stop, tp)
                return price, y[1], y[2]
            if (H[j] >= tp) if side > 0 else (L[j] <= tp):
                return np.nan, np.nan, j
        return np.nan, np.nan, last
    swing = {}                                                                             # 15-minute swings: price, first row known, row of first touch
    for hi in (True, False):
        v = []
        for i, f in enumerate(c15.top if hi else c15.bot):
            if f:
                p, j = (c15.h if hi else c15.l)[i], c15.i1[i] + 1
                while j < len(H) and not (H[j] > p if hi else L[j] < p):
                    j += 1
                v.append((p, c15.i1[i + 2] + 1, j, c15.start[i], c15.i1[i], c15.atr[i]))
        swing[hi] = v
    zone = {1: [], -1: []}
    for side in (1, -1):
        ref = None
        for i in range(3, len(c15.c)):
            if (c15.top if side > 0 else c15.bot)[i - 3]:
                ref = i - 3
            if ref is not None and ((c15.c[i] > c15.h[ref]) if side > 0 else (c15.c[i] < c15.l[ref])):
                k = min(range(ref, i + 1), key=lambda q: c15.l[q]) if side > 0 else max(range(ref, i + 1), key=lambda q: c15.h[q])
                e = next((j for j in range(i + 1, min(i + 701, len(c15.c))) if ((c15.c[j] < c15.l[k]) if side > 0 else (c15.c[j] > c15.h[k]))), None)
                zone[side].append((c15.l[k], c15.h[k], c15.i1[i] + 1, 10 ** 12 if e is None else c15.i1[e] + 1))
                ref = None
    asia = {}
    for a in days:
        u = x[at(a - pd.Timedelta("5h")):at(a + pd.Timedelta("3h"))]
        asia[a] = (u.h.max(), u.l.min(), abs(u.c.iloc[-1] - u.o.iloc[0])) if len(u) >= 200 else None
    out = []
    for n, a in enumerate(days):
        if a.dayofweek > 4:
            continue
        T = lambda m: at(a + m * MIN)
        last = T(1005) - 1
        for side in (-1, 1):
            # 1. fuller SMC
            for ses, m0, m1 in (("London", 120, 300), ("NY", 510, 660)):
                r0, r1 = T(m0), T(m1)
                if r1 - r0 < 30:
                    continue
                mon = a - pd.Timedelta(days=a.dayofweek)
                spans = ([(at(days[n - 1] - 360 * MIN), at(days[n - 1] + 1020 * MIN))] if n else []) + [(at(mon - 7 * pd.Timedelta("1D") - 360 * MIN), at(mon - 360 * MIN)), (T(-360), T(120))] + ([(T(120), T(300))] if ses == "NY" else [])
                P = {True: [], False: []}
                for p, q in spans:
                    if q > p:
                        if q >= r0 or H[q:r0].max() <= H[p:q].max():
                            P[True].append(H[p:q].max())
                        if q >= r0 or L[q:r0].min() >= L[p:q].min():
                            P[False].append(L[p:q].min())
                for hi in (True, False):
                    v = [w for w in swing[hi] if w[3] >= U[r0] - 86400 and w[1] <= r0]
                    for j in range(len(v)):
                        for i in range(j):
                            if abs(v[i][0] - v[j][0]) <= .1 * v[j][5]:
                                p = max(v[i][0], v[j][0]) if hi else min(v[i][0], v[j][0])
                                if (H[v[i][4] + 1:r0].max() <= p) if hi else (L[v[i][4] + 1:r0].min() >= p):
                                    P[hi].append(p)
                near, far = P[side < 0], P[side > 0]
                if not near or not far:
                    continue
                for size in (1, 5):
                    b = ch[size]
                    left, live, e, res = list(near), False, None, None
                    for i in range(len(b.start)) if False else range(np.searchsorted(b.i0, r0), np.searchsorted(b.i0, r1)):
                        edge = b.h[i] if side < 0 else b.l[i]
                        hit = [p for p in left if (edge > p if side < 0 else edge < p)]
                        if hit:
                            left = [p for p in left if p not in hit]
                            if not live or (edge >= b.h[e] if side < 0 else edge <= b.l[e]):
                                e = i
                            live = True
                        elif live and (edge >= b.h[e] if side < 0 else edge <= b.l[e]):
                            e = i
                        if live and i > e + 20:
                            live = False
                        if not live:
                            continue
                        ref = [p for p in range(max(0, e - 299), e) if p <= i - 3 and (b.bot if side < 0 else b.top)[p]]
                        if not ref or not (b.c[i] < b.l[ref[-1]] if side < 0 else b.c[i] > b.h[ref[-1]]):
                            continue
                        live, found = False, None
                        gap = lambda k, o: (b.l[k - 2] - b.h[k] if side < 0 else b.l[k] - b.h[k - 2]) >= .1 * b.atr[o] and (b.l[k - 2] > b.h[k] if side < 0 else b.l[k] > b.h[k - 2])
                        for k in range(i, e, -1):
                            if gap(k, i) and all((b.h[q] <= b.h[k]) if side < 0 else (b.l[q] >= b.l[k]) for q in range(k + 1, i + 1)):
                                found = k, i
                                break
                        if not found and i + 1 < len(b.h) and (b.h[i + 1] <= b.h[e] if side < 0 else b.l[i + 1] >= b.l[e]) and gap(i + 1, i + 1):
                            found = i + 1, i + 1
                        if not found:
                            continue
                        k, o = found
                        r = b.i1[o] + 1
                        if np.isnan(b.atr[o]) or r >= last:
                            continue
                        en = b.h[k] if side < 0 else b.l[k]
                        st = b.h[e] + .1 * b.atr[o] if side < 0 else b.l[e] - .1 * b.atr[o]
                        tp = [p for p in far if (en - p) * -side >= 2 * abs(st - en) and (L[r0:r].min() >= p if side < 0 else H[r0:r].max() <= p)]
                        if not tp:
                            continue
                        res = (r, st) + rest(side, r, b.i1[min(o + 20, len(b.i1) - 1)], last, en, st, max(tp) if side < 0 else min(tp))
                        break
                    if res:
                        out.append(("SMC", ses, f"{size}m", side, a, U[res[0]], res[1], res[2], res[3]))
            # 2. London rules
            w = [asia[q] for q in days[max(0, n - 20):n]]
            good = [q[0] - q[1] for q in w if q]
            if n >= 20 and good and asia[a]:
                hi, lo, move = asia[a]
                avg = sum(good) / len(good)
                if .5 * avg <= hi - lo <= 1.5 * avg and move <= .7 * (hi - lo):
                    for size in (1, 5):
                        b, ext, tries, after, need = ch[size], None, 0, -1, None
                        for i in range(np.searchsorted(b.i0, T(180)), np.searchsorted(b.i0, T(360))):
                            edge = b.h[i] if side < 0 else -b.l[i]
                            ext = edge if ext is None else max(ext, edge)
                            if b.i0[i] <= after or ext <= (hi if side < 0 else -lo):
                                continue
                            if need is not None and ext <= need:
                                continue
                            body = (b.o[i] - b.c[i]) * -side
                            if body <= 0 or body < .5 * (b.h[i] - b.l[i]):
                                continue
                            r = b.i1[i] + 1
                            if trend(60, r) != side:
                                break
                            st = ext + .1 * b.atr[i] if side < 0 else -ext - .1 * b.atr[i]
                            risk = (st - O[r]) * -side
                            tp = O[r] + side * 2 * risk
                            if r >= last or risk <= 0 or (tp < lo if side < 0 else tp > hi):
                                break
                            y = go(side, r, last, st, tp)
                            out.append(("L", "London", f"{size}m", side, a, U[r], st, y[0], y[1]))
                            tries, after, need = tries + 1, y[2], ext
                            if tries == 2 or ((y[1] < st) if side < 0 else (y[1] > st)):
                                break
            # 3. five steps
            for careful in (False, True):
                for ses, m0, m1 in (("London", 180, 360), ("NY", 510, 660)):
                    r0, r1 = T(m0), T(m1)
                    if r1 - r0 < 30:
                        continue
                    sweeps = sorted((w for w in swing[side < 0] if r0 <= w[2] < r1 and w[1] <= w[2] and U[w[2]] - w[3] <= 86400), key=lambda w: w[2])
                    for p, known, r, *_ in sweeps:
                        if trend(60, r) != side or trend(15, r) != side:
                            continue
                        if not any(z[2] <= r < z[3] and U[z[2]] >= U[r] - 5 * 86400 and (H[r] >= z[0] if side < 0 else L[r] <= z[1]) for z in zone[side] if z[2] >= r - 7200):
                            continue
                        e, hit = r, None
                        for i in range(r, min(r + (61 if careful else 11), last - 1)):
                            if H[i] >= H[e] if side < 0 else L[i] <= L[e]:
                                e = i
                            if careful:
                                ref = [q for q in range(max(0, e - 299), e) if q <= i - 3 and (c1.bot if side < 0 else c1.top)[q]]
                                yes = ref and (C[i] < L[ref[-1]] if side < 0 else C[i] > H[ref[-1]])
                            else:
                                yes = (C[i] < O[i] and C[i] < p) if side < 0 else (C[i] > O[i] and C[i] > p)
                            if yes:
                                hit = i
                                break
                        if hit is None:
                            continue
                        en = (L[e] if side < 0 else H[e]) if careful else O[hit + 1]
                        st = H[e] + .1 * c1.atr[hit] if side < 0 else L[e] - .1 * c1.atr[hit]
                        risk = (st - en) * -side
                        if risk <= 0 or (careful and (C[hit] >= en if side < 0 else C[hit] <= en)):
                            continue
                        tp = [w[0] for w in swing[side > 0] if U[hit] - 86400 <= w[3] < U[hit] and w[1] <= hit + 1 and w[2] > hit and (en - w[0]) * -side >= risk]
                        if not tp:
                            continue
                        tp = max(tp) if side < 0 else min(tp)
                        y = rest(side, hit + 1, hit + 60, last, en, st, tp) if careful else go(side, hit + 1, last, st, tp)
                        out.append(("G", ses, "careful" if careful else "fast", side, a, U[hit + 1], st, y[0], y[1]))
                        break
    return pd.DataFrame(out, columns=["set", "ses", "way", "side", "day", "t", "stop", "entry", "exit"])


if __name__ == "__main__":
    key = ["set", "ses", "way", "side", "t"]
    for m, n in (("XAU", 250000), ("NQ", 200000), ("EURUSD", 200000), ("BTC", 250000)):
        d = scalp.scramble(scalp.load(m, rules.P[m][1]), 3).iloc[:n].reset_index(drop=True)
        a, b = rules.trades(d, m, orders=True), recount(d)
        b["net"] = b.side * (b.exit / b.entry - 1) * 100 - rules.COST[m]
        j = a.merge(b, on=key, how="outer", suffixes=("", "_2"), indicator=True)
        both = j[j._merge == "both"]
        same = ((both.net - both.net_2).abs() < 1e-6) | (both.net.isna() & both.net_2.isna())
        print(m, f"orders {len(a)}, recount {len(b)}, same order {len(both)}, same result {same.sum()};", "first differences:" if len(both) < len(j) or not same.all() else "no differences", flush=True)
        bad = pd.concat([j[j._merge != "both"], both[~same]])
        if len(bad):
            print(bad.groupby(["set", "way", "_merge"], observed=True).size().to_string())
            print(bad.head(5)[key + ["_merge", "net", "net_2"]].to_string())
