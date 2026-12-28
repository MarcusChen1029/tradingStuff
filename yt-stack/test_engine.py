"""Checks of the simulator: no look-ahead, nothing earned on random walks, a planted edge is found, hand-made fills."""
import numpy as np, pandas as pd
import engine as E, daily as D
rng = np.random.default_rng(1)
def walk(n, drift=0.0, rev=0.0):
    x = np.zeros(n); e = rng.normal(drift, .01, n)
    for i in range(1, n): x[i] = e[i] + rev * x[i - 1]
    c = 100 * np.exp(np.cumsum(x)); o = np.r_[100, c[:-1]]
    s = np.abs(rng.normal(0, .004, (2, n)))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) * (1 + s[0]), low=np.minimum(o, c) * (1 - s[1]), close=c), pd.bdate_range("1990-01-01", periods=n))
go = lambda b, g, cost=0.0: E.sim(b, g.get("le"), g.get("se"), g.get("lx"), g.get("sx"), cost, bars=g.get("bars"), first=226)
# 1 look-ahead: results before a cut must not change when the future is removed
b = D.load("SPY")
def lookahead(make):
    """Signals up to a cut, the last bar included, must be the same with and without the bars after it."""
    full, bad = make(b), 0
    for cut in range(700, 8300, 253):
        for k, g in make(b.iloc[:cut]).items():
            bad += any(isinstance(v, pd.Series) and not v.fillna(False).astype(bool).equals(full[k][n].iloc[:cut].fillna(False).astype(bool)) for n, v in g.items())
    return bad
print("look-ahead differences", lookahead(D.rules), "| a rule that sees tomorrow gives", lookahead(lambda x: {"cheat": dict(le=x.close.shift(-1) > x.close)}))
# 2 random walks without cost: t values should look like noise
t = [E.stats(pd.Series(go(w, g)[0][226:]), None, 252).get("t", 0) for w in (walk(3000) for _ in range(25)) for g in D.rules(w).values()]
print("random walk: mean t %.2f, share above 2: %.1f%%" % (np.mean(t), 100 * np.mean(np.array(t) > 2)))
# 3 planted short-term reversal must be found by the dip rules
w = walk(6000, 0.0003, -0.25)
print("planted reversal, t:", {k: round(E.stats(pd.Series(go(w, g)[0][226:]), None, 252)["t"], 1) for k, g in D.rules(w).items() if k in ("D1", "D5", "D7", "T5")})
# 4 fills by hand
x = pd.DataFrame(dict(open=[10, 10, 11, 12, 9.], high=[10, 11, 12, 12, 9.5], low=[10, 10, 11, 10.5, 8.], close=[10, 11, 12, 11, 9.]))
s = lambda *a: pd.Series([i in a for i in range(5)])
r, _, tr = E.sim(x, s(1), None, s(2), None, 0.001)
print("exit by signal", np.isclose(r.sum(), (12 / 11 - 1) + (12 / 12 - 1) - .002), tr)
r, _, tr = E.sim(x, s(1), None, None, None, 0, pct=0.1)
print("gap through the stop fills at the open", np.isclose(r.sum(), (12 / 11 - 1) + (11 / 12 - 1) + (9 / 11 - 1)), tr)
