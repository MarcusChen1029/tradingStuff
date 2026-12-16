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
    """Random inputs every 15 minutes (a 2-way block, 10 pattern flags, 2 numbers); rule(t, x) is the chance of green."""
    rng = np.random.default_rng(seed)
    t = np.arange(days * 96) * S.M15
    k = rng.integers(0, 2, len(t))
    x = np.column_stack([np.eye(2)[k], rng.integers(0, 2, (len(t), 10)), rng.normal(0, 1, (len(t), 2))])
    y = (rng.random(len(t)) < rule(t, x)).astype(int)
    r = np.where(y > 0, 1.0, -1.0) * rng.exponential(10, len(t))
    end = days * S.DAY
    m, (tt, p, by, rr) = A.learn(x, y, t, np.ones(len(t)), r, np.zeros(len(t), int), "15m", end, [2], ("mag",))
    return m, (p, y, t, r)


def test_noise_is_never_useful():
    m, _ = rows(400, lambda t, x: np.full(len(t), .5))
    assert not m["useful"] and not any(q["useful"] for q in m["recent"].values())
    assert m["check"]["n"] > 20000 and abs(m["check"]["z"]) < 3


def test_a_planted_edge_is_useful_unless_untrusted():
    m, (p, y, t, r) = rows(400, lambda t, x: np.where(x[:, 0] > 0, .56, .44))
    c = m["check"]
    assert m["useful"] and c["z"] > 3 and c["gain"] > 0 and c["gain_t"] > 3
    assert c["first"] >= A.WARM * S.DAY and c["C"] in A.GRID
    assert len(m["coef"][0]) == 2 and len(m["pat"]) == 10 and len(m["num"]) == 2 and m["blocks"] == ["mag"]
    assert m["regions"][0][4] and not any(g[4] for g in m["regions"][1:])
    k = ~np.isnan(p)
    assert not A.judge(p, np.full(len(p), .5), y, t, r, np.zeros(len(t), int), "15m", t[-1], trusted=False)["useful"]
    assert (t[k] >= c["first"]).all()


def test_period_models_follow_a_rule_that_keeps_flipping():
    m, _ = rows(500, lambda t, x: np.where((x[:, 0] > 0) == (t // (180 * S.DAY) % 2 == 0), .6, .4))
    q = m["recent"]
    assert q[30]["useful"] and q[30]["auc"] > q[365]["auc"] + .03
    assert len(q[30]["coef"][0]) == 2 and len(q[30]["pat"]) == 10 and len(q[30]["num"]) == 2
    assert q[15]["rows"] < A.TOO_FEW and not q[15]["useful"]          # too few rows to trust, however good
