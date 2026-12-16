import numpy as np
import pytest

import stats as S
import strategy as T


def test_a_limit_fills_only_when_the_price_trades_through():
    side, px = np.array([1, 1, -1, -1]), np.full(4, 100.0)
    h, l = np.array([101, 101, 100, 100.01]), np.array([100, 99.99, 99, 99])
    assert T.through(side, px, h, l).tolist() == [False, True, False, True]


def test_execution_cost_against_a_market_order():
    o, c, usual = np.full(2, 100.0), np.array([101.0, 101.0]), np.full(2, .004)
    fill, cost = T.execution(1.0, .25, usual, o, np.full(2, 102.0), np.array([99.85, 99.9]), c)
    assert fill.tolist() == [True, False]
    assert cost == pytest.approx([-10 + T.MAKER - T.TAKER, 100])     # filled 0.1% lower; else bought at the close
    fill, cost = T.execution(-1.0, 0, usual, o, np.array([100.5, 100.0]), np.full(2, 99.0), c)
    assert fill.tolist() == [True, False] and cost == pytest.approx([T.MAKER - T.TAKER, -100])


def test_trades_on_four_hand_made_candles():
    f = dict(t=np.arange(4) * S.DAY, o=np.full(4, 100.0), h=np.array([101, 100, 102, 101.0]),
             l=np.array([99, 99.5, 100, 98.0]), c=np.array([100.5, 99.8, 101, 99.0]), usual=np.full(4, .01))
    p, by = np.array([.6, .4, .59, .44]), np.array([5, 0, 6, 1])
    ret = (f["c"] / f["o"] - 1) * 1e4                                   # 50, -20, 100, -100
    x = T.trades(f, f["t"], p, by, ret, 4)
    s1 = x["S1"]["all"]
    assert s1["n"] == 4 and s1["gross"][:2] == [4, 67.5] and s1["net"][1] == 57.5 and s1["win"][1] == 1
    assert x["S1"]["quiet"]["gross"][:2] == [2, 75]
    s2 = x["S2"]["signal"]                                              # the buy at 100 with low 100 and the sell with high 100 miss
    assert s2["fill"][1] == .5 and s2["gross"][:2] == [2, 75] and s2["net"][1] == 75 - T.MAKER - T.TAKER
    assert x["S6"]["2"]["gross"][0] == 3 and x["S6"]["2"]["gross"][1] == pytest.approx(-73.33, abs=.01)
    buy = x["S4"]["buy"]["0"]
    assert buy["with"]["fill"][:2] == [2, .5] and buy["with"]["cost"][1] == pytest.approx((-3 + 100) / 2)
    assert buy["against"]["cost"][:2] == [2, T.MAKER - T.TAKER] and buy["near"]["cost"][0] == 0
    bands = {(b["lo"], b["hi"]): b["right"][:2] for b in x["S7"]["all"]}
    assert bands[5, 8] == [1, 1] and bands[8, 12] == [3, 1] and bands[0, 3] == [0, None]
