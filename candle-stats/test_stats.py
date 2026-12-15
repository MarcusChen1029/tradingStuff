import numpy as np
import pytest

import stats as S


def bars(colours, start=0, step=S.M15):
    ts = start + np.arange(len(colours)) * step
    c = 100 * np.cumprod(1 + 0.01 * np.array(colours))
    o = np.r_[100, c[:-1]]
    return ts, o, np.maximum(o, c), np.minimum(o, c), c


def frames(colours, **k):
    return S.build(*bars(colours, **k), "utc", S.TFS)


def ms(s):
    return int(np.datetime64(s, "ms").astype(np.int64))


def test_streaks_restart_on_flip_and_flat():
    assert S.streaks(np.array([1, 1, -1, -1, -1, 0, 1])).tolist() == [1, 2, -1, -2, -3, 0, 1]


@pytest.mark.parametrize("ohlc,name", [
    ((100, 110, 100, 110), "full"), ((100, 110, 99.5, 102), "upper"), ((102, 103, 92, 101), "lower"),
    ((100, 105, 95, 100.2), "doji"), ((99, 105, 95, 101.5), "both"), ((97, 105, 95, 103), "body"),
    ((100, 100, 100, 100), "plain")])
def test_shapes(ohlc, name):
    assert S.SHAPES[S.shapes(*(np.array([float(x)]) for x in ohlc))[0]] == name


def test_new_york_clock_changes():
    t = np.array([ms("2026-03-08T06:59"), ms("2026-03-08T07:00"), ms("2026-11-01T05:59"), ms("2026-11-01T06:00")])
    assert (S.ny_offset(t) // S.HOUR).tolist() == [-5, -4, -4, -5]


def test_sessions():
    # Sunday 18:00 New York opens Monday's futures session; 17:00-18:00 is closed; Saturday is closed
    t = np.array([ms("2026-12-13T23:00"), ms("2026-12-14T22:30"), ms("2026-12-12T15:00")])
    day, off, ok = S.sessions(t, "cme")
    assert ok.tolist() == [True, False, False] and off[0] == 0
    assert day[0] == ms("2026-12-14") // S.DAY
    _, off, ok = S.sessions(np.array([ms("2026-12-14T14:30"), ms("2026-12-14T21:00")]), "us")
    assert ok.tolist() == [True, False] and off[0] == 0


def test_stock_hours_start_at_the_open():
    t = ms("2026-12-14T14:30") + np.arange(26) * S.M15
    x = np.linspace(100, 110, 26)
    f = S.build(t, x, x + 1, x - 1, x + .1, "us", S.TFS)
    assert [len(f[k]["o"]) for k in S.TFS] == [26, 7, 2, 1]
    assert f["1h"]["t"][1] - f["1h"]["t"][0] == S.HOUR


def test_streak_table_counts_the_next_candle():
    w = S.window(S.conditions(frames([1, 1, 1, -1] * 96), None), 0, 10**15)["streak|15m"]
    assert w[S.MAX_STREAK + 3][:2].tolist() == [96, 0]
    assert w[S.MAX_STREAK + 1][:2].tolist() == [96, 96]


def test_combo_matches_a_slow_count():
    rng = np.random.default_rng(1)
    b = bars(rng.choice([-1, 1], 96 * 20))
    o, c = b[1], b[4]
    col = np.sign(c - o)
    w = S.window(S.conditions(S.build(*b, "utc", S.TFS), None), 0, 10**15)["combo|15m|1h"]
    n = g = 0
    for i in range(12, len(col)):
        h = [np.sign(c[4 * j + 3] - o[4 * j]) for j in range(i // 4)]  # finished hours only
        if h[-1] == h[-2] == 1 and h[-3] != 1 and col[i - 1] == col[i - 2] == 1 and col[i - 3] != 1:
            n += 1
            g += col[i] == 1
    assert n > 10 and w[S.MAX_PARENT + 2, S.MAX_CHILD + 2][:2].tolist() == [n, g]


def test_nothing_about_a_candle_changes_when_later_bars_arrive():
    rng = np.random.default_rng(2)
    ts, o, h, l, c = bars(rng.choice([-1, 1], 96 * 40))
    cut = 96 * 30
    a = S.build(ts, o, h, l, c, "utc", S.TFS)
    b = S.build(ts[:cut], o[:cut], h[:cut], l[:cut], c[:cut], "utc", S.TFS)
    for tf in S.TFS:
        n = len(b[tf]["o"])
        for k in ("streak", "shape", "size", "ctx", "pat"):
            assert (a[tf][k][:n] == b[tf][k]).all(), (tf, k)
        fa, fb = S.features(a, tf), S.features(b, tf)
        for (x, _), (y, _) in zip(fa[0], fb[0]):
            assert (x[:n] == y).all()


def test_engulfing_and_breakout():
    ts, o, h, l, c = (x.copy() for x in bars([1, -1] * 15 + [1]))
    assert c[-2] < o[-2]                       # the candle before is red
    c[-1] = h[-1] = h.max() * 1.1              # the last one closes above everything
    f = S.build(ts, o, h, l, c, "utc", S.TFS)["15m"]
    assert {S.PATTERNS[j] for j in np.flatnonzero(f["pat"][-1])} == {"bull_engulf", "break_high"}


def test_inside_uses_only_the_first_k_children():
    x = S.inside(frames([1, 1, 1, -1] * 96), "15m", "1h", 0, 10**15)
    assert x[2, 1][:3].tolist() == [96, 0, 96]  # next 15m red, the hour still closes green
    assert x[2, 1][3] < 0                       # and buying at that moment loses


def test_progress_counts_every_finished_child_once():
    f = frames([1, 1, 1, -1] * 96)
    assert S.progress(f, "15m", "1h", 0, 10**15)[:, 0].sum() == 3 * (96 - S.LOOK)


def test_bh_keeps_only_strong_results():
    assert S.bh([0.001, 0.9, 0.5, 0.8]).tolist() == [True, False, False, False]
