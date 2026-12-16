"""Build the tables, the luck checks and the live model, and write web/stats.js.

quick() is rerun after every 15-minute candle by update.py. slow() holds the checks and the
models; they hardly move from one day to the next, so they are kept in data/slow.json.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from scipy.stats import binom, norm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

import record
import stats as S
import strategy

HERE = Path(__file__).parent
MARKETS = json.loads((HERE / "markets.json").read_text(encoding="utf-8"))
WINDOWS = [365, 180, 90, 30, 15, 7]
COST = 10.0        # bps: OKX taker 0.05% in and 0.05% out
SHUFFLES = 100
SURE = 3           # standard errors above chance; strict because the check is repeated every day
END_PRIOR = 20     # cases at the next row's rate added to each end row of a forming table
SHORT_PRIOR = 200  # cases at the 全部 table's rate added to each row of the 7/15/30-day forming tables
GRID = (.0003, .001, .003, .01, .03, .1)   # ridge strengths C tried by the walk-forward check
STEP, WARM = 30, 180                       # days between refits; days of history before the first one
TOO_FEW = 2000     # a period model learning from fewer rows is never trusted
THIN = .1          # share of 15m bars without a trade (high == low) that makes a market too thin to model
# 15m candles in trading hours shipped to the page: what the 15m model's numeric inputs need, plus a
# spare (the 1h model's 15m inputs need only LOOK + 1)
SHIP = S.history(S.BLOCKS["15m"]) + S.LOOK
CODE = hashlib.md5(b"".join((HERE / f).read_text(encoding="utf-8").encode()
                            for f in ("analyze.py", "stats.py", "strategy.py", "markets.json"))).hexdigest()
PICK = ("streak", "combo", "shapectx", "shapeup", "pattern")


def read(name):
    a = np.loadtxt(HERE / "data" / f"{name}.csv", delimiter=",", skiprows=1)
    return (a[:, 0].astype(np.int64), *a[:, 1:].T)


def load(m, end):
    """(name, raw bars, trading days, timeframes, has15 flag, end) for the 15m and the 1h data.

    `end` is when the last bar we have closed, at most the given `end`.
    """
    def upto(bars, step):
        ok = bars[0] + step <= end
        return tuple(x[ok] for x in bars), int(bars[0][ok][-1]) + step

    def days(bars):
        day, _, ok = S.sessions(bars[0], m["session"])
        return np.unique(day[ok])

    b15, e15 = upto(read(f"{m['id']}_15m"), S.M15)
    if not m["yahoo"]:
        return [("all", b15, days(b15), S.TFS, None, e15)]
    b1, e1 = upto(read(f"{m['id']}_1h"), S.HOUR)
    # the perpetual also trades on holidays; keep only days the real market was open
    d1 = days(b1)
    return [("short", b15, np.intersect1d(days(b15), d1), S.TFS, True, e15), ("long", b1, d1, S.TFS[1:], False, e1)]


def base_rate(tab, tf):
    n, g = tab[f"streak|{tf}"][..., :2].sum(0)
    return g / n if n else .5


def cells(tab, groups=None):
    for k, v in tab.items():
        if groups and k.split("|")[0] not in groups:
            continue
        for i in np.ndindex(v.shape[:-1]):
            if k.startswith("streak") and i[0] == S.MAX_STREAK:
                continue
            yield k, i, v[i]


def extreme(tab, min_n=10, level=.7):
    a = np.concatenate([v.reshape(-1, 3) for k, v in tab.items() if k.split("|")[0] in PICK])
    a = a[a[:, 0] >= min_n]
    return int((np.maximum(a[:, 1], a[:, 0] - a[:, 1]) / a[:, 0] >= level).sum()), len(a)


def chances(tab, min_n=10, level=.7):
    """(cells at `level` or more, cells, each cell's chance to get there in a market where the past
    says nothing): binomial with the cell's cases and the green share of its timeframe in `tab`
    (per session when the table is split by session, as S.window(..., kind) does for 15m and 1h)."""
    real, tested, p = 0, 0, []
    for k, v in tab.items():
        if k.split("|")[0] not in PICK:
            continue
        s = tab[f"streak|{k.split('|')[1]}"]
        by = s.shape[-2] if s.ndim == 3 else 1                     # sessions on the last axis, or one
        s = s.reshape(-1, by, 3).sum(0)
        b = np.where(s[:, 0] > 0, s[:, 1] / np.maximum(s[:, 0], 1), .5)
        a = v.reshape(-1, by, 3)
        for r in range(by):
            x = a[:, r][a[:, r, 0] >= min_n]
            real += int((np.maximum(x[:, 1], x[:, 0] - x[:, 1]) / x[:, 0] >= level).sum())
            tested += len(x)
            n = np.round(x[:, 0]).astype(int)
            for m, times in zip(*np.unique(n, return_counts=True)):
                g = np.arange(m + 1)
                p += [float(binom.pmf(g, m, b[r])[np.maximum(g, m - g) / m >= level].sum())] * int(times)
    return real, tested, p


def spread(p, lo=5, hi=95):
    """(mean, lo and hi percentiles) of the number of hits among independent chances p."""
    d = np.ones(1)
    for q in sorted(x for x in p if x > 1e-12):
        d = np.r_[d * (1 - q), 0] + np.r_[0, d * q]
    cdf = np.cumsum(d)
    return float(sum(p)), int(np.searchsorted(cdf, lo / 100)), int(np.searchsorted(cdf, hi / 100))


def shuffled(src, kind, rng):
    """The same bars in random order: a market where the past says nothing."""
    _, (ts, o, h, l, c), days, tfs, has15, end = src
    _, _, ok = S.sessions(ts, kind)
    ts, o, h, l, c = (x[ok] for x in (ts, o, h, l, c))
    j = rng.permutation(len(o))
    c2 = 100 * np.cumprod((c / o)[j])
    o2 = c2 / (c / o)[j]
    return S.conditions(S.build(ts, o2, o2 * (h / o)[j], o2 * (l / o)[j], c2, kind, tfs, days, end), has15)


def ints(v):
    return [int(round(float(x))) for x in v.reshape(-1)]


def zscore(cell, b):
    n, g, _ = cell
    return (g - n * b) / np.sqrt(n * b * (1 - b)) if n else 0.0


def universal(per_market):
    """Conditions tested on all markets together: newer half finds them, older half confirms."""
    rows = []
    keys = per_market[0][0].keys()
    for k in keys:
        if k.split("|")[0] in ("shape3", "pattern3", "hour"):
            continue
        tf = k.split("|")[1]
        for i in np.ndindex(per_market[0][0][k].shape[:-1]):
            if k.startswith("streak") and i[0] == S.MAX_STREAK:
                continue
            z = [[], []]
            tot = np.zeros((2, 3))
            each = []
            for tabs in per_market:
                for half, tab in enumerate(tabs):
                    cell = tab[k][i]
                    tot[half] += cell
                    if cell[0] >= 20:
                        z[half].append(zscore(cell, base_rate(tab, tf)))
                a = tabs[0][k][i] + tabs[1][k][i]
                each.append([int(a[0]), int(a[1])])
            if len(z[0]) < 5 or len(z[1]) < 5:
                continue
            zn, zo = (sum(x) / np.sqrt(len(x)) for x in z)
            rows.append(dict(key=k, i=[int(x) for x in i], z=zn, zo=zo, pv=2 * norm.sf(abs(zn)), each=each,
                             n=[int(x) for x in tot[:, 0]], p=[round(float(x[1] / x[0]), 4) for x in tot],
                             r=[round(float(x[2] / x[0]), 2) for x in tot]))
    keep = S.bh([r["pv"] for r in rows])
    out = []
    for r, s in zip(rows, keep):
        if s:
            r["hold"] = bool(np.sign(r["z"]) == np.sign(r["zo"]) and norm.sf(abs(r["zo"])) < .05)
            r["z"], r["zo"] = round(float(r["z"]), 2), round(float(r["zo"]), 2)
            del r["pv"]
            out.append(r)
    return dict(tested=len(rows), found=len(out), rows=sorted(out, key=lambda r: -abs(r["z"])))


def walk(conds, end, look, level=.7, min_n=10, ahead=30):
    """Pick conditions at >= level over `look` days, then score them over the next 30 days."""
    a = dict(picks=0, inn=0, inw=0, n=0, w=0, r=0.0)
    for cond, spans in conds:
        for has, first in spans.items():
            sub = {k: v for k, v in cond.items() if ("15m" in k) == has and k.split("|")[0] in PICK}
            t = first + look * S.DAY
            while t + ahead * S.DAY <= end:
                past, nxt = S.window(sub, t - look * S.DAY, t), S.window(sub, t, t + ahead * S.DAY)
                for k in past:
                    x, y = past[k].reshape(-1, 3), nxt[k].reshape(-1, 3)
                    best = np.maximum(x[:, 1], x[:, 0] - x[:, 1])
                    m = (x[:, 0] >= min_n) & (best >= level * x[:, 0])
                    up = x[:, 1] * 2 > x[:, 0]
                    a["picks"] += int(m.sum())
                    a["inn"] += x[m, 0].sum()
                    a["inw"] += best[m].sum()
                    a["n"] += y[m, 0].sum()
                    a["w"] += np.where(up, y[:, 1], y[:, 0] - y[:, 1])[m].sum()
                    a["r"] += np.where(up, y[:, 2], -y[:, 2])[m].sum()
                t += ahead * S.DAY
    return dict(look=look, picks=a["picks"], before=round(a["inw"] / a["inn"], 4), n=int(a["n"]),
                after=round(a["w"] / a["n"], 4), bps=round(a["r"] / a["n"], 2))


def design(frames, tf, kind, blocks=()):
    """Model rows: inputs of candle i, outcome of candle i+1. Rows with a missing input are left out."""
    cols, pat, ok = S.features(frames, tf)
    f = frames[tf]
    num = S.numeric(frames, tf, kind, blocks)[:-1]
    ok = ok[:-1] & (f["col"][1:] != 0) & np.isfinite(num).all(1)
    x = [np.eye(n)[v[:-1][ok]] for v, n in cols] + [pat[:-1][ok], num[ok]]
    return np.hstack(x), (f["col"][1:][ok] > 0).astype(int), f["t"][1:][ok], f["ret"][1:][ok], [n for _, n in cols]


def fit(x, y, w, c):
    return LogisticRegression(C=c, max_iter=500).fit(x, y, sample_weight=w)


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def forward(x, y, t, w, c, start, end, look=0):
    """Walk forward from `start`: every STEP days (every `look` days if fewer) learn from the rows
    that opened before (only the last `look` days, if given) and predict the next stretch.

    Returns the chance of green and the plain green rate known at the same moment (nan where none).
    """
    step = min(look or STEP, STEP) * S.DAY
    p, flat, m = np.full(len(y), np.nan), np.full(len(y), np.nan), None
    for s in range(start, end, step):
        tr = (t < s) & (t >= s - look * S.DAY) if look else t < s
        te = (t >= s) & (t < s + step)
        if not te.any() or tr.sum() < 300 or y[tr].min() == y[tr].max():
            continue
        if m is None:
            m = LogisticRegression(C=c, max_iter=400, warm_start=True)
        p[te] = m.fit(x[tr], y[tr], sample_weight=w[tr]).predict_proba(x[te])[:, 1]
        flat[te] = np.average(y[tr], weights=w[tr])
    return p, flat


def score(p, flat, y, t, r):
    """Ranking against chance (auc, se, z), share guessed right, return along the guess (bps), and the
    log-loss gain over the plain green rate (1e-4 nats; gain_t from whole-day errors)."""
    n, up = len(y), int(y.sum())
    if min(up, n - up) < 100:
        return dict(n=n)
    auc, se = float(roc_auc_score(y, p)), float(np.sqrt((n + 1) / (12 * up * (n - up))))
    gain, gse = S.cluster_se(logloss(flat, y) - logloss(p, y), t)
    return dict(n=n, auc=round(auc, 4), se=round(se, 4), z=round((auc - .5) / se, 2), hit=round(float((y == (p > .5)).mean()), 4),
                bps=round(float((np.sign(p - .5) * r).mean()), 2), gain=round(gain * 1e4, 2), gain_t=round(gain / gse, 2) if gse else 0.0)


def marks(p, y, r):
    """Chances at least 5 points from 50%: how many, how sure, share right, return along them (bps)."""
    m = np.abs(p - .5) >= .05
    if not m.any():
        return dict(n=0)
    return dict(n=int(m.sum()), said=round(float(np.maximum(p, 1 - p)[m].mean()), 4),
                right=round(float((y == (p > .5))[m].mean()), 4), bps=round(float((np.sign(p - .5) * r)[m].mean()), 2))


def judge(p, flat, y, t, r, by, tf, end, trusted, full=True):
    """Verdicts from walk-forward chances (rows without one are skipped), never from in-sample fits.

    useful: ranking (AUC z) and probability (log-loss gain t) both beat chance by SURE errors.
    A session passes when the whole model is useful and its own z > SURE with a positive gain.
    """
    k = ~np.isnan(p)
    p, flat, y, t, r, by = (v[k] for v in (p, flat, y, t, r, by))
    out = score(p, flat, y, t, r)
    out["useful"] = bool(trusted and out.get("z", 0) > SURE and out.get("gain_t", 0) > SURE)
    out["regions"], out["sessions"] = [], []
    for i in range(len(S.REGIONS)) if tf in ("15m", "1h") else ():
        m = by == i
        s = score(p[m], flat[m], y[m], t[m], r[m])
        s["pass"] = bool(out["useful"] and s.get("z", 0) > SURE and s.get("gain", 0) > 0)
        s["marks"] = marks(p[m], y[m], r[m])
        out["regions"].append([s["n"], s["auc"], s["se"], s["hit"], s["pass"]] if "auc" in s else [0, 0, 0, 0, False])
        out["sessions"].append(s)
    if not full or "auc" not in out:
        return out
    edges, sure = [0, .42, .46, .49, .51, .54, .58, 1], np.abs(p - .5) >= np.quantile(np.abs(p - .5), .9)
    late = t >= end - 90 * S.DAY
    return out | dict(
        first=int(t.min()), days=round((end - int(t.min())) / S.DAY), top_n=int(sure.sum()),
        top_hit=round(float((y == (p > .5))[sure].mean()), 4), top_bps=round(float((np.sign(p - .5) * r)[sure].mean()), 2),
        bins=[[round(float(p[m].mean()), 4) if m.any() else None, int(m.sum()), int(y[m].sum())]
              for a, b in zip(edges, edges[1:]) for m in [(p >= a) & (p < b)]],
        recent90=score(p[late], flat[late], y[late], t[late], r[late]) | dict(marks=marks(p[late], y[late], r[late])))


def weights(final, sizes, blocks):
    co, cuts = final.coef_[0], np.cumsum([0] + sizes)
    k = cuts[-1] + len(S.PATTERNS)
    return dict(b0=round(float(final.intercept_[0]), 5), coef=[[round(float(v), 5) for v in co[a:b]] for a, b in zip(cuts, cuts[1:])],
                pat=[round(float(v), 5) for v in co[cuts[-1]:k]], blocks=list(blocks), num=[round(float(v), 5) for v in co[k:]])


def learn(x, y, t, w, r, by, tf, end, sizes, blocks=(), trusted=True):
    """C, walk-forward verdicts, live weights and the period models of one group and timeframe.

    Returns the model and the walk-forward rows (time, chance, region, return) for strategy.py.
    """
    warm = WARM if end - t.min() >= 400 * S.DAY else 90
    start = int(t.min()) + warm * S.DAY
    runs = {c: forward(x, y, t, w, c, start, end) for c in GRID}
    k = ~np.isnan(runs[GRID[0]][0])
    loss = {c: logloss(p[k], y[k]).mean() if k.any() else 0.0 for c, (p, _) in runs.items()}
    best = min(GRID, key=loss.get)                      # the C with the best walk-forward log-loss
    p, flat = runs[best]
    check = judge(p, flat, y, t, r, by, tf, end, trusted)
    plain = logloss(flat[k], y[k]).mean() if k.any() else 0.0
    check |= dict(C=best, C_edge=best in (GRID[0], GRID[-1]), grid=[round(float(plain - loss[c]) * 1e4, 2) for c in GRID], warm=warm)
    out = dict(base=round(float(np.average(y, weights=w)), 4), useful=check.pop("useful"), regions=check.pop("regions"),
               sessions=check.pop("sessions"), **weights(fit(x, y, w, best), sizes, blocks), check=check, recent={})
    for look in WINDOWS:
        # The same C, learning only from the last `look` days before each refit.
        now = t >= end - look * S.DAY
        q, base = forward(x, y, t, w, best, start, end, look)
        v = judge(q, base, y, t, r, by, tf, end, trusted and now.sum() >= TOO_FEW, full=False)
        v.pop("sessions")
        out["recent"][look] = v | dict(rows=int(now.sum()), C=best)
        if now.sum() >= 300 and 0 < y[now].sum() < now.sum():
            out["recent"][look] |= weights(fit(x[now], y[now], w[now], best), sizes, blocks)
    return out, (t, p, by, r)


def model(sources, tf, end):
    """Ridge logistic model of one group of markets, checked walk-forward (see learn()).

    `useful` false: the live page shows the plain green rate (`base`) instead.
    """
    chosen = [next((f, has, kind) for f, has in srcs if tf in f and (has is None or has == (tf == "15m"))) for srcs, kind in sources]
    blocks = [b for b in S.BLOCKS[tf] if b != "chi" or all("15m" in f for f, _, _ in chosen)]
    parts, reg = [], []
    for frames, _, kind in chosen:
        parts.append(design(frames, tf, kind, blocks))
        reg.append(S.candle_region(parts[-1][2], tf, kind))
    sizes = parts[0][4]
    x = np.vstack([p[0] for p in parts])
    y, t, r = (np.concatenate([p[j] for p in parts]) for j in (1, 2, 3))
    w = np.concatenate([np.full(len(p[1]), min(1, 20000 / len(p[1]))) for p in parts])
    # The other markets' 1h, 4h and 1d candles come from Yahoo (the underlying), but live the model
    # would get OKX candles, which differ a lot: such a model is never trusted.
    yahoo = any(has is False for _, has, _ in chosen)
    out, rows = learn(x, y, t, w, r, np.concatenate(reg), tf, end, sizes, blocks, trusted=not yahoo)
    out["source"] = "yahoo" if yahoo else "okx"
    return out, rows


def gather(end):
    """Candles and conditions of every market."""
    out = []
    for m in MARKETS:
        x = dict(m=m, srcs=load(m, end), frames=[], cond={}, spans={})
        for _, bars, days, tfs, has, stop in x["srcs"]:
            f = S.build(*bars, m["session"], tfs, days, stop)
            x["frames"].append((f, has))
            x["cond"] |= S.conditions(f, has)
            for flag in ((True, False) if has is None else (has,)):
                x["spans"][flag] = int(f["base"]["ts"][0])
        x["short"], x["main"] = x["frames"][0][0], x["frames"][-1][0]
        x["days"] = x["srcs"][0][2]
        b = x["short"]["base"]
        late = b["ts"] >= end - 30 * S.DAY
        x["thin"] = bool(late.any() and (b["h"][late] == b["l"][late]).mean() > THIN)
        out.append(x)
    return out


FORMING = (("5m", "15m"), ("15m", "1h"), ("1h", "4h"), ("1h", "1d"))


def forming(x, end):
    """Frames to follow a candle while it forms: (frames, child, parent, kind)."""
    five = S.build(*read(f"{x['m']['id']}_5m"), x["m"]["session"], ["5m", "15m"], x["days"], end)
    for ch, pa in FORMING:
        yield {"5m": five, "15m": x["short"]}.get(ch, x["main"]), ch, pa, x["m"]["session"] if pa in ("15m", "1h") else None


def curve(v, least):
    """Rows of one progress table: [typical u, chance of green, average return to the close, cases, candles].

    Each end row gets END_PRIOR cases at the next row's rate, so no row says exactly 0% or 100%."""
    rows = [[r[3] / r[0], r[1] / r[0], r[2] / r[0], r[0], r[4]] for r in v if r[0] >= least]
    ends = sorted({0, len(rows) - 1}) if rows else []
    near = [.5 if len(rows) < 2 else (rows[j][1] * rows[j][3] + 1) / (rows[j][3] + 2) for j in (1 if e == 0 else e - 1 for e in ends)]
    for e, q in zip(ends, near):
        rows[e][1] = (rows[e][1] * rows[e][3] + END_PRIOR * q) / (rows[e][3] + END_PRIOR)
    return [[round(float(z), 4) for z in r] for r in rows]


def steps(v, least=30, ids=None):
    """curve() for a short period: neighbouring rows are joined until each has `least` candles
    and the chance of green never falls while the price rises.

    ids: (bin, candle id) of every case; a joined row then counts each candle once."""
    each = None if ids is None else [np.unique(ids[1][ids[0] == b]) for b in range(len(v))]

    def join(a, b):
        a[0] += b[0]
        a[1] += b[1]
        if each is not None:
            a[0][4] = len(np.unique(np.concatenate([each[j] for j in a[1]])))

    out = []
    for j in np.flatnonzero(v[:, 0] > 0):
        out.append([v[j].copy(), [j]])
        while len(out) > 1 and (out[-2][0][4] < least or out[-2][0][1] / out[-2][0][0] >= out[-1][0][1] / out[-1][0][0]):
            join(out[-2], out.pop())
    if len(out) > 1 and out[-1][0][4] < least:
        join(out[-2], out.pop())
    return curve([r for r, _ in out], 1)


def shrink(forming, full, days=(30, 15, 7), prior=SHORT_PRIOR):
    """The short-period forming tables pulled toward the 全部 table: each row gets `prior` cases at
    the 全部 table's chance and return for its u (read between rows like closing() in core.js)."""
    out = dict(forming)
    for d in days:
        if d not in forming:
            continue
        out[d] = {}
        for pa, groups in forming[d].items():
            out[d][pa] = []
            for rows, ref in zip(groups, full.get(pa, [[]] * len(groups))):
                if not ref:
                    out[d][pa].append(rows)
                    continue
                u, p, r = (np.array([x[j] for x in ref]) for j in range(3))
                out[d][pa].append([[x[0], round(float((x[1] * x[3] + prior * np.interp(x[0], u, p)) / (x[3] + prior)), 4),
                                    round(float((x[2] * x[3] + prior * np.interp(x[0], u, r)) / (x[3] + prior)), 4), x[3], x[4]]
                                   for x in rows])
    return out


def block(frames, child, parent, kind):
    """Which part of the trading day inside() covers, in words for the page."""
    n, a, full = S.scheduled(frames, child, parent, S.LENGTH[kind])
    every, kept = sorted(set(a.tolist())), sorted(set(a[n == full].tolist()))
    if kept == every:
        return "全天"
    opens, where = {"us": (9 * 60 + 30, "紐約"), "cme": (18 * 60, "紐約"), "utc": (0, "UTC")}[kind]

    def hours(x):
        m = (opens + x // S.MIN) % 1440
        return f"{m // 60:02d}:{m % 60:02d}"

    span = [f"{hours(x)}–{hours(min(x + S.TF[parent], S.LENGTH[kind]))}" for x in (kept if len(kept) <= 2 else sorted(set(every) - set(kept)))]
    return f"{where} {'、'.join(span)}" if len(kept) <= 2 else f"不含{where} {'、'.join(span)}"


def quick(ms, end):
    """Tables of every period and trading region."""
    out = dict(end=end, windows=WINDOWS, regions=S.REGIONS, markets=[], win={}, inside={}, range={}, handoff={})
    year = end - 365 * S.DAY
    prog = {d: {} for d in WINDOWS}
    who = {d: {} for d in WINDOWS}             # (group, bin, candle id) of every case, to count candles once
    since15 = []
    for j, x in enumerate(ms):
        length = S.LENGTH[x["m"]["session"]]
        for fr, ch, pa, kind in forming(x, end):
            for d in WINDOWS:
                ids = []
                prog[d][pa] = prog[d].get(pa, 0) + S.progress(fr, ch, pa, end - d * S.DAY, end, kind, length, ids).reshape(-1, len(S.U_EDGES) + 1, 5)
                who[d].setdefault(pa, []).append((ids[0][0], ids[0][1], ids[0][2] * len(ms) + j))
                if pa == "15m" and d == WINDOWS[0] and len(ids[0][2]):
                    since15.append(int(ids[0][2].min()))
        m, main, short = x["m"], x["main"], x["short"]
        i = m["id"]
        out["win"][i] = {d: {k: ints(v) for k, v in S.window(x["cond"], end - d * S.DAY, end, m["session"]).items()} for d in WINDOWS}
        out["win"][i]["all"] = {k: ints(v) for k, v in S.window(x["cond"], 0, end, m["session"]).items()}
        out["inside"][i] = {d: {pa: ints(S.inside(short if ch == "15m" else main, ch, pa, end - d * S.DAY, end, length=length))
                                for ch, pa in (("15m", "1h"), ("1h", "4h"), ("4h", "1d"))} for d in WINDOWS}
        out.setdefault("inside_block", {})[i] = {pa: block(short if ch == "15m" else main, ch, pa, m["session"])
                                                  for ch, pa in (("15m", "1h"), ("1h", "4h"), ("4h", "1d"))}
        out["range"][i] = {}
        for tf, f in (("15m", short["15m"]), ("1h", main["1h"])):   # typical high-low in bps over a year
            g, rng = S.candle_region(f["t"], tf, m["session"]), (f["h"] / f["l"] - 1) * 1e4
            out["range"][i][tf] = [round(float(np.median(v)), 1) if len(v := rng[(g == k) & (f["t"] >= year)]) >= 30 else None
                                   for k in range(len(S.REGIONS))]
        if m["session"] != "us":
            out["handoff"][i] = []
            for rows in S.handoff(main["base"], 0, end).values():   # newer half, older half: cases, same way, return
                newer = rows[:, 0] >= np.median(rows[:, 0])
                out["handoff"][i].append([[int((v[:, 1] != 0).sum()), int((v[:, 1] > 0).sum()), round(float(v[:, 2].mean()), 2)]
                                          for v in (rows[newer], rows[~newer])])
        info = {k: m[k] for k in ("id", "name", "okx", "session")}
        info |= dict(days15=round((end - x["spans"][True]) / S.DAY), days1h=round((end - x["spans"][False]) / S.DAY), thin=x["thin"])
        if m["yahoo"]:
            a, b = short["1h"], main["1h"]
            _, p, q = np.intersect1d(a["t"], b["t"], return_indices=True)
            info["agree"] = round(float((a["col"][p] == b["col"][q]).mean()), 3)
        d = main["1d"]
        info["year_move"] = round(float(d["c"][-1] / d["o"][np.searchsorted(d["t"], year)] - 1) * 100, 1)
        out["markets"].append(info)
    def cases(d, pa, k):
        a = [(b[g == k], c[g == k]) for g, b, c in who[d][pa]]
        return np.concatenate([x[0] for x in a]), np.concatenate([x[1] for x in a])

    out["forming"] = {d: {pa: [steps(t, 30, cases(d, pa, k)) for k, t in enumerate(v)] for pa, v in p.items()} for d, p in prog.items()}
    out["since15"] = min(since15) if since15 else None    # the 5-minute history behind the 15m forming table is short
    return out


def slow(ms, end):
    """Luck checks, confirmed rules, walk-forward test, models."""
    halves, luck, daily = [], {d: [0, 0, []] for d in WINDOWS}, {}
    prog = {p: np.zeros((2, 4 if p in ("15m", "1h") else 1, len(S.U_EDGES) + 1, 5)) for p in S.TFS}
    for x in ms:
        m, main = x["m"], x["main"]
        tabs = [{}, {}]
        for has in (True, False):
            sub = {k: v for k, v in x["cond"].items() if ("15m" in k) == has}
            first = x["spans"][has]
            mid = max(end - 365 * S.DAY, (first + end) // 2)
            tabs[0] |= S.window(sub, mid, end)
            tabs[1] |= S.window(sub, first, mid)
        halves.append(tabs)
        daily[m["id"]] = dict(zip(((main["1d"]["t"] + 8 * S.HOUR) // S.DAY).tolist(), main["1d"]["c"].tolist()))
        for fr, ch, pa, kind in forming(x, end):
            mid = (int(fr["base"]["ts"][0]) + end) // 2
            for j, (a, b) in enumerate(((mid, end), (0, mid))):
                prog[pa][j] += S.progress(fr, ch, pa, a, b, kind, S.LENGTH[m["session"]])
        for d in WINDOWS:                      # the tables the page shows: 15m and 1h split by session
            for k, v in enumerate(chances(S.window(x["cond"], end - d * S.DAY, end, m["session"]))):
                luck[d][k] += v
        print(m["id"], "checked", flush=True)
    out = dict(progress={}, checked=end)
    for k, v in prog.items():
        out["progress"][k] = [curve(t, 100) for t in v.sum(0)]
        ok = (v[..., 0] >= 100).all(0)
        p = v[..., 1] / np.maximum(v[..., 0], 1)
        print("progress", k, "largest newer/older gap", np.abs(p[0] - p[1])[ok].max().round(3))
    out["luck"] = {}
    for d in WINDOWS:                          # sim, lo, hi: expected count and 90% range if the past said nothing
        mean, lo, hi = spread(luck[d][2])
        out["luck"][d] = dict(real=luck[d][0], tested=luck[d][1], sim=round(mean, 1), lo=lo, hi=hi)
    conds = [(x["cond"], x["spans"]) for x in ms]
    out["walk"] = [walk(conds, end, look) for look in (7, 30, 90, 180)]
    out["rules"] = universal(halves)
    # BTC trades round the clock and behaves differently, so it gets its own model. Thin markets
    # (many 15m bars without a trade) stay out of the pooled 15m model.
    out["model"], rows = {"BTC": {}, "rest": {}}, {}
    for g, tf in ((g, tf) for g in out["model"] for tf in S.TFS):
        pick = [x for x in ms if (x["m"]["id"] == "BTC") == (g == "BTC")]
        out["model"][g][tf], rows[g, tf] = model([(x["frames"], x["m"]["session"]) for x in pick if not (tf == "15m" and x["thin"])], tf, end)
        if tf == "15m":
            out["model"][g][tf]["left_out"] = [x["m"]["id"] for x in pick if x["thin"]]
        print(g, tf, "modelled", flush=True)
    btc = next(x for x in ms if x["m"]["id"] == "BTC")["main"]
    out["strategy"] = strategy.report(btc, {tf: rows["BTC", tf] for tf in ("15m", "1h")}, end)
    out["corr"] = corr(daily, end)
    return out


def corr(daily, end):
    """Correlation of daily returns over the last year; each pair uses returns between consecutive
    days on which both markets have a close, so a Monday spans the same days for both."""
    ids, since = list(daily), end // S.DAY - 365
    out = []
    for a in ids:
        out.append([])
        for b in ids:
            days = sorted(k for k in daily[a].keys() & daily[b].keys() if k >= since)
            x, y = ([daily[i][e] / daily[i][s] - 1 for s, e in zip(days, days[1:])] for i in (a, b))
            out[-1].append(round(float(np.corrcoef(x, y)[0, 1]), 2))
    return out


def recent(ms, end):
    """Bars the live page starts from: 30-minute ones for 45 days, 15-minute ones for the last 6
    days and for at least SHIP 15-minute candles inside trading hours. The page builds its 15m
    candles from these alone, so after a holiday or a weekend every numeric input still has the
    candles it needs and the page shows the chance the log writes down."""
    out = {}
    week = end // S.DAY * S.DAY - 6 * S.DAY
    closed = record.holidays()
    for x in ms:
        b = np.column_stack(x["srcs"][0][1])
        day, _, ok = S.sessions(b[:, 0].astype(np.int64), x["m"]["session"])
        t = b[ok & ~np.isin(day, closed[x["m"]["session"]]), 0]
        cut = min(week, int(t[max(len(t) - SHIP, 0)]) // S.HOUR * S.HOUR) if len(t) else week   # on the hour, as the page joins
        a = b[(b[:, 0] >= week - 39 * S.DAY) & (b[:, 0] < cut)]
        # by time: a half hour whose two quarter hours are not both there is left out
        _, i, n = np.unique(a[:, 0].astype(np.int64) // (2 * S.M15), return_index=True, return_counts=True)
        i = i[n == 2]
        half = np.column_stack([a[i, 0], a[i, 1], np.maximum(a[i, 2], a[i + 1, 2]), np.minimum(a[i, 3], a[i + 1, 3]), a[i + 1, 4]])
        out[x["m"]["id"]] = [[[int(r[0]), *(float(v) for v in r[1:])] for r in v] for v in (half, b[b[:, 0] >= cut])]
    return out


def write(name, text):
    """Swap the file in one step, so the page never reads half of it."""
    swap(HERE / "web" / name, text)


def swap(path, text):
    """Write `text` next to `path` and swap it in, so a stop half way never leaves half a file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(20):
        try:
            return os.replace(tmp, path)
        except PermissionError:               # the browser is reading it
            time.sleep(.2)
    raise PermissionError(path.name)


def stamp(built):
    """The last fields of stats.js. cloud: the copy GitHub keeps current (CANDLE_CLOUD=1), so the page
    can word its notes about old data for it."""
    return dict(built=built) | (dict(cloud=True) if os.environ.get("CANDLE_CLOUD") == "1" else {})


def run(force=False):
    """Refresh web/stats.js. The slow part runs once per UTC day, after the tables are out."""
    asof = int(time.time() * 1000)             # the bars read below all closed before this
    end = asof // S.M15 * S.M15
    ms = gather(end)
    path = HERE / "data" / "slow.json"
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except ValueError:                         # a cut file: build it again
        old = None
    if old and old.get("code") != CODE:        # made by another version of this program
        old = None
    tables = quick(ms, end)
    write("bars.js", "window.KBARS=" + json.dumps(recent(ms, end), separators=(",", ":")))
    due = force or not old or old["checked"] // S.DAY < end // S.DAY
    recorded = dict(log=None, wait=None)       # log: None not written, True written, else the error

    def publish(checks, log=True):
        built = int(time.time() * 1000)
        if log:
            try:
                write("record.js", "window.KRECORD=" + json.dumps(record.step(ms, tables | checks, asof=asof), separators=(",", ":")))
                recorded["log"] = True
                recorded["wait"] = round(time.time() - asof / 1000)   # seconds from reading the bars to the write
            except Exception as e:             # the statistics must not wait for it
                print("predictions not recorded:", type(e).__name__, e, flush=True)
                recorded["log"] = f"{type(e).__name__}: {e}"
        shown = tables | dict(forming=shrink(tables["forming"], checks["progress"]))
        write("stats.js", "window.KSTATS=" + json.dumps(shown | checks | stamp(built), separators=(",", ":"), ensure_ascii=False))
        write("version.js", f"window.KVERSION={built}")

    if old:
        publish(old, log=not due)              # predictions wait for the model the page will show
    if due:
        new = slow(ms, end) | dict(code=CODE)
        swap(path, json.dumps(new))
        publish(new)
        return tables | new | dict(recorded=recorded["log"], log_wait=recorded["wait"])
    return tables | old | dict(recorded=recorded["log"], log_wait=recorded["wait"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    res = run(force=True)
    for d, l in res["luck"].items():
        print(d, l)
    for w in res["walk"]:
        print(w)
    for g, ms in res["model"].items():
        for tf, m in ms.items():
            c = m["check"]
            print(g, tf, m["source"], "useful" if m["useful"] else "no signal", "base", m["base"], "left out", m.get("left_out"),
                  {k: c.get(k) for k in ("n", "days", "C", "C_edge", "auc", "z", "hit", "top_hit", "bps", "gain", "gain_t")}, "gain by C", c.get("grid"))
            print("    newest 90 days:", c.get("recent90"))
            for n, s in zip(S.REGIONS, m["sessions"]):
                print(f"    {n:<8}", s)
            for d, q in m["recent"].items():
                print("    last", d, "days:", "useful" if q["useful"] else "no signal", {k: q.get(k) for k in ("rows", "n", "auc", "z", "gain", "gain_t")},
                      [n for n, r in zip(S.REGIONS, q["regions"]) if r[4]])
    for line in strategy.lines(res["strategy"]):
        print(line)
    r = res["rules"]
    print("rules tested", r["tested"], "found", r["found"], "hold", sum(x["hold"] for x in r["rows"]))
    for x in r["rows"][:45]:
        print(x["key"], x["i"], "z", x["z"], x["zo"], "n", x["n"], "p", x["p"], "r", x["r"], "HOLD" if x["hold"] else "")
    print(f"{time.time() - t0:.0f}s")
