"""The three rule sets of SPEC.md and SPEC-BRAD.md. Everything is written for shorts; longs run on mirrored prices.
Run: python smc-full/rules.py dev | null SEED | plant [G]   then   exam   (finalists only, once)"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
import pandas as pd
from numba import njit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scalp"))
import scalp
from scalp import P

COST = dict(NQ=.0096, SPX=.0135, XAU=.0173, EURUSD=.0118, BTC=.0304, ETH=.0341)             # % round trip, Vest 2026-12-30
SESSIONS = {"SMC": (("London", 120, 300), ("NY", 510, 660)), "G": (("London", 180, 360), ("NY", 510, 660))}
FLAT, DAY = 1005, 86400                                                                     # 16:45 in minutes of the trading day; seconds


@njit(cache=True)
def atr14(h, l, c):
    a, s = np.full(len(h), np.nan), 0.
    tr = np.empty(len(h))
    for i in range(len(h)):
        p = c[i - 1] if i else c[0]
        tr[i] = max(h[i], p) - min(l[i], p)
        s += tr[i] - (tr[i - 14] if i >= 14 else 0.)
        if i >= 13:
            a[i] = s / 14
    return a


def swings(h):
    """True where a high is above the two on both sides; known once the second one on the right has closed."""
    s = np.zeros(len(h), bool)
    m = h[2:-2]
    s[2:-2] = (m > h[:-4]) & (m > h[1:-3]) & (m > h[3:-1]) & (m > h[4:])
    return s


@njit(cache=True)
def structure(c, h, l, sh, sl):
    """+1 after a close above the latest confirmed swing high, -1 after a close below the latest confirmed swing low."""
    out, hi, lo, s = np.zeros(len(c), np.int64), np.nan, np.nan, 0
    for i in range(len(c)):
        if i >= 3 and sh[i - 3]:
            hi = h[i - 3]
        if i >= 3 and sl[i - 3]:
            lo = l[i - 3]
        if c[i] > hi:
            s, hi = 1, np.nan
        elif c[i] < lo:
            s, lo = -1, np.nan
        out[i] = s
    return out


@njit(cache=True)
def first_above(H, start, level, maxlen):
    out = np.empty(len(start), np.int64)
    for n in range(len(start)):
        j, e = start[n], min(len(H), start[n] + maxlen)
        while j < e and H[j] <= level[n]:
            j += 1
        out[n] = j if j < e else len(H)
    return out


@njit(cache=True)
def market(O, H, L, C, i, last, stop, tp):
    """Short at the open of minute i. Returns entry, exit, row of the exit."""
    for j in range(i, last + 1):
        if H[j] >= stop:
            return O[i], max(stop, O[j]), j
        if L[j] <= tp:
            return O[i], tp, j
    return O[i], C[last], last


@njit(cache=True)
def limit(O, H, L, C, i, until, last, price, stop, tp):
    """Sell limit, filled when the price trades 0.002% through. Cancelled when the target comes first."""
    for j in range(i, min(until, last) + 1):
        if H[j] > price + abs(price) * .00002:
            if H[j] >= stop:
                return price, stop, j
            for k in range(j + 1, last + 1):
                if H[k] >= stop:
                    return price, max(stop, O[k]), k
                if L[k] <= tp:
                    return price, tp, k
            return price, C[last], last
        if L[j] <= tp:
            return np.nan, np.nan, j
    return np.nan, np.nan, last


class Side:
    """Prices of one market, as they are for shorts and mirrored for longs."""

    def __init__(self, d, side):
        self.side, self.T, self.pool = side, d.t.values, {}
        self.O, self.C = d.o.values * -side, d.c.values * -side
        self.H, self.L = (d.h.values, d.l.values) if side < 0 else (-d.l.values, -d.h.values)
        self.key = d.key.values                                                             # minutes, rising: trading day * 1440 + minute of the trading day
        self.f = {k: self.frame(k) for k in (1, 5, 15, 60)}
        for k in (15, 60):
            f = self.f[k]
            f["state"] = structure(f["c"], f["h"], f["l"], f["sh"], f["sl"])
        f = self.f[15]
        ph, pl = np.flatnonzero(f["sh"]), np.flatnonzero(f["sl"])
        e = f["nxt"]
        self.hi = dict(lv=f["h"][ph], t=f["t"][ph], known=e[ph + 2], gone=first_above(self.H, e[ph], f["h"][ph], 2000), end=e[ph], atr=f["atr"][ph])
        self.lo = dict(lv=f["l"][pl], t=f["t"][pl], known=e[pl + 2], gone=first_above(-self.L, e[pl], -f["l"][pl], 2000), end=e[pl], atr=f["atr"][pl])

    def frame(self, k):
        b = self.T // (60 * k)
        s = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
        n = np.r_[s[1:], len(b)]
        f = dict(t=b[s] * 60 * k, o=self.O[s], h=np.maximum.reduceat(self.H, s), l=np.minimum.reduceat(self.L, s), c=self.C[n - 1], row=s, nxt=n)
        f["atr"], f["sh"], f["sl"] = atr14(f["h"], f["l"], f["c"]), swings(f["h"]), swings(-f["l"])
        return f

    def row(self, day, mn):
        return int(np.searchsorted(self.key, day * 1440 + mn))

    def state(self, k, r):
        """Structure known at the open of row r."""
        i = np.searchsorted(self.f[k]["nxt"], r, side="right") - 1
        return self.f[k]["state"][i] if i >= 0 else 0


@njit(cache=True)
def equal(X, sign, lv, atr, end, r0):
    """Pairs of swing highs within 0.1 ATR of each other that nobody has passed since the first one."""
    out, top, m = [0.][:0], np.empty(len(lv)), -np.inf
    r = r0
    for i in range(len(lv) - 1, -1, -1):                                                   # highest price from each swing to the session
        while r > end[i]:
            r -= 1
            m = max(m, X[r] * sign)
        top[i] = m
    for j in range(len(lv)):
        for i in range(j):
            x = max(lv[i], lv[j])
            if abs(lv[i] - lv[j]) <= .1 * atr[j] and top[i] <= x:
                out.append(x)
    return out


def pools(s, days, n, r0, ny):
    """Highs and lows with resting stops that nobody has touched until the start of the session (row r0)."""
    day, span = days[n], []
    if n:
        span.append((s.row(days[n - 1], -360), s.row(days[n - 1], 1020)))
    wk = (day + 3) // 7                                                                    # Monday to Sunday
    span.append((s.row(wk * 7 - 10, -360), s.row(wk * 7 - 3, -360)))
    span.append((s.row(day, -360), s.row(day, 120)))
    if ny:
        span.append((s.row(day, 120), s.row(day, 300)))
    hi, lo = [], []
    for a, b in span:
        if b > a:
            x, y = s.H[a:b].max(), s.L[a:b].min()
            if b >= r0 or s.H[b:r0].max() <= x:
                hi.append(x)
            if b >= r0 or s.L[b:r0].min() >= y:
                lo.append(y)
    now = s.T[r0]
    for q, out, sign in ((s.hi, hi, 1), (s.lo, lo, -1)):
        a, b = np.searchsorted(q["t"], now - DAY), np.searchsorted(q["known"], r0, side="right")
        if b - a > 1:
            out += [x * sign for x in equal(s.H if sign > 0 else s.L, sign, q["lv"][a:b] * sign, q["atr"][a:b], q["end"][a:b], r0)]
    return np.array(sorted(hi)), np.array(sorted(lo))


def smc(s, days, n, size, a, z, last):
    """Sweep, structure shift, gap, limit order; at most one order. Returns (row of the order, entry, exit, stop) or None."""
    r0, r1 = s.row(days[n], a), s.row(days[n], z)
    if r1 - r0 < 30:
        return None
    if (n, a) not in s.pool:                                                               # the same for both candle sizes
        s.pool[n, a] = pools(s, days, n, r0, a > 300)
    hi, lo = s.pool[n, a]
    if not len(hi) or not len(lo):
        return None
    f = s.f[size]
    h, l, c, atr, nxt = f["h"], f["l"], f["c"], f["atr"], f["nxt"]
    i0, i1 = np.searchsorted(f["row"], r0), np.searchsorted(f["row"], r1)
    top, e, live = -np.inf, -1, False                                                      # highest pool level taken so far
    i = i0
    while i < i1:
        if ((hi < h[i]) & (hi > top)).any():
            top, live, e = hi[hi < h[i]].max(), True, i if not live or h[i] >= h[e] else e
        elif live and h[i] >= h[e]:
            e = i
        if live and i - e > 20:
            live = False
        if live:
            p = min(e - 1, i - 3)
            while p > e - 300 and p >= 0 and not f["sl"][p]:
                p -= 1
            if p >= 0 and f["sl"][p] and c[i] < l[p]:
                live = False
                k = next((k for k in range(i, e, -1) if l[k - 2] - h[k] >= .1 * atr[i] and l[k - 2] > h[k] and (k == i or h[k + 1:i + 1].max() <= h[k])), None)
                o = i
                if k is None and i + 1 < len(h) and h[i + 1] <= h[e] and l[i - 1] - h[i + 1] >= .1 * atr[i + 1] and i >= e:
                    k = o = i + 1
                if k is not None and not np.isnan(atr[o]) and nxt[o] < last:
                    stop = h[e] + .1 * atr[o]
                    t = lo[lo <= h[k] - 2 * (stop - h[k])]
                    t = [x for x in t if s.L[r0:nxt[o]].min() >= x]
                    if t:
                        x = limit(s.O, s.H, s.L, s.C, nxt[o], nxt[min(o + 20, len(nxt) - 1)] - 1, last, h[k], stop, max(t))
                        return nxt[o], x[0], x[1], stop
        i += 1
    return None


def london(s, days, n, size, asia, last):
    """Brad Goh's simple London rules. Yields up to two trades."""
    mean = np.nanmean(asia["size"][max(0, n - 20):n]) if n >= 20 else np.nan
    w = asia["size"][n]
    if np.isnan(mean) or np.isnan(w) or not .5 * mean <= w <= 1.5 * mean or asia["move"][n] > .7 * w:
        return
    hi, lo = (asia["hi"][n], asia["lo"][n]) if s.side < 0 else (-asia["lo"][n], -asia["hi"][n])
    f = s.f[size]
    i0, i1 = np.searchsorted(f["row"], s.row(days[n], 180)), np.searchsorted(f["row"], s.row(days[n], 360))
    ext, free, done = -np.inf, 0, 0
    for i in range(i0, i1):
        ext = max(ext, f["h"][i])
        if f["row"][i] < free or ext <= hi:
            continue
        rng = f["h"][i] - f["l"][i]
        if f["c"][i] < f["o"][i] and f["o"][i] - f["c"][i] >= .5 * rng:
            r = f["nxt"][i]
            if s.state(60, r) != -1:
                return
            stop = ext + .1 * f["atr"][i]
            e = s.O[r]
            if r >= last or stop <= e or e - 2 * (stop - e) < lo:
                return
            x = market(s.O, s.H, s.L, s.C, r, last, stop, e - 2 * (stop - e))
            yield r, x[0], x[1], stop
            done, free = done + 1, x[2] + 1
            if done == 2 or x[1] < stop:
                return


def zones(s):
    """Supply zones of the 15-minute chart: low, high, first row at which the zone is known, row at which it is dead."""
    f = s.f[15]
    out, lo = [], -1
    for i in range(3, len(f["c"])):
        if f["sl"][i - 3]:
            lo = i - 3
        if lo >= 0 and f["c"][i] < f["l"][lo]:
            k = lo + int(np.argmax(f["h"][lo:i + 1]))
            out.append((f["l"][k], f["h"][k], f["nxt"][i], i))
            lo = -1
    z = np.array(out)
    dead = first_above(f["c"], z[:, 3].astype(np.int64) + 1, z[:, 1], 700)
    return z[:, 0], z[:, 1], z[:, 2].astype(np.int64), np.r_[f["nxt"], 1 << 60][np.minimum(dead, len(f["nxt"]))]


def gold(s, zn, days, n, a, z, last, careful):
    """Brad Goh's five steps: trend on two charts, supply zone, sweep, entry, next swing as target."""
    r0, r1, q, w, f = s.row(days[n], a), s.row(days[n], z), s.hi, s.lo, s.f[1]
    if r1 - r0 < 30:
        return None
    lz, hz, born, dead = zn
    m = slice(*np.searchsorted(q["t"], [s.T[r0] - DAY, s.T[r1 - 1]]))
    g, kn, t0 = q["gone"][m], q["known"][m], q["t"][m]
    for j in np.argsort(g, kind="stable"):
        r = g[j]
        if r < r0 or r >= r1 or kn[j] > r or s.T[r] - t0[j] > DAY or s.state(60, r) != -1 or s.state(15, r) != -1:
            continue
        b0, b1 = np.searchsorted(born, r - 7200), np.searchsorted(born, r, side="right")
        ok = (dead[b0:b1] > r) & (s.T[np.minimum(born[b0:b1], len(s.T) - 1)] >= s.T[r] - 5 * DAY) & (lz[b0:b1] <= s.H[r])
        if not ok.any():
            continue
        level, e, hit = q["lv"][m][j], r, -1
        for i in range(r, min(r + (61 if careful else 11), last - 1)):
            if s.H[i] >= s.H[e]:
                e = i
            if not careful:
                if s.C[i] < s.O[i] and s.C[i] < level:
                    hit = i
                    break
            else:
                p = min(e - 1, i - 3)
                while p > e - 300 and p >= 0 and not f["sl"][p]:
                    p -= 1
                if p >= 0 and f["sl"][p] and s.C[i] < s.L[p]:
                    hit = i
                    break
        if hit < 0 or np.isnan(f["atr"][hit]):
            continue
        entry = s.L[e] if careful else s.O[hit + 1]
        stop = s.H[e] + .1 * f["atr"][hit]
        if stop <= entry or (careful and s.C[hit] >= entry):
            continue
        u = slice(*np.searchsorted(w["t"], [s.T[hit] - DAY, s.T[hit]]))
        t = w["lv"][u][(w["known"][u] <= hit + 1) & (w["gone"][u] > hit) & (w["lv"][u] <= entry - (stop - entry))]
        if not len(t):
            continue
        x = limit(s.O, s.H, s.L, s.C, hit + 1, hit + 60, last, entry, stop, t.max()) if careful else market(s.O, s.H, s.L, s.C, hit + 1, last, stop, t.max())
        return hit + 1, x[0], x[1], stop
    return None


def prepare(d):
    ny = pd.DatetimeIndex(pd.to_datetime(d.t.values, unit="s", utc=True)).tz_convert("America/New_York").tz_localize(None).as_unit("s").asi8
    k = (ny + 6 * 3600) // 60 - 360                                                         # the trading day starts at minute -360
    d = d.assign(key=k)
    return d[(k + 360) % 1440 < 1380].reset_index(drop=True)                                # 17:00-18:00 is the break


def trades(d, m, sets=("SMC", "L", "G"), orders=False):
    d = prepare(d)
    days = np.unique((d.key.values + 360) // 1440)
    wd = (days + 3) % 7                                                                     # 0 = Monday
    S = [Side(d, -1), Side(d, 1)]
    s = S[0]
    asia = dict(hi=[], lo=[], size=[], move=[])
    for x in days:
        a, b = s.row(x, -300), s.row(x, 180)
        ok = b - a >= 200
        v = (s.H[a:b].max(), s.L[a:b].min()) if ok else (np.nan, np.nan)
        for k, y in zip(asia, (v[0], v[1], v[0] - v[1], abs(s.C[b - 1] - s.O[a]) if ok else np.nan)):
            asia[k].append(y)
    asia = {k: np.array(v) for k, v in asia.items()}
    out = []
    for s in S:
        zn = zones(s) if "G" in sets else None
        for n, day in enumerate(days):
            last = s.row(day, FLAT) - 1
            if wd[n] > 4:
                continue

            def add(kind, ses, tf, x):
                r, e, q, stop = x
                risk = (stop - e) / abs(e) * 100
                net = (e - q) / abs(e) * 100 - COST[m]
                out.append((kind, ses, tf, s.side, day, int(s.T[r]), s.state(60, r) == -1, net, net / risk, (net + COST[m]) / risk, risk))
            for size in (1, 5):
                if "SMC" in sets:
                    for ses, a, z in SESSIONS["SMC"]:
                        x = smc(s, days, n, size, a, z, last)
                        if x is not None:
                            add("SMC", ses, f"{size}m", x)
                if "L" in sets and n:
                    for x in london(s, days, n, size, asia, last):
                        add("L", "London", f"{size}m", x)
            if "G" in sets:
                for careful in (False, True):
                    for ses, a, z in SESSIONS["G"]:
                        x = gold(s, zn, days, n, a, z, last, careful)
                        if x is not None:
                            add("G", ses, "careful" if careful else "fast", x)
    t = pd.DataFrame(out, columns=["set", "ses", "way", "side", "day", "t", "with", "net", "R", "gross", "risk"])
    return t if orders else t.dropna(subset="net").reset_index(drop=True)


def cells(t, split=None):
    rows = []
    for f in (False, True):
        u = t[t["with"]] if f else t
        for (a, b, c), x in u.groupby(["set", "ses", "way"]):
            if f and a != "SMC":
                continue
            y = x.groupby("day").R.sum()                                                  # the sum, not the mean: a second try only follows a loss
            g = x.groupby("day").gross.sum()
            tt = lambda v: v.mean() / v.std() * len(v) ** .5 if len(v) > 2 else np.nan
            r = {"set": a, "ses": b, "way": c, "trend": f, "n": len(x), "win": (x.gross > 0).mean() * 100, "gross": x.gross.mean(), "R": x.R.mean(), "pct": x.net.mean(), "stop": x.risk.median(), "t_gross": tt(g), "t": tt(y)}
            if split is not None:
                r["first"], r["second"] = (x[x.day < split].R.mean(), x[x.day >= split].R.mean())
            rows.append(r)
    return rows


def dayno(x):
    return (pd.Timestamp(x) - pd.Timestamp("1970-01-01")).days


def dev(change=None):
    rows = []
    for m in COST:
        d = scalp.load(m, P[m][2])
        t = trades(change(d, m) if change else d, m)
        rows += [dict(market=m, **r) for r in cells(t, dayno(P[m][1]))]
    t = pd.DataFrame(rows)
    t["pass"] = (t.n >= 100) & (t.t >= 2) & (t["first"] > 0) & (t["second"] > 0)
    return t


def planted(d, m):
    """Scrambled prices that fall (rise) 0.3% over two hours after every short (long) order of the rule sets named on the command line (all without a name)."""
    d = scalp.scramble(d)
    o = trades(d, m, tuple(sys.argv[2:]) or ("SMC", "L", "G"), orders=True).drop_duplicates(["side", "day", "ses"])
    add, r = np.zeros(len(d)), np.searchsorted(d.t.values, o.t.values)
    for i, side in zip(r, o.side):
        add[i + 15:i + 135] += side * .3 / 120 / 100
    f = np.exp(np.cumsum(add))
    return d.assign(**{k: d[k] * f for k in "ohlc"})


def main():
    mode = sys.argv[1]
    if mode == "exam":
        if (HERE / "exam.csv").exists():
            sys.exit("the exam has been opened already")
        fin, rows = json.loads((HERE / "final.json").read_text()), []
        for m in {f["market"] for f in fin}:
            t = trades(scalp.load(m, P[m][3]), m)
            rows += [dict(market=m, **r) for r in cells(t[t.day >= dayno(P[m][2])]) if any(all(f[k] == dict(market=m, **r)[k] for k in f) for f in fin)]
        t = pd.DataFrame(rows)
        t.round(4).to_csv(HERE / "exam.csv", index=False)
    else:
        seed = int(sys.argv[2]) if mode == "null" else 0
        t = dev({"dev": None, "plant": planted, "null": lambda d, m: scalp.scramble(d, seed)}[mode])
        print(" ".join(f"{k}: {len(x)} cells, pass {x['pass'].sum()}, t>=2 {(x.t >= 2).sum()}, gross t>=2 {(x.t_gross >= 2).sum()}, mean gross R {np.average(x.gross, weights=x.n):+.3f};" for k, x in t.groupby("set")), flush=True)
        if mode == "null":
            return
        if mode == "dev":
            t.round(4).to_csv(HERE / "dev.csv", index=False)
            (HERE / "final.json").write_text(t[t["pass"]].sort_values("t", ascending=False).head(10)[["market", "set", "ses", "way", "trend"]].to_json(orient="records", indent=0))
    print(t.sort_values(["set", "t"], ascending=[True, False]).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
