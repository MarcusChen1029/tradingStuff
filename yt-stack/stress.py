"""After the exam, description only: yearly results, double cost, one bar later, and what the filter adds."""
import sys, numpy as np, pandas as pd
import crypto as C, daily as D, engine as E

def coin(args):
    c, cost, delay = args
    b, fund = C.bars(c, 4)
    size = (0.3 / (b.close.pct_change().rolling(180).std() * 2190 ** 0.5)).clip(upper=1)
    g, ok, no = C.rules(b, "S6"), C.filters(b)["+O2"][0], pd.Series(False, b.index)
    first, out = int(np.searchsorted(b.index, C.START)), {}
    for n, le in (("S6", g["le"]), ("S6+O2", g["le"] & ok), ("S6 without O2", g["le"] & ~ok)):
        q = [x.shift(delay, fill_value=False).astype(bool) for x in (le, g["lx"])]
        r, _, t = E.sim(b, q[0], no, q[1], no, cost, size=size, fund=fund, first=first)
        out[n] = (pd.Series(r, b.index).iloc[first:].groupby(b.index[first:].normalize()).sum(), [(b.index[a], p / w) for a, _, _, p, w in t])
    return c, out

if __name__ == "__main__":
    import concurrent.futures as cf
    allc = C.OLD + C.NEW
    with cf.ProcessPoolExecutor(6) as ex:
        for label, cost, delay in (("as written", .0007, 0), ("double cost", .0014, 0), ("one bar later", .0007, 1)):
            res = dict(ex.map(coin, [(c, cost, delay) for c in allc]))
            for n in ("S6", "S6+O2", "S6 without O2") if label == "as written" else ("S6+O2",):
                for g, cs in (("old 6", C.OLD), ("new 20", C.NEW)):
                    r = pd.DataFrame({c: res[c][n][0] for c in cs}).mean(axis=1)
                    tr = [x for c in cs for x in res[c][n][1]]
                    e, s = r[r.index < C.Y26], E.stats(r[r.index < C.Y26])
                    y = {k: f"{v * 100:+.1f}" for k, v in r.groupby(r.index.year).sum().items()}
                    print(f"{label:14}{n:14}{g:7} t{s['t']:+5.2f} sharpe{s['sharpe']:+5.2f} dd{s['dd']:6.1f} avg trade {100*np.mean([p for t, p in tr if t < C.Y26]):+.2f}% | years {y}")
            if label == "as written":
                w = pd.DataFrame({c[:-4]: {"yr22-25": res[c]["S6+O2"][0][:"2025-12-31"].mean() * 36500, "2026": res[c]["S6+O2"][0]["2026":].mean() * 36500} for c in allc}).round(1)
                print(w.T.to_string())
    old = D.run()
    for k in ("D3 QQQ", "D3+F SPY", "D4 SPY", "T1 SPY"):
        r = old[k][0]["2016":]
        print(k, "years", {y: f"{v * 100:+.0f}" for y, v in r.groupby(r.index.year).sum().items()}, "| in the market %.0f%%" % (100 * (r != 0).mean()))
