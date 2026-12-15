"""Build every table, the luck checks and the live model, and write web/stats.js."""
import csv
import json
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
LENGTH = {"utc": S.DAY, "cme": 23 * S.HOUR, "us": 6 * S.HOUR + 30 * S.MIN}
PICK = ("streak", "combo", "shapectx", "shapeup", "pattern")


def read(name):
    with (HERE / "data" / f"{name}.csv").open() as f:
        a = np.array([[float(x) for x in r] for r in list(csv.reader(f))[1:]])
    return (a[:, 0].astype(np.int64), *a[:, 1:].T)


def full_days(ts, kind, end):
    """Sessions that had closed by `end`."""
    day, off, ok = S.sessions(ts, kind)
    d, i = np.unique(day[ok], return_index=True)
    return d[(ts - off)[ok][i] + LENGTH[kind] <= end]


def load(m, end):
    """(name, raw bars, trading days, timeframes, has15 flag) for the 15m data and the 1h data."""
    b15 = read(f"{m['id']}_15m")
    days = full_days(b15[0], m["session"], end)
    if not m["yahoo"]:
        return [("all", b15, days, S.TFS, None)]
    b1 = read(f"{m['id']}_1h")
    d1 = full_days(b1[0], m["session"], end)
    # the perpetual also trades on holidays; keep only days the real market was open
    return [("short", b15, np.intersect1d(days, d1), S.TFS, True), ("long", b1, d1, S.TFS[1:], False)]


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
    _, (ts, o, h, l, c), days, tfs, has15 = src
    _, _, ok = S.sessions(ts, kind)
    ts, o, h, l, c = (x[ok] for x in (ts, o, h, l, c))
    j = rng.permutation(len(o))
    c2 = 100 * np.cumprod((c / o)[j])
    o2 = c2 / (c / o)[j]
    return S.conditions(S.build(ts, o2, o2 * (h / o)[j], o2 * (l / o)[j], c2, kind, tfs, days), has15)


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

    `useful` is true only if its ranking beats chance there by more than two standard errors;
    the live page shows the plain green rate (`base`) for the others.
    """
    parts = []
    for srcs in sources:
        frames = [f for f, has in srcs if tf in f and (has is None or has == (tf == "15m"))][0]
        parts.append(design(frames, tf))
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
    co = final.coef_[0]
    cuts = np.cumsum([0] + sizes)
    return dict(
        base=round(float(np.average(y, weights=w)), 4), useful=auc - .5 > 2 * se,
        b0=round(float(final.intercept_[0]), 5), coef=[[round(float(v), 5) for v in co[a:b]] for a, b in zip(cuts, cuts[1:])],
        pat=[round(float(v), 5) for v in co[cuts[-1]:]],
        check=dict(days=120 if tf == "15m" else 365, n=int(te.sum()), C=best, auc=round(auc, 4), se=round(se, 4),
                   gain=round(float(log_loss(y[te], flat) - log_loss(y[te], p)), 6), bins=bins,
                   hit=round(float((y[te] == (p > .5)).mean()), 4), bps=round(float((d * r[te]).mean()), 2),
                   top_n=int(sure.sum()), top_hit=round(float((y[te] == (p > .5))[sure].mean()), 4),
                   top_bps=round(float((d * r[te])[sure].mean()), 2)))


def run():
    end = int(time.time() * 1000) // S.DAY * S.DAY
    out = dict(end=end, built=int(time.time() * 1000), windows=WINDOWS, shapes=S.SHAPES, patterns=S.PATTERNS,
               markets=[], win={}, inside={}, progress={})
    halves, conds, sources, luck, daily = [], [], [], {d: np.zeros(2) for d in WINDOWS}, {}
    sims = {d: np.zeros((SHUFFLES, 2)) for d in WINDOWS}
    prog = {p: np.zeros((2, len(S.U_EDGES) + 1, 4)) for p in ("1h", "4h", "1d")}
    rng = np.random.default_rng(7)
    for m in MARKETS:
        srcs = load(m, end)
        frames, cond, spans, span_days = [], {}, {}, {}
        tabs = [{}, {}]
        for name, bars, days, tfs, has in srcs:
            f = S.build(*bars, m["session"], tfs, days)
            frames.append((f, has))
            c = S.conditions(f, has)
            cond |= c
            first = int(f["base"]["ts"][0])
            for flag in ((True, False) if has is None else (has,)):
                spans[flag] = first
                span_days[flag] = round((end - first) / S.DAY)
            mid = max(end - 365 * S.DAY, (first + end) // 2)
            tabs[0] |= S.window(c, mid, end)
            tabs[1] |= S.window(c, first, mid)
        halves.append(tabs)
        conds.append((cond, spans))
        sources.append(frames)
        main = frames[-1][0]
        daily[m["id"]] = dict(zip(((main["1d"]["t"] + 8 * S.HOUR) // S.DAY).tolist(), main["1d"]["c"].tolist()))
        wins, ins = {}, {}
        for d in WINDOWS:
            tab = S.window(cond, end - d * S.DAY, end)
            wins[d] = {k: ints(v) for k, v in tab.items()}
            luck[d] += extreme(tab)
            ins[d] = {}
            for ch, pa in (("15m", "1h"), ("1h", "4h"), ("4h", "1d")):
                fr = frames[0][0] if ch == "15m" else main
                ins[d][pa] = ints(S.inside(fr, ch, pa, end - d * S.DAY, end))
        for ch, pa in (("15m", "1h"), ("1h", "4h"), ("1h", "1d")):
            fr = frames[0][0] if ch == "15m" else main
            mid = (int(fr["base"]["ts"][0]) + end) // 2
            prog[pa][0] += S.progress(fr, ch, pa, mid, end)
            prog[pa][1] += S.progress(fr, ch, pa, 0, mid)
        for s in range(SHUFFLES):
            sc = {}
            for src in srcs:
                sc |= shuffled(src, m["session"], rng)
            for d in WINDOWS:
                sims[d][s] += extreme(S.window(sc, end - d * S.DAY, end))
        info = {k: m[k] for k in ("id", "name", "okx", "session")}
        info |= dict(days15=span_days[True], days1h=span_days[False])
        if m["yahoo"]:
            a, b = frames[0][0]["1h"], main["1h"]
            _, i, j = np.intersect1d(a["t"], b["t"], return_indices=True)
            info["agree"] = round(float((a["col"][i] == b["col"][j]).mean()), 3)
            info["agree_n"] = len(i)
        i0 = np.searchsorted(main["1d"]["t"], end - 365 * S.DAY)
        info["year_move"] = round(float(main["1d"]["c"][-1] / main["1d"]["o"][i0] - 1) * 100, 1)
        out["markets"].append(info)
        out["win"][m["id"]], out["inside"][m["id"]] = wins, ins
        print(info, flush=True)
    out["progress"] = {}
    for k, v in prog.items():   # [typical u, chance of green, average return to the close, cases]
        t = v[0] + v[1]
        out["progress"][k] = [[round(float(x), 4) for x in (r[3] / r[0], r[1] / r[0], r[2] / r[0], r[0])] for r in t if r[0] >= 100]
    for k, v in prog.items():
        ok = (v[..., 0] >= 100).all(0)
        p = v[..., 1] / np.maximum(v[..., 0], 1)
        print("progress", k, "largest newer/older gap", np.abs(p[0] - p[1])[ok].max().round(3))
    out["luck"] = {d: dict(real=int(luck[d][0]), tested=int(luck[d][1]), sim=round(float(sims[d][:, 0].mean()), 1),
                           sim_tested=int(sims[d][:, 1].mean()), lo=int(np.percentile(sims[d][:, 0], 5)),
                           hi=int(np.percentile(sims[d][:, 0], 95))) for d in WINDOWS}
    out["walk"] = [walk(conds, end, look) for look in (7, 30, 90, 180)]
    out["rules"] = universal(halves)
    ids = [m["id"] for m in MARKETS]
    # BTC trades round the clock and behaves differently, so it gets its own model.
    out["model"] = {g: {tf: model([s for s, i in zip(sources, ids) if (i == "BTC") == (g == "BTC")], tf, end)
                        for tf in S.TFS} for g in ("BTC", "rest")}
    ret = {}
    for i in ids:
        days = sorted(k for k in daily[i] if k >= end // S.DAY - 365)
        ret[i] = {b: daily[i][b] / daily[i][a] - 1 for a, b in zip(days, days[1:])}
    out["corr"] = [[round(float(np.corrcoef(*zip(*[(ret[a][d], ret[b][d]) for d in ret[a].keys() & ret[b].keys()]))[0, 1]), 2)
                    for b in ids] for a in ids]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    res = run()
    (HERE / "web").mkdir(exist_ok=True)
    (HERE / "web" / "stats.js").write_text("window.KSTATS=" + json.dumps(res, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    for d, l in res["luck"].items():
        print(d, l)
    for w in res["walk"]:
        print(w)
    for g, ms in res["model"].items():
        for tf, m in ms.items():
            print(g, tf, "useful" if m["useful"] else "no signal", m["base"], m["check"])
    r = res["rules"]
    print("rules tested", r["tested"], "found", r["found"], "hold", sum(x["hold"] for x in r["rows"]))
    for x in r["rows"][:45]:
        print(x["key"], x["i"], "z", x["z"], x["zo"], "n", x["n"], "p", x["p"], "r", x["r"], "HOLD" if x["hold"] else "")
    print("corr", res["corr"])
    print(f"{time.time() - t0:.0f}s")
