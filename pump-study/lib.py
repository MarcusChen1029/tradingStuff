"""Shared arrays and the fast loops. Minute 0 = 2024-12-23 00:00 UTC+8, so minute // 1440 is the UTC+8 day."""
import json, os
from pathlib import Path
import numpy as np
from numba import njit
DATA = Path(os.environ.get("PUMP_DATA", Path(__file__).parent / "data"))
M = json.load(open(DATA / "meta.json"))
SYM, N, T0 = M["syms"], M["nmin"], M["t0"]
NAME = [s[:-10] for s in SYM]
NOT_ALT = {"BTC", "ETH", "USDC", "XAUT", "SPACEX"} | {n for n in NAME if n.startswith("TEST")}
ALT = [i for i, n in enumerate(NAME) if n not in NOT_ALT]
BOARD = [i for i, n in enumerate(NAME) if n not in {"USDC", "XAUT", "SPACEX"} and not n.startswith("TEST")]
DAY, G = 1440, 5                                     # G: minutes per step of the board grid
SPLIT = 554 * DAY                                    # 2026-06-30 00:00 UTC+8 + 1 day -> set in check() below
WS, XS = (1, 5, 15), (2, 3, 5, 8, 10)
MAIN = (5, 3)
TOUCH = ((3, 3), (5, 5), (10, 10), (10, 5), (5, 3))
HOR = (5, 15, 30, 60, 240, 720, 1440)


def _split():
    import datetime as dt
    tz = dt.timezone(dt.timedelta(hours=8))
    return int((dt.datetime(2026, 7, 1, tzinfo=tz).timestamp() * 1000 - T0) // 60000)


SPLIT = _split()


def mm(f):
    ty = "f4" if f in "cv" else "f2"
    return np.memmap(DATA / f"{f}.{ty}", ty, "r", shape=(len(SYM), N))


def row(f, i):
    ty = "f4" if f in "cv" else "f2"
    return np.fromfile(DATA / f"{f}.{ty}", ty, N, offset=i * N * int(ty[1])).astype("f8")


def load(i):
    """close, turnover, open, high, low of coin i as float64 (NaN where OKX has no candle)"""
    c = row("c", i); c[c <= 0] = np.nan
    v = row("v", i); v[np.isnan(c)] = np.nan
    o, h, l = (c * (1 + row(f, i)) for f in "ohl")
    return c, v, o, np.maximum(h, np.fmax(c, o)), np.minimum(l, np.fmin(c, o))


@njit(cache=True)
def cum(a):
    out = np.zeros(len(a) + 1); s = 0.0
    for i in range(len(a)):
        if a[i] == a[i]: s += a[i]
        out[i + 1] = s
    return out


@njit(cache=True)
def state(c, v, first):
    """ok[t]: at least 3 days old, 95% of the last 24 h present; tv[t]: turnover of the 24 h up to and including t"""
    n = len(c); ok = np.zeros(n, np.bool_); tv = np.full(n, np.nan); s = 0.0; k = 0
    for t in range(n):
        if c[t] == c[t]: s += v[t]; k += 1
        if t >= 1440 and c[t - 1440] == c[t - 1440]: s -= v[t - 1440]; k -= 1
        if t >= 1440:
            tv[t] = s
            ok[t] = k >= 1368 and t - first >= 4320
    return ok, tv


@njit(cache=True)
def triggers(c, ok, tv, W, X, sign, cool=240, minturn=1e6):
    """first minutes with a move of X (as a share) in W minutes, sign +1 up / -1 down; and the last raw trigger before each minute"""
    n = len(c); out = []; last = -10**9
    for t in range(W + 1440, n):
        if not (c[t] == c[t] and c[t - W] == c[t - W]): continue
        r = c[t] / c[t - W] - 1
        if (sign > 0 and r >= X) or (sign < 0 and r <= -X):
            if t - last > cool and ok[t - W] and tv[t - W] >= minturn: out.append(t)
            last = t
    return np.array(out, np.int64)


@njit(cache=True)
def raw(c, W, X):
    """every minute with a move of X in W minutes, up and down, repeats included"""
    a, b = [], []
    for t in range(W, len(c)):
        if not (c[t] == c[t] and c[t - W] == c[t - W]): continue
        r = c[t] / c[t - W] - 1
        if r >= X: a.append(t)
        elif r <= -X: b.append(t)
    return np.array(a, np.int64), np.array(b, np.int64)


def up(r):
    """1 higher, 0 lower, NaN if the price is the same (up to 4% of ordinary 5-minute steps) or unknown"""
    r = np.asarray(r, "f8"); return np.where(np.isnan(r) | (r == 0), np.nan, r > 0)


@njit(cache=True)
def outcome(c, o, h, l, ts, up, dn, hor):
    """what follows each trigger minute t; entry = open of t+1. Mirror nothing: always from the point of view of a buyer."""
    n = len(c); k = len(ts); nt = len(up)
    ret = np.full((k, len(hor)), np.nan); touch = np.full((k, nt), -9, np.int8); tt = np.full((k, nt), -1, np.int16); both = np.zeros((k, nt), np.bool_)
    mfe = np.full(k, np.nan); mae = np.full(k, np.nan); tp = np.full(k, -1, np.int32); mb = np.full(k, np.nan); entry = np.full(k, np.nan); full = np.zeros(k, np.bool_)
    for a in range(k):
        t = ts[a]
        if t + 1 >= n or not (o[t + 1] == o[t + 1]): continue
        e = o[t + 1]; entry[a] = e
        for q in range(nt): touch[a, q] = 0
        hi = -1.0; lo = 1e300; lob = 1e300; seen = 0; last = c[t]; end = min(n, t + 1441); hp = 0
        for j in range(t + 1, end):
            if c[j] == c[j]:
                seen += 1; last = c[j]
                if l[j] < lo: lo = l[j]
                if h[j] > hi: hi = h[j]; tp[a] = j - t; lob = lo
                for q in range(nt):
                    if touch[a, q] == 0:
                        u = h[j] >= e * (1 + up[q]); d = l[j] <= e * (1 - dn[q])
                        if u or d:
                            touch[a, q] = 1 if (u and not d) else -1; both[a, q] = u and d; tt[a, q] = j - t
            for x in range(len(hor)):
                if j - t == hor[x]:
                    y = last / e - 1
                    ret[a, x] = 0.0 if abs(y) < 2e-5 else y       # opens are stored short: the same price can come out 1e-6 apart, a real tick is above 2e-5
        full[a] = (end - t - 1 == 1440) and seen >= 1368
        mfe[a] = hi / e - 1; mae[a] = lo / e - 1; mb[a] = lob / e - 1
    return entry, ret, touch, tt, both, mfe, mae, mb, tp, full


@njit(cache=True)
def rolling(x, n, sign):
    """highest (sign 1) or lowest (sign -1) value of the n minutes up to and including each minute; NaN is skipped"""
    m = len(x); q = np.empty(m, np.int64); a = 0; b = 0; out = np.full(m, np.nan)
    for t in range(m):
        if x[t] == x[t]:
            while b > a and sign * x[q[b - 1]] <= sign * x[t]: b -= 1
            q[b] = t; b += 1
        while b > a and q[a] <= t - n: a += 1
        if b > a: out[t] = x[q[a]]
    return out


def extremes(h, l): return tuple(rolling(x, n, s) for n in (240, 1440, 10080) for x, s in ((h, 1), (l, -1)))


@njit(cache=True)
def before(c, ex, cv, cr, S, pumps, crashes):
    """state at minute s (inclusive), nothing later is read"""
    out = np.full((len(S), 19), np.nan)
    for a in range(len(S)):
        s = S[a]
        if s < 1500: continue
        base = (cv[s - 59] - cv[s - 1439]) / 1380                 # per-minute turnover, last 24 h without the last hour
        if base > 0:
            for q, w in enumerate((5, 15, 60)): out[a, q] = (cv[s + 1] - cv[s + 1 - w]) / w / base
        v1 = (cr[s + 1] - cr[s - 59]) / 60; v24 = (cr[s + 1] - cr[s - 1439]) / 1440
        if v24 > 0: out[a, 3] = np.sqrt(v1 / v24)
        out[a, 4] = np.sqrt(v24 * 1440)
        for q, w in enumerate((15, 60, 240, 1440, 10080)):
            if s - w >= 0: out[a, 6 + q] = c[s] / c[s - w] - 1
        hi, lo = ex[2][s], ex[3][s]
        if hi > lo: out[a, 11] = (c[s] - lo) / (hi - lo); out[a, 13] = hi / lo - 1
        h4, l4 = ex[0][s], ex[1][s]
        if hi > lo: out[a, 14] = (h4 - l4) / (hi - lo)
        if s >= 11520:
            v7 = (cr[s + 1] - cr[s - 10079]) / 10080
            if v7 > 0: out[a, 5] = np.sqrt(v24 / v7)
            hi, lo = ex[4][s], ex[5][s]
            if hi > lo: out[a, 12] = (c[s] - lo) / (hi - lo)
            w7 = (cv[s - 1439] - cv[s - 10079]) / 8640
            if w7 > 0: out[a, 15] = (cv[s + 1] - cv[s - 1439]) / 1440 / w7
        i = np.searchsorted(pumps, s, side="right"); j = np.searchsorted(crashes, s, side="right")
        out[a, 16] = min(720.0, (s - pumps[i - 1]) / 60) if i else 720.0
        out[a, 17] = i - np.searchsorted(pumps, s - 10080, side="right")
        out[a, 18] = j - np.searchsorted(crashes, s - 10080, side="right")
    return out


BEFORE = ["rv5", "rv15", "rv60", "vol1h_24h", "vol24h", "vol24h_7d", "r15", "r60", "r240", "r1440", "r10080", "pos24", "pos7d",
          "range24", "range4_24", "turn24_7d", "h_since_pump", "pumps7d", "crashes7d"]
