import numpy as np

from fib import EDGES, atr, both, load, resample, scan, starts
from strategy import stats, trades, trend_trades
from test_fib import START, path


def run(points, zone, rule):
    o, h, l, c = path(points)
    ev = scan(h, l, c, atr(h, l, c), EDGES)[1]
    ev = ev[np.isclose(ev[:, 4], 124.1)]
    return trades(ev, zone, rule, o, h, l, c)


def test_by_hand():
    # A 103.9, tip 124.1, body 124; first close in 38.2-50% is 116
    up, down = START + [115, 130], START + [115, 100]
    pct = lambda p, x=116: 100 * (p - x) / x
    assert np.allclose(run(up, 1, 0)[:, 2], pct(124))
    assert np.allclose(run(up, 1, 1)[:, 2], pct(124.1))
    assert np.allclose(run(up, 1, 2)[:, 2], pct(125))       # first close beyond the tip
    assert np.allclose(run(up, 1, 3)[:, 2], -pct(125))
    for rule in (0, 1, 2):
        assert np.allclose(run(down, 1, rule)[:, 2], pct(103))   # first close beyond A
    assert np.allclose(run(down, 1, 3)[:, 2], -pct(103.9))
    assert len(run(START + [115, 120], 1, 1)) == 0          # still open


def slow(ev, zone, rule, o, h, l, c):
    out, busy = [], -1
    for i, z, _, A, B, ai in ev[:, :6]:
        i, ai = int(i), int(ai)
        if z != zone or i < busy:
            continue
        goal = np.maximum(o, c)[ai:i + 1].max() if rule == 0 else B
        if goal <= c[i]:
            continue
        H, L, C = h[i + 1:], l[i + 1:], c[i + 1:]
        if rule == 3:
            stop, win = C > B, L < A
        else:
            stop, win = C < A, (C > B if rule == 2 else H > goal)
        k = np.flatnonzero(stop | win)
        if not len(k):
            break
        k = k[0]
        p = C[k] if stop[k] or rule == 2 else (A if rule == 3 else goal)
        out.append((i, i + 1 + k, (-1 if rule == 3 else 1) * 100 * (p - c[i]) / abs(c[i])))
        busy = i + 1 + k
    return np.array(out).reshape(-1, 3)


def test_slow_recount():
    for m, tf in (("ETH", "4H"), ("SPX", "1H")):
        d = load(m)
        b = resample(*(d[x].to_numpy(float) for x in "ohlc"), starts(d.index, tf, m)[0])
        state, u, dn = both(b)
        o, h, l, c = b
        for ev, q in ((u, b), (dn, (-o, -l, -h, -c))):
            for z in range(5):
                for k in range(4):
                    a, w = trades(ev, z, k, *q), slow(ev, z, k, *q)
                    assert a.shape == w.shape and np.allclose(a, w)
                    assert (a[1:, 0] >= a[:-1, 1]).all()
        for want in (1, -1):
            t = trend_trades(state, c, want)
            assert len(t) > 50
            for a, e, g in t:
                a, e = int(a), int(e)
                assert (state[a:e] == want).all() and state[e] != want and (a == 0 or state[a - 1] != want)
                assert np.isclose(g, want * 100 * (c[e] - c[a]) / c[a])


def test_stats_split_by_entry():
    t = np.array([[1, 3, 1.0], [2, 4, 3.0], [6, 7, -1.0], [8, 9, -3.0]])
    s = stats(t, np.array([.5, 1.0]), 10)
    assert np.allclose(s[:, 0], 2) and np.allclose(s[:, 1], [2, -2]) and np.allclose(s[:, 3], [1, 1])
