import numpy as np
import pandas as pd

import size_table as Z


def frame(c, lo=None, start="2001-01-01"):
    return pd.DataFrame({"close": c, "low": lo if lo is not None else c}, pd.bdate_range(start, periods=len(c))).astype(float)


def test_full_size_is_the_index():
    c = 100 * np.exp(np.random.default_rng(1).normal(0, 0.01, 800).cumsum())
    w, _ = Z.monthly(frame(c), 1.0, 0, 0)
    np.testing.assert_allclose(w, c / c[0])


def test_by_hand():
    d = frame([100, 110, 120], [100, 90, 120], "2001-01-30")                                   # 30 Jan, 31 Jan, 1 Feb: set back to half on the third day
    w, wl = Z.monthly(d, 0.5, 0, 0)
    np.testing.assert_allclose(w, [1, 1.05, 1.10])
    np.testing.assert_allclose(wl, [1, 0.95, 1.10])
    k = Z.look(w, wl)
    assert np.isclose(k["fall"], -0.05)
    w, _ = Z.monthly(d, 0.5, 0.01, 0)                                                          # opens 0.5, later sells 0.6 - 0.5 * 1.095
    np.testing.assert_allclose(w, [0.995, 1.045, 1.095 - (0.6 - 0.5 * 1.095) * 0.01])
    w, _ = Z.monthly(frame([100, 100]), 2.0, 0, 0.365)
    np.testing.assert_allclose(w, [1, 1 - 2 * 0.001])


def test_monthly_reset_against_a_second_way():
    c = 100 * np.exp(np.random.default_rng(2).normal(0, 0.01, 900).cumsum())
    d = frame(c)
    w, _ = Z.monthly(d, 1.5, 0, 0)
    first = d.close[np.r_[True, np.diff(d.index.month) != 0]]
    np.testing.assert_allclose(w[first.index[-1]], (1 + 1.5 * first.pct_change().dropna()).prod())


def test_lost_account_stays_lost():
    w, wl = Z.monthly(frame([100, 100, 100, 200], [100, 79, 100, 200]), 5.0, 0, 0)              # 21% at 5x
    assert w.iloc[-1] == 0 and Z.look(w, wl)["fall"] == -1 and Z.look(w, wl)["year"] == -1
    assert Z.fits(frame([100, 80, 100]), 0.10, 0, 0) == 50


def test_once():
    c = np.r_[np.full(5, 100.0), 80, 130, 130]
    r = Z.once(frame(c), 2.0, 0, 0, n=6)
    assert r["starts"] == 2 and np.isclose(r["low_worst"], -0.4) and np.isclose(r["median_end"], 0.6) and r["lost"] == 0
