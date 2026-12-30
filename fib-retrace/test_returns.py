import numpy as np

from fib import EDGES, TF, atr, both, load, resample, scan, starts, tables
from returns import follow
from test_fib import START, path


def run(points, tweak=None):
    o, h, l, c = path(points)
    ev = scan(h, l, c, atr(h, l, c), EDGES)[1]
    if tweak:
        tweak(h, c)
    keep = np.isclose(ev[:, 4], 124.1)
    return follow(ev[keep], o, h, l, c)


def test_body_and_tip_by_hand():
    # last high: body 124, tip 124.1. Closing at 124 has a wick to 124.1: touches both, closes beyond neither.
    f = run(START + [115, 124, 100])
    # zones 0 and 1 are entered on the way to 115, the deeper ones only on the last fall, after the touch
    assert np.allclose(f[:, 0], 124) and (f[:2, 1] > 0).all() and (f[:2, 3] > 0).all() and (f[2:, 1:5] == -1).all()
    assert (f[:, 2] == -1).all() and (f[:, 4] == -1).all() and (f[:, 5] == 1).all()
    f = run(START + [115, 123, 100])        # wick only to 123.1
    assert (f[:, 1:5] == -1).all() and (f[:, 5] == 1).all()
    f = run(START + [115, 125])             # all four
    assert (f[:, 1:5] > 0).all()
    f = run(START + [115, 120])             # still open at the end
    assert (f[:, 5] == 0).all()


def test_wick_on_the_breaking_candle_counts():
    def spike(h, c):
        h[np.flatnonzero(c < 103.9)[-1]] = 130
    f = run(START + [115, 103], spike)
    assert (f[:, 3] > 0).all() and (f[:, 4] == -1).all()


def test_against_scan_and_slow_recount():
    for m, tf in (("BTC", "4H"), ("NQ", "1H"), ("GOLD", "15m")):
        d = load(m)
        b = resample(*(d[x].to_numpy(float) for x in "ohlc"), starts(d.index, tf, m)[0])
        _, u, dn = both(b)
        o, h, l, c = b
        for ev, (O, H, L, C) in ((u, (o, h, l, c)), (dn, (-o, -l, -h, -c))):
            f = follow(ev, O, H, L, C)
            # closing beyond the tip is the same thing the first study counted in another way
            assert ((f[:, 4] > 0) == (ev[:, 8] == 1)).all() and ((f[:, 5] == 1) == (ev[:, 8] > 0)).all()
            done = f[:, 5] == 1
            t = f[done, 1:5] > 0
            assert (t[:, 0] >= t[:, 2]).all() and (t[:, 2] >= t[:, 3]).all() and (t[:, 1] >= t[:, 3]).all()
            for e in np.flatnonzero(done)[:: max(1, done.sum() // 800)]:
                i, A, B, ai = int(ev[e, 0]), ev[e, 3], ev[e, 4], int(ev[e, 5])
                body = np.maximum(O, C)[ai:i + 1].max()
                end = i + 1 + np.flatnonzero((C[i + 1:] > B) | (C[i + 1:] < A))[0]
                w = slice(i + 1, end + 1)
                for q, x in enumerate((H[w] >= body, C[w] > body, H[w] >= B, C[w] > B)):
                    assert f[e, 1 + q] == (np.argmax(x) + 1 if x.any() else -1)


def test_first_study_unchanged():
    d = load("BTC")
    got = tables(tuple(d[x].to_numpy(float) for x in "ohlc"), {tf: starts(d.index, tf, "BTC") for tf in TF})
    assert np.array_equal(got, np.load("counts.npz")["BTC"])
