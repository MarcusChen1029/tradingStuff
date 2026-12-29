import numpy as np

from fib import EDGES, MARKETS, TF, atr, both, flip, load, resample, scan, starts


def path(points, step=1.0):
    """Closes that walk in steps of 1 through the points; candles have wicks of 0.1."""
    c = [points[0]]
    for p in points[1:]:
        while abs(c[-1] - p) > 1e-9:
            c.append(c[-1] + np.sign(p - c[-1]) * min(step, abs(p - c[-1])))
    c = np.array(c, float)
    o = np.r_[c[0], c[:-1]]
    return o, np.maximum(o, c) + .1, np.minimum(o, c) - .1, c


START = [100, 110, 100, 110, 104, 124]     # low 100, high 110, higher low 104, new high: up trend A=103.9 B=124.1


def events(points):
    o, h, l, c = path(points)
    return scan(h, l, c, atr(h, l, c), EDGES)[1], c


def test_continue_break_range():
    e, c = events(START + [115, 130])
    e = e[np.isclose(e[:, 4], 124.1)]
    assert np.allclose(e[:, 3], 103.9) and list(e[:, 1]) == [0, 1] and set(e[:, 7]) == {1}
    e, c = events(START + [100])
    e = e[np.isclose(e[:, 4], 124.1)]
    assert list(e[:, 1]) == [0, 1, 2, 3, 4] and set(e[:, 7]) == {2}
    e, c = events(START + [114] + [115, 114] * 20 + [130])
    e = e[np.isclose(e[:, 4], 124.1)]
    assert set(e[:, 7]) == {3} and set(e[:, 8]) == {1}


def test_no_look_ahead():
    d = load("BTC").iloc[:60000]
    b = tuple(d[x].to_numpy(float) for x in "ohlc")
    s, eu, ed = both(b)
    for cut in (20011, 41234):
        s2, u2, d2 = both(tuple(x[:cut] for x in b))
        assert (s2 == s[:cut]).all()
        for full, part in ((eu, u2), (ed, d2)):
            f = full[full[:, 0] < cut]
            assert len(f) == len(part) and np.allclose(f[:, :7], part[:, :7])
            done = part[:, 7] > 0
            assert np.allclose(f[done, 7], part[done, 7])


def test_results_recounted_the_slow_way():
    for m, tf in (("BTC", "4H"), ("NQ", "1H"), ("GOLD", "15m")):
        d = load(m)
        s, _ = starts(d.index, tf, m)
        o, h, l, c = resample(*(d[x].to_numpy(float) for x in "ohlc"), s)
        for sign, ev in zip((1, -1), both((o, h, l, c))[1:]):
            C, H, L = sign * c, (h if sign == 1 else -l), (l if sign == 1 else -h)
            assert len(ev) > 50
            early = total = 0
            for i, z, r, A, B, ai, bi, res, late, wait in ev[:: max(1, len(ev) // 1500)]:
                i, ai, bi = int(i), int(ai), int(bi)
                assert L[ai] == A and H[bi] == B and H[ai + 1:i + 1].max() == B and L[ai:bi + 1].min() == A and C[ai:i + 1].min() >= A
                q = (B - C[bi:i + 1]) / (B - A)
                assert EDGES[int(z)] <= q[-1] < EDGES[int(z) + 1] and np.isclose(q[-1], r)
                total += 1        # an earlier close in the zone is possible only before the trend was confirmed
                early += ((q[:-1] >= EDGES[int(z)]) & (q[:-1] < EDGES[int(z) + 1])).any()
                f = C[i + 1:i + 1 + int(wait)]
                hit = np.flatnonzero((f > B) | (f < A))
                want = (1 if f[hit[0]] > B else 2) if len(hit) else (3 if len(f) == wait else 0)
                assert res == want, (m, tf, i, res, want)
            assert early <= 0.02 * total, (m, tf, early, total)


def test_mirror_swaps_up_and_down():
    d = load("ETH").iloc[:80000]
    o, h, l, c = (d[x].to_numpy(float) for x in "ohlc")
    s, u, dn = both((o, h, l, c))
    s2, u2, dn2 = both((-o, -l, -h, -c))
    assert (s == -s2).all() and np.allclose(u, dn2) and np.allclose(dn, u2)


def test_fake_keeps_size_and_loses_direction():
    d = load("BTC")
    b = tuple(d[x].to_numpy(float) for x in "ohlc")
    f = flip(*b, 1)
    assert np.allclose(np.log(f[1] / f[2]), np.log(b[1] / b[2])) and np.allclose(abs(np.log(f[3] / f[0])), abs(np.log(b[3] / b[0])))


def test_resample_matches_pandas():
    d = load("SOL")
    s, t = starts(d.index, "4H", "SOL")
    r = resample(*(d[x].to_numpy(float) for x in "ohlc"), s)
    g = d.resample("4h")
    assert np.allclose(r[1], g["h"].max().dropna()) and np.allclose(r[3], g["c"].last().dropna())
    assert (np.diff(t) > 0).all()
