"""Candle statistics: streaks, shapes, patterns, timeframe combinations.

A condition only uses candles that are finished when the next candle opens.
Colour: +1 green (close > open), -1 red, 0 flat. A flat candle ends a streak and is
left out of the green/red percentage. web/core.js repeats the candle code for the live
page; test_core.py checks that both give the same answer.
"""
import numpy as np

MIN = 60_000
M15, HOUR, DAY = 15 * MIN, 60 * MIN, 1440 * MIN
TF = {"5m": 5 * MIN, "15m": M15, "1h": HOUR, "4h": 4 * HOUR, "1d": DAY}
TFS = ["15m", "1h", "4h", "1d"]
PAIRS = [("15m", "1h"), ("15m", "4h"), ("15m", "1d"), ("1h", "4h"), ("1h", "1d"), ("4h", "1d")]
NEXT_UP = {"15m": "1h", "1h": "4h", "4h": "1d"}
MAX_STREAK, MAX_PARENT, MAX_CHILD = 8, 4, 5   # the last step means "or more"
LOOK = 20                                     # candles used for usual size and recent high/low
PROGRESS = np.array([0, 0, 0, 1, 2, 3, 0])     # region -> table of the forming-candle odds
SIZE_EDGES = [0.5, 0.8, 1.25, 2]              # range / median range of the 20 candles before
U_EDGES = [-1.6, -1.1, -0.8, -0.55, -0.35, -0.2, -0.07, 0.07, 0.2, 0.35, 0.55, 0.8, 1.1, 1.6]
SHAPES = ["full", "upper", "lower", "doji", "both", "body", "plain"]
PATTERNS = ["bull_engulf", "bear_engulf", "inside", "outside", "morning", "evening",
            "two_lower", "two_upper", "break_high", "break_low"]


# ---------- trading hours ----------

LENGTH = {"utc": DAY, "cme": 23 * HOUR, "us": 6 * HOUR + 30 * MIN}


def ny_offset(ts):
    """New York offset from UTC in ms (US rule: 2nd Sunday of March to 1st Sunday of November)."""
    d = ts.astype("datetime64[ms]")
    y = d.astype("datetime64[Y]")

    def sunday(month, nth, hour):
        first = (y.astype("datetime64[M]") + month).astype("datetime64[D]")
        dow = (first.astype(int) + 4) % 7  # Sunday = 0
        return (first + (7 - dow) % 7 + 7 * (nth - 1)).astype("datetime64[ms]").astype(np.int64) + hour * HOUR

    dst = (ts >= sunday(2, 2, 7)) & (ts < sunday(10, 1, 6))
    return np.where(dst, -4 * HOUR, -5 * HOUR)


def sessions(ts, kind):
    """(session day, ms since the session opened, inside trading hours)."""
    if kind == "utc":
        return ts // DAY, ts % DAY, np.ones(len(ts), bool)
    local = ts + ny_offset(ts)
    if kind == "cme":                      # 18:00 to 17:00 New York, named by its last day
        x = local + 6 * HOUR
        day, off = x // DAY, x % DAY
        ok = off < 23 * HOUR
    else:                                  # us: 9:30 to 16:00 New York
        day, off = local // DAY, local % DAY - 9 * HOUR - 30 * MIN
        ok = (off >= 0) & (off < 6 * HOUR + 30 * MIN)
    return day, off, ok & ((day + 3) % 7 < 5)


REGIONS = ["asia", "asia_eu", "eu", "eu_ny", "ny", "none", "weekend"]


def london_offset(ts):
    """London offset from UTC in ms (last Sunday of March to last Sunday of October, 01:00 UTC)."""
    y = ts.astype("datetime64[ms]").astype("datetime64[Y]")

    def sunday(month):
        end = (y.astype("datetime64[M]") + month + 1).astype("datetime64[D]") - 1
        return (end - (end.astype(int) + 4) % 7).astype("datetime64[ms]").astype(np.int64) + HOUR

    return np.where((ts >= sunday(2)) & (ts < sunday(9)), HOUR, 0)


def regions(ts):
    """Which stock markets are open at `ts` (index into REGIONS).

    Asia: Tokyo open to Hong Kong close, 00:00-08:00 UTC. Europe: London 8:00-16:30.
    New York: 9:30-16:00. Exchange holidays are ignored.
    """
    lon, ny = (ts + london_offset(ts)) % DAY, (ts + ny_offset(ts)) % DAY
    a = ts % DAY < 8 * HOUR
    e = (lon >= 8 * HOUR) & (lon < 16 * HOUR + 30 * MIN)
    n = (ny >= 9 * HOUR + 30 * MIN) & (ny < 16 * HOUR)
    weekend = (ts // DAY + 3) % 7 > 4
    return np.select([weekend, a & e, a, e & n, e, n], [6, 1, 0, 3, 2, 4], 5)


def candle_region(t, tf, kind):
    """Region at the middle of the candle that opens at `t`; known before it opens."""
    off, step = sessions(t, kind)[1], TF[tf]
    start = off // step * step
    return regions(t - off + (start + np.minimum(start + step, LENGTH[kind])) // 2)


# ---------- candles ----------

def streaks(col):
    """Signed length of the run of equal colours ending at each candle."""
    col = np.asarray(col)
    i = np.arange(len(col))
    new = np.r_[True, col[1:] != col[:-1]] if len(col) else np.zeros(0, bool)
    return (i - np.maximum.accumulate(np.where(new, i, 0)) + 1) * col


def shapes(o, h, l, c):
    rng = h - l
    safe = np.where(rng > 0, rng, 1)
    body, up, lo = np.abs(c - o) / safe, (h - np.maximum(o, c)) / safe, (np.minimum(o, c) - l) / safe
    return np.select([rng <= 0, body >= .8, (up >= .5) & (up >= 2 * lo), (lo >= .5) & (lo >= 2 * up),
                      body <= .1, (up >= .3) & (lo >= .3), body >= .5], [6, 0, 1, 2, 3, 4, 5], 6)


def rolling(x, n, fn):
    """fn over the n values BEFORE each position; nan where there are fewer."""
    out = np.full(len(x), np.nan)
    if len(x) > n:
        out[n:] = fn(np.lib.stride_tricks.sliding_window_view(x, n)[:-1], axis=1)
    return out


def candles(base, step, kind, end=None):
    """Group base bars into candles of one timeframe and describe each candle.

    A last candle that is still open at `end` is left out, but `of` keeps its number.
    """
    key = base["day"] * 1000 + (0 if step == DAY else base["off"] // step)
    first = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    last = np.r_[first[1:], len(key)] - 1
    of = np.repeat(np.arange(len(first)), last - first + 1)
    if end is not None and len(first):
        i = first[-1]
        n = LENGTH[kind] if step == DAY else min((base["off"][i] // step + 1) * step, LENGTH[kind])
        if base["ts"][i] - base["off"][i] + n > end:
            first, last = first[:-1], last[:-1]
    if not len(first):
        raise ValueError("no finished candle")
    o, c = base["o"][first], base["c"][last]
    stop = last[-1] + 1
    h, l = np.maximum.reduceat(base["h"][:stop], first), np.minimum.reduceat(base["l"][:stop], first)
    f = dict(t=base["ts"][first], first=first, last=last, o=o, h=h, l=l, c=c, of=of)
    f["col"] = np.sign(c - o).astype(int)
    f["ret"] = (c / o - 1) * 1e4  # basis points
    f["streak"] = streaks(f["col"])
    f["shape"] = shapes(o, h, l, c)
    rng = h / l - 1
    f["usual"] = rolling(rng, LOOK, np.median)
    f["ready"] = f["usual"] > 0
    f["size"] = np.digitize(rng / np.where(f["ready"], f["usual"], 1), SIZE_EDGES)
    hi, lo = rolling(h, LOOK, np.max), rolling(l, LOOK, np.min)
    top, bot = np.fmax(hi, h), np.fmin(lo, l)
    pos = (c - bot) / np.where(top > bot, top - bot, 1)
    f["ctx"] = np.where(pos < 1 / 3, 0, np.where(pos > 2 / 3, 2, 1))
    f["pat"] = patterns(f, hi, lo)
    return f


def patterns(f, hi, lo):
    o, h, l, c, col, sh = (f[k] for k in ("o", "h", "l", "c", "col", "shape"))
    n = len(o)
    out = np.zeros((n, len(PATTERNS)), bool)
    if n < 3:
        return out
    b = np.abs(c - o)
    po, ph, pl, pc, pcol, pb = (np.r_[x[:1], x[:-1]] for x in (o, h, l, c, col, b))
    qo, qc, qcol, qb = (np.r_[x[:1], x[:1], x[:-2]] for x in (o, c, col, b))
    qr = np.r_[(h - l)[:1], (h - l)[:1], (h - l)[:-2]]
    star = (qb >= .5 * qr) & (pb <= .3 * qb)
    mid = (qo + qc) / 2
    psh = np.r_[-1, sh[:-1]]
    out[:, 0] = (pcol < 0) & (col > 0) & (c >= po) & (o <= pc) & (b > pb)
    out[:, 1] = (pcol > 0) & (col < 0) & (c <= po) & (o >= pc) & (b > pb)
    out[:, 2] = (h <= ph) & (l >= pl)
    out[:, 3] = (h > ph) & (l < pl)
    out[:, 4] = (qcol < 0) & star & (col > 0) & (c > mid)
    out[:, 5] = (qcol > 0) & star & (col < 0) & (c < mid)
    out[:, 6] = (sh == 2) & (psh == 2)
    out[:, 7] = (sh == 1) & (psh == 1)
    out[:, 8] = c > hi
    out[:, 9] = c < lo
    out[:2] = False
    return out


def build(ts, o, h, l, c, kind, tfs, only_days=None, end=None):
    """Finished candles of every timeframe from base bars inside trading hours."""
    day, off, ok = sessions(ts, kind)
    if only_days is not None:
        ok &= np.isin(day, only_days)
    base = dict(ts=ts[ok], day=day[ok], off=off[ok], o=o[ok], h=h[ok], l=l[ok], c=c[ok])
    frames = {tf: candles(base, TF[tf], kind, end) for tf in tfs}
    frames["base"] = base
    return frames


def done(frames, tf, start):
    """Newest candle of `tf` finished when base bar `start` opens (-1 if none)."""
    return frames[tf]["of"][start] - 1


# ---------- conditions ----------

def clip(x, m):
    return np.clip(x, -m, m) + m


def conditions(frames, has15):
    """{group: (time, keys, shape, colour, return)} of the next candle for every condition.

    Groups with a 15m candle come from the 15m data, the others from the longer 1h data.
    """
    out = {}
    tfs = [t for t in TFS if t in frames]

    def want(*names):
        return all(n in frames for n in names) and (has15 is None or ("15m" in names) == has15)

    for tf in tfs:
        f = frames[tf]
        col, ret, t = f["col"][1:], f["ret"][1:], f["t"][1:]
        if want(tf):
            p = {k: f[k][:-1] for k in ("streak", "shape", "size", "ctx", "ready", "pat", "o", "c")}
            g = (p["c"] >= p["o"]).astype(int)
            r = p["ready"]
            ret3 = np.full(len(col), np.nan)
            if len(col) > 3:
                ret3[:-2] = (f["c"][3:] / f["o"][1:-2] - 1) * 1e4
            ok3 = np.isfinite(ret3)
            out[f"streak|{tf}"] = (t, (clip(p["streak"], MAX_STREAK),), (2 * MAX_STREAK + 1,), col, ret)
            out[f"size|{tf}"] = (t[r], (g[r], p["size"][r]), (2, 5), col[r], ret[r])
            out[f"shape|{tf}"] = (t, (p["shape"], g), (7, 2), col, ret)
            out[f"shape3|{tf}"] = (t[ok3], (p["shape"][ok3], g[ok3]), (7, 2), np.sign(ret3[ok3]).astype(int), ret3[ok3])
            out[f"shapectx|{tf}"] = (t[r], (p["shape"][r], g[r], p["ctx"][r]), (7, 2, 3), col[r], ret[r])
            i, j = np.nonzero(p["pat"])
            out[f"pattern|{tf}"] = (t[i], (j,), (len(PATTERNS),), col[i], ret[i])
            k = ok3[i]
            out[f"pattern3|{tf}"] = (t[i][k], (j[k],), (len(PATTERNS),), np.sign(ret3[i][k]).astype(int), ret3[i][k])
        if tf in ("15m", "1h"):
            ups = TFS[TFS.index(tf):]
            if want(*ups):
                cs = [f["col"][:-1]] + [last(frames, u, f, "col") for u in ups[1:]]
                ok = np.all([x != 0 for x in cs], axis=0) & (done(frames, "1d", f["first"][1:]) >= 0)
                out[f"align|{tf}"] = (t[ok], tuple((x[ok] > 0).astype(int) for x in cs), (2,) * len(cs), col[ok], ret[ok])
    for ch, pa in PAIRS:
        if want(ch, pa):
            f = frames[ch]
            ok = done(frames, pa, f["first"][1:]) >= 0
            t, col, ret = f["t"][1:][ok], f["col"][1:][ok], f["ret"][1:][ok]
            ps = clip(last(frames, pa, f, "streak")[ok], MAX_PARENT)
            out[f"combo|{ch}|{pa}"] = (t, (ps, clip(f["streak"][:-1][ok], MAX_CHILD)),
                                       (2 * MAX_PARENT + 1, 2 * MAX_CHILD + 1), col, ret)
            pc = last(frames, pa, f, "col")[ok]
            g = (f["c"] >= f["o"])[:-1][ok].astype(int)
            z = pc != 0
            out[f"shapeup|{ch}|{pa}"] = (t[z], (f["shape"][:-1][ok][z], g[z], (pc[z] > 0).astype(int)), (7, 2, 2), col[z], ret[z])
    if want("1h"):
        f = frames["1h"]
        out["hour|1h"] = (f["t"], ((f["t"] // HOUR + 8) % 24,), (24,), f["col"], f["ret"])  # Taipei
    return out


def last(frames, tf, f, field):
    """`field` of the newest finished `tf` candle when each candle of f (from the 2nd) opens."""
    return frames[tf][field][np.maximum(done(frames, tf, f["first"][1:]), 0)]


def tally(keys, col, ret, shape):
    """Array shape+(3,): decided candles, green ones, summed return (bps)."""
    flat = np.ravel_multi_index(keys, shape)
    size = int(np.prod(shape))
    w = col != 0
    return np.stack([np.bincount(flat, w, size), np.bincount(flat, col > 0, size),
                     np.bincount(flat, ret * w, size)], -1).reshape(*shape, 3)


def window(cond, start, end, kind=None):
    """Tables of the candles that opened in [start, end).

    With `kind`, 15m and 1h tables get a last axis: the region of the next candle.
    """
    out = {}
    for k, (t, keys, shape, col, ret) in cond.items():
        m = (t >= start) & (t < end)
        keys = tuple(a[m] for a in keys)
        if kind and split(k):
            keys, shape = (*keys, candle_region(t[m], k.split("|")[1], kind)), (*shape, len(REGIONS))
        out[k] = tally(keys, col[m], ret[m], shape)
    return out


def split(key):
    group, tf = key.split("|")[:2]
    return tf in ("15m", "1h") and group != "hour"


def scheduled(frames, child, parent, length=LENGTH["utc"]):
    """(children each parent should have, its block's start in the session, the block size that counts).

    From the trading hours alone (`length`: the session's length), not from the bars that came.
    The block size that counts is the most common one; a tie goes to the longer block.
    """
    g, base = frames[parent], frames["base"]
    off = base["off"][g["first"]]
    if parent == "1d":
        a, b = np.zeros_like(off), np.full_like(off, length)
    else:
        a = off // TF[parent] * TF[parent]
        b = np.minimum(a + TF[parent], length)
    n = -(-b // TF[child]) - a // TF[child]
    count = np.bincount(n) if len(n) else np.zeros(1, int)
    return n, a, len(count) - 1 - int(np.argmax(count[::-1]))


def inside(frames, child, parent, start, end, kmax=5, length=LENGTH["utc"]):
    """A parent candle is still forming and its first k children share one colour.

    [k-1, colour] -> cases, next child green, parent closes green, summed return from now
    to the parent's close. Only parents of the usual block (scheduled(): by the trading hours,
    not by the bars that came) with all their children count.
    """
    f, g = frames[child], frames[parent]
    a, b = f["of"][g["first"]], f["of"][g["last"]]
    n = b - a + 1
    plan, _, full = scheduled(frames, child, parent, length)
    out = np.zeros((kmax, 2, 4))
    ok = (plan == full) & (n == full) & (g["t"] >= start) & (g["t"] < end) & (g["col"] != 0)
    a, up, close = a[ok], g["col"][ok] > 0, g["c"][ok]
    if not len(a):
        return out
    kids = f["col"][a[:, None] + np.arange(full)]
    for k in range(1, min(full, kmax + 1)):
        now = f["o"][a + k]
        for ci, colour in enumerate((-1, 1)):
            h = np.all(kids[:, :k] == colour, axis=1) & (kids[:, k] != 0)
            out[k - 1, ci] = [h.sum(), (kids[h, k] > 0).sum(), up[h].sum(), ((close[h] / now[h] - 1) * 1e4).sum()]
    return out


def share_left(frames, parent, p, t, length=LENGTH["utc"]):
    """Share of parent candle p still to come at time t, from its scheduled open and close
    (the same quantity the page uses: 1 - (now - from) / (end - from))."""
    i = frames[parent]["first"][p]
    base = frames["base"]
    opened = base["ts"][i] - base["off"][i]    # the session's open
    if parent == "1d":
        a, b = np.zeros_like(opened), np.full_like(opened, length)
    else:
        a = base["off"][i] // TF[parent] * TF[parent]
        b = np.minimum(a + TF[parent], length)
    return (opened + b - t) / (b - a)


def progress(frames, child, parent, start, end, kind=None, length=LENGTH["utc"], ids=None):
    """Chance that a forming candle closes green, from how far it has moved and the time left.

    u = (move since the open / usual range) / sqrt(share of the candle still to come), the share
    from the scheduled times (`length`: the session's length), as on the page.
    [bin of u] -> cases, green, summed return from now to the close, summed u, candles. One candle
    can be several cases, so the last column is the real sample size. In the two open-ended end
    bins the summed u is cases x the median u, so a heavy tail does not drag the row outwards.
    With `kind` a first axis is added: the group (PROGRESS) of the parent's region.
    With a list `ids`, (group, bin, parent's open time) of every case is added to it.
    """
    f, g = frames[child], frames[parent]
    p = g["of"][f["first"]]
    p = p[p < len(g["t"])]                     # the parent must have finished
    k = np.arange(len(p)) - f["of"][g["first"]][p]
    ok = (k > 0) & g["ready"][p] & (g["col"][p] != 0) & (g["t"][p] >= start) & (g["t"][p] < end)
    p, now = p[ok], f["o"][:len(p)][ok]
    rest = np.maximum(share_left(frames, parent, p, f["t"][:len(ok)][ok], length), .02)
    u = (now / g["o"][p] - 1) / g["usual"][p] / np.sqrt(rest)
    bins, size = np.digitize(u, U_EDGES), len(U_EDGES) + 1
    grp = PROGRESS[candle_region(g["t"][p], parent, kind)] if kind else np.zeros(len(p), int)
    groups = PROGRESS.max() + 1 if kind else 1
    out = tally((grp, bins), g["col"][p], (g["c"][p] / now - 1) * 1e4, (groups, size))
    cell = grp * size + bins
    mid = u.copy()
    for c in np.unique(cell[(bins == 0) | (bins == size - 1)]):
        mid[cell == c] = np.median(u[cell == c])
    once = np.unique(cell * (len(g["t"]) + 1) + p) // (len(g["t"]) + 1)
    out = np.concatenate([out, *(np.bincount(a, b, groups * size).reshape(groups, size, 1)
                                 for a, b in ((cell, mid), (once, None)))], -1)
    if ids is not None:
        ids.append((grp, bins, g["t"][p]))
    return out if kind else out[0]


# One session decides, the next one follows: how often does it go the same way?
HANDOFF = [("asia", "eu"), ("eu", "ny"), ("ny", "none"), ("ny", "asia"), ("asia_eu_day", "ny")]


def handoff(base, start, end):
    """{(from, to)}: (time, same direction +1/-1/0, return along the first direction) per day.

    Sessions: Asia until Europe opens, Europe until New York opens, New York until its close, and
    the weekday hours after it. asia_eu_day is Asia and Europe together.
    """
    ts, day = base["ts"], base["ts"] // DAY
    step = HOUR if np.median(np.diff(ts[:200])) >= HOUR else M15
    g = np.array([0, 0, 1, 2, 2, 3, 9])[regions(ts + step // 2)]
    parts = {}
    for name, ids in (("asia", (0,)), ("eu", (1,)), ("ny", (2,)), ("none", (3,)), ("asia_eu_day", (0, 1))):
        j = np.flatnonzero(np.isin(g, ids))
        d, a = np.unique(day[j], return_index=True)
        b = np.r_[a[1:], len(j)] - 1
        parts[name] = {int(x): (base["o"][j[p]], base["c"][j[q]], int(ts[j[p]]))
                       for x, p, q in zip(d, a, b)}
    out = {}
    for a, b in HANDOFF:
        rows = []
        for d, (o, c, _) in parts[a].items():
            nxt = d + (a == "ny" and b == "asia")
            if nxt in parts[b] and nxt < end // DAY:       # today's sessions count from tomorrow
                o2, c2, t = parts[b][nxt]
                if start <= t and c != o:
                    s = np.sign(c - o)
                    rows.append((t, s * np.sign(c2 - o2), s * (c2 / o2 - 1) * 1e4))
        out[a, b] = np.array(rows, float).reshape(-1, 3)
    return out


# ---------- features of the pooled model ----------

def features(frames, tf):
    """(indices into one long 0/1 vector, pattern flags, row mask, sizes). Row i describes candle i."""
    f = frames[tf]
    g = (f["c"] >= f["o"]).astype(int)
    cols = [(clip(f["streak"], MAX_STREAK), 2 * MAX_STREAK + 1), ((f["shape"] * 2 + g) * 3 + f["ctx"], 42),
            (g * 5 + f["size"], 10)]
    ok = f["ready"].copy()
    nxt = f["last"] + 1                                   # base bar where the next candle opens
    for up in TFS[TFS.index(tf) + 1:]:
        u = frames[up]
        of = np.r_[u["of"], len(u["o"])]                   # after the last bar every candle is finished
        i = of[nxt] - 1
        ok &= i >= 0
        cols.append((clip(u["streak"][np.maximum(i, 0)], MAX_PARENT), 2 * MAX_PARENT + 1))
    return cols, f["pat"], ok


# Numeric inputs added to the one-hot ones, by timeframe of the model.
BLOCKS = {"15m": ("mag", "shape", "reg", "rsign", "rm1", "rs4", "par"),
          "1h": ("mag", "shape", "reg", "rsign", "rm1", "rs4", "chi"), "4h": (), "1d": ()}
SPANS = (4, 16, 64)  # candles behind the longer moves of "mag"
VR = 100             # candles behind the median range that "shape" compares the usual range with


def history(blocks):
    """Finished candles of the model's timeframe a row of numeric(blocks) needs, its own included."""
    need = [0]                                 # both blocks also divide by the usual range (LOOK before)
    if "mag" in blocks:
        need += [LOOK, SPANS[-1] - 1]
    if "shape" in blocks:
        need += [LOOK, VR]
    return max(need) + 1


def lagged(x, k):
    out = np.full(len(x), np.nan)
    if k < len(x):
        out[k:] = x[:len(x) - k]
    return out


def cap(v, a=4.0):
    return np.clip(v, -a, a)


def numeric(frames, tf, kind, blocks, after=None):
    """Numeric inputs, one row per finished candle of tf, columns in block order.

    Row i holds only what is known when candle i+1 opens. That is the real next candle for every
    row but the newest one, which is predicted at `after` (nan without it). Sizes are in units of
    the usual range; the session terms use the session of the candle that is predicted.
    web/core.js numeric() repeats this for the newest row.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        x = _numeric(frames, tf, kind, blocks, after)
    if after is None and len(x):
        x[-1] = np.nan
    return x


def _numeric(frames, tf, kind, blocks, after):
    f, base = frames[tf], frames["base"]
    o, h, l, c = (f[k].astype(float) for k in "ohlc")
    usual = np.where(f["ready"], f["usual"], np.nan)
    tn = np.r_[f["t"][1:], 0 if after is None else after].astype(np.int64)   # open of the predicted candle
    nxt = f["last"] + 1                                                      # base bar where it opens
    ret = c / o - 1
    m1, s4 = cap(ret / usual), cap((c / lagged(o, 3) - 1) / usual / np.sqrt(4))
    out = []
    if "mag" in blocks:
        out += [m1] + [cap(lagged(ret, k) / usual) for k in (1, 2, 3)]
        out += [cap((c / lagged(o, k - 1) - 1) / usual / np.sqrt(k)) for k in SPANS] + [np.abs(m1), m1 * np.abs(m1)]
    if "shape" in blocks:
        safe = np.where(h > l, h - l, np.nan)
        top, bot = np.fmax(rolling(h, LOOK, np.max), h), np.fmin(rolling(l, LOOK, np.min), l)
        out += [np.clip(np.log(np.maximum((h / l - 1) / usual, 1e-3)), -3, 3),
                np.nan_to_num((h - np.maximum(o, c)) / safe, nan=0.0), np.nan_to_num((np.minimum(o, c) - l) / safe, nan=0.0),
                np.nan_to_num((c - l) / safe, nan=0.5) - 0.5,
                np.where(top > bot, (c - bot) / np.where(top > bot, top - bot, 1), 0.5) - 0.5,
                np.clip(np.log(usual / rolling(h / l - 1, VR, np.median)), -2, 2)]
    if tf in ("15m", "1h"):
        r = np.eye(len(REGIONS))[candle_region(tn, tf, kind)]
        terms = dict(reg=np.ones(len(o)), rsign=np.sign(c - o), rm1=np.nan_to_num(m1), rs4=np.nan_to_num(s4))
        out += [col for k, v in terms.items() if k in blocks for col in (r * v[:, None]).T]
    if "par" in blocks:                       # the last finished bigger candle, and the one that is forming
        nb, end = len(base["ts"]), f["last"]
        day, off, _ = sessions(tn, kind)
        for up in TFS[TFS.index(tf) + 1:]:
            u = frames[up]
            j = np.r_[u["of"], len(u["o"])][nxt] - 1           # newest finished one, as in features()
            jj = np.maximum(j, 0)
            pu = np.where(u["ready"], u["usual"], np.nan)
            step = 0 if TF[up] == DAY else TF[up]
            same = day * 1000 + (off // step if step else 0) == base["day"][end] * 1000 + (base["off"][end] // step if step else 0)
            pn = u["of"][end] + ~same                           # the bigger candle the predicted one belongs to
            first = np.r_[0, np.flatnonzero(np.diff(u["of"])) + 1, nb]
            start = first[np.minimum(pn, len(first) - 1)]
            new = start >= nxt                                  # the predicted candle starts it
            st = np.minimum(start, nb - 1)
            fu = rolling(np.r_[u["h"] / u["l"] - 1, np.nan], LOOK, np.median)   # its usual range, known at its open
            fu = fu[np.minimum(pn, len(fu) - 1)]
            move = cap(np.where(new, 0.0, (c / base["o"][st] - 1) / np.where(fu > 0, fu, np.nan)))
            frac = np.where(new, 0.0, np.clip((tn - base["ts"][st]) / min(TF[up], LENGTH[kind]), 0, 1))
            out += [cap(np.where(j >= 0, (u["c"] / u["o"] - 1)[jj] / pu[jj], np.nan)), move, frac, move * frac]
    if "chi" in blocks:                       # the last smaller candles
        for ch in TFS[:TFS.index(tf)]:
            g = frames[ch]
            ci = np.minimum(g["of"][f["last"]], len(g["t"]) - 1)
            cu = np.where(g["ready"], g["usual"], np.nan)[ci]
            cb = g["c"] / g["o"] - 1
            out += [cap(cb[ci] / cu), cap(cb[np.maximum(ci - 1, 0)] / cu), np.clip(g["streak"][ci], -5, 5) / 5]
    return np.column_stack(out) if out else np.zeros((len(o), 0))


# ---------- checks ----------

def bh(p, q=0.10):
    """Benjamini-Hochberg: which p-values stay significant at false discovery rate q."""
    p = np.asarray(p)
    order = np.argsort(p)
    good = p[order] <= q * np.arange(1, len(p) + 1) / len(p)
    keep = np.zeros(len(p), bool)
    if good.any():
        keep[order[: np.flatnonzero(good).max() + 1]] = True
    return keep


def cluster_se(v, t):
    """Mean of v and its standard error with whole UTC days (of the times t) as the independent units."""
    _, inv = np.unique(t // DAY, return_inverse=True)
    s, k = np.bincount(inv, v), np.bincount(inv)
    mean, g = v.sum() / len(v), len(s)
    return float(mean), float(np.sqrt(g / max(g - 1, 1) * ((s - mean * k) ** 2).sum()) / len(v))
