"""Tests for the audit fixes: downloading, the prediction log, the forming-candle tables, holidays."""
import io
import json
import sqlite3
import time
import urllib.parse
from contextlib import closing

import numpy as np
import pytest

import analyze as A
import fetch
import record
import stats as S
import update
from test_record import at, market, result

Q = S.M15


# ---------- 1. downloading and writing ----------

def okx_reply(full):
    """A fake OKX history-candles endpoint over {ts: row}: newest first, before `after`."""
    def get(url, pick=lambda j: j):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        after, limit = int(q["after"][0]), int(q["limit"][0])
        ks = sorted((k for k in full if k < after), reverse=True)[:limit]
        return pick(dict(data=[[str(k), *full[k][1:], "1", "1", "1", "1"] for k in ks]))
    return get


def fake_okx(monkeypatch, tmp_path, minutes, days):
    monkeypatch.setattr(fetch, "DATA", tmp_path)
    step = minutes * 60_000
    now = int(time.time() * 1000) // step * step
    full = {now - k * step: [str(now - k * step), "100.5", "101", "99.5", f"{100 + k % 7}.25"] for k in range(1, days * 1440 // minutes + 1)}
    monkeypatch.setattr(fetch, "get", okx_reply(full))
    return full


def test_a_cut_csv_line_is_downloaded_again(tmp_path, monkeypatch):
    full = fake_okx(monkeypatch, tmp_path, 15, 1)
    ks = sorted(full)
    path = tmp_path / "X_15m.csv"
    lines = ["ts,open,high,low,close"] + [",".join(full[k]) for k in ks[:-1]] + [f"{ks[-1]},100."]
    lines[10] = lines[10][:7]                  # cut inside the time
    lines[20] = "\x00\x00\x00"
    path.write_text("\n".join(lines))
    fetch.okx(dict(id="X", okx="X-USDT-SWAP"), 15, 1, 0)
    a = np.loadtxt(path, delimiter=",", skiprows=1)
    assert a[:, 0].astype(np.int64).tolist() == ks
    assert fetch.load(path) == {k: full[k] for k in ks}
    assert not list(tmp_path.glob("*.tmp"))


def test_unchanged_files_are_not_written_and_5m_files_keep_their_span(tmp_path, monkeypatch):
    full = fake_okx(monkeypatch, tmp_path, 5, 1)
    old = min(full) - 3 * 86400_000
    fetch.save(tmp_path / "X_5m.csv", {old: [str(old), "1", "1", "1", "1"]})
    fetch.okx(dict(id="X", okx="X-USDT-SWAP"), 5, 1, 0)
    assert sorted(fetch.load(tmp_path / "X_5m.csv")) == sorted(full)
    saved = []
    monkeypatch.setattr(fetch, "save", lambda *a: saved.append(a))
    fetch.okx(dict(id="X", okx="X-USDT-SWAP"), 5, 1, 0)
    assert saved == []


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_a_bad_json_reply_is_asked_again(monkeypatch):
    replies = [b"<html>busy</html>", b"", b'{"chart": {"result": []}}', b'{"chart": {"result": [{"ok": 1}]}}']
    monkeypatch.setattr(fetch.urllib.request, "urlopen", lambda *a, **k: Reply(replies.pop(0)))
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    assert fetch.get("https://example.invalid", lambda j: j["chart"]["result"][0]) == {"ok": 1}
    assert replies == []


def test_one_market_failing_does_not_stop_the_others(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "DATA", tmp_path)
    monkeypatch.setattr(fetch, "get", lambda url, pick=None: dict(data=[dict(instId=m["okx"], listTime="0") for m in fetch.MARKETS]))
    done = []

    def yahoo(m):
        if m["id"] == "XAU":
            raise ValueError("Expecting value: line 1 column 1")
        done.append((m["id"], "1h"))

    monkeypatch.setattr(fetch, "yahoo", yahoo)
    monkeypatch.setattr(fetch, "okx", lambda m, minutes, days, listed: done.append((m["id"], minutes)))
    assert fetch.refresh() == ["XAU"]
    assert len(done) == 2 * len(fetch.MARKETS) + sum(bool(m["yahoo"]) for m in fetch.MARKETS) - 1


def test_update_log_keeps_the_newest_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(update, "LOG", tmp_path / "update.log")
    for i in range(60):
        update.note(f"cycle {i}", keep=20)
    lines = (tmp_path / "update.log").read_text(encoding="utf-8").splitlines()
    assert 20 <= len(lines) <= 22 and lines[-1].endswith("cycle 59") and lines[-1][:4] == time.strftime("%Y", time.gmtime())


def test_half_hours_are_paired_by_time(monkeypatch):
    end = 50 * S.DAY
    ts = np.arange(0, end, Q)
    keep = ts != 20 * S.DAY + 10 * Q             # one missing quarter hour
    ts = ts[keep]
    v = ts / Q
    bars = (ts, v, v + .5, v - .5, v + .25)
    got = A.recent([dict(m=dict(id="X", session="utc"), srcs=[("all", bars)])], end)["X"][0]
    assert all(r[0] % (2 * Q) == 0 for r in got)
    assert 20 * S.DAY + 10 * Q not in [r[0] for r in got] and len(got) == 39 * 48 - 1
    for t, o, h, l, c in got:
        k = t / Q
        assert (o, h, l, c) == (k, k + 1.5, k - .5, k + 1.25)


# ---------- 2. the prediction log ----------

def fake_run(monkeypatch, tmp_path, checked):
    """analyze.run() with every heavy part replaced; returns the record.step calls."""
    (tmp_path / "data").mkdir()
    (tmp_path / "web").mkdir()
    monkeypatch.setattr(A, "HERE", tmp_path)
    monkeypatch.setattr(A, "gather", lambda end: [])
    monkeypatch.setattr(A, "quick", lambda ms, end: dict(end=end, forming={}))
    monkeypatch.setattr(A, "recent", lambda ms, end: {})
    monkeypatch.setattr(A, "slow", lambda ms, end: dict(checked=end, progress={}, model="new"))
    calls = []
    monkeypatch.setattr(record, "step", lambda ms, res, **kw: calls.append(res["model"]) or {})
    if checked is not None:
        (tmp_path / "data" / "slow.json").write_text(json.dumps(dict(checked=checked, progress={}, model="old", code=A.CODE)))
    return calls


def test_predictions_wait_for_a_new_model(tmp_path, monkeypatch):
    calls = fake_run(monkeypatch, tmp_path, checked=int(time.time() * 1000) - 2 * S.DAY)
    assert A.run()["recorded"] is True
    assert calls == ["new"]


def test_predictions_use_the_kept_model_on_a_normal_cycle(tmp_path, monkeypatch):
    calls = fake_run(monkeypatch, tmp_path, checked=int(time.time() * 1000))
    A.run()
    assert calls == ["old"]


def test_a_cut_slow_json_is_built_again(tmp_path, monkeypatch):
    calls = fake_run(monkeypatch, tmp_path, checked=None)
    (tmp_path / "data" / "slow.json").write_text('{"checked": 17')
    A.run()
    assert calls == ["new"] and json.loads((tmp_path / "data" / "slow.json").read_text())["model"] == "new"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(record, "DB", tmp_path / "p.db")

    def read(where="1"):
        with closing(sqlite3.connect(tmp_path / "p.db")) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(f"SELECT * FROM prediction WHERE {where} ORDER BY open, tf")]
    return read


def test_a_row_is_not_written_long_before_its_candle_opens(db):
    m, bars = market("NVDA")
    res = result()
    friday = int(np.datetime64("2026-09-25T20:15", "ms").astype(np.int64))     # 16:15 New York
    monday = int(np.datetime64("2026-09-28T13:30", "ms").astype(np.int64))     # 9:30 New York
    record.step(at(m, bars, friday), res, friday + 60_000)
    assert db() == []
    record.step(at(m, bars, monday - Q), res, monday - Q + 60_000)
    got = db()
    assert {r["tf"] for r in got} == set(S.TFS) and {r["open"] for r in got} == {monday}


def test_late_rows_are_counted_apart(db):
    m, bars = market("BTC")
    res = result()
    stop = S.DAY * (int(np.datetime64("2026-09-29", "D").astype(np.int64)))
    record.step(at(m, bars, stop), res, stop + 5 * S.MIN)            # the updater starts 5 minutes late
    for i in range(1, 97):
        out = record.step(at(m, bars, stop + i * Q), res, stop + i * Q + 11_000)
    rows = db("c IS NOT NULL")
    late = [r for r in rows if r["made"] - r["open"] > 120_000]
    assert len(late) == 4 and {r["tf"] for r in late} == set(S.TFS)
    on = [r for r in rows if r["made"] - r["open"] <= 120_000 and r["c"] != r["o"]]
    assert sum(g[5] for g in out["groups"]) == len(on)
    right = sum((r["c"] > r["o"]) == ((r["model"] if r["signal"] else r["usual"]) > .5) for r in late if r["c"] != r["o"])
    assert out["late"] == [4, sum(r["c"] != r["o"] for r in late), right]
    assert out["written"] == stop + 96 * Q + 11_000


# ---------- 3. forming-candle odds and tables ----------

def us_hours(days, start="2026-06-01", missing=()):
    """Yahoo-like 1h bars of a us stock (9:30, 10:30 ... 15:30 New York) with random moves."""
    t0 = int(np.datetime64(start, "ms").astype(np.int64))
    ts = np.arange(t0, t0 + days * S.DAY, 30 * S.MIN)
    day, off, ok = S.sessions(ts, "us")
    ts = ts[ok & (off % S.HOUR == 0) & ~np.isin(ts, missing)]
    c = 100 * np.exp(np.cumsum(np.random.default_rng(4).normal(0, .004, len(ts))))
    o = np.r_[100, c[:-1]]
    return S.build(ts, o, np.maximum(o, c) * 1.001, np.minimum(o, c) * .999, c, "us", ["1h", "4h", "1d"])


def test_time_left_is_taken_from_the_trading_hours():
    f = us_hours(10)
    t = f["1h"]["t"]
    at = int(np.flatnonzero((t + S.ny_offset(t)) % S.DAY == 15 * S.HOUR + 30 * S.MIN)[0])     # 15:30 New York
    for parent, want in (("1d", 30 / 390), ("4h", 30 / 150)):
        p = f[parent]["of"][f["1h"]["first"][at]]
        assert S.share_left(f, parent, np.array([p]), t[at], S.LENGTH["us"])[0] == pytest.approx(want)


def test_end_rows_sit_at_the_median_of_their_cases():
    ts = np.arange(96 * 60) * Q
    rng = np.random.default_rng(2)
    c = 100 * np.exp(np.cumsum(rng.standard_t(2, len(ts)) * .003))
    o = np.r_[100, c[:-1]]
    f = S.build(ts, o, np.maximum(o, c), np.minimum(o, c), c, "utc", S.TFS)
    x = S.progress(f, "1h", "1d", 0, 10**15)
    g, h = f["1d"], f["1h"]
    us = []
    for p in range(len(g["t"])):
        for k in range(1, 24):
            j = h["of"][g["first"][p]] + k
            if g["ready"][p] and g["col"][p] != 0 and j < len(h["t"]) and h["of"][g["first"][p]] <= j <= h["of"][g["last"][p]]:
                us.append((h["o"][j] / g["o"][p] - 1) / g["usual"][p] / np.sqrt((24 - k) / 24))
    us = np.array(us)
    for b, m in ((0, us < S.U_EDGES[0]), (len(S.U_EDGES), us >= S.U_EDGES[-1])):
        assert x[b, 0] == m.sum() > 0
        assert x[b, 3] / x[b, 0] == pytest.approx(np.median(us[m]))


def test_no_forming_row_says_0_or_100_percent():
    v = np.array([[40, 0, 0, -2 * 40, 30], [60, 20, 0, -.5 * 60, 50], [60, 40, 0, .5 * 60, 50], [40, 40, 0, 2 * 40, 30]], float)
    for rows in (A.curve(v, 1), A.steps(v)):
        assert all(0 < r[1] < 1 for r in rows)
    assert A.curve(v, 1)[0][1] == pytest.approx((0 + 20 * 21 / 62) / 60, abs=1e-4)


def test_short_tables_are_pulled_toward_the_full_one_and_count_candles_once():
    v = np.array([[30, 18, -30, -2 * 30, 20], [30, 12, 0, 0, 20], [30, 30, 30, 2 * 30, 20]], float)
    ids = (np.r_[[0] * 30, [1] * 30, [2] * 30], np.r_[np.arange(30) % 20, np.arange(30) % 20, 100 + np.arange(30) % 20])
    assert [r[4] for r in A.steps(v, 10)] == [40, 20]
    rows = A.steps(v, 10, ids)
    assert [r[4] for r in rows] == [20, 20]                     # bins 0 and 1 are the same 20 candles
    full = {"1d": [[[-2, .2, -10, 500, 100], [2, .8, 10, 500, 100]]]}
    got = A.shrink({7: {"1d": [rows]}, 90: {"1d": [rows]}}, full)
    assert got[90]["1d"][0] == rows
    r = got[7]["1d"][0][0]
    want = .2 + (r[0] + 2) / 4 * .6
    assert r[1] == pytest.approx((rows[0][1] * 60 + 200 * want) / 260, abs=1e-4)


def test_inside_follows_the_trading_hours_not_the_bars_that_came():
    f = us_hours(120)
    t = f["1h"]["t"]
    local = (t + S.ny_offset(t)) % S.DAY
    gone = t[(local == 10 * S.HOUR + 30 * S.MIN) & (np.arange(len(t)) % 3 == 0)]       # some mornings lose a bar
    f = us_hours(120, missing=gone)
    plan, a, full = S.scheduled(f, "1h", "4h", S.LENGTH["us"])
    assert full == 4 and set(plan.tolist()) == {3, 4}
    x = S.inside(f, "1h", "4h", 0, 10**15, length=S.LENGTH["us"])
    assert x[2].sum() > 0                                       # three hours of the morning block are in the table
    assert A.block(f, "1h", "4h", "us") == "紐約 09:30–13:30" and A.block(f, "4h", "1d", "us") == "全天"


def test_luck_compares_with_the_binomial_expectation():
    tab = {"streak|15m": np.array([[10, 5, 0], [10, 5, 0]], float), "size|1h": np.array([[5, 5, 0]], float),
           "streak|1h": np.array([[10, 9, 0]], float)}
    real, tested, p = A.chances(tab)
    assert (real, tested) == (1, 3)
    assert p[:2] == pytest.approx([2 * 176 / 1024] * 2)
    assert p[2] == pytest.approx(sum(__import__("scipy.stats").stats.binom.pmf(g, 10, .9) for g in (0, 1, 2, 3, 7, 8, 9, 10)))
    assert A.spread([.5, .5]) == (1.0, 0, 2) and A.spread([.1] * 100)[0] == pytest.approx(10)
    split = {"streak|15m": np.array([[[10, 9, 0], [10, 1, 0]]], float)}             # two sessions, one row
    real, tested, p = A.chances(split)
    tail = sum(__import__("scipy.stats").stats.binom.pmf(g, 10, .9) for g in (0, 1, 2, 3, 7, 8, 9, 10))
    assert (real, tested) == (2, 2) and p == pytest.approx([tail, tail])


def test_btc_correlation_uses_days_both_markets_closed():
    days = np.arange(20000, 20400)
    rng = np.random.default_rng(1)
    btc = dict(zip(days.tolist(), (100 * np.cumprod(1 + rng.normal(0, .02, len(days)))).tolist()))
    week = {d: v for d, v in btc.items() if (d + 3) % 7 < 5}
    assert A.corr(dict(BTC=btc, X=week), 20400 * S.DAY) == [[1.0, 1.0], [1.0, 1.0]]


# ---------- 4. holidays ----------

def test_holiday_lists_reach_60_days_past_the_newest_bar():
    newest = int(time.time() * 1000)
    for path in (record.HERE / "data").glob("*_15m.csv"):
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 200))
            last = f.read().decode(errors="ignore").strip().splitlines()[-1]
        newest = max(newest, int(last.split(",")[0]))
    closed = record.holidays()
    for kind in ("us", "cme"):
        assert closed[kind].max() * S.DAY >= newest + 60 * S.DAY, f"{kind.upper()}_CLOSED in web/core.js needs more years"
        assert int(np.datetime64("2028-12-25", "D").astype(np.int64)) in closed[kind]       # Christmas 2028
        days = closed[kind].astype("datetime64[D]")
        assert (np.diff(closed[kind]) > 0).all() and ((closed[kind] + 3) % 7 < 5).all(), days   # sorted weekdays


# ---------- verifier follow-ups ----------

def rule_days(start=2026, stop=2028):
    """NYSE full closures and CME no-session days from the exchange rules, made without core.js."""
    D = lambda y, m, d: int(np.datetime64(f"{y:04d}-{m:02d}-{d:02d}", "D").astype(np.int64))
    wd = lambda d: (d + 3) % 7                               # 0 = Monday

    def nth(y, m, weekday, k):                               # k-th weekday of the month; k = -1: the last
        if k > 0:
            d = D(y, m, 1)
            return d + (weekday - wd(d)) % 7 + 7 * (k - 1)
        d = D(y + m // 12, m % 12 + 1, 1) - 1
        return d - (wd(d) - weekday) % 7

    def observed(d):                                         # Saturday -> Friday, Sunday -> Monday
        return d - 1 if wd(d) == 5 else d + 1 if wd(d) == 6 else d

    def easter(y):
        a, b, c = y % 19, y // 100, y % 100
        d, e = b // 4, b % 4
        g = (8 * b + 13) // 25
        h = (19 * a + b - d - g + 15) % 30
        i, k = c // 4, c % 4
        l = (32 + 2 * e + 2 * i - h - k) % 7
        m = (a + 11 * h + 22 * l) // 451
        return D(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)

    us, cme = set(), set()
    for y in range(start, stop + 1):
        new_year = D(y, 1, 1)
        common = {new_year + (wd(new_year) == 6), easter(y) - 2, observed(D(y, 12, 25))} - {new_year - 1}
        common = {d for d in common if wd(d) < 5}            # a Saturday New Year's Day is not made up
        cme |= common
        us |= common | {nth(y, 1, 0, 3), nth(y, 2, 0, 3), nth(y, 5, 0, -1), observed(D(y, 6, 19)), observed(D(y, 7, 4)),
                        nth(y, 9, 0, 1), nth(y, 11, 3, 4)}
    return sorted(us), sorted(cme)


def test_holiday_lists_are_the_rule_days_from_january_2026():
    us, cme = rule_days()
    day = lambda s: int(np.datetime64(s, "D").astype(np.int64))
    cme_extra = [day("2026-05-25"), day("2026-09-07")]       # no Yahoo bars for any cme market on these days
    closed = record.holidays()
    assert closed["us"].tolist() == us
    assert closed["cme"].tolist() == sorted(cme + cme_extra)
    assert day("2026-09-07") in closed["us"] and day("2026-09-07") in closed["cme"]       # Labor Day 2026
    first = int(np.datetime64("2026-01-01", "D").astype(np.int64))
    assert closed["us"][0] == first and closed["cme"][0] == first


def test_the_rule_maker_knows_the_tricky_days():
    us, cme = rule_days(2021, 2023)
    names = {str(np.datetime64(d, "D")) for d in us}
    assert {"2021-12-24", "2022-06-20", "2022-12-26", "2023-01-02", "2022-04-15", "2023-04-07"} <= names
    assert "2021-12-31" not in names                         # New Year's Day 2022 was a Saturday


def test_a_row_takes_the_time_its_bars_were_read(db):
    m, bars = market("BTC")
    res = result()
    stop = S.DAY * (int(np.datetime64("2026-09-29", "D").astype(np.int64)))
    record.step(at(m, bars, stop), res, stop + 40_000 + 95_000, asof=stop + 40_000)   # a 95 s refit before the write
    rows = db(f"open = {stop}")
    assert {r["tf"] for r in rows} == set(S.TFS) and {r["made"] for r in rows} == {stop + 40_000}
    out = record.step(at(m, bars, stop + Q), res, stop + Q + 11_000)
    assert out["late"][0] == 0


def test_run_hands_record_the_time_before_the_refit(tmp_path, monkeypatch):
    fake_run(monkeypatch, tmp_path, checked=int(time.time() * 1000) - 2 * S.DAY)
    seen = []
    monkeypatch.setattr(record, "step", lambda ms, res, **kw: seen.append((kw.get("asof"), time.time())) or {})
    slow = A.slow
    monkeypatch.setattr(A, "slow", lambda ms, end: time.sleep(.3) or slow(ms, end))
    t0 = time.time()
    out = A.run()
    (asof, wrote), = seen
    assert asof is not None and t0 * 1000 - 1 <= asof <= t0 * 1000 + 200 and wrote * 1000 - asof >= 300
    assert out["recorded"] is True and out["log_wait"] is not None


def test_a_market_that_fails_twice_is_named_once(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "DATA", tmp_path)
    monkeypatch.setattr(fetch, "get", lambda url, pick=None: dict(data=[dict(instId=m["okx"], listTime="0") for m in fetch.MARKETS]))

    def fail(*a):
        raise ValueError("down")

    monkeypatch.setattr(fetch, "yahoo", lambda m: fail() if m["id"] == "XAU" else None)
    monkeypatch.setattr(fetch, "okx", lambda m, minutes, days, listed: fail() if m["id"] in ("XAU", "NVDA") else None)
    assert fetch.refresh() == ["NVDA", "XAU"]
