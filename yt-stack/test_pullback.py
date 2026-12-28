"""Simulator equals engine.sim without a target; signals never use later bars; hand-made target/stop cases; random bars earn nothing."""
import numpy as np, pandas as pd
import daily as D, engine as E, pullback as T
b = D.load("QQQ").iloc[:3000]
L, done = T.longs(b); S, sd = T.longs(T.mirror(b)); atr = E.rma(E.tr(b), 14)
for p in T.P:
    a = T.sim(b, L[p], S[p], None, None, 0.0002, atr, trail=3, first=226)
    e = E.sim(b, L[p], S[p], S[p], L[p], 0.0002, stop=2, trail=3, atr=atr, first=226)
    assert np.allclose(a[0], e[0]) and len(a[1]) == len(e[2]), p
print("simulator = engine")
bad = n = 0
for cut in range(400, 3000, 173):
    for x, full in ((b, L), (T.mirror(b), S)):
        y, _ = T.longs(x.iloc[:cut])
        for p in T.P:
            n += 1; bad += not y[p].equals(full[p].iloc[:cut])
print("look-ahead cases", n, "differences", bad); assert not bad
def case(bars, want):
    d = pd.DataFrame(bars, columns=["open", "high", "low", "close"], dtype=float)
    r, t = T.sim(d, [1] + [0] * (len(d) - 1), None, None, None, 0, pd.Series(1.0, d.index), target=4)
    assert abs(t[0][3] - want) < 1e-9, (t, want)
case([(100, 100, 100, 100), (100, 105, 99, 101)], 0.04)                          # target
case([(100, 100, 100, 100), (100, 105, 97, 101)], -0.02)                         # both touched: stop
case([(100, 100, 100, 100), (100, 101, 99, 100), (95, 96, 94, 95)], -0.05)       # gap through the stop
case([(100, 100, 100, 100), (100, 101, 99, 100), (106, 107, 105, 106)], 0.06)    # gap through the target
print("hand cases ok")
rng, ts = np.random.default_rng(1), {}
base = D.load("SPY"); lo, hi, op = base.low / base.close.shift(), base.high / base.close.shift(), base.open / base.close.shift(); cl = base.close / base.close.shift()
for s in range(12):
    i = rng.permutation(np.arange(1, len(base))); k = cl.to_numpy()[i]; k = k / np.exp(np.log(k).mean()); c = 100 * np.cumprod(k); q = np.r_[100, c[:-1]]
    adj = k / cl.to_numpy()[i]
    d = pd.DataFrame(dict(open=q * op.to_numpy()[i] * adj, high=q * hi.to_numpy()[i] * adj, low=q * lo.to_numpy()[i] * adj, close=c), base.index[1:])
    for key, (r, _) in T.cells(d, True, 0.0).items():
        ts.setdefault(key, []).append(r.mean() / r.std() * len(r) ** 0.5)
print("shuffled bars: mean t %.2f, spread of cells %.2f to %.2f" % (np.mean(list(ts.values())), min(map(np.mean, ts.values())), max(map(np.mean, ts.values()))))
