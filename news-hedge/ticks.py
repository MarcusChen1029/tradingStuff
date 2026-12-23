"""Versions A and B again, on Dukascopy's real bid and ask quotes. Rules: SPEC.md, second part.

python ticks.py    every news time whose files are all on disk -> data/ticks.csv, data/ticks_skipped.json
"""
import csv
import json
import lzma
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import fetch_ticks
import sim

DATA = Path(__file__).resolve().parent / "data"
NY = ZoneInfo("America/New_York")
MIN = 60_000
POINT = {"EURUSD": 1e5, "XAUUSD": 1e3}
TICK_MINUTES = 30
EPS = 1e-9                                                   # a quote exactly at the order price counts as touched
WIDER = np.array([0, EPS, -EPS, 0])                          # the same for candles: open, high, low, close
SIZES = (0.5, 1, 2)
# way of filling: (delay of market and stop orders in ms, None = filled at the level; target may fill better than its price; cost of one leg, share of the price)
MODES = {"gross": (None, False, 0.0), "spread": (0, False, 0.0), "best": (0, True, 0.0), "real": (250, False, 0.00005)}
FIELDS = ["pair", "ts", "day", "kinds", "k", "n", "mode", "price", "s", "a", "a_exit", "b", "b_exit", "spread_in", "spread_max"]


def decode_ticks(raw, hour_ms, point):
    """ms, bid, ask of one hour file."""
    r = np.frombuffer(lzma.decompress(raw) if raw else b"", dtype=[("t", ">u4"), ("ask", ">u4"), ("bid", ">u4"), ("av", ">f4"), ("bv", ">f4")])
    return hour_ms + r["t"].astype(np.int64), r["bid"] / point, r["ask"] / point


def decode_day(raw, day_ms, point):
    """ms and open, high, low, close of one day of 1-minute candles."""
    r = np.frombuffer(lzma.decompress(raw) if raw else b"", dtype=[("t", ">u4"), ("o", ">u4"), ("c", ">u4"), ("l", ">u4"), ("h", ">u4"), ("v", ">f4")])
    return day_ms + r["t"].astype(np.int64) * 1000, np.stack([r["o"], r["h"], r["l"], r["c"]], 1) / point


def grid(ts, x, a, b):
    """Every minute from a up to b; a missing minute is flat at the last close. None if nothing comes before the first gap."""
    want = np.arange(a, b, MIN)
    i = np.searchsorted(ts, want, "right") - 1
    if len(ts) == 0 or i[0] < 0:
        return None
    out = x[i].copy()
    late = ts[i] != want
    out[late] = out[late][:, 3:4]
    return out


class Quotes:
    """The quotes of one news time: ticks from one minute before it to 30 minutes after it, then bid and ask candles."""

    def __init__(self, t, bid, ask, cbid, cask):
        self.t, self.bid, self.ask, self.cbid, self.cask = t, bid, ask, cbid, cask

    def mid(self):
        m, c = (self.bid + self.ask) / 2, (self.cbid + self.cask) / 2
        return Quotes(self.t, m, m, c, c)

    def at(self, ms):
        """Index of the quote that stands at this time."""
        return max(int(np.searchsorted(self.t, ms, "right")) - 1, 0)


def leg(q, i0, entry, side, s, n, delay, better=False):
    """One position held from tick i0 (i0 = len(ticks): from the first candle). Returns (R, 'stop' | 'target' | 'time')."""
    out = q.bid if side > 0 else q.ask                            # the side of the market where the position is closed
    move = side * (out[i0:] - entry)
    i, j = (sim.first(m) if len(move) else 0 for m in (move <= EPS - s, move >= n * s - EPS))
    if j < i:
        return float(move[j]) / s if better else float(n), "target"          # better: the quote that jumped over the target
    if i < len(move):
        if delay is None:
            return -1.0, "stop"
        return side * (out[q.at(q.t[i0 + i] + delay)] - entry) / s, "stop"
    c = q.cbid if side > 0 else q.cask
    if len(c) == 0:
        return float(move[-1]) / s, "time"
    r, how, _ = sim.leg(*(c + WIDER).T, entry, side, s, n)
    return r, how


def hedge(q, s, n, delay, better=False):
    i = q.at(q.t[0] + (delay or 0))
    a, x = leg(q, i, q.ask[i], 1, s, n, delay, better)
    b, y = leg(q, i, q.bid[i], -1, s, n, delay, better)
    return a + b, f"{x}/{y}"


def breakout(q, s, n, delay, better=False):
    p = (q.bid[0] + q.ask[0]) / 2
    up, down = sim.first(q.ask >= p + s - EPS), sim.first(q.bid <= p - s + EPS)
    k, side = min(up, down), 1 if up <= down else -1
    if k < len(q.t):
        i = k if delay is None else q.at(q.t[k] + delay)
        entry = p + side * s if delay is None else (q.ask if side > 0 else q.bid)[i]
        return leg(q, i, entry, side, s, n, delay, better)
    if len(q.cbid) == 0:
        return 0.0, "none"
    up, down = sim.first(q.cask[:, 1] >= p + s - EPS), sim.first(q.cbid[:, 2] <= p - s + EPS)
    k = min(up, down)
    if k == len(q.cbid):
        return 0.0, "none"
    if up == down:
        return -1.0, "stop"
    side = 1 if up < down else -1
    entry = max(p + s, q.cask[k, 0]) if side > 0 else min(p - s, q.cbid[k, 0])
    r, how, _ = sim.leg(*((q.cbid if side > 0 else q.cask)[k:] + WIDER).T, entry, side, s, n, skip_stop_on_first=True)
    return r, how


def read(path):
    return (fetch_ticks.OUT / path).read_bytes()


def load(pair, t):
    """(Quotes, ATR) of one news time, or the reason why there is none."""
    point = POINT[pair]
    files = [p for p in fetch_ticks.paths(t) if p.startswith(pair)]
    if not all((fetch_ticks.OUT / p).exists() for p in files):
        return "not downloaded"
    hours = sorted({m // (60 * MIN) * 60 * MIN for m in (t - MIN, t, t + TICK_MINUTES * MIN - 1)})
    parts = [decode_ticks(read(fetch_ticks.hour_path(pair, fetch_ticks.utc(h))), h, point) for h in hours]
    tt, bid, ask = (np.concatenate(z) for z in zip(*parts))
    a, b = np.searchsorted(tt, [t - MIN, t + TICK_MINUTES * MIN])
    if np.searchsorted(tt, t) == a:
        return "no quotes before the news"
    if a:                                                          # the quote that stands when the minute begins
        a -= 1
    tt, bid, ask = tt[a:b].copy(), bid[a:b], ask[a:b]
    tt[0] = max(tt[0], t - MIN)
    days = sorted({fetch_ticks.utc(m).date() for m in (t - 240 * MIN, t, t + 240 * MIN)})
    side = {}
    for name in ("BID", "ASK"):
        got = [decode_day(read(fetch_ticks.day_path(pair, d, name)), int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000), point) for d in days]
        side[name] = [np.concatenate(z) for z in zip(*got)]
    cb, ca = (grid(*side[name], t + TICK_MINUTES * MIN, t + 240 * MIN) for name in ("BID", "ASK"))
    before = grid(*side["BID"], t - 240 * MIN, t)
    if cb is None or ca is None or before is None:
        return "no candles"
    atr = sim.atr15(np.arange(t - 240 * MIN, t, MIN), before, t - MIN)
    return (Quotes(tt, bid, ask, cb, ca), atr) if atr else "no ATR"


def one(job):
    pair, t, kinds = job
    got = load(pair, t)
    if isinstance(got, str):
        return [], (pair, t, got)
    q, atr = got
    m, day, rows = q.mid(), datetime.fromtimestamp(t / 1000, NY).date().isoformat(), []
    p, spread = m.bid[0], q.ask - q.bid
    minute = (q.t >= t) & (q.t < t + MIN)
    widest = float(spread[minute].max()) if minute.any() else float("nan")
    for k in SIZES:
        s = k * atr
        for n in sim.NS:
            for mode, (delay, better, cost) in MODES.items():
                fee = cost * p / s
                use = m if mode == "gross" else q
                (a, ax), (b, bx) = hedge(use, s, n, delay, better), breakout(use, s, n, delay, better)
                rows.append([pair, t, day, kinds, k, n, mode, p, round(s, 6), round(a - 2 * fee, 5), ax, round(b - fee * (bx != "none"), 5), bx,
                             round(spread[0], 6), round(widest, 6)])
    return rows, None


def main():
    ev = json.loads((DATA / "events.json").read_text(encoding="utf-8"))
    use = set(fetch_ticks.news())
    jobs = [(pair, e["ts"], "+".join(e["kinds"])) for pair in POINT for e in ev if e["ts"] in use]
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(one, jobs, chunksize=20))
    with open(DATA / "ticks.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for rows, _ in got:
            w.writerows(rows)
    skipped = [s for _, s in got if s]
    (DATA / "ticks_skipped.json").write_text(json.dumps(skipped))
    for pair in POINT:
        why = [s[2] for s in skipped if s[0] == pair]
        print(pair, sum(1 for (j, (r, _)) in zip(jobs, got) if r and j[0] == pair), "times used; skipped", {w: why.count(w) for w in set(why)})


if __name__ == "__main__":
    main()
