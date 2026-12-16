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
    got = A.recent([dict(m=dict(id="X"), srcs=[("all", bars)])], end)["X"][0]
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
    monkeypatch.setattr(record, "step", lambda ms, res: calls.append(res["model"]) or {})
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
