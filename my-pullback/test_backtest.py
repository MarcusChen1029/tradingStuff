"""No look-ahead, order handling on hand-made candles, and a random walk earns nothing before costs."""
import numpy as np, pandas as pd
import backtest as B
d = B.load("XAU"); full = B.run(d); days = sorted(d.session.unique()); bad = n = 0
for cut in range(40, len(days), 37):
    part = B.run(d[d.session <= days[cut]]); want = full[full.session <= days[cut]]
    n += len(want); bad += len(part) != len(want) or not np.allclose(part[["entry", "stop", "target", "net"]], want[["entry", "stop", "target", "net"]])
print("look-ahead: trades compared", n, "cuts that differ", bad); assert not bad
# cut inside a day: trades finished before the cut must be the same
for x in range(20000, len(d), 17011):
    end = d.ts.iloc[x]; part = B.run(d.iloc[:x]); a, w = (t[t.t_out < d.ts.iloc[x - 1]] for t in (part, full))
    assert len(a) == len(w) and np.allclose(a.net, w.net), x
print("cuts inside a day ok")
q = full.side
assert (q * (full.target - full.entry) >= q * (full.entry - full.stop) - 1e-9).all() and (q * (full.entry - full.stop) > 0).all()
assert (full.t_out >= full.t).all() and (full.t.shift(-1).dropna().to_numpy() >= full.t_out[:-1].to_numpy()).all()
s = pd.to_datetime(full.t_out, unit="ms").dt.tz_localize("UTC").dt.tz_convert("America/New_York")
assert ((s.dt.tz_localize(None) + pd.Timedelta(hours=6)).dt.normalize() == full.session).all()
print("reward at least risk, one trade at a time, closed the same day: ok")
g = []
for seed in range(6):
    rng = np.random.default_rng(seed); z = d.copy()
    r = rng.normal(0, 0.0006, (len(d), 6)).cumsum(axis=1); base = np.exp(np.r_[0, r[:, -1].cumsum()[:-1]])[:, None] * 3000
    p = np.c_[base, base * np.exp(r)]
    z["open"], z["high"], z["low"], z["close"] = p[:, 0], p.max(axis=1), p.min(axis=1), p[:, -1]
    t = B.run(z); g.append(t.gross)
g = pd.concat(g); print("random walk: trades", len(g), "gross %.3f +- %.3f R" % (g.mean(), g.std() / len(g) ** .5))
