"""Checks of the loops on made-up prices, where the right answer is known.  python test_lib.py"""
import numpy as np
from lib import triggers, outcome, state, before, cum, rolling, extremes, raw, up, BEFORE
rng = np.random.default_rng(1)
n = 60000
def flat():
    c = np.full(n, 100.0); return c, np.full(n, 5000.0)

# 1. a 3% rise spread over 5 minutes fires once, at the minute the 5-minute change reaches 3%
c, v = flat(); c[20000:] = 103.1; c[19996:20000] = [100.5, 101, 101.5, 102.5]
ok, tv = state(c, v, 0); t = triggers(c, ok, tv, 5, .03, 1); assert list(t) == [20000], t
assert len(triggers(c, ok, tv, 5, .03, -1)) == 0
# 2. a second rise 3 h later belongs to the same event, one 5 h later is new
c[20180:] *= 1.04; assert list(triggers(c, ok, tv, 5, .03, 1)) == [20000]
c[20500:] *= 1.04; assert list(triggers(c, ok, tv, 5, .03, 1)) == [20000, 20500]
# 3. too thin (below 1M USDT a day) and too young never fire
assert len(triggers(c, *state(c, v / 10, 0), 5, .03, 1)) == 0
assert list(triggers(c, *state(c, v, 17000), 5, .03, 1)) == [20500 if 20180 - 17000 < 4320 and 20500 - 17000 >= 4320 else 0][:0]
# 4. first touch: entry at the open of the next minute, both in one minute is a loss, order matters
c, v = flat(); o = c.copy(); h = c.copy(); l = c.copy(); T = np.array([30000]); U = np.array([.05]); D = np.array([.05]); H = np.array([5, 60])
h[30010] = 105.1; l[30020] = 90; r = outcome(c, o, h, l, T, U, D, H); assert r[2][0, 0] == 1 and r[3][0, 0] == 10
l[30010] = 94; r = outcome(c, o, h, l, T, U, D, H); assert r[2][0, 0] == -1 and r[4][0, 0]
l[30005] = 94.9; h[30010] = 105.1; r = outcome(c, o, h, l, T, U, D, H); assert r[2][0, 0] == -1 and r[3][0, 0] == 5
h[30000] = 200; r = outcome(c, o, h, l, T, U, D, H); assert abs(r[5][0] - .051) < 1e-9, "the trigger minute itself must not count"
# 5. random walk without drift: +A before -B must be near B/(A+B), up and down triggers alike
P, B2 = [], []
for k in range(60):
    x = np.exp(np.cumsum(rng.normal(0, .004, n) - .000008)); hh = np.maximum(x, np.roll(x, 1)); ll = np.minimum(x, np.roll(x, 1)); oo = np.roll(x, 1); hh[0] = ll[0] = oo[0] = x[0]
    ok, tv = state(x, np.full(n, 5000.0), 0); t = triggers(x, ok, tv, 5, .03, 1)
    r = outcome(x, oo, hh, ll, t, np.array([.05, .10]), np.array([.05, .05]), H); P.append((r[2] == 1).sum(0)); B2.append((r[2] != 0).sum(0))
p = np.sum(P, 0) / np.sum(B2, 0); m = np.sum(B2, 0); print("random walk: +5 before -5", p[0].round(3), "+10 before -5", p[1].round(3), "n", m)
assert abs(p[0] - .5) < .03 and abs(p[1] - 1 / 3) < .03
# 6. the state before reads nothing after s
c = np.exp(np.cumsum(rng.normal(0, .002, n))) * 10; v = rng.exponential(5000, n); lr = np.zeros(n); lr[1:] = np.log(c[1:] / c[:-1])
ok, tv = state(c, v, 0); S = np.array([30000]); a = before(c, extremes(c, c), cum(v), cum(lr * lr), S, np.array([29000, 29900]), np.array([100]))
c2, v2 = c.copy(), v.copy(); c2[30001:] *= 3; v2[30001:] *= 9; lr2 = np.zeros(n); lr2[1:] = np.log(c2[1:] / c2[:-1])
b = before(c2, extremes(c2, c2), cum(v2), cum(lr2 * lr2), S, np.array([29000, 29900, 30010]), np.array([100]))
assert np.allclose(a, b, equal_nan=True); d = dict(zip(BEFORE, a[0]))
assert abs(d["h_since_pump"] - 100 / 60) < 1e-9 and d["pumps7d"] == 2 and d["crashes7d"] == 0
assert abs(d["r60"] - (c[30000] / c[29940] - 1)) < 1e-12 and abs(d["rv60"] - v[29941:30001].mean() / v[28561:29941].mean()) < 1e-6, d["rv60"]
# 7. the sliding highest / lowest equals the slow way, gaps included
x = rng.normal(0, 1, 3000); x[rng.random(3000) < .1] = np.nan; import pandas as pd
for w in (1, 7, 240):
    assert np.allclose(rolling(x, w, 1), pd.Series(x).rolling(w, min_periods=1).max(), equal_nan=True) and np.allclose(rolling(x, w, -1), pd.Series(x).rolling(w, min_periods=1).min(), equal_nan=True)
# 8. every raw move is found, both signs; the same price is neither up nor down
z = np.exp(np.cumsum(rng.normal(0, .008, 5000))); a, b = raw(z, 5, .03); r = z[5:] / z[:-5] - 1
assert list(a) == list(np.flatnonzero(r >= .03) + 5) and list(b) == list(np.flatnonzero(r <= -.03) + 5) and len(a) > 100
q = up(np.array([.1, 0, -.1, np.nan])); assert q[0] == 1 and np.isnan(q[1]) and q[2] == 0 and np.isnan(q[3])
c, v = flat(); o = c * (1 + 1e-6); assert outcome(c, o, c, c, T, U, D, H)[1][0, 0] == 0
# 9. a market order: 3 trades of 400 USDT at 10, 11, 12; 1,000 USDT takes 400 + 400 + 200
from fills import fill
ms, px, u = np.array([1000., 2000, 3000]), np.array([10., 11, 12]), np.array([400., 400, 400])
p, s = fill(ms, px, u, 1000, 1000); assert abs(p - 1000 / (400 / 10 + 400 / 11 + 200 / 12)) < 1e-9 and s == 2
p, s = fill(ms, px, u, 1500, 400); assert abs(p - 11) < 1e-9 and s == .5
assert np.isnan(fill(ms, px, u, 1500, 1000)[0])
print("all checks passed")
