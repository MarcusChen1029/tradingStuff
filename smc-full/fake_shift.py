"""The fake market shift entry of SPEC-FAKE-SHIFT.md. Written for shorts; longs run on mirrored prices.
Run: python smc-full/fake_shift.py null SEED | plant | dev   then   exam   (finalists only, once)"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from numba import njit

import rules as r
from rules import COST, DAY, FLAT, P, scalp

SESSIONS = (("London", 120, 360), ("NY", 510, 660))


def areas(s):
    """15-minute supply zones and falling gaps: low, high, first row at which the area is known, row at which it is dead."""
    f = s.f[15]
    i = np.arange(2, len(f["c"]))
    i = i[f["l"][i - 2] - f["h"][i] >= .1 * f["atr"][i]]                                    # False while the ATR is unknown
    dead = r.first_above(f["c"], i + 1, f["l"][i - 2], 700)
    gap = f["h"][i], f["l"][i - 2], f["nxt"][i], np.r_[f["nxt"], 1 << 60][np.minimum(dead, len(f["nxt"]))]
    z = [np.concatenate(x) for x in zip(r.zones(s), gap)]
    o = np.argsort(z[2], kind="stable")
    return [x[o] for x in z]


@njit(cache=True)
def turns(c, h, l, sh, sl):
    """Market shifts down: a close below the last swing low before the top of the up leg. Up legs start the same way, mirrored."""
    at, top, up, e = [0][:0], [0][:0], True, 0
    for i in range(3, len(c)):
        x, sw = (h, sl) if up else (l, sh)
        if (x[i] >= x[e]) if up else (x[i] <= x[e]):
            e = i
        p = min(e - 1, i - 3)
        while p > e - 300 and p >= 0 and not sw[p]:
            p -= 1
        if p < 0 or not sw[p]:
            continue
        if up and c[i] < l[p]:
            at.append(i)
            top.append(e)
            k = e
            for j in range(e, i + 1):
                if l[j] <= l[k]:
                    k = j
            up, e = False, k
        elif not up and c[i] > h[p]:
            k = e
            for j in range(e, i + 1):
                if h[j] >= h[k]:
                    k = j
            up, e = True, k
    return np.array(at), np.array(top)


def shifts(f):
    return turns(f["c"], f["h"], f["l"], f["sh"], f["sl"])


def low_before(f, e, i):
    """Latest swing low before candle e that is confirmed at candle i; -1 without one in 300 candles."""
    p = min(e - 1, i - 3)
    while p > e - 300 and p >= 0 and not f["sl"][p]:
        p -= 1
    return p if p >= 0 and f["sl"][p] else -1


def inside(s, z, born, now, top):
    """The price has reached an area that existed at row `born` and is alive at row `now`."""
    a, b = np.searchsorted(z[2], born - 7200), np.searchsorted(z[2], born, side="right")
    return bool(((z[3][a:b] > now) & (s.T[z[2][a:b]] >= s.T[born] - 5 * DAY) & (z[0][a:b] <= top)).any())


def order(s, f, e, k, last, careful):
    """Order after candle k with the stop above candle e, target 2R. Returns (row, entry, exit, stop) or None."""
    x, stop = f["nxt"][k], f["h"][e] + .1 * f["atr"][k]
    if x >= last or np.isnan(stop):
        return None
    entry = f["l"][e] if careful else s.O[x]
    if stop <= entry or (careful and f["c"][k] >= entry):
        return None
    tp = entry - 2 * (stop - entry)
    if careful:
        y = r.limit(s.O, s.H, s.L, s.C, x, f["nxt"][min(k + 60, len(f["nxt"]) - 1)] - 1, last, entry, stop, tp)
    else:
        y = r.market(s.O, s.H, s.L, s.C, x, last, stop, tp)
    return x, y[0], y[1], stop


def fake(s, f, z, sh, r0, r1, last, careful):
    """One order at most: shift, sweep of its high inside the session, confirmation. Also returns the candles for the charts."""
    i, e = sh
    a, b = np.searchsorted(f["row"], [r0, r1])
    m = np.flatnonzero((i >= a - 60) & (i < b))
    j = r.first_above(f["h"], i[m] + 1, f["h"][e[m]], 60)
    for q in np.lexsort((-i[m], j)):                                                       # by time of the sweep, the latest shift first
        w, one, top = j[q], i[m][q], f["h"][e[m][q]]
        if w < a or w >= b:
            continue
        x = w
        for k in range(w, min(w + (61 if careful else 11), len(f["c"]) - 1)):
            if f["h"][k] >= f["h"][x]:
                x = k
            if careful:
                p = low_before(f, x, k)
                hit = p >= 0 and f["c"][k] < f["l"][p]
            else:
                hit = f["c"][k] < f["o"][k] and f["c"][k] < top
            if hit:
                n = f["nxt"][k]
                if s.state(60, n) == -1 and inside(s, z, f["nxt"][one], n, f["h"][x]):
                    y = order(s, f, x, k, last, careful)
                    if y:
                        return y, (one, e[m][q], w, x, k)
                break
    return None


def plain(s, f, z, sh, r0, r1, last):
    """The comparison: the first shift is taken at face value."""
    i, e = sh
    a, b = np.searchsorted(f["row"], [r0, r1])
    for q in np.flatnonzero((i >= a) & (i < b)):
        k, x = i[q], e[q]
        n = f["nxt"][k]
        if s.state(60, n) == -1 and inside(s, z, f["nxt"][x], n, f["h"][x]):
            y = order(s, f, x, k, last, True)
            if y:
                return y, None
    return None


def trades(d, m, orders=False, marks=None):
    d = r.prepare(d)
    days, out = np.unique((d.key.values + 360) // 1440), []
    for side in (-1, 1):
        s = r.Side(d, side)
        z = areas(s)
        for size in (1, 5):
            f = s.f[size]
            sh = shifts(f)
            for day in days[(days + 3) % 7 <= 4]:
                last = s.row(day, FLAT) - 1
                for ses, a, b in SESSIONS:
                    r0, r1 = s.row(day, a), s.row(day, b)
                    if r1 - r0 < 30:
                        continue
                    for kind, way, x in (("F", "fast", fake(s, f, z, sh, r0, r1, last, False)), ("F", "slow", fake(s, f, z, sh, r0, r1, last, True)),
                                         ("plain", "slow", plain(s, f, z, sh, r0, r1, last))):
                        if x is None:
                            continue
                        (n, e, q, stop), c = x
                        risk = (stop - e) / abs(e) * 100
                        net = (e - q) / abs(e) * 100 - COST[m]
                        out.append((kind, ses, f"{size}m {way}", side, day, int(s.T[n]), True, net, net / risk, (net + COST[m]) / risk, risk))
                        if marks is not None and c and not np.isnan(e):
                            marks.append((s, f, c, kind, f"{size}m {way}", ses, side, e, stop))
    t = pd.DataFrame(out, columns=["set", "ses", "way", "side", "day", "t", "with", "net", "R", "gross", "risk"])
    return t if orders else t.dropna(subset="net").reset_index(drop=True)


def planted(d, m):
    """Scrambled prices that fall (rise) 0.3% over two hours after every short (long) order."""
    d = scalp.scramble(d)
    o = trades(d, m, orders=True).query("set == 'F'").drop_duplicates(["side", "day", "ses"])
    add, n = np.zeros(len(d)), np.searchsorted(d.t.values, o.t.values)
    for i, side in zip(n, o.side):
        add[i + 15:i + 135] += side * .3 / 120 / 100
    f = np.exp(np.cumsum(add))
    return d.assign(**{k: d[k] * f for k in "ohlc"})


def one(a):
    m, mode, seed = a
    d = scalp.load(m, P[m][2])
    d = scalp.scramble(d, seed) if mode == "null" else planted(d, m) if mode == "plant" else d
    return [dict(market=m, **x) for x in r.cells(trades(d, m), r.dayno(P[m][1])) if not x["trend"]]


def main():
    mode, seed = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    if mode == "exam":
        if (r.HERE / "fake_exam.csv").exists():
            sys.exit("the exam has been opened already")
        fin, rows = json.loads((r.HERE / "fake_final.json").read_text()), []
        for m in {f["market"] for f in fin}:
            t = trades(scalp.load(m, P[m][3]), m)
            rows += [dict(market=m, **x) for x in r.cells(t[t.day >= r.dayno(P[m][2])]) if not x["trend"] and dict(market=m, ses=x["ses"], way=x["way"], set=x["set"]) in fin]
        t = pd.DataFrame(rows)
        t.round(4).to_csv(r.HERE / "fake_exam.csv", index=False)
        return print(t.round(3).to_string(index=False))
    with ProcessPoolExecutor(3) as ex:
        t = pd.DataFrame(sum(ex.map(one, [(m, mode, seed) for m in COST]), []))
    t["pass"] = (t.n >= 100) & (t.t >= 2) & (t["first"] > 0) & (t["second"] > 0)
    print(mode, seed, " ".join(f"{k}: {len(x)} cells, {x.n.sum()} trades, pass {x['pass'].sum()}, t>=2 {(x.t >= 2).sum()}, gross t>=2 {(x.t_gross >= 2).sum()}, mean gross R {np.average(x.gross, weights=x.n):+.3f};" for k, x in t.groupby("set")), flush=True)
    if mode == "null":
        return
    if mode == "dev":
        t.round(4).to_csv(r.HERE / "fake_dev.csv", index=False)
        (r.HERE / "fake_final.json").write_text(t[t["pass"] & (t.set == "F")].sort_values("t", ascending=False).head(10)[["market", "set", "ses", "way"]].to_json(orient="records", indent=0))
    print(t.drop(columns="trend").sort_values(["set", "t"], ascending=[True, False]).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
