"""Part B of SPEC.md: marubozu and wick statistics of the first candle after 09:30 New York -> data/open_*.csv"""
import numpy as np, pandas as pd
import fetch as F
import news
from news import sim
MIN = F.MIN

def agg(b, tf):
    n = len(b) // tf; b = b[:n * tf].reshape(n, tf, 4)
    return np.stack([b[:, 0, 0], b[:, :, 1].max(1), b[:, :, 2].min(1), b[:, -1, 3]], 1)

def feats(c):
    o, h, l, cl = c.T; R = np.where(h > l, h - l, np.nan)
    up, dn = (h - np.maximum(o, cl)) / R, (np.minimum(o, cl) - l) / R
    return dict(up=up, dn=dn, open_side=np.where(cl >= o, dn, up), close_side=np.where(cl >= o, up, dn), A=np.minimum(h - o, o - l) / o * 100, R=(h - l) / o * 100, green=cl >= o)

def load(sym):
    """{day: 1-minute candles from 09:30 to 11:15}"""
    ts, x = news.candles(sym) if sym != "QQQ" else [np.load(F.DATA / "QQQ.npz")[k] for k in ("ts", "x")]
    out = {}
    for d in F.days():
        a = np.searchsorted(ts, F.ms(d, 9, 30)); b = np.searchsorted(ts, F.ms(d, 11, 15))
        if b - a == 105: out[d] = x[a:b, :4]
    return out

def trade(b, x):
    """Stop orders x above and below the open, the other order is the stop, out at the end of the 15th minute. Returns net return in units of the 2x risk."""
    p = b[0, 0]; s = p * x / 100
    up, dn = sim.first(b[:, 1] >= p + s), sim.first(b[:, 2] <= p - s); k = min(up, dn)
    if k == len(b): return 0.0, "none"
    c = (.001 + .0008) * p / (2 * s)
    if up == dn: return -1 - c, "both"
    sd = 1 if up < dn else -1; e = max(p + s, b[k, 0]) if sd > 0 else min(p - s, b[k, 0])
    adverse = b[k + 1:, 2] <= p - s if sd > 0 else b[k + 1:, 1] >= p + s
    if len(adverse) and adverse.any():
        o = b[k + 1 + int(adverse.argmax()), 0]; ex = min(p - s, o) if sd > 0 else max(p + s, o); how = "stop"
    else: ex, how = b[-1, 3], "time"
    return sd * (ex - e) / (2 * s) - c, how

if __name__ == "__main__":
    rows, tr = [], []
    for sym in F.universe().id:
        D = load(sym); days = sorted(D)
        if len(days) < 100: print("skip", sym, len(days)); continue
        for tf in (1, 5, 15):
            f = feats(np.array([agg(D[d], tf)[0] for d in days]))
            later = feats(np.concatenate([agg(D[d][30:], tf) for d in days]))
            h = len(days) // 2; ok = ~np.isnan(f["up"])
            prev = pd.Series(f["R"]).rolling(14).mean().shift(1).to_numpy(); rel = f["A"] / prev
            r = dict(sym=sym, tf=tf, days=len(days), range_pct=np.nanmedian(f["R"]))
            for part, m in (("", slice(None)), ("_h1", slice(None, h)), ("_h2", slice(h, None))):
                r["bald_top" + part] = np.nanmean(np.where(ok, f["up"] <= .05, np.nan)[m]); r["bald_bottom" + part] = np.nanmean(np.where(ok, f["dn"] <= .05, np.nan)[m])
                r["either" + part] = np.nanmean(np.where(ok, (f["up"] <= .05) | (f["dn"] <= .05), np.nan)[m]); r["open_side" + part] = np.nanmean(np.where(ok, f["open_side"] <= .05, np.nan)[m])
            r["later_either"] = np.nanmean((later["up"] <= .05) | (later["dn"] <= .05)); r["later_open_side"] = np.nanmean(later["open_side"] <= .05)
            for q in (50, 80, 90, 95):
                a = np.nanpercentile(f["A"][:h], q); r[f"A{q}"] = np.nanpercentile(f["A"], q); r[f"cov{q}"] = np.mean(f["A"][h:] <= a)
                z = np.nanpercentile(rel[:h], q); r[f"rel{q}"] = z; r[f"rcov{q}"] = np.nanmean(np.where(np.isnan(rel[h:]), np.nan, rel[h:] <= z))
            rows.append(r)
        A15 = pd.Series(feats(np.array([agg(D[d], 15)[0] for d in days]))["A"]); x = A15.rolling(20).quantile(.8).shift(1)
        for i, d in enumerate(days):
            if x[i] > 0: tr.append((sym, d, x[i], *trade(D[d][:15], x[i])))
    T = pd.DataFrame(rows); T.to_csv(F.DATA / "open_stats.csv", index=False)
    d = pd.DataFrame(tr, columns="sym day x net how".split()); d.to_csv(F.DATA / "open_trades.csv", index=False)
    pd.set_option("display.width", 250)
    for tf in (1, 5, 15):
        t = T[T.tf == tf].sort_values("either_h1", ascending=False)
        print(f"\n== first {tf} min; rank correlation first/second half: either {t.either_h1.corr(t.either_h2, 'spearman'):.2f} open side {t.open_side_h1.corr(t.open_side_h2, 'spearman'):.2f}")
        print("median over symbols:", t[["either", "later_either", "open_side", "later_open_side", "cov50", "cov80", "cov90", "cov95", "rcov50", "rcov80", "rcov90", "rcov95"]].median().round(2).to_dict(), "symbols above their later candles", int((t.either > t.later_either).sum()), "of", len(t))
        print("top 10 by first half, their second half:", t.head(10).either_h1.mean().round(3), t.head(10).either_h2.mean().round(3), "rest second half", t.iloc[10:].either_h2.mean().round(3))
        print(t[["sym", "days", "range_pct", "bald_top", "bald_bottom", "either", "either_h1", "either_h2", "later_either", "open_side", "open_side_h1", "open_side_h2", "later_open_side", "A50", "A80", "A90", "A95", "cov80", "cov90", "rcov80", "rcov90"]].round(2).to_string(index=False))
    P = []
    for s, g in d.groupby("sym"):
        P.append(dict(sym=s, n=len(g), traded=(g.how != "none").mean(), pierced=g.how.isin(["both", "stop"]).sum() / max((g.how != "none").sum(), 1), x=g.x.median(), **news.row(g.net.to_numpy(), g.day.astype(str).to_numpy())))
    P = pd.DataFrame(P).sort_values("t", ascending=False); P["pass"] = (P["mean"] > 0) & (P.t >= 2) & (P.h1 > 0) & (P.h2 > 0)
    P.to_csv(F.DATA / "open_trade_table.csv", index=False); print("\n== trade check\n", P.round(3).to_string(index=False)); print("pass", int(P["pass"].sum()), "of", len(P), "; mean of all", P["mean"].mean().round(3), "; positive in h1:", int((P.h1 > 0).sum()), "their h2 mean", P[P.h1 > 0].h2.mean().round(3))
