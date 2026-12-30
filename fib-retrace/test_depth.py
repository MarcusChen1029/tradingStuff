import numpy as np

from depth import deepest, legs, tables
from fib import EDGES, TF, atr, both, load, resample, scan, starts
from test_fib import START, path


def run(points):
    o, h, l, c = path(points)
    hs = scan(h, l, c, atr(h, l, c), EDGES)[2]
    return hs, deepest(hs, h, c, EDGES)


def at(points, B=124.1):
    hs, g = run(points)
    k = np.isclose(hs[:, 4], B)
    assert k.sum() == 1
    return g[k][0]


def test_groups_by_hand():
    # A = 103.9, B = 124.1, 20.2 apart
    assert at(START + [121, 130]) == 0      # 3.1 / 20.2 = 15%
    assert at(START + [118, 130]) == 1      # 30%
    assert at(START + [115, 130]) == 2      # 45%
    assert at(START + [113, 130]) == 3      # 55%
    assert at(START + [110, 130]) == 4      # 70%
    assert at(START + [105, 130]) == 5      # 95%
    assert at(START + [103, 130]) == 6      # closed beyond A
    assert at(START + [115, 120]) == -1     # still open


def test_leg_takes_its_deepest_pullback():
    # 124.1 pulls back one step (too small to end the leg), 134.1 pulls back 30% and ends it
    hs, g = run(START + [123, 134, 125, 150, 90])
    s, gl = legs(hs, g)
    one = np.isclose(hs[s, 3], 103.9)
    assert one.sum() == 1
    same = np.isclose(hs[:, 3], 103.9)
    assert g[same][0] == 0 and gl[one][0] == g[same].max() == 1


def test_against_first_study_and_slow_recount():
    for m, tf in (("BTC", "4H"), ("NQ", "1H"), ("GOLD", "15m")):
        d = load(m)
        b = resample(*(d[x].to_numpy(float) for x in "ohlc"), starts(d.index, tf, m)[0])
        _, *E = both(b)
        _, *H = both(b, what=2)
        o, h, l, c = b
        for ev, hs, (hh, ll, cc) in zip(E, H, ((h, l, c), (-l, -h, -c))):
            g = deepest(hs, hh, cc, EDGES)
            assert len(np.unique(hs[:, [1, 4]], axis=0)) == len(hs) and (np.diff(hs[:, 0]) > 0).all()
            # every event of the first study hangs on one of these highs and is not deeper than its deepest close
            key = {(int(x[1]), x[4]): k for k, x in enumerate(hs)}
            for x in ev:
                k = key[int(x[5]), x[4]]
                assert g[k] == -1 or g[k] >= x[1] + 1
            # and in reverse: a high with an event is never in the group "none"
            hit = {key[int(x[5]), x[4]] for x in ev}
            assert all(g[k] != 0 for k in hit)
            for k in range(0, len(hs), max(1, len(hs) // 1000)):
                i, ai, bi, A, B = int(hs[k, 0]), int(hs[k, 1]), int(hs[k, 2]), hs[k, 3], hs[k, 4]
                assert ll[ai] == A and hh[bi] == B and hh[ai + 1:i + 1].max() == B
                end = np.flatnonzero((hh[i + 1:] > B) | (cc[i + 1:] < A))
                if not len(end):
                    assert g[k] == -1
                    continue
                e = i + 1 + end[0]
                r = (B - cc[i:e].min()) / (B - A)
                want = 6 if cc[e] < A else int((r >= EDGES[:5]).sum())
                assert g[k] == want
            s, gl = legs(hs, g)
            for a, z, x in zip(s, np.r_[s[1:], len(hs)], gl):
                assert len(set(hs[a:z, 1])) == 1 and x == (-1 if g[a:z].min() < 0 else g[a:z].max())
            assert len(set(hs[s, 1])) == len(s)


def test_tables_count_every_high_and_leg_once():
    d = load("BTC")
    base = tuple(d[x].to_numpy(float) for x in "ohlc")
    grids = {tf: starts(d.index, tf, "BTC") for tf in TF}
    t = tables(base, grids)
    for scale, tf in ((1, "4H"), (4, "15m")):
        b = resample(*base, grids[tf][0])
        for dn, hs in enumerate(both(b, what=2)[1:]):
            g = deepest(hs, *((b[1], b[3]) if dn == 0 else (-b[2], -b[3])), EDGES)
            assert t[scale, dn, :, 0].sum() == (g >= 0).sum()
            assert t[scale, dn, :, 1].sum() == (legs(hs, g)[1] >= 0).sum()
