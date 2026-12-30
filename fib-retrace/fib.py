"""Fibonacci retracement outcomes in big and small trends. Rules: SPEC.md. Run: python fib.py [n_fake] [swing size in ATR, output file]"""
import glob
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

ROOT = r"C:\Users\user\Desktop\trading stuff"
BS = r"C:\Users\user\Desktop\black scholes\analysis\data\intraday\bars"
HERE = os.path.dirname(os.path.abspath(__file__))
EDGES = np.array([0.236, 0.382, 0.5, 0.618, 0.786, 1.0])
ZONES = ["23.6-38.2", "38.2-50", "50-61.8", "61.8-78.6", "78.6-100"]
CRYPTO = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE"]
MARKETS = CRYPTO + ["NQ", "SPX", "GOLD"]
EARLY = ["BTC_EARLY", "ETH_EARLY", "SOL_EARLY"]                 # before the months in MARKETS
MORE = ["WTI", "WTI_1H", "NAS_2026", "EURUSD"] + EARLY          # never used in this study before 2026-12-30
FILES = dict(SPX="USA500", GOLD="XAUUSD", EURUSD="EURUSD", BTC_EARLY="BTCUSDT", ETH_EARLY="ETHUSDT", SOL_EARLY="SOLUSDT")
TF = {"5m": 5, "15m": 15, "1H": 60, "4H": 240, "1D": 1440}
PAIRS = [("1D", "1H"), ("4H", "15m"), ("1H", "5m")]


def load(m):
    """5-minute candles, UTC open times."""
    if m in CRYPTO:
        d = pd.read_parquet(f"{ROOT}/.claude/worktrees/coinglass-signals/coinglass-signals/data/{m}USDT_k5.parquet")
        d.index = pd.DatetimeIndex(d["t"])
        d = d[["open", "high", "low", "close"]].set_axis(list("ohlc"), axis=1)
        return d[~d.index.duplicated()].sort_index()
    if m in ("WTI", "NAS_2026", "WTI_1H"):
        f = {"WTI": "coinglass-signals/my-pullback/data/CL_5m.csv", "NAS_2026": "coinglass-signals/my-pullback/data/QQQ_5m.csv",
             "WTI_1H": "golive/candle-stats/data/CL_1h.csv"}[m]
        d = pd.read_csv(f"{ROOT}/.claude/worktrees/{f}")
        d.index = pd.to_datetime(d["ts"], unit="ms")
        d = d[["open", "high", "low", "close"]].set_axis(list("ohlc"), axis=1)
        d = d[~d.index.duplicated()].sort_index()
        ny = d.index.tz_localize("UTC").tz_convert("America/New_York") + pd.Timedelta("6h")     # keep futures hours only
        return d[(ny.dayofweek < 5) & (ny.hour < 23)]
    if m == "NQ":
        d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{ROOT}/box-orb/data/nq/*.parquet"))])
        d.index = pd.DatetimeIndex(d["timestamp"])
        d = d[["open", "high", "low", "close"]].set_axis(list("ohlc"), axis=1)
    else:
        parts = []
        for f in sorted(glob.glob(f"{BS}/{FILES[m]}/*.npz")):
            z = np.load(f)
            k = z["v"] > 0
            parts.append(pd.DataFrame({x: z[x][k] for x in "ohlc"}, index=pd.to_datetime(z["t"][k], unit="s")))
        d = pd.concat(parts)
    d = d[~d.index.duplicated()].sort_index()
    if m in EARLY:
        d = d[d.index < load(m[:3]).index[0]]
    g = d.resample("5min")
    return pd.DataFrame({"o": g["o"].first(), "h": g["h"].max(), "l": g["l"].min(), "c": g["c"].last()}).dropna()


def starts(idx, tf, m):
    """First 5m position of every candle, and every candle's close time (int64 ns). Futures days start 18:00 New York."""
    if m in CRYPTO + EARLY:
        loc = idx
    else:
        loc = idx.tz_localize("UTC").tz_convert("America/New_York").tz_localize(None) + pd.Timedelta("6h")
    key = loc.floor(f"{TF[tf]}min")
    s = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    last = np.r_[s[1:], len(idx)] - 1
    return s, idx.values.astype("datetime64[ns]").astype(np.int64)[last] + 300 * 10**9


@njit(cache=True)
def resample(o, h, l, c, s):
    n = len(s)
    O, H, L, C = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    for i in range(n):
        a, b = s[i], (s[i + 1] if i + 1 < n else len(o))
        O[i], C[i], H[i], L[i] = o[a], c[b - 1], h[a:b].max(), l[a:b].min()
    return O, H, L, C


@njit(cache=True)
def flip(o, h, l, c, seed):
    """Same candle sizes in the same places, direction decided by a coin."""
    np.random.seed(seed)
    n = len(o)
    O, H, L, C = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    p = np.log(c[0])
    for i in range(n):
        gap = np.log(o[i] / c[i - 1]) if i else 0.0
        up, dn, bd = np.log(h[i] / o[i]), np.log(l[i] / o[i]), np.log(c[i] / o[i])
        if np.random.random() < 0.5:
            gap, bd, up, dn = -gap, -bd, -dn, -up
        a = p + gap
        p = a + bd
        O[i], H[i], L[i], C[i] = np.exp(a), np.exp(a + up), np.exp(a + dn), np.exp(p)
    return O, H, L, C


@njit(cache=True)
def atr(h, l, c, n=14):
    a = np.full(len(c), np.nan)
    s = 0.0
    for i in range(1, len(c)):
        tr = max(h[i], c[i - 1]) - min(l[i], c[i - 1])
        if i <= n:
            s += tr
            if i == n:
                a[i] = s / n
        else:
            a[i] = (a[i - 1] * (n - 1) + tr) / n
    return a


@njit(cache=True)
def scan(h, l, c, at, edges, k=2.0, min_wait=10):
    """Up trends only; pass mirrored prices for down trends.
    Returns the state after each close (True = up trend) and events:
    bar, zone, ratio, A, B, A bar, B bar, result (1 continue, 2 break, 3 range, 0 unfinished), later side (1, 2, 0), wait.
    Third: every high B the trend made: bar at which it was known, A bar, B bar, A, B."""
    n, nz = len(c), len(edges) - 1
    state = np.zeros(n, np.bool_)
    ev = np.zeros((n, 10))
    highs = np.zeros((n, 5))
    ne = nh = 0
    live = np.empty(4096, np.int64)
    nl = 0
    d = 0                                   # swing direction being drawn: 1 up, -1 down
    hi = lo = np.nan
    hii = loi = 0
    sh = sl = psl = np.nan                  # last confirmed high, last confirmed low, the low before it
    act = False                             # up trend in force, retracement drawn from A to B
    A = B = np.nan
    ai = bi = 0
    seen = np.zeros(nz, np.bool_)
    sli = 0
    for i in range(n):
        new = False                         # A or B changed on this candle
        # results of open events
        j = 0
        while j < nl:
            e = live[j]
            r = 1 if c[i] > ev[e, 4] else (2 if c[i] < ev[e, 3] else 0)
            if r:
                if ev[e, 7] == 0:
                    ev[e, 7] = r
                ev[e, 8] = r
                nl -= 1
                live[j] = live[nl]
                continue
            if ev[e, 7] == 0 and i - ev[e, 0] >= ev[e, 9]:
                ev[e, 7] = 3
            j += 1
        if np.isnan(at[i]):
            continue
        t = k * at[i]
        if d == 0:
            if np.isnan(hi):
                hi, lo, hii, loi = h[i], l[i], i, i
            if h[i] > hi:
                hi, hii = h[i], i
            if l[i] < lo:
                lo, loi = l[i], i
            if hi - l[i] >= t and hii < i:
                d, sh, lo, loi = -1, hi, l[i], i
            elif h[i] - lo >= t and loi < i:
                d, sl, sli, hi, hii = 1, lo, loi, h[i], i
        elif d == 1:
            if h[i] > hi and l[i] < sl:     # one candle beyond both ends: the leg starts again from its low
                sl, sli, hi, hii, act = l[i], i, h[i], i, False
            elif h[i] > hi:
                hi, hii = h[i], i
            elif hi - l[i] >= t or l[i] < sl:
                if act and hi < B:          # lower high inside the leg: range
                    act = False
                d, sh, lo, loi = -1, hi, l[i], i
                hi, hii = c[i], i
        else:
            if l[i] < lo:
                lo, loi, hi, hii = l[i], i, c[i], i
            else:
                if h[i] > hi:
                    hi, hii = h[i], i
            if h[i] > sh or (loi < i and h[i] - lo >= t):
                psl, sl, sli, d, hi = sl, lo, loi, 1, max(hi, h[i])
                hii = i if hi == h[i] else hii
                if act and sl <= A:
                    act = False
        if act and c[i] < A:
            act = False
        # a close above the last confirmed high with a higher low = up trend, drawn from the last confirmed low
        if d == 1 and c[i] > sh and sl > psl and (not act or A != sl):
            act, A, ai, B, bi, new = True, sl, sli, hi, hii, True
            seen[:] = False
        if act and h[i] > B:
            B, bi, new = h[i], i, True
            seen[:] = False
        state[i] = act
        if act and bi > ai:                 # A and B on one candle: order unknown, no event
            if new:
                highs[nh, 0], highs[nh, 1], highs[nh, 2], highs[nh, 3], highs[nh, 4] = i, ai, bi, A, B
                nh += 1
            r = (B - c[i]) / (B - A)
            for z in range(nz):
                if edges[z] <= r < edges[z + 1] and not seen[z]:
                    seen[z] = True
                    ev[ne, 0], ev[ne, 1], ev[ne, 2], ev[ne, 3], ev[ne, 4] = i, z, r, A, B
                    ev[ne, 5], ev[ne, 6], ev[ne, 9] = ai, bi, max(min_wait, bi - ai)
                    live[nl] = ne
                    nl += 1
                    ne += 1
    return state, ev[:ne], highs[:nh]


def both(bars, k=2.0, what=1):
    """The trend after each close, then the events (what=1) or the highs (what=2) of up trends and of down trends."""
    _, h, l, c = bars
    a = atr(h, l, c)
    u = scan(h, l, c, a, EDGES, k)
    d = scan(-l, -h, -c, a, EDGES, k)
    return u[0].astype(np.int8) - d[0].astype(np.int8), u[what], d[what]


def context(state, closes, t, d):
    """Big trend at the last closed big candle, seen from a small trend of direction d: 0 with, 1 against, 2 none."""
    j = np.searchsorted(closes, t, side="right") - 1
    s = np.where(j >= 0, state[np.maximum(j, 0)], 0)
    return np.where(s == 0, 2, np.where(s == (1 if d == 0 else -1), 0, 1))


def events(base, grids, k=2.0, what=1):
    """Yields scale, direction (0 up, 1 down), candles, events, context, half. Scale 0-2: big trend of pair p, context 0.
    Scale 3-5: small trend, context 0 with, 1 against, 2 no big trend."""
    bars = {tf: resample(*base, grids[tf][0]) for tf in grids}
    res = {tf: both(bars[tf], k, what) for tf in grids}
    for p, (big, small) in enumerate(PAIRS):
        for scale, tf in ((p, big), (p + 3, small)):
            for d, ev in ((0, res[tf][1]), (1, res[tf][2])):
                i = ev[:, 0].astype(int)
                ctx = context(res[big][0], grids[big][1], grids[tf][1][i], d) if scale >= 3 else np.zeros(len(i), int)
                yield scale, d, bars[tf], ev, ctx, (i >= len(grids[tf][0]) // 2).astype(int)


def tables(base, grids, k=2.0):
    """Counts [scale, direction(up, down), context, zone, half, (n, continue, break, range, later continue, later break, sum(1 - r))]."""
    out = np.zeros((6, 2, 3, 5, 2, 7))
    for scale, d, _, ev, ctx, half in events(base, grids, k):
        ok = ev[:, 7] > 0
        ev, ctx, half = ev[ok], ctx[ok], half[ok]
        z, r, w = ev[:, 1].astype(int), ev[:, 7], ev[:, 8]
        for col, v in enumerate((np.ones(len(z)), r == 1, r == 2, r == 3, (r == 3) & (w == 1), (r == 3) & (w == 2), 1 - ev[:, 2])):
            np.add.at(out[scale, d], (ctx, z, half, col), v)
    return out


def main(n, k=2.0, out="counts.npz"):
    cells = {}
    for m in MARKETS:
        t0 = time.time()
        d = load(m)
        base = tuple(d[x].to_numpy(float) for x in "ohlc")
        grids = {tf: starts(d.index, tf, m) for tf in TF}
        real = tables(base, grids, k)
        fake = np.stack([tables(flip(*base, 1000 + s), grids, k) for s in range(n)])
        cells[m], cells[m + "_fake"] = real, fake
        print(f"{m}: {d.index[0]} to {d.index[-1]}, {len(d)} 5m candles, biggest jump between candles "
              f"{100 * np.abs(np.log(base[0][1:] / base[3][:-1])).max():.1f}%, {time.time() - t0:.0f}s", flush=True)
    np.savez_compressed(os.path.join(HERE, out), **cells)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(int(a[0]) if a else 200, *((float(a[1]), a[2]) if len(a) == 3 else ()))
