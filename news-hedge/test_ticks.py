import lzma

import numpy as np
import pytest

import ticks as tk

NONE = np.empty((0, 4))


def quotes(mid, half=0.0, step=100, cb=NONE, ca=NONE):
    mid = np.asarray(mid, float)
    return tk.Quotes(np.arange(len(mid)) * step, mid - half, mid + half, cb, ca)


def test_files_are_decoded_in_their_own_field_order():
    raw = np.array([(1500, 110012, 110010, 1.0, 2.0)], dtype=[("t", ">u4"), ("a", ">u4"), ("b", ">u4"), ("x", ">f4"), ("y", ">f4")]).tobytes()
    t, bid, ask = tk.decode_ticks(lzma.compress(raw), 1000, 1e5)
    assert (t[0], bid[0], ask[0]) == (2500, 1.1001, 1.10012)
    raw = np.array([(60, 10, 12, 9, 13, 1.0)], dtype=[("t", ">u4"), ("o", ">u4"), ("c", ">u4"), ("l", ">u4"), ("h", ">u4"), ("v", ">f4")]).tobytes()
    t, x = tk.decode_day(lzma.compress(raw), 0, 1)
    assert t[0] == 60_000 and x[0].tolist() == [10, 13, 9, 12]
    assert len(tk.decode_ticks(b"", 0, 1)[0]) == 0


def test_candles_from_ticks():
    t = np.array([60_000, 60_500, 119_999, 180_000])
    m, x = tk.candles(t, np.array([2.0, 5, 1, 7]))
    assert m.tolist() == [60_000, 180_000] and x.tolist() == [[2, 5, 1, 1], [7, 7, 7, 7]]


def test_one_version_of_every_hour_is_kept():
    h = 3_600_000
    t = np.array([0, 0, 5, 5, h, h + 1, 2 * h, 2 * h + 1])
    v = np.array([0, 1, 0, 1, 0, 0, 1, 1.0])                     # doubled hour, hour without volumes, normal hour
    assert tk.one_version(t, v).tolist() == [False, True, False, True, True, True, True, True]


def test_a_hole_in_the_quotes_is_found_but_not_the_daily_break():
    at = lambda h, m=0: 1_709_856_000_000 + (h * 60 + m) * tk.MIN         # 2024-03-08 00:00 UTC; New York is 5 hours behind
    t = np.arange(at(14), at(20), 60_000)
    assert not tk.hole(t, at(14), at(20))
    assert tk.hole(t[(t < at(16)) | (t > at(17))], at(14), at(20))
    assert tk.hole(t, at(13), at(20)) and tk.hole(t, at(14), at(21))
    t = np.arange(at(19), at(23, 30), 60_000)
    assert not tk.hole(t[(t < at(22)) | (t >= at(23))], at(19), at(23, 30))


def test_the_copy_gives_the_same_as_the_original_files(tmp_path, monkeypatch):
    t0 = 1_709_906_400_000                                     # 2024-03-08 14:00 UTC
    t = np.arange(t0 - 300 * tk.MIN, t0 + 240 * tk.MIN, 7_000)
    bid = 100_000 + np.cumsum(np.random.default_rng(1).integers(-9, 10, len(t)))
    twice = {"timestamp": np.repeat(t, 2), "bid": np.repeat(bid, 2), "ask": np.repeat(bid + 4, 2), "bid_volume": np.tile([0, 1.0], len(t)), "ask_volume": np.tile([0, 1.0], len(t))}
    np.savez(tmp_path / "EURUSD_2024-03.npz", spans=np.array([[t0 - 300 * tk.MIN, t0 + 240 * tk.MIN]]), **twice)
    monkeypatch.setattr(tk, "COPY", tmp_path)
    monkeypatch.setattr(tk.fetch_ticks, "OUT", tmp_path / "duka")
    tk.copy_month.cache_clear()
    (ct, cb, ca), side = tk.copied("EURUSD", t0)
    assert ct.tolist() == t.tolist() and cb == pytest.approx(bid / 1e5) and ca == pytest.approx((bid + 4) / 1e5)
    assert side["ASK"][1] == pytest.approx(tk.candles(t, (bid + 4) / 1e5)[1])
    assert tk.copied("EURUSD", t0 + tk.MIN) is None              # outside what was downloaded
    q, atr = tk.load("EURUSD", t0)
    assert len(q.cbid) == 210 and atr > 0
    tk.copy_month.cache_clear()


def test_missing_minutes_are_flat():
    x = np.array([[1, 3, 0, 2], [5, 6, 4, 5.]])
    assert tk.grid(np.array([0, 120_000]), x, 0, 180_000).tolist() == [[1, 3, 0, 2], [2, 2, 2, 2], [5, 6, 4, 5]]
    assert tk.grid(np.array([60_000]), x[:1], 0, 120_000) is None


def test_hedge_one_side_stops_the_other_reaches_the_target():
    q = quotes([100, 101, 102, 103, 104])
    assert tk.hedge(q, 1, 3, None) == (2.0, "target/stop")


def test_spread_is_paid_on_both_sides():
    q = quotes([100, 101, 102, 103, 103.1, 104], half=0.1)
    r, how = tk.hedge(q, 1, 3, 0)                              # long in at 100.1, target 103.1 on the bid; short in at 99.9, stopped at the ask of 101.1
    assert how == "target/stop" and r == pytest.approx(3 - 1.2)


def test_a_jump_over_the_stop_fills_at_the_quote_and_a_delay_at_the_later_quote():
    q = quotes([100, 100, 103, 105, 105, 105])
    assert tk.leg(q, 0, 100.0, -1, 1, 9, 0) == (-3.0, "stop")
    assert tk.leg(q, 0, 100.0, -1, 1, 9, 100) == (-5.0, "stop")
    assert tk.leg(q, 0, 100.0, -1, 1, 9, 99) == (-3.0, "stop")
    assert tk.leg(q, 0, 100.0, -1, 1, 9, None) == (-1.0, "stop")


def test_a_quote_exactly_at_the_order_price_counts():
    for side, at in ((1, 1.1 - 0.3), (-1, 1.1 + 0.3)):
        q = quotes([1.1, at, 1.1])
        assert tk.leg(q, 0, 1.1, side, 0.3, 5, 0)[1] == "stop"
        assert tk.leg(q, 0, 1.1, -side, 0.1, 3, 0) == (3.0, "target")
        c = np.array([[1.1, max(at, 1.1), min(at, 1.1), 1.1]])
        assert tk.leg(quotes([1.1], cb=c, ca=c), 0, 1.1, side, 0.3, 5, 0)[1] == "stop"
        assert tk.leg(quotes([1.1], cb=c, ca=c), 0, 1.1, -side, 0.1, 3, 0) == (3.0, "target")


def test_a_jump_over_the_target_fills_better_only_when_asked():
    q = quotes([100, 105])
    assert tk.leg(q, 0, 100.0, 1, 1, 3, 0) == (3.0, "target")
    assert tk.leg(q, 0, 100.0, 1, 1, 3, 0, True) == (5.0, "target")


def test_breakout_enters_on_the_ask_and_cancels_the_other_side():
    q = quotes([100, 100.8, 101, 104.5, 90], half=0.2)
    r, how = tk.breakout(q, 1, 3, 0)                           # ask 101.0 fills the buy stop at 100.8's quote, bid 104.3 is past 104.0
    assert (r, how) == (3.0, "target")
    assert tk.breakout(quotes([100, 100.5, 99.5]), 1, 3, 0) == (0.0, "none")


def test_a_spread_wider_than_the_stop_loses_at_once():
    q = tk.Quotes(np.array([0, 100, 200]), np.array([100, 97, 100.]), np.array([100, 103, 100.]), NONE, NONE)
    r, how = tk.breakout(q, 1, 3, 0)
    assert how == "stop" and r == -6.0


def test_candles_go_on_where_the_ticks_end():
    cb = np.array([[100, 100.5, 99.5, 100], [100, 103.5, 100, 103.]])
    q = quotes([100, 100], cb=cb, ca=cb + 0.1)
    assert tk.leg(q, 0, 100.0, 1, 1, 3, 0) == (3.0, "target")
    assert tk.leg(q, 0, 100.0, 1, 1, 5, 0) == (3.0, "time")
    r, how = tk.leg(q, 0, 100.0, -1, 1, 5, 0)                  # the short is stopped on the ask candle, at the stop
    assert how == "stop" and r == pytest.approx(-1)
    assert tk.breakout(q, 1, 2, 0)[1] == "target"


@pytest.mark.parametrize("n", [3, 10])
def test_random_walk_makes_nothing_and_a_spread_loses(n):
    rng = np.random.default_rng(n)
    gross, cost = [], []
    for _ in range(1500):
        w = 100 + np.r_[0, rng.choice([-0.1, 0.1], 6000)].cumsum().round(1)
        gross.append((tk.hedge(quotes(w), 1, n, None)[0], tk.breakout(quotes(w), 1, n, None)[0]))
        cost.append(tk.hedge(quotes(w, 0.05), 1, n, 0)[0])
    g = np.array(gross)
    assert (np.abs(g.mean(0)) < 3.5 * g.std(0) / len(g) ** .5).all()
    assert np.mean(cost) < g[:, 0].mean()


def test_both_directions_are_treated_alike():
    rng = np.random.default_rng(1)
    for _ in range(50):
        w = rng.normal(0, .3, 500).cumsum()
        a, b = quotes(100 + w, .05), quotes(100 - w, .05)
        for f in (tk.hedge, tk.breakout):
            assert f(a, 1, 4, 150)[0] == pytest.approx(f(b, 1, 4, 150)[0])
