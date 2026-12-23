"""BTC again, second by second: Binance BTCUSDT 1-second candles (public API, no key), 1 minute before to 30 minutes after every news time.

Stop orders fill three ways: at the order price ("exact"), at the last trade of the second that reached it ("close"),
at the worst trade of that second ("worst"). After the first 30 minutes 1-minute candles are used, fills at the order price.

python binance_seconds.py fetch | run
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import fetch_prices
import sim

DATA = Path(__file__).parent / "data"
FILE = DATA / "BTC_binance.npz"
FINE = 31 * 60                                       # seconds of 1-second candles, from 1 minute before the news
MIN = sim.MIN
SIZES, WAYS = (0.5, 1, 2), ("exact", "close", "worst")


def get(interval, start, limit):
    url = f"https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval={interval}&startTime={start}&limit={limit}"
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                return [[int(k[0])] + [float(v) for v in k[1:5]] for k in json.load(r)]
        except (OSError, ValueError):
            time.sleep(1 + 2 * attempt)
    raise RuntimeError(url)


def one(t):
    a = t - MIN
    sec = [k for k in get("1s", a, 1000) + get("1s", a + 1000_000, FINE - 1000) if k[0] < a + FINE * 1000]
    minute = get("1m", t - 240 * MIN, 480)
    ok = len(sec) == FINE and sec[-1][0] == a + (FINE - 1) * 1000 and len(minute) == 480 and minute[-1][0] == t + 239 * MIN
    return (np.array(sec)[:, 1:], np.array(minute)[:, 1:]) if ok else None


def fetch():
    t0, times = time.time(), fetch_prices.news("BTC")
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(one, times))
    keep = [i for i, g in enumerate(got) if g]
    np.savez_compressed(FILE, t=np.array([times[i] for i in keep]), sec=np.array([got[i][0] for i in keep], np.float64),
                        minute=np.array([got[i][1] for i in keep], np.float64))
    print(len(keep), "of", len(times), "news times,", round(time.time() - t0), "s")


def fill(level, side, i, o, h, l, c, way):
    """Fill of a stop order that trades in direction `side` (+1 buys) and is reached in candle i."""
    base = max(level, o[i]) if side > 0 else min(level, o[i])
    if way == "exact" or i >= FINE:
        return base
    v = c[i] if way == "close" else h[i] if side > 0 else l[i]
    return max(base, v) if side > 0 else min(base, v)


def position(o, h, l, c, k, entry, side, s, n, way, stop, target):
    """Follow one position from candle k on. Returns its result in R."""
    lo, hi = (l, h) if side > 0 else (-h, -l)
    i, j = sim.first(lo[k:] <= side * stop) + k, sim.first(hi[k:] >= side * target) + k
    if i >= len(o) and j >= len(o):
        return side * (c[-1] - entry) / s
    if j < i:
        return side * (target - entry) / s
    return side * (fill(stop, -side, i, o, h, l, c, way) - entry) / s


def both(bars, s, n, way):
    """(A, B, was B filled)"""
    o, h, l, c = bars.T
    p = o[0]
    a = sum(position(o, h, l, c, 0, p, d, s, n, way, p - d * s, p + d * n * s) for d in (1, -1))
    up, down = sim.first(h >= p + s), sim.first(l <= p - s)
    k = min(up, down)
    if k == len(o):
        return a, 0.0, 0
    side = (1 if up < down else -1) if up != down else (1 if c[k] < o[k] else -1)      # both in one second: the losing order counts
    e = fill(p + side * s, side, k, o, h, l, c, way)
    if side * (c[k] - (e - side * s)) <= 0:                                             # that second already ends beyond the stop
        return a, side * (c[k] - e) / s if way != "exact" else -1.0, 1
    return a, position(o, h, l, c, k + 1, e, side, s, n, way, e - side * s, e + side * n * s) if k + 1 < len(o) else 0.0, 1


def run():
    z = np.load(FILE)
    t, sec, minute = z["t"], z["sec"], z["minute"]
    kinds = {e["ts"]: set(e["kinds"]) for e in json.loads((DATA / "events.json").read_text(encoding="utf-8"))}
    day = np.array([datetime.fromtimestamp(x / 1000, ZoneInfo("America/New_York")).date().isoformat() for x in t])
    res = np.full((len(t), len(SIZES), len(sim.NS), len(WAYS), 3), np.nan)
    unit = np.zeros((len(t), len(SIZES)))
    for q in range(len(t)):
        a = sim.atr15(np.arange(480) * MIN + t[q] - 240 * MIN, minute[q], t[q] - MIN)
        if not a:
            continue
        bars = np.vstack([sec[q], minute[q][240 + 30:]])
        for i, k in enumerate(SIZES):
            unit[q, i] = bars[0, 0] / (k * a)
            for j, n in enumerate(sim.NS):
                for w, way in enumerate(WAYS):
                    res[q, i, j, w] = both(bars, k * a, n, way)
    np.savez_compressed(DATA / "BTC_binance_results.npz", t=t, day=day, res=res, unit=unit)
    good = ~np.isnan(res[:, 0, 0, 0, 0])
    half = np.arange(len(t)) < len(t) // 2
    print(good.sum(), "news times")
    for group in ("ALL", "CPI", "NFP", "FOMC", "PPI", "GDP/PCE", "ISM"):
        g = good & np.array([group == "ALL" or group in kinds.get(int(x), ()) for x in t])
        for i, k in enumerate(SIZES):
            for j in (0, 2, 4, 7):
                line = f"{group:8} n={g.sum():3} stop {k} ATR {sim.NS[j]:2}RR"
                for v, name in ((0, "A"), (1, "B")):
                    for w, way in enumerate(WAYS):
                        r = res[g, i, j, w, v]
                        legs = 2 if v == 0 else res[g, i, j, w, 2]
                        m, se = sim.clustered(r - .0004 * unit[g, i] * legs, day[g])
                        line += f" | {name} {way} {m:+.2f}±{se:.2f}" + (f" gross {r.mean():+.2f}" if way == "exact" else "")
                net = res[:, i, j, 1, 1] - .0004 * unit[:, i] * res[:, i, j, 1, 2]
                h = [np.flatnonzero(g)[:g.sum() // 2], np.flatnonzero(g)[g.sum() // 2:]]
                print(line, "| B close halves", [round(float(net[x].mean()), 2) for x in h])


if __name__ == "__main__":
    fetch() if sys.argv[1] == "fetch" else run()
