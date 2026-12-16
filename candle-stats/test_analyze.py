import numpy as np

import analyze as A
import stats as S


def table(*rows):
    """cases, green, summed return, summed u, candles"""
    return np.array([[n, g, 0, u * n, k] for n, g, u, k in rows], float)


def test_steps_join_thin_rows_and_never_fall():
    rows = A.steps(table((50, 5, -2, 40), (8, 8, -1, 5), (60, 30, 0, 50), (60, 20, 1, 50), (0, 0, 0, 0), (40, 36, 2, 35), (9, 9, 3, 9)))
    assert all(r[4] >= 30 for r in rows)
    assert sum(r[3] for r in rows) == 227                     # no case is lost
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)
    assert all(a[1] < b[1] for a, b in zip(rows, rows[1:]))


def test_steps_of_nothing():
    assert A.steps(np.zeros((15, 5))) == []


def test_progress_counts_each_candle_once_per_group():
    ts = np.arange(96 * 40) * S.M15
    c = 100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, .001, len(ts))))
    o = np.r_[100, c[:-1]]
    f = S.build(ts, o, np.maximum(o, c), np.minimum(o, c), c, "utc", S.TFS)
    x = S.progress(f, "1h", "1d", 0, 10**15)
    assert (x[:, 4] <= x[:, 0]).all() and x[:, 4].max() <= 40 - S.LOOK and x[:, 4].sum() < x[:, 0].sum()


def rows(days, rule, seed=3):
    """Random 0/1 inputs every 15 minutes; rule(t, x) is the chance of green."""
    rng = np.random.default_rng(seed)
    t = np.arange(days * 96) * S.M15
    x = rng.integers(0, 2, (len(t), 4)).astype(np.float32)
    y = (rng.random(len(t)) < rule(t, x)).astype(int)
    end = days * S.DAY
    return A.recent_models(x, y, t, np.ones(len(t)), np.zeros(len(t), int), "15m", end, end - 120 * S.DAY, [2])


def test_recent_models_find_nothing_in_noise():
    assert not any(m["useful"] for m in rows(500, lambda t, x: np.full(len(t), .5)).values())


def test_recent_models_follow_a_rule_that_keeps_flipping():
    flips = rows(500, lambda t, x: np.where((x[:, 0] > 0) == (t // (60 * S.DAY) % 2 == 0), .6, .4))
    assert flips[15]["useful"] and flips[15]["auc"] > flips[365]["auc"] + .03
    assert len(flips[15]["coef"][0]) == 2 and len(flips[15]["pat"]) == 2
