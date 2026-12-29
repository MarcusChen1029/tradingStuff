"""SPEC-VEST.md: the two-sided order at the wick lines with Vest prices and Vest fees."""
import numpy as np, pandas as pd
import fetch as F, ladder as L
Q = L.Q; M = (.16, .21, .26, .31, .40, .48); HALF = (.01, .03, .05, .10); FILLS = 4
def stat(v, day):
    d = pd.Series(v).groupby(np.asarray(day)).mean(); return d.mean() / d.std() * len(d) ** .5 if len(d) > 2 and d.std() > 0 else np.nan
def pair15(p, c, s):
    o, h, l, cl = c; u, d = h >= p + s, l <= p - s
    if not (u or d): return 0., 0
    if u and d: return -2 * s / p * 100, 2
    return ((cl - max(p + s, o)) if u else (min(p - s, o) - cl)) / p * 100, 1
rows, first = [], {}
for f in sorted((F.DATA / "vest15").glob("*.npz")):
    z = np.load(f); ts, x = z["ts"], z["x"]; pos = {t: i for i, t in enumerate(ts)}; sym = f.stem.split("-")[0]; C = []
    for d in F.days():
        a, b = pos.get(F.ms(d, 9, 15)), pos.get(F.ms(d, 9, 30))
        if a is not None and b is not None and x[b, 1] > x[b, 2]: C.append((d, x[a, 3], *x[b]))
    if len(C) < 40: print("skip", sym, len(C)); continue
    c = np.array([r[2:] for r in C]); base = pd.Series(c[:, 1] - c[:, 2]).rolling(10).mean().shift(1).to_numpy()
    for i in range(len(C)):
        first[sym, C[i][0]] = C[i][1:]
        if i < 10: continue
        p = C[i][1]; dep = min(c[i, 1] - c[i, 0], c[i, 0] - c[i, 2])
        for q, m in zip(Q, M):
            g, hits = pair15(p, c[i], base[i] * m); rows.append((sym, C[i][0], i >= (len(C) + 10) // 2, q, g, hits, dep <= base[i] * m, float(z["fee"]), base[i] * m / p * 100))
T = pd.DataFrame(rows, columns="sym day h2 q gross hits inside fee dist".split()); T.to_csv(F.DATA / "vest_trades.csv", index=False)
print("== 1. Vest 15-minute candles:", T.sym.nunique(), "markets,", T.day.nunique(), "mornings", T.day.min(), "to", T.day.max())
R = []
for q, g in T.groupby("q"):
    r = dict(q=q, inside=g.inside.mean(), both=(g.hits == 2).sum() / (g.hits > 0).sum(), dist=g.dist.median(), gross=g.gross.mean(), t_gross=stat(g.gross.to_numpy(), g.day))
    for h in HALF: r[f"net_{h}"] = (g.gross - FILLS * (g.fee + h)).mean()
    r["breakeven_half_spread"] = (g.gross / FILLS - g.fee).mean(); R.append(r)
print(pd.DataFrame(R).round(3).to_string(index=False))
for q in (50, 80):
    P = []
    for s, g in T[T.q == q].groupby("sym"):
        n = g.gross - FILLS * (g.fee + .03)
        P.append(dict(sym=s, n=len(g), dist=g.dist.median(), gross=g.gross.mean(), t_gross=stat(g.gross.to_numpy(), g.day), h1=g[~g.h2].gross.mean(), h2=g[g.h2].gross.mean(), fees=FILLS * g.fee.iloc[0], breakeven_half=g.gross.mean() / FILLS - g.fee.iloc[0], net_03=n.mean(), t_03=stat(n.to_numpy(), g.day)))
    P = pd.DataFrame(P).sort_values("gross", ascending=False); print(f"\n{q}% line by market (% of price per morning)\n", P.round(3).to_string(index=False)); print("pass at half spread 0.03:", ((P.net_03 > 0) & (P.t_03 >= 2) & (P.h1 > P.gross - P.net_03) & (P.h2 > P.gross - P.net_03)).sum(), "of", len(P))
print("\n== 2. Vest against OKX, first 15-minute candle, same mornings")
O = []
for s in F.universe().id:
    D = L.path(s)
    for d, b in D.items():
        if (s, d) in first:
            v = first[s, d]; k = b[31:46]; O.append((s, d, v[1], v[2], v[3], v[4], k[0, 0], k[:, 1].max(), k[:, 2].min(), k[-1, 3]))
O = pd.DataFrame(O, columns="sym day vo vh vl vc oo oh ol oc".split())
O["rv"] = (O.vh - O.vl) / O.vo * 100; O["ro"] = (O.oh - O.ol) / O.oo * 100; O["mv"] = (O.vc / O.vo - 1) * 100; O["mo"] = (O.oc / O.oo - 1) * 100
O["dv"] = np.minimum(O.vh - O.vo, O.vo - O.vl) / O.vo * 100; O["do"] = np.minimum(O.oh - O.oo, O.oo - O.ol) / O.oo * 100; O["gap"] = (O.vo / O.oo - 1).abs() * 100
print(len(O), "mornings,", O.sym.nunique(), "symbols; range ratio Vest/OKX median", (O.rv / O.ro).median().round(3), "; correlation range", O.rv.corr(O.ro).round(3), "move", O.mv.corr(O.mo).round(3), "wick", O.dv.corr(O["do"]).round(3), "; open price gap median %", O.gap.median().round(3))
K = pd.read_csv(F.DATA / "ladder.csv"); K = K[(K["mode"] == "stop") & (K.tf == 15) & (K.lead == 1)]; K["day"] = K.day.astype(str); T["day"] = T.day.astype(str)
J = K.merge(T, on=["sym", "day", "q"], suffixes=("_o", "_v")); print("pair result, same mornings:", J.groupby("q")[["gross_o", "gross_v"]].mean().round(3).T.to_string(), "\ncorrelation", J.gross_o.corr(J.gross_v).round(3))
print("\n== 3. OKX candles, Vest fee 0.01% x 4 fills")
idx = set(T.sym); K = K.assign(on_vest=K.sym.isin(idx))
for q, g in K.groupby("q"):
    print(q, "all", round(g.gross.mean() - .04, 3), "on Vest", round(g[g.on_vest].gross.mean() - .04, 3), "t gross", round(stat(g[g.on_vest].gross.to_numpy(), g[g.on_vest].day), 1), "break-even half spread", round(g[g.on_vest].gross.mean() / 4 - .01, 3))
g = K[K.q == 50].groupby("sym").gross.agg(["mean", "size"]); print((g.loc[[s for s in ("NBIS", "CRWV", "IREN", "NVDA", "TSLA", "MU", "QQQ", "SPY") if s in g.index]]).round(3).T.to_string())
