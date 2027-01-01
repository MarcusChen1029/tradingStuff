"""Second, separately written version of SPEC-FAKE-SHIFT.md: plain loops over candles, nothing from rules.py except data and session days.
Run: python smc-full/fake_recount.py MARKET FROM TO [real]   (scrambled prices unless "real")"""
import sys
from bisect import bisect_left, bisect_right

import numpy as np
import pandas as pd

import fake_shift
from rules import P, prepare, scalp


def candles(rows, k):
    out = []
    for t, o, h, l, c in rows:
        b = t // (60 * k)
        if out and out[-1]["b"] == b:
            x = out[-1]
            x["h"], x["l"], x["c"], x["end"] = max(x["h"], h), min(x["l"], l), c, t
        else:
            out.append(dict(b=b, t=b * 60 * k, o=o, h=h, l=l, c=c, end=t))
    pc, trs = out[0]["c"], []
    for x in out:
        trs.append(max(x["h"], pc) - min(x["l"], pc))
        x["atr"] = sum(trs[-14:]) / 14 if len(trs) >= 14 else None
        pc = x["c"]
    return out


def is_low(x, i):
    return 2 <= i < len(x) - 2 and all(x[i]["l"] < x[j]["l"] for j in (i - 2, i - 1, i + 1, i + 2))


def is_high(x, i):
    return 2 <= i < len(x) - 2 and all(x[i]["h"] > x[j]["h"] for j in (i - 2, i - 1, i + 1, i + 2))


def walk(x):
    """Structure after every candle, and every break of a swing low as (candle, swing low, structure before)."""
    hi = lo = None
    s, st, breaks = 0, [], []
    for i, c in enumerate(x):
        if is_high(x, i - 3):
            hi = i - 3
        if is_low(x, i - 3):
            lo = i - 3
        if hi is not None and c["c"] > x[hi]["h"]:
            s, hi = 1, None
        elif lo is not None and c["c"] < x[lo]["l"]:
            breaks.append((i, lo, s))
            s, lo = -1, None
        st.append(s)
    return st, breaks


def legs(x):
    """Market shifts down as (candle of the close, candle of the top)."""
    out, lows, highs, up, best = [], [], [], True, 0
    for i in range(3, len(x)):
        if is_low(x, i - 3):
            lows.append(i - 3)
        if is_high(x, i - 3):
            highs.append(i - 3)
        c = x[i]
        if up:
            if c["h"] >= x[best]["h"]:
                best = i
            before = lows[bisect_left(lows, best - 300):bisect_left(lows, best)]
            if before and c["c"] < x[before[-1]]["l"]:
                out.append((i, best))
                best, up = min(range(best, i + 1), key=lambda q: (x[q]["l"], -q)), False
        else:
            if c["l"] <= x[best]["l"]:
                best = i
            before = highs[bisect_left(highs, best - 300):bisect_left(highs, best)]
            if before and c["c"] > x[before[-1]]["h"]:
                best, up = max(range(best, i + 1), key=lambda q: (x[q]["h"], q)), True
    return out


def count(d, side):
    """Orders of one side as {(day, session, size, way): (time, entry, exit, stop)}; prices mirrored for longs."""
    R = list(zip(d.t, d.o, d.h, d.l, d.c)) if side < 0 else list(zip(d.t, -d.o, -d.l, -d.h, -d.c))
    T = [x[0] for x in R]
    ny = pd.to_datetime(d.t, unit="s", utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
    date, mins = (ny + pd.Timedelta(hours=6)).dt.normalize(), None
    mins = ((ny - date).dt.total_seconds() // 60).astype(int).tolist()
    date = date.tolist()
    H1, M15 = candles(R, 60), candles(R, 15)
    hst, hend = walk(H1)[0], [x["end"] for x in H1]
    # areas: (low, high, time known, time dead)
    Z = []
    st15, br = walk(M15)
    lo = None
    for i, c in enumerate(M15):                                                             # every close below the latest swing low, whatever the structure was
        if is_low(M15, i - 3):
            lo = i - 3
        if lo is not None and c["c"] < M15[lo]["l"]:
            k = max(range(lo, i + 1), key=lambda q: (M15[q]["h"], -q))
            Z.append((M15[k]["l"], M15[k]["h"], i))
            lo = None
        if i >= 2 and c["atr"] and M15[i - 2]["l"] - c["h"] >= .1 * c["atr"]:
            Z.append((c["h"], M15[i - 2]["l"], i))
    zones = []
    for a, b, i in Z:
        dead = next((M15[j]["end"] for j in range(i + 1, min(len(M15), i + 701)) if M15[j]["c"] > b), float("inf"))
        zones.append((a, b, M15[i]["end"], dead))

    def ok(born, now, top):
        """born, now: time of the last minute of the candle."""
        i = bisect_right(hend, now) - 1
        if i < 0 or hst[i] != -1:
            return False
        nxt = T[bisect_right(T, born)]
        return any(z <= born and dead > now and T[bisect_right(T, z)] >= nxt - 432000 and a <= top for a, b, z, dead in zones)

    out = {}
    for size in (1, 5):
        x = candles(R, size)
        ends = [c["end"] for c in x]
        flips = legs(x)
        where = [bisect_left(T, c["t"]) for c in x]

        def lowest(e, k):
            for p in range(min(e - 1, k - 3), max(-1, e - 301), -1):
                if is_low(x, p):
                    return p

        def put(key, e, k, slow):
            if key in out:
                return
            n = bisect_right(T, x[k]["end"])
            if n >= len(T) or date[n] != key[0] or mins[n] >= 1005 or x[k]["atr"] is None:
                return
            stop = x[e]["h"] + .1 * x[k]["atr"]
            price = x[e]["l"] if slow else R[n][1]
            if price >= stop or slow and x[k]["c"] >= price:
                return
            tp, live, until = price - 2 * (stop - price), not slow, ends[min(k + 60, len(x) - 1)]
            j, res = n, (None, None)
            while True:
                if j >= len(T) or date[j] != key[0] or mins[j] >= 1005:
                    res = (price, R[j - 1][4]) if live else res
                    break
                t, o, h, l, c = R[j]
                if not live:
                    if t > until:
                        break
                    if h > price + abs(price) * .00002:
                        live = True
                        if h >= stop:
                            res = (price, stop)
                            break
                    elif l <= tp:
                        break
                else:
                    if h >= stop:
                        res = (price, max(stop, o) if j > n else stop)
                        break
                    if l <= tp:
                        res = (price, tp)
                        break
                j += 1
            out[key] = (T[n], *res, stop)

        def session(k):
            a = where[k]
            if date[a].weekday() > 4:
                return None
            return next(((date[a], s) for s, lo, hi in (("London", 120, 360), ("NY", 510, 660)) if lo <= mins[a] < hi), None)

        swept = []
        for i, e in flips:
            s = session(i)
            if s and ok(x[e]["end"], x[i]["end"], x[e]["h"]):
                put((*s, size, "plain"), e, i, True)
            w = next((w for w in range(i + 1, min(len(x), i + 61)) if x[w]["h"] > x[e]["h"]), None)
            if w is not None:
                swept.append((w, -i, x[e]["h"]))
        for w, i, top in sorted(swept):
            s = session(w)
            if not s:
                continue
            for way, wait in (("fast", 10), ("slow", 60)):
                e = w
                for k in range(w, min(w + wait + 1, len(x) - 1)):
                    if x[k]["h"] >= x[e]["h"]:
                        e = k
                    c = x[k]
                    if way == "fast":
                        hit = c["c"] < c["o"] and c["c"] < top
                    else:
                        p = lowest(e, k)
                        hit = p is not None and c["c"] < x[p]["l"]
                    if hit:
                        if ok(x[-i]["end"], c["end"], x[e]["h"]):
                            put((*s, size, way), e, k, way == "slow")
                        break
    return out


def main():
    m, a, b = sys.argv[1:4]
    d = scalp.load(m, P[m][2])
    d = d[(d.t >= pd.Timestamp(a, tz="UTC").timestamp()) & (d.t < pd.Timestamp(b, tz="UTC").timestamp())].reset_index(drop=True)
    if "real" not in sys.argv:
        d = scalp.scramble(d, 7)
    o = fake_shift.trades(d, m, orders=True)
    one = {}
    for x in o.itertuples():
        size, way = x.way.split("m ")
        one[(x.side, pd.Timestamp("1970-01-01") + pd.Timedelta(days=x.day), x.ses, int(size), "plain" if x.set == "plain" else way)] = (x.t, x.gross, x.risk)
    two = {}
    for side in (-1, 1):
        for (day, ses, size, way), (t, e, q, stop) in count(prepare(d), side).items():
            two[(side, day, ses, size, way)] = (t, np.nan, np.nan) if e is None else (t, (e - q) / (stop - e), (stop - e) / abs(e) * 100)
    same = [k for k in one if k in two and np.allclose(one[k], two[k], rtol=1e-6, atol=1e-6, equal_nan=True)]
    print(m, a, b, "first", len(one), "second", len(two), "same", len(same), "only first", len(set(one) - set(two)), "only second", len(set(two) - set(one)), "different", sum(k in two for k in one) - len(same))
    for k in sorted((set(one) ^ set(two)) | {k for k in one if k in two and k not in same}, key=str)[:8]:
        print("  ", k[0], k[1].date(), *k[2:], one.get(k), two.get(k))


if __name__ == "__main__":
    main()
