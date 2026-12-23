"""The two ways to trade a news time, on 1-minute candles. Results are in R (R = one side's stop distance). Rules: SPEC.md."""
import numpy as np

MIN = 60_000
HOLD = 240                       # minutes after the news before what is still open is closed
NS = (3, 4, 5, 6, 7, 8, 9, 10)


def first(mask):
    """Index of the first True, or a number past the end."""
    i = int(mask.argmax())
    return i if mask[i] else len(mask)


def atr15(ts, x, entry_ts, n=14):
    """Mean true range of the last n full 15-minute candles that end at or before entry_ts; None if minutes are missing."""
    end = entry_ts // (15 * MIN) * (15 * MIN)
    a = np.searchsorted(ts, end - (n + 1) * 15 * MIN)
    b = np.searchsorted(ts, end)
    if b - a != (n + 1) * 15:
        return None
    h = x[a:b, 1].reshape(-1, 15).max(1)
    l = x[a:b, 2].reshape(-1, 15).min(1)
    c = x[a:b, 3].reshape(-1, 15)[:, -1]
    return float(np.mean(np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1])))


def leg(o, h, l, c, entry, side, s, n, good=False, skip_stop_on_first=False):
    """One position opened at `entry` before or in candle 0. Returns (R before costs, 'stop' | 'target' | 'time', candle of the exit).

    good=False: a candle that touches both levels counts as the stop. good=True: as the target.
    skip_stop_on_first: candle 0's range before the entry must not stop the position (used by the stop-order version).
    """
    if side < 0:                                     # a short is a long on the mirrored price
        o, h, l, c, entry = -o, -l, -h, -c, -entry
    stop, target = entry - s, entry + n * s
    hit = l <= stop
    if skip_stop_on_first:
        hit = hit.copy()
        hit[0] = c[0] <= stop
    i, j = first(hit), first(h >= target)
    if i == len(o) and j == len(o):
        return (c[-1] - entry) / s, "time", len(o) - 1
    if j < i or (j == i and good):
        return float(n), "target", j
    fill = stop if (i == 0 and skip_stop_on_first) else min(stop, o[i])      # opened beyond the stop: filled at the open
    return (fill - entry) / s, "stop", i


def hedge(bars, s, n, good=False):
    """A: long and short at the open of the minute before the news. Returns (R of both sides together, exits)."""
    o, h, l, c = bars.T[:4]
    a, x, _ = leg(o, h, l, c, o[0], 1, s, n, good)
    b, y, _ = leg(o, h, l, c, o[0], -1, s, n, good)
    return a + b, (x, y)


def breakout(bars, s, n, good=False):
    """B: buy stop s above, sell stop s below; the first one filled cancels the other. Returns (R, exits); no fill = (0, ('none',))."""
    o, h, l, c = bars.T[:4]
    p = o[0]
    up, down = first(h >= p + s), first(l <= p - s)
    if up == down == len(o):
        return 0.0, ("none",)
    k = min(up, down)
    if up == down:                                   # both orders touched within one minute
        if good and max(h[k] - p, p - l[k]) >= (n + 1) * s:          # best case: one side ran to its target first
            return float(n), ("target",)
        return -1.0, ("stop",)                       # the way to the other order crosses this side's stop
    side = 1 if up < down else -1
    entry = max(p + s, o[k]) if side > 0 else min(p - s, o[k])
    r, how, _ = leg(o[k:], h[k:], l[k:], c[k:], entry, side, s, n, good, skip_stop_on_first=True)
    return r, (how,)


def stop_fills(bars, s, n):
    """How many stop orders fill in the news minute (candle 1) and in other minutes: (A news, A other, B news, B other)."""
    o, h, l, c = bars.T[:4]
    p = o[0]
    at = [i for side in (1, -1) for _, how, i in [leg(o, h, l, c, p, side, s, n)] if how == "stop"]
    b = []
    up, down = first(h >= p + s), first(l <= p - s)
    k = min(up, down)
    if k < len(o):                                   # the entry is a stop order too
        side = 1 if up < down else -1
        entry = max(p + s, o[k]) if side > 0 else min(p - s, o[k])
        _, how, i = leg(o[k:], h[k:], l[k:], c[k:], entry, side, s, n, skip_stop_on_first=True)
        b = [k] + ([k] if up == down else [k + i] if how == "stop" else [])
    return at.count(1), len(at) - at.count(1), b.count(1), len(b) - b.count(1)


def window(ts, x, news_ts, hold=HOLD):
    """The candles from one minute before the news to `hold` minutes after it; None if any is missing."""
    a = np.searchsorted(ts, news_ts - MIN)
    b = np.searchsorted(ts, news_ts + hold * MIN)
    return x[a:b, :4] if b - a == hold + 1 else None


def clustered(r, day):
    """Mean and its standard error, with results of one day counted as one block."""
    r = np.asarray(r, float)
    m = r.mean()
    _, g = np.unique(day, return_inverse=True)
    k = g.max() + 1
    if k < 3:
        return m, float("nan")
    return m, float(np.sqrt((np.bincount(g, r - m) ** 2).sum() * k / (k - 1)) / len(r))
