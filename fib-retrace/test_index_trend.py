import numpy as np
import pandas as pd

import index_trend as I
import trend as T
from test_trend import walk


def test_look_by_hand():
    r = pd.Series([0.10, -0.50, 0.20, 0.0, 1.0], pd.to_datetime(["2001-01-01", "2001-01-02", "2002-01-01", "2002-01-02", "2002-01-03"]))
    d = I.look(r)
    assert np.isclose(d["fall"], -0.5) and np.isclose(d["worst_year"], 1.1 * 0.5 - 1)
    assert np.isclose(d["under"] * T.YEAR, 4)                  # top after day 1, back above it on day 5


def test_hold_is_the_plain_index():
    c = walk()
    ix = I.index_lines(c, c, "SP500", False)
    np.testing.assert_allclose(ix.HOLD, c.pct_change().iloc[T.WARM:])


def test_costs():
    side, year = I.costs(False)
    assert np.isclose(side("QQQ"), side("NASDAQ")) and year("BTC-USD") == 0.1095 and year("GOLD") == 0
    assert I.costs(True)[0]("UNG") > 2.5 * side("GAS_US") - 0.0001 and np.isclose(I.costs(True)[1]("GOLD"), 0.02)


def test_lines_same_volatility_and_no_look_ahead():
    a, b = walk(1400, 8), walk(1400, 9)
    t = T.market(b, b, 0.0)["T"]
    ix = I.index_lines(a, a, "SP500", False)
    x = I.lines(ix, t)
    np.testing.assert_allclose(x.std() / x.HOLD.std(), 1)
    y = I.lines(ix.iloc[:800], t.iloc[:800])
    q = x.loc[y.index]                                         # apart from the one constant, the past does not change
    for k in x:
        assert (q[k] / y[k]).dropna().std() < 1e-9
