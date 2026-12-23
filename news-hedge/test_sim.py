"""python -m pytest -q test_sim.py"""
import numpy as np

import sim


def bars(*rows):
    return np.array(rows, float)


def flat(n, p=100.0):
    return [(p, p, p, p)] * n


def walk(rng, n_min, start=100.0, step=0.01, drift=None, sub=60):
    """1-minute candles made from a fine random walk. drift: one number per minute, added to each small step."""
    d = rng.choice((-step, step), size=(n_min, sub)).astype(float)
    if drift is not None:
        d += np.asarray(drift)[:, None]
    p = start + d.cumsum().reshape(n_min, sub)
    o = np.r_[start, p[:-1, -1]]
    return np.c_[o, np.maximum(p.max(1), o), np.minimum(p.min(1), o), p[:, -1]]


def test_one_way_move_pays_n_minus_1():
    b = bars((100, 100, 100, 100), (100, 100.5, 100, 100.5), (100.5, 104, 100.5, 104), *flat(5, 104))
    assert sim.hedge(b, 1, 3) == (2.0, ("target", "stop"))


def test_down_move_is_the_mirror():
    b = bars((100, 100, 100, 100), (100, 100, 99.5, 99.5), (99.5, 99.5, 96, 96), *flat(5, 96))
    assert sim.hedge(b, 1, 3) == (2.0, ("stop", "target"))


def test_whipsaw_loses_both():
    b = bars((100, 101.2, 98.8, 100), *flat(5))
    assert sim.hedge(b, 1, 3) == (-2.0, ("stop", "stop"))


def test_nothing_happens_costs_nothing():
    r, how = sim.hedge(bars(*flat(5)), 1, 3)
    assert r == 0 and how == ("time", "time")


def test_gap_beyond_the_stop_fills_at_the_open():
    b = bars((100, 100, 100, 100), (98, 98, 98, 98), *flat(3, 98))
    r, how = sim.hedge(b, 1, 3)
    assert how == ("stop", "time") and r == -2 + 2


def test_both_levels_in_one_minute_uses_the_chosen_order():
    b = bars((100, 100, 100, 100), (100, 103.5, 98.5, 103), *flat(3, 103))
    assert sim.hedge(b, 1, 3)[0] == -2
    assert sim.hedge(b, 1, 3, good=True)[0] == 2


def test_breakout_fill_target_and_none():
    b = bars((100, 100, 100, 100), (100, 101.4, 99.8, 101.3), (101.3, 104.2, 101.3, 104), *flat(3, 104))
    assert sim.breakout(b, 1, 3) == (3.0, ("target",))
    assert sim.breakout(bars(*flat(5)), 1, 3) == (0.0, ("none",))


def test_breakout_that_falls_back_is_stopped():
    b = bars((100, 100, 100, 100), (100, 101.4, 99.8, 101.3), (101.3, 101.3, 99.9, 100), *flat(3))
    assert sim.breakout(b, 1, 3) == (-1.0, ("stop",))


def test_breakout_with_both_orders_in_one_minute():
    b = bars((100, 101.2, 98.8, 101), *flat(3, 101))
    assert sim.breakout(b, 1, 3)[0] == sim.breakout(b, 1, 3, good=True)[0] == -1
    far = bars((100, 104.2, 98.8, 101), *flat(3, 101))
    assert sim.breakout(far, 1, 3)[0] == -1 and sim.breakout(far, 1, 3, good=True)[0] == 3


def test_stop_fills_are_counted_by_minute():
    spike = bars((100, 100, 100, 100), (100, 101.2, 98.8, 100), *flat(5))
    assert sim.stop_fills(spike, 1, 3) == (2, 0, 2, 0)
    late = bars((100, 100, 100, 100), (100, 100, 100, 100), (100, 101.4, 100, 101.3), (101.3, 101.3, 99.9, 100), *flat(3))
    assert sim.stop_fills(late, 1, 3) == (0, 1, 0, 2)


def test_atr_uses_only_candles_before_the_entry():
    ts = np.arange(0, 300) * sim.MIN
    x = np.tile([100, 101, 99, 100, 1.0], (300, 1))
    x[285:, 1] = 500                                       # inside the unfinished 15-minute candle
    assert sim.atr15(ts, x, 299 * sim.MIN) == 2
    assert sim.atr15(np.delete(ts, 200), np.delete(x, 200, 0), 299 * sim.MIN) is None


def test_random_walk_has_no_edge_and_a_planted_trend_is_found():
    rng = np.random.default_rng(1)
    walks = [walk(rng, 241) for _ in range(1500)]
    for fn in (sim.hedge, sim.breakout):
        for n in (3, 6):
            low = np.array([fn(b, .6, n)[0] for b in walks])
            high = np.array([fn(b, .6, n, True)[0] for b in walks])
            assert (high >= low).all()
            for r in (low, high):
                assert abs(r.mean()) < 3.5 * r.std() / len(r) ** .5, (fn.__name__, n, r.mean())
    drift = np.zeros(241)
    drift[1:90] = .0008
    up = np.array([sim.hedge(walk(rng, 241, drift=drift), .6, 5)[0] for _ in range(300)])
    assert up.mean() > .5


def test_clustered_error_grows_when_a_day_moves_together():
    r = np.repeat(np.random.default_rng(3).normal(size=50), 4)
    _, alone = sim.clustered(r, np.arange(200))
    _, together = sim.clustered(r, np.repeat(np.arange(50), 4))
    assert together > 1.8 * alone
