"""Part A of SPEC.md: stop orders around news on the perpetuals each kind of news should move -> data/news.csv"""
import json, sys
from datetime import datetime
import numpy as np, pandas as pd
import fetch as F
sys.path.insert(0, str(F.HERE.parent / "news-hedge"))
import sim
MIN, SLIP = F.MIN, {"XAU": .001, "XAG": .001}

def candles(sym):
    parts = [np.load(p) for p in (F.DATA / f"{sym}.npz", F.NEWS / f"{sym}.npz") if p.exists() and sym != "QQQ" or p.parent == F.DATA and p.exists()]
    if not parts: return None
    ts = np.concatenate([p["ts"] for p in parts]); x = np.concatenate([p["x"][:, :4] for p in parts])
    ts, i = np.unique(ts, return_index=True); return ts, x[i]

def trade(ts, x, t, hold, sym, wait=None):
    """wait: orders stand this many minutes and the trade closes `hold` minutes after the fill (earnings)."""
    atr = sim.atr15(ts, x, t - MIN)
    n = hold + (wait or 0)
    b = sim.window(ts, x, t, n)
    if atr is None or b is None or atr == 0: return None
    p, s = b[0, 0], 2 * atr
    if wait:
        k = min(sim.first(b[:wait + 1, 1] >= p + s), sim.first(b[:wait + 1, 2] <= p - s))
        b = b[:wait + 1] if k > wait else b[:k + hold + 1]
    r, (how,) = sim.breakout(b, s, 3)
    cost = 0 if how == "none" else (.001 + 2 * SLIP.get(sym, .0004)) * p / s
    return r, r - cost, how, s / p

def jobs():
    for s in F.MACRO:
        for t, k in F.macro(): yield s, t, "FOMC" if "FOMC" in k else "CPI+NFP", None
    for s in ("CL", "BZ"):
        for t in F.eia(2): yield s, t, "EIA oil", None
    for t in F.eia(3): yield "NG", t, "EIA gas", None
    for e in json.loads((F.DATA / "earnings.json").read_text()): yield e["sym"], e["t"], "Earnings", 120

def row(r, day):
    m, se = sim.clustered(r, day); h = len(r) // 2
    return dict(mean=m, se=se, t=m / se if se else np.nan, h1=r[:h].mean(), h2=r[h:].mean())

if __name__ == "__main__":
    C, out = {}, []
    for s, t, k, w in jobs():
        if s not in C: C[s] = candles(s)
        if C[s] is None: continue
        for hold in (15,) if w else (1, 5, 15):
            g = trade(*C[s], t, hold, s, w)
            if g: out.append((s, k, hold, t, datetime.fromtimestamp(t / 1000, F.NY).date().isoformat(), *g))
    d = pd.DataFrame(out, columns="sym news hold ts day gross net how stop".split()).sort_values("ts"); d.to_csv(F.DATA / "news.csv", index=False)
    T = []
    for (k, s, h), g in d.groupby(["news", "sym", "hold"]):
        if len(g) < 3: continue
        T.append(dict(news=k, sym=s, hold=h, n=len(g), trades=int((g.how != "none").sum()), stop_pct=100 * g.stop.median(), gross=g.gross.mean(), **row(g.net.to_numpy(), g.day.to_numpy())))
    g = d[d.news == "Earnings"]; T.append(dict(news="Earnings", sym="ALL 8", hold=15, n=len(g), trades=int((g.how != "none").sum()), stop_pct=100 * g.stop.median(), gross=g.gross.mean(), **row(g.net.to_numpy(), g.day.to_numpy())))
    T = pd.DataFrame(T); T["pass"] = (T["mean"] > 0) & (T.t >= 2) & (T.h1 > 0) & (T.h2 > 0)
    T.to_csv(F.DATA / "news_table.csv", index=False); print(T.round(2).to_string()); print("pass", int(T["pass"].sum()), "of", len(T))
