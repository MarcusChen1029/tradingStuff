import numpy as np
import pandas as pd

import trend as T


def walk(n=1500, seed=3, drift=0.0):
    r = np.random.default_rng(seed)
    return pd.Series(1000 + (r.normal(drift, 1, n) * (1 + np.sin(np.arange(n) / 90) ** 2)).cumsum(), pd.bdate_range("2000-01-03", periods=n))


def test_no_look_ahead():
    c = walk()
    full = T.market(c, c, 0.0003)
    for cut in (700, 911, 1203):
        part = T.market(c.iloc[:cut], c.iloc[:cut], 0.0003)
        pd.testing.assert_frame_equal(part, full.iloc[:len(part)])


def test_trade_is_one_close_after_the_signal():
    c = walk()
    sg = T.signals(c)["C"]
    d, sd = c.diff(), c.diff().ewm(span=33, min_periods=33).std()
    got = T.market(c, c, 0.0)["C"]
    pos, cur = [], 0.0
    for i in range(len(c)):                          # plain recount of the position
        if i >= T.WARM:
            want = sg.iloc[i] / sd.iloc[i]
            if sg.iloc[i] == 0:
                cur = 0.0
            elif abs(want - cur) * sd.iloc[i] > 0.25 or want * cur < 0:
                cur = want
        pos.append(cur)
    want = [pos[i - 2] * d.iloc[i] for i in range(T.WARM, len(c))]
    np.testing.assert_allclose(got, want, atol=1e-12)


def test_zone_wait():
    """Up 100 to 200 in waves, pullback to 50%, then up: F1 starts in the pullback, S before it."""
    x = np.r_[np.full(20, 100.) + np.tile([0, 1], 10), np.linspace(101, 140, 14), np.linspace(140, 125, 6), np.linspace(126, 200, 26),
              np.linspace(198, 162, 12), np.linspace(164, 260, 30)]
    c = pd.Series(x, pd.bdate_range("2000-01-03", periods=len(x)))
    old, T.SPEEDS = T.SPEEDS, (3.0,)
    try:
        s = T.signals(c)
    finally:
        T.SPEEDS = old
    a, b = np.flatnonzero(s.S.to_numpy() == 1), np.flatnonzero(s.F1.to_numpy() == 1)
    assert a[0] < 66 <= b[0] < 78                   # S before the top at 200, F1 on the way down
    assert (s.F2.iloc[a[0]:b[0]] == 0.5).all() and s.F2.iloc[b[0]] == 1


def test_steady_trend_pays_and_cost_costs():
    c = walk(drift=0.4)
    a, b = T.market(c, c, 0.0), T.market(c, c, 0.001)
    assert T.stat(a.C)[1] > 3 and T.stat(a.S)[1] > 3 and (b.sum() <= a.sum() + 1e-9).all()


def test_half_half_uses_the_past_only():
    a, b = walk(900, 5).diff().fillna(0), walk(900, 6).diff().fillna(0)
    full = T.half_half(pd.DataFrame({"T": a}), b)
    pd.testing.assert_frame_equal(T.half_half(pd.DataFrame({"T": a[:600]}), b[:600]), full[:full.index.get_loc(a.index[599]) + 1])
