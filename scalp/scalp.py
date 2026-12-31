"""Scalping search, rules in SPEC.md. Run: python scalp/scalp.py search [null|plant]   then   python scalp/scalp.py exam"""
import glob
import json
import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
import pandas as pd
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
BARS = r"C:\Users\user\Desktop\black scholes\analysis\data\intraday\bars"
NQ = os.path.join(HERE, "..", "box-orb", "data", "nq")
COST = dict(NQ=.0104, SPX=.0152, XAU=.019, EURUSD=.0105, BTC=.0288, ETH=.0315, SOL=.0723)  # % round trip
FOLDER = dict(SPX="USA500", XAU="XAUUSD", EURUSD="EURUSD", BTC="BTCUSDT", ETH="ETHUSDT", SOL="SOLUSDT")
P = {"NQ": ("2015-01-01", "2021-01-01", "2023-01-01", "2025-08-01")}
P["SPX"] = P["XAU"] = ("2021-09-01", "2024-01-01", "2025-07-01", "2026-12-01")
P["EURUSD"] = ("2021-01-01", "2024-01-01", "2025-07-01", "2026-12-01")
P["BTC"] = P["ETH"] = P["SOL"] = ("2020-01-01", "2023-01-01", "2025-01-01", "2026-11-01")
CRYPTO = ("BTC", "ETH", "SOL")
SESS = ["Asia", "London", "Open", "Midday", "Close"]
HOLD = (5, 15, 30)


def load(m, upto):
    """1-minute candles before `upto` (a period border), so a search run cannot see later data."""
    if m == "NQ":
        d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(os.path.join(NQ, "*.parquet")))])
        t = pd.DatetimeIndex(d["timestamp"]).tz_localize("UTC").as_unit("s").asi8
        d = pd.DataFrame(dict(t=t, o=d.open.values, h=d.high.values, l=d.low.values, c=d.close.values, v=d.volume.values.astype(float)))
    else:
        parts = []
        for f in sorted(glob.glob(os.path.join(BARS, FOLDER[m], "*.npz"))):
            z = np.load(f)
            parts.append(pd.DataFrame({k: z[k].astype(float) if k != "t" else z[k].astype(np.int64) for k in (("t", "o", "h", "l", "c", "v") + (("tbv",) if m in CRYPTO else ()))}))
        d = pd.concat(parts)
    d = d[d.v > 0].drop_duplicates("t").sort_values("t")
    lim = [pd.Timestamp(x, tz="UTC").timestamp() for x in (P[m][0], upto)]
    return d[(d.t >= lim[0]) & (d.t < lim[1])].reset_index(drop=True)


def scramble(d, seed=1):
    """Random sign for every 1-minute move: same volatility, no direction left."""
    s = np.random.default_rng(seed).choice([-1., 1.], len(d))
    lo, lh, ll, lc = (np.log(d[k].values) for k in "ohlc")
    prev = np.r_[lo[0], lc[:-1]]
    c = lo[0] + np.cumsum(s * (lc - prev))
    p = np.r_[lo[0], c[:-1]]
    e = d.copy()
    a, b = p + s * (lh - prev), p + s * (ll - prev)
    e["o"], e["c"], e["h"], e["l"] = np.exp(p + s * (lo - prev)), np.exp(c), np.exp(np.maximum(a, b)), np.exp(np.minimum(a, b))
    return e


@njit(cache=True)
def ew_var(r, gap, half):
    a, out, v = 1 - .5 ** (1 / half), np.empty(len(r)), r[1:2000].var()
    for i in range(len(r)):
        if not gap[i]:
            v += a * (r[i] * r[i] - v)
        out[i] = v
    return out


@njit(cache=True)
def ex_index(t, h):
    """Entry i+1, exit = first candle at or after entry + h minutes; -1 where a break of over 5 minutes is in the way."""
    n, out, j = len(t), np.full(len(t), -1), 0
    for i in range(n - 1):
        if t[i + 1] - t[i] != 60:
            continue
        want = t[i + 1] + h * 60
        while j < n and t[j] < want:
            j += 1
        if j < n and t[j] - want <= 300:
            out[i] = j
    return out


@njit(cache=True)
def pick(sig, ex, ok):
    """Signals taken one at a time: a new one only after the last exit."""
    out, free = [], 0
    for i in range(len(sig)):
        if sig[i] != 0 and ok[i] and ex[i] > 0 and i >= free:
            out.append(i)
            free = ex[i] - 1
    return np.array(out, dtype=np.int64)


@njit(cache=True)
def limits(o, h, l, c, t, s, k, ex, every):
    """Limit orders k x s x sqrt(5) under and over the last close, valid 5 minutes. Returns fill candle, side, price."""
    fi = [0 for _ in range(0)]
    sd = [0. for _ in range(0)]
    px = [0. for _ in range(0)]
    src = [0 for _ in range(0)]
    for i in range(len(c) - 6):
        if (t[i] + 60) % (every * 60) or t[i + 5] - t[i] != 300:
            continue
        w = k * s[i] * 5 ** .5
        b, a = c[i] * (1 - w), c[i] * (1 + w)
        for j in range(i + 1, i + 6):
            dn, up = l[j] < b * (1 - 2e-5), h[j] > a * (1 + 2e-5)
            if dn or up:
                if not (dn and up):
                    fi.append(j); sd.append(1. if dn else -1.); px.append(min(b, o[j]) if dn else max(a, o[j])); src.append(i)
                break
    return np.array(fi), np.array(sd), np.array(px), np.array(src)


def tstat(r, day):
    if len(r) < 20:
        return dict(n=len(r), mean=float(np.mean(r)) if len(r) else 0., t=0., win=0.)
    m = r.mean()
    s = np.bincount(np.unique(day, return_inverse=True)[1], r - m)
    se = np.sqrt((s ** 2).sum()) / len(r)
    return dict(n=len(r), mean=float(m), t=float(m / se) if se > 0 else 0., win=float((r > 0).mean()))


class Market:
    def __init__(self, m, upto, mode=""):
        d = load(m, upto)
        if mode in ("null", "plant"):
            d = scramble(d)
        self.m, self.d = m, d
        t, c = d.t.values, d.c.values
        self.t, self.o, self.h, self.l, self.c = t, d.o.values, d.h.values, d.l.values, c
        ny = pd.to_datetime(t, unit="s", utc=True).tz_convert("America/New_York")
        self.hm = np.asarray(ny.hour * 60 + ny.minute) + 1          # New York minute at which this candle has finished
        self.wd = np.asarray(ny.dayofweek)
        hm = self.hm
        self.sess = np.select([(hm > 1080) | (hm <= 180), hm <= 570, hm <= 660, hm <= 870, hm <= 1020], [0, 1, 2, 3, 4], -1)
        self.day = (t + 2 * 3600) // 86400
        lc = np.log(c)
        r = np.diff(lc, prepend=lc[0])
        gap = np.diff(t, prepend=t[0]) > 300
        self.r, self.lc = r, lc
        self.s = np.sqrt(np.maximum(ew_var(r, gap, 60.), 1e-12))
        self.s1d = np.sqrt(np.maximum(ew_var(r, gap, 1440.), 1e-12))
        S = pd.Series
        self.f = {}
        cont = lambda k: np.r_[np.zeros(k, bool), t[k:] - t[:-k] == 60 * k]
        for k in (1, 5, 15, 60):
            x = np.zeros(len(c)); x[k:] = lc[k:] - lc[:-k]
            s0 = np.r_[np.full(k, np.nan), self.s[:-k]]
            self.f[f"z{k}"] = np.where(cont(k), x / (s0 * k ** .5), 0.)
        self.f["str"] = np.where(cont(60), (lc - S(lc).rolling(60).mean().values) / (np.r_[np.full(60, np.nan), self.s[:-60]] * 20 ** .5), 0.)
        for n in (30, 60, 240):
            hi, lo = S(self.h).rolling(n).max().shift(1).values, S(self.l).rolling(n).min().shift(1).values
            prev = np.r_[c[0], c[:-1]]
            self.f[f"brk{n}"] = np.where((c > hi) & (prev <= hi), 1., 0.) - np.where((c < lo) & (prev >= lo), 1., 0.)
            if n == 30:
                w = np.log(hi / lo) / (self.s1d * 30 ** .5 * 1.6)   # mean range of a random walk = 1.6 x its spread
                self.f["sq"] = np.where(w < .6, self.f["brk30"], 0.)
                self.f["w30"] = np.nan_to_num(w)
        v5 = S(d.v.values).rolling(5).sum()
        rv = (v5 / (S(d.v.values).rolling(1440).mean().shift(5) * 5)).values
        self.f["rv"] = np.nan_to_num(rv)
        if m in CRYPTO:
            for k in (5, 15):
                q = d.tbv.rolling(k).sum() / d.v.rolling(k).sum()
                self.f[f"of{k}"] = np.nan_to_num(((q - q.rolling(1440).mean()) / q.rolling(1440).std()).values)
        self.ex = {h: ex_index(t, h) for h in HOLD}
        if mode == "plant":                                         # 0.05% in the next 5 minutes after every 3-sigma 5-minute drop
            i = np.flatnonzero((self.f["z5"] < -3) & (self.ex[5] > 0))
            self.plant = i

    def signals(self):
        sg = lambda x, z: np.where(x > z, 1., 0.) - np.where(x < -z, 1., 0.)
        for k in (1, 5, 15):
            for z in (2, 3):
                yield f"A burst {k}m z{z}", sg(self.f[f"z{k}"], z)
        for z in (2, 3):
            yield f"B stretch z{z}", sg(self.f["str"], z)
        for n in (30, 60, 240):
            yield f"C break {n}m", self.f[f"brk{n}"]
        yield "D volume", np.where(self.f["rv"] > 3, np.sign(self.f["z5"]), 0.)
        yield "E squeeze", self.f["sq"]
        if self.m in CRYPTO:
            for k in (5, 15):
                yield f"F flow {k}m", sg(self.f[f"of{k}"], 2)

    def ret(self, i, h, side, late=0):
        """% return of trades signalled at candle i."""
        x = self.ex[h][i]
        a, b = i + 1 + late, np.minimum(x + late, len(self.o) - 1)
        return side * (self.o[b] / self.o[a] - 1) * 100

    def cells(self, late=0):
        """(name, times, day, gross % returns, cost %) for every cell."""
        cost = COST[self.m]
        for name, s in self.signals():
            for h in HOLD:
                for k, sn in enumerate(SESS):
                    i = pick(s, self.ex[h], self.sess == k)
                    g = self.ret(i, h, s[i], late)
                    if getattr(self, "plant", None) is not None and h == 5:
                        g = g + np.where(np.isin(i, self.plant), -s[i] * .05, 0)
                    for way, q in (("follow", 1), ("fade", -1)):
                        yield f"{name} | {way} | {h}m | {sn}", self.t[i], self.day[i], q * g, cost
        for z in (2, 3):
            fi, sd, px, src = limits(self.o, self.h, self.l, self.c, self.t, self.s, float(z), self.ex[5], 5)
            for h in HOLD:
                x = self.ex[h][fi]
                for k, sn in enumerate(SESS):
                    keep, free = [], -1
                    for q in np.flatnonzero((x > 0) & (self.sess[src] == k)):
                        if src[q] >= free:
                            keep.append(q)
                            free = x[q]
                    q = np.array(keep, dtype=int)
                    if len(q):
                        yield f"H limit z{z} | fade | {h}m | {sn}", self.t[fi[q]], self.day[fi[q]], sd[q] * (self.o[np.minimum(x[q] + late, len(self.o) - 1)] / px[q] - 1) * 100, cost / 2
        base = pd.Series(np.where(self.hm == 1081, self.o, np.nan)).ffill(limit=1440).values
        for slot in range(0, 1440, 30):
            i = np.flatnonzero((self.hm % 1440 == slot) & (self.wd < 5) & (self.ex[30] > 0) & ~np.isnan(base))
            if len(i) < 100:
                continue
            g, since = self.ret(i, 30, 1., late), np.sign(self.c[i] / base[i] - 1)
            for way, q in (("buy", 1.), ("sell", -1.), ("follow", since), ("fade", -since)):
                yield f"G clock {slot // 60:02d}:{slot % 60:02d} | {way} | 30m | NY", self.t[i], self.day[i], q * g, cost


def splits(m, t):
    b = [pd.Timestamp(x, tz="UTC").timestamp() for x in P[m]]
    return [(t >= b[k]) & (t < b[k + 1]) for k in range(3)]


def search(mode=""):
    rows = []
    for m in COST:
        k = Market(m, P[m][2], mode)                                # candles end where the exam begins
        n0 = len(rows)
        for name, t, day, g, cost in k.cells():
            a, b, _ = splits(m, t)
            x, y = tstat(g[a] - cost, day[a]), tstat(g[b] - cost, day[b])
            rows.append(dict(market=m, cell=name, n1=x["n"], mean1=x["mean"], t1=x["t"], win1=x["win"], gross1=x["mean"] + cost,
                             n2=y["n"], mean2=y["mean"], t2=y["t"], win2=y["win"], gross2=y["mean"] + cost, cost=cost))
        print(m, len(k.t), "candles, last", pd.to_datetime(k.t[-1], unit="s"), "cells", len(rows) - n0, "largest 1m move %.2f%%" % (100 * np.abs(k.r).max()), flush=True)
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(HERE, f"cells{'_' + mode if mode else ''}.csv"), index=False, float_format="%.5f")
    p1 = (d.n1 >= 100) & (d.mean1 > 0) & (d.t1 >= 2.5)
    p2 = p1 & (d.n2 >= 50) & (d.mean2 > 0) & (d.t2 >= 1.5)
    print(f"{mode or 'real'}: cells {len(d)}, pass search {p1.sum()}, of these positive in check {(p1 & (d.mean2 > 0)).sum()}, pass both {p2.sum()}")
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200); pd.set_option("display.max_colwidth", 60)
    print(d[p1].sort_values("t2", ascending=False).drop(columns=["win1", "win2"]).round(4).head(60).to_string())
    return d


if __name__ == "__main__":
    if sys.argv[1] == "search":
        search(sys.argv[2] if len(sys.argv) > 2 else "")
