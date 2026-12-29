"""Six wick lines (50-95%), known before the open. How far the centre drifts when it is set before 09:30,
and what two orders at each line do. Multipliers from the first half of the days only."""
import numpy as np, pandas as pd
import fetch as F, opening as O, news
Q = (50, 60, 70, 80, 90, 95); W = 10; MIN = F.MIN
LEADS = (0, 1, 5, 15, 30)   # minutes before 09:30 at which the centre is read

def path(sym):
    ts, x = news.candles(sym) if sym != "QQQ" else [np.load(F.DATA / "QQQ.npz")[k] for k in ("ts", "x")]
    out = {}
    for d in F.days():
        t = F.ms(d, 9, 30); a, b, z = np.searchsorted(ts, [t - 31 * MIN, t, t + 105 * MIN])
        if z - b == 105 and b - a == 31: out[d] = x[a:z, :4]      # index 31 = 09:30
    return out

def pair(b, p, s, mode):
    """b: 1-minute candles while the orders work; p centre; s distance. Gross and net result in % of price.
    stop: buy stop above, sell stop below, the other line is the stop. fade: sell limit above, buy limit below, the other line is the target."""
    up, dn = news.sim.first(b[:, 1] >= p + s), news.sim.first(b[:, 2] <= p - s); k = min(up, dn)
    if k == len(b): return 0., 0., 0
    sd = 1 if up < dn else -1
    if up == dn: g, both = -2 * s, True
    else:
        e = max(p + s, b[k, 0]) if sd > 0 else min(p - s, b[k, 0])
        hit = b[k + 1:, 2] <= p - s if sd > 0 else b[k + 1:, 1] >= p + s; both = bool(hit.any())
        g = sd * ((p - sd * s if both else b[-1, 3]) - e)
    if mode == "stop": return g / p * 100, g / p * 100 - .18, 1 + both      # taker twice 0.10, slippage 0.08
    return -g / p * 100, -g / p * 100 - (.04 if both else .02 + .05 + .04), 1 + both  # maker 0.02; market exit 0.05 + 0.04

if __name__ == "__main__":
    P = {s: path(s) for s in F.universe().id}; P = {s: v for s, v in P.items() if len(v) >= 100}
    print("symbols", len(P)); rec = []
    for tf in (5, 15):
        B = {}
        for s, D in P.items():
            d = sorted(D); f = np.array([O.agg(D[x][31:], tf)[0] for x in d]); R = pd.Series(f[:, 1] - f[:, 2])
            B[s] = d, f, R.rolling(W).mean().shift(1).to_numpy(), len(d) // 2
        dep = lambda f, p: np.minimum(f[:, 1] - p, p - f[:, 2])
        rel = {s: dep(f, f[:, 0]) / b for s, (d, f, b, h) in B.items()}
        m = [round(float(np.median([np.percentile(rel[s][W:B[s][3]], q) for s in B])), 2) for q in Q]
        c = np.array([[np.mean(rel[s][B[s][3]:] <= x) for x in m] for s in B]); allr = np.concatenate([rel[s][B[s][3]:] for s in B])
        print(f"\n== {tf} min multipliers {dict(zip(Q, m))}\n second half {len(allr)} mornings: {[round(float(np.mean(allr <= x)), 3) for x in m]}; per symbol min {c.min(0).round(2)} max {c.max(0).round(2)}")
        for lead in LEADS:
            dr, cv = [], []
            for s, (d, f, b, h) in B.items():
                p = np.array([P[s][x][31, 0] if lead == 0 else P[s][x][30 - lead, 3] for x in d])   # last close known at 09:30 - lead
                dr.append(np.abs(f[:, 0] - p)[h:] / b[h:]); cv.append((dep(f, p) / b)[h:])
            dr, cv = np.concatenate(dr), np.concatenate(cv)
            print(f" centre read {lead:2d} min before: |open - centre| / mean range median {np.median(dr):.2f}, 90% {np.percentile(dr, 90):.2f}; wick within the lines {[round(float(np.mean(cv <= x)), 3) for x in m]}")
        for s, (d, f, b, h) in B.items():
            for i in range(W, len(d)):
                x = P[s][d[i]]
                for lead in (0, 1):
                    p = x[31, 0] if lead == 0 else x[29, 3]; w = x[31 - lead:31 + tf]
                    for q, k in zip(Q, m):
                        for mode in ("stop", "fade"):
                            g, n, hits = pair(w, p, b[i] * k, mode); rec.append((tf, lead, q, mode, s, d[i], i >= h, g, n, hits, b[i] * k / p * 100))
    T = pd.DataFrame(rec, columns="tf lead q mode sym day h2 gross net hits dist".split()); T.to_csv(F.DATA / "ladder.csv", index=False)
    rows = []
    for key, g in T.groupby(["mode", "tf", "lead", "q"]):
        day = g.groupby("day").net.mean(); r = dict(zip(("mode", "tf", "lead", "q"), key)); a = g[g.hits > 0]
        r |= dict(filled=len(a) / len(g), both=(a.hits == 2).mean(), dist=g.dist.median(), gross=g.gross.mean(), net=g.net.mean(), t=day.mean() / day.std() * len(day) ** .5, h1=g[~g.h2].net.mean(), h2=g[g.h2].net.mean())
        per = [(x.net.mean(), x.net.mean() / max(x.net.std(), 1e-9) * len(x) ** .5, x[~x.h2].net.mean(), x[x.h2].net.mean()) for _, x in g.groupby("sym")]
        r["sym_pass"] = sum(a > 0 and t >= 2 and b > 0 and c > 0 for a, t, b, c in per); rows.append(r)
    print("\n== two orders at each line, % of price per morning (averages over symbols; sym_pass counts single symbols)\n", pd.DataFrame(rows).round(3).to_string(index=False))
    g = T[(T["mode"] == "stop") | (T["mode"] == "fade")].groupby(["mode", "tf", "lead", "q", "sym"]).net.agg(["mean", "std", "size"]); g["t"] = g["mean"] / g["std"] * g["size"] ** .5
    h = T.groupby(["mode", "tf", "lead", "q", "sym", "h2"]).net.mean().unstack(); w = g[(g.t >= 2) & (h[False] > 0) & (h[True] > 0)].reset_index()
    print("passing cells by symbol", w.groupby(["mode", "sym"]).size().to_dict(), "of", len(g))
