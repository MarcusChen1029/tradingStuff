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
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score

import stats as S

HERE = Path(__file__).parent
MARKETS = json.loads((HERE / "markets.json").read_text(encoding="utf-8"))
WINDOWS = [365, 180, 90, 30, 15, 7]
COST = 10.0        # bps: OKX taker 0.05% in and 0.05% out
SHUFFLES = 100
SURE = 3           # standard errors above chance; strict because the check is repeated every day
CODE = hashlib.md5(b"".join((HERE / f).read_text(encoding="utf-8").encode() for f in ("analyze.py", "stats.py", "markets.json"))).hexdigest()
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


def design(frames, tf):
    """Model rows: features of candle i, outcome of candle i+1."""
    cols, pat, ok = S.features(frames, tf)
    f = frames[tf]
    ok = ok[:-1] & (f["col"][1:] != 0)
    x = [np.eye(n, dtype=np.float32)[v[:-1][ok]] for v, n in cols]
    x.append(pat[:-1][ok].astype(np.float32))
    return np.hstack(x), (f["col"][1:][ok] > 0).astype(int), f["t"][1:][ok], f["ret"][1:][ok], [n for _, n in cols]


def fit(x, y, w, c):
    return LogisticRegression(C=c, max_iter=500).fit(x, y, sample_weight=w)


def model(sources, tf, end):
    """Ridge logistic model over `sources`. Scored on the newest part, which it never saw.

    `useful` is true only if its ranking beats chance there by more than SURE standard errors;
    the live page shows the plain green rate (`base`) for the others.
    """
    parts, reg = [], []
    for srcs, kind in sources:
        frames = [f for f, has in srcs if tf in f and (has is None or has == (tf == "15m"))][0]
        parts.append(design(frames, tf))
        reg.append(S.candle_region(parts[-1][2], tf, kind))
    sizes = parts[0][4]
    x = np.vstack([p[0] for p in parts])
    y, t, r = (np.concatenate([p[j] for p in parts]) for j in (1, 2, 3))
    w = np.concatenate([np.full(len(p[1]), min(1, 20000 / len(p[1]))) for p in parts])
    cut = end - (120 if tf == "15m" else 365) * S.DAY
    tr, te = t < cut, t >= cut
    inner = np.quantile(t[tr], .7)
    best = min((.0003, .001, .003, .01, .03), key=lambda c: log_loss(
        y[tr & (t >= inner)], fit(x[tr & (t < inner)], y[tr & (t < inner)], w[tr & (t < inner)], c)
        .predict_proba(x[tr & (t >= inner)])[:, 1]))
    p = fit(x[tr], y[tr], w[tr], best).predict_proba(x[te])[:, 1]
    flat = np.full(te.sum(), np.average(y[tr], weights=w[tr]))
    edges = [0, .42, .46, .49, .51, .54, .58, 1]
    bins = []
    for a, b in zip(edges, edges[1:]):
        m = (p >= a) & (p < b)
        bins.append([round(float(p[m].mean()), 4) if m.any() else None, int(m.sum()), int(y[te][m].sum())])
    d = np.sign(p - .5)
    sure = np.abs(p - .5) >= np.quantile(np.abs(p - .5), .9)
    final = fit(x, y, w, best)
    up = int(y[te].sum())
    auc = float(roc_auc_score(y[te], p))
    se = float(np.sqrt((te.sum() + 1) / (12 * up * (te.sum() - up))))
    by = np.concatenate(reg)[te]
    regions = []                              # the same check inside each trading region
    for k in range(len(S.REGIONS)) if tf in ("15m", "1h") else ():
        m, a = by == k, [0, 0, 0, 0, False]
        g = int(y[te][m].sum())
        if min(g, m.sum() - g) >= 100:
            x1, s1 = roc_auc_score(y[te][m], p[m]), np.sqrt((m.sum() + 1) / (12 * g * (m.sum() - g)))
            a = [int(m.sum()), round(float(x1), 4), round(float(s1), 4),
                 round(float((y[te] == (p > .5))[m].mean()), 4), bool(auc - .5 > SURE * se and x1 - .5 > SURE * s1)]
        regions.append(a)
    co = final.coef_[0]
    cuts = np.cumsum([0] + sizes)
    return dict(
        base=round(float(np.average(y, weights=w)), 4), useful=auc - .5 > SURE * se, regions=regions,
        b0=round(float(final.intercept_[0]), 5), coef=[[round(float(v), 5) for v in co[a:b]] for a, b in zip(cuts, cuts[1:])],
        pat=[round(float(v), 5) for v in co[cuts[-1]:]],
        check=dict(days=120 if tf == "15m" else 365, n=int(te.sum()), C=best, auc=round(auc, 4), se=round(se, 4),
                   gain=round(float(log_loss(y[te], flat) - log_loss(y[te], p)), 6), bins=bins,
                   hit=round(float((y[te] == (p > .5)).mean()), 4), bps=round(float((d * r[te]).mean()), 2),
                   top_n=int(sure.sum()), top_hit=round(float((y[te] == (p > .5))[sure].mean()), 4),
                   top_bps=round(float((d * r[te])[sure].mean()), 2)))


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
        out.append(x)
    return out


def quick(ms, end):
    """Tables of every period and trading region."""
    out = dict(end=end, windows=WINDOWS, regions=S.REGIONS, markets=[], win={}, inside={}, range={}, handoff={})
    year = end - 365 * S.DAY
    for x in ms:
        m, main, short = x["m"], x["main"], x["short"]
        i = m["id"]
        out["win"][i] = {d: {k: ints(v) for k, v in S.window(x["cond"], end - d * S.DAY, end, m["session"]).items()} for d in WINDOWS}
        out["inside"][i] = {d: {pa: ints(S.inside(short if ch == "15m" else main, ch, pa, end - d * S.DAY, end))
                                for ch, pa in (("15m", "1h"), ("1h", "4h"), ("4h", "1d"))} for d in WINDOWS}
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
        info |= dict(days15=round((end - x["spans"][True]) / S.DAY), days1h=round((end - x["spans"][False]) / S.DAY))
        if m["yahoo"]:
            a, b = short["1h"], main["1h"]
            _, p, q = np.intersect1d(a["t"], b["t"], return_indices=True)
            info["agree"] = round(float((a["col"][p] == b["col"][q]).mean()), 3)
        d = main["1d"]
        info["year_move"] = round(float(d["c"][-1] / d["o"][np.searchsorted(d["t"], year)] - 1) * 100, 1)
        out["markets"].append(info)
    return out


def slow(ms, end):
    """Luck checks, confirmed rules, walk-forward test, models."""
    halves, luck, daily = [], {d: np.zeros(2) for d in WINDOWS}, {}
    sims = {d: np.zeros((SHUFFLES, 2)) for d in WINDOWS}
    prog = {p: np.zeros((2, 4 if p in ("15m", "1h") else 1, len(S.U_EDGES) + 1, 4)) for p in S.TFS}
    rng = np.random.default_rng(7)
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
        five = S.build(*read(f"{m['id']}_5m"), m["session"], ["5m", "15m"], x["days"], end)
        for ch, pa in (("5m", "15m"), ("15m", "1h"), ("1h", "4h"), ("1h", "1d")):
            fr = {"5m": five, "15m": x["short"]}.get(ch, main)
            mid = (int(fr["base"]["ts"][0]) + end) // 2
            for j, (a, b) in enumerate(((mid, end), (0, mid))):
                prog[pa][j] += S.progress(fr, ch, pa, a, b, m["session"] if pa in ("15m", "1h") else None)
        for d in WINDOWS:
            luck[d] += extreme(S.window(x["cond"], end - d * S.DAY, end))
        for s in range(SHUFFLES):
            sc = {}
            for src in x["srcs"]:
                sc |= shuffled(src, m["session"], rng)
            for d in WINDOWS:
                sims[d][s] += extreme(S.window(sc, end - d * S.DAY, end))
        print(m["id"], "checked", flush=True)
    out = dict(progress={}, checked=end)
    for k, v in prog.items():   # per group: [typical u, chance of green, average return to the close, cases]
        out["progress"][k] = [[[round(float(z), 4) for z in (r[3] / r[0], r[1] / r[0], r[2] / r[0], r[0])] for r in t if r[0] >= 100]
                              for t in v.sum(0)]
        ok = (v[..., 0] >= 100).all(0)
        p = v[..., 1] / np.maximum(v[..., 0], 1)
        print("progress", k, "largest newer/older gap", np.abs(p[0] - p[1])[ok].max().round(3))
    out["luck"] = {d: dict(real=int(luck[d][0]), tested=int(luck[d][1]), sim=round(float(sims[d][:, 0].mean()), 1),
                           lo=int(np.percentile(sims[d][:, 0], 5)), hi=int(np.percentile(sims[d][:, 0], 95))) for d in WINDOWS}
    conds = [(x["cond"], x["spans"]) for x in ms]
    out["walk"] = [walk(conds, end, look) for look in (7, 30, 90, 180)]
    out["rules"] = universal(halves)
    # BTC trades round the clock and behaves differently, so it gets its own model.
    out["model"] = {g: {tf: model([(x["frames"], x["m"]["session"]) for x in ms if (x["m"]["id"] == "BTC") == (g == "BTC")], tf, end)
                        for tf in S.TFS} for g in ("BTC", "rest")}
    ret, ids = {}, list(daily)
    for i in ids:
        days = sorted(k for k in daily[i] if k >= end // S.DAY - 365)
        ret[i] = {b: daily[i][b] / daily[i][a] - 1 for a, b in zip(days, days[1:])}
    out["corr"] = [[round(float(np.corrcoef(*zip(*[(ret[a][d], ret[b][d]) for d in ret[a].keys() & ret[b].keys()]))[0, 1]), 2)
                    for b in ids] for a in ids]
    return out


def recent(ms, end):
    """Bars the live page starts from: 30-minute ones for 45 days, 15-minute ones for the last 6."""
    out = {}
    cut = end // S.DAY * S.DAY - 6 * S.DAY
    for x in ms:
        b = np.column_stack(x["srcs"][0][1])
        a = b[(b[:, 0] >= cut - 39 * S.DAY) & (b[:, 0] < cut)]
        a = a[np.argmax(a[:, 0] % (2 * S.M15) == 0):]
        a = a[:len(a) // 2 * 2].reshape(-1, 2, 5)      # 15-minute bars have no gaps
        half = np.column_stack([a[:, 0, 0], a[:, 0, 1], a[:, :, 2].max(1), a[:, :, 3].min(1), a[:, 1, 4]])
        out[x["m"]["id"]] = [[[int(r[0]), *(float(v) for v in r[1:])] for r in v] for v in (half, b[b[:, 0] >= cut])]
    return out


def write(name, text):
    """Swap the file in one step, so the page never reads half of it."""
    tmp = HERE / "web" / (name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(20):
        try:
            return os.replace(tmp, HERE / "web" / name)
        except PermissionError:               # the browser is reading it
            time.sleep(.2)
    raise PermissionError(name)


def run(force=False):
    """Refresh web/stats.js. The slow part runs once per UTC day, after the tables are out."""
    end = int(time.time() * 1000) // S.M15 * S.M15
    ms = gather(end)
    path = HERE / "data" / "slow.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if old and old.get("code") != CODE:        # made by another version of this program
        old = None
    tables = quick(ms, end)
    write("bars.js", "window.KBARS=" + json.dumps(recent(ms, end), separators=(",", ":")))

    def publish(checks):
        built = int(time.time() * 1000)
        write("stats.js", "window.KSTATS=" + json.dumps(tables | checks | dict(built=built), separators=(",", ":"), ensure_ascii=False))
        write("version.js", f"window.KVERSION={built}")

    if old:
        publish(old)
    if force or not old or old["checked"] // S.DAY < end // S.DAY:
        new = slow(ms, end) | dict(code=CODE)
        path.write_text(json.dumps(new), encoding="utf-8")
        publish(new)
        return tables | new
    return tables | old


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
            print(g, tf, "useful" if m["useful"] else "no signal", m["base"], m["check"])
            print("   ", {n: r for n, r in zip(S.REGIONS, m["regions"]) if r[0]})
    r = res["rules"]
    print("rules tested", r["tested"], "found", r["found"], "hold", sum(x["hold"] for x in r["rows"]))
    for x in r["rows"][:45]:
        print(x["key"], x["i"], "z", x["z"], x["zo"], "n", x["n"], "p", x["p"], "r", x["r"], "HOLD" if x["hold"] else "")
    print(f"{time.time() - t0:.0f}s")
