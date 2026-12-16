"""The cloud copy: the log as day files, one timed cycle, and the cloud mark on the page."""
import os
import socket
import sqlite3
import subprocess
import sys
import time
import types
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

import analyze
import record
import update

HERE = Path(__file__).parent
Q = 15 * 60_000
T0 = int(np.datetime64("2026-11-30T23:45", "ms").astype(np.int64))   # 07:45 on 12/01 in Taipei, 11/30 in UTC
ODD = (.1, 1 / 3, 1e-17, 123456.789012345)


def row(market="BTC", tf="15m", open_=T0, model=.1, usual=1 / 3, o=None, c=None, region=2, signal=1):
    return (market, tf, open_, open_ + Q, open_ - 5000, region, signal, model, usual, o, c)


ROWS = [row(), row("XAU", "15m", T0, None, .5, 1e-17, 123456.789012345, signal=0),
        row("BTC", "4h", T0, *ODD, region=-1), row("BTC", "15m", T0 + Q, 1 / 3, .1, 1e-17, 1e-17),
        row("NVDA", "1h", T0 + 31 * 96 * Q, 123456.789012345, 1e-17, region=0),
        row("BTC", "1d", T0 + 33 * 96 * Q, region=-1)]


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Point record.DB at a database of its own; db(rows) fills it, db() reads it back."""
    def use(name="a.db", rows=None):
        monkeypatch.setattr(record, "DB", tmp_path / name)
        if rows is not None:
            with closing(sqlite3.connect(record.DB)) as con, con:
                con.execute(record.TABLE)
                con.executemany("INSERT INTO prediction VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        return read()

    def read():
        if not record.DB.exists():
            return None
        with closing(sqlite3.connect(record.DB)) as con:
            return [tuple(map(repr, r)) for r in con.execute("SELECT * FROM prediction ORDER BY market, tf, open")]
    use.read = read
    return use


def files(folder):
    """{day file: bytes} of everything under folder, temp files included."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def run(capsys, *argv):
    code = record.main([str(a) for a in argv])
    return code, capsys.readouterr().out.strip()


def test_export_then_import_gives_the_same_table(db, tmp_path, capsys):
    a = db("a.db", ROWS)
    assert run(capsys, "export", tmp_path / "log") == (0, "export: 4 files written, 6 rows in the log, 6 new, 0 newly scored")
    db("b.db")
    assert run(capsys, "import", tmp_path / "log") == (0, "import: 6 rows read, 6 added, 0 scores filled, 0 conflicts")
    assert db.read() == a                       # repr: same values and same types, None included
    assert {r[0] for r in a} >= {"'BTC'", "'XAU'", "'NVDA'"} and any("None" in r for r in a)


def test_day_files_by_utc_day_sorted_with_plain_line_ends(db, tmp_path, capsys):
    db("a.db", ROWS[::-1])
    run(capsys, "export", tmp_path / "log")
    got = files(tmp_path / "log")
    assert list(got) == ["2026/11/30.csv", "2026/12/01.csv", "2026/12/31.csv", "2027/01/02.csv"]
    text = got["2026/11/30.csv"]
    assert not text.startswith(b"\xef\xbb\xbf") and b"\r" not in text and text.endswith(b"\n")
    lines = text.decode().split("\n")
    assert lines[0] == record.HEAD
    assert lines[1:-1] == [f"BTC,15m,{T0},{T0 + Q},{T0 - 5000},2,1,0.1,0.3333333333333333,,",
                           f"BTC,4h,{T0},{T0 + Q},{T0 - 5000},-1,1,0.1,0.3333333333333333,1e-17,123456.789012345",
                           f"XAU,15m,{T0},{T0 + Q},{T0 - 5000},2,0,,0.5,1e-17,123456.789012345"]
    assert got["2026/12/01.csv"].decode().split("\n")[1].startswith(f"BTC,15m,{T0 + Q},")


def test_only_changed_days_are_rewritten(db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    for p in log.rglob("*.csv"):
        os.utime(p, (1e9, 1e9))
    assert run(capsys, "export", log) == (0, "export: 0 files written, 6 rows in the log, 0 new, 0 newly scored")
    with closing(sqlite3.connect(record.DB)) as con, con:
        con.execute("INSERT INTO prediction VALUES (?,?,?,?,?,?,?,?,?,?,?)", row("XCU", open_=T0 + 31 * 96 * Q - Q))
        con.execute("UPDATE prediction SET o=1.5, c=1.25 WHERE market='NVDA'")
    assert run(capsys, "export", log) == (0, "export: 1 files written, 7 rows in the log, 1 new, 1 newly scored")
    times = {p.relative_to(log).as_posix(): p.stat().st_mtime for p in log.rglob("*") if p.is_file()}
    assert times.pop("2026/12/31.csv") != 1e9 and set(times.values()) == {1e9} and len(times) == 3


@pytest.mark.parametrize("change", [
    "DELETE FROM prediction WHERE market='NVDA'",
    "UPDATE prediction SET model=0.10000000000000002 WHERE market='BTC' AND tf='4h'",
    "UPDATE prediction SET made=made+1 WHERE market='BTC' AND tf='1d'",
    "UPDATE prediction SET c=2.0 WHERE market='XAU'",           # a score may be filled, never changed
    "UPDATE prediction SET o=NULL, c=NULL WHERE market='XAU'"])
def test_export_never_shrinks_the_log(change, db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    before = files(log)
    with closing(sqlite3.connect(record.DB)) as con, con:
        con.execute(change)
        con.execute("INSERT INTO prediction VALUES (?,?,?,?,?,?,?,?,?,?,?)", row(open_=T0 + 400 * Q))   # a new day too
    code, out = run(capsys, "export", log)
    assert code == 3 and out.startswith("export: refused, 1 rows") and "nothing written" in out
    assert files(log) == before                 # byte for byte, and no new or temp file


def test_export_may_fill_a_score(db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    with closing(sqlite3.connect(record.DB)) as con, con:
        con.execute("UPDATE prediction SET o=?, c=? WHERE market='BTC' AND tf='15m' AND open=?", (1 / 3, 1e-17, T0))
    assert run(capsys, "export", log) == (0, "export: 1 files written, 6 rows in the log, 0 new, 1 newly scored")
    db("b.db")
    run(capsys, "import", log)
    assert dict(((r[0], r[1], r[2]), r) for r in db.read())["'BTC'", "'15m'", repr(T0)][-2:] == (repr(1 / 3), "1e-17")


def test_import_twice_adds_nothing_and_fills_scores_only(db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    db("b.db")
    run(capsys, "import", log)
    assert run(capsys, "import", log) == (0, "import: 6 rows read, 0 added, 0 scores filled, 0 conflicts")
    db("a.db")                                  # the scores arrive in the next export
    with closing(sqlite3.connect(record.DB)) as con, con:
        con.execute("UPDATE prediction SET o=1.5, c=1.25 WHERE c IS NULL")
    run(capsys, "export", log)
    want = db.read()
    db("b.db")
    assert run(capsys, "import", log) == (0, "import: 6 rows read, 0 added, 3 scores filled, 0 conflicts")
    assert db.read() == want


def test_import_leaves_a_conflicting_row_alone(db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    mine = [r[:7] + (.7,) + r[8:] if r[1] == "4h" else r for r in ROWS]
    mine = [r[:9] + (None, None) if r[0] == "XAU" else r for r in mine]
    kept = db("b.db", mine)
    assert run(capsys, "import", log) == (0, "import: 6 rows read, 0 added, 1 scores filled, 1 conflicts")
    after = {r[:3]: r for r in db.read()}
    assert after["'BTC'", "'4h'", repr(T0)] == {r[:3]: r for r in kept}["'BTC'", "'4h'", repr(T0)]


def test_import_never_fills_or_changes_a_score_of_a_row_it_keeps(db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    mine = [r[:7] + (.7, r[8], None, None) if r[1] == "4h" else r[:9] + (5.0, 6.0) if r[0] == "XAU" else r for r in ROWS]
    kept = db("b.db", mine)
    assert run(capsys, "import", log) == (0, "import: 6 rows read, 0 added, 0 scores filled, 1 conflicts")
    assert db.read() == kept


@pytest.mark.parametrize("bad", [
    lambda t: t.replace(b"market,", b"mkt,", 1),
    lambda t: t.replace(b"\n", b"\r\n"),
    lambda t: b"\xef\xbb\xbf" + t,
    lambda t: t + b"BTC,15m,1,2,3,0,1,0.5,0.5,,\nBTC,15m,4,5,6,0,1,0.5\n",
    lambda t: t + b"BTC,15m,1,2,3,0,1,0.5,0.5,,\nBTC,15m,x,5,6,0,1,0.5,0.5,,\n",
    lambda t: t + b"BTC,15m,1,2,3,0,1,0.5,,,\n",
    lambda t: t + b"BTC,15m,1,2,3,0,1,0.5,0.5,\xff,\n",
    lambda t: t[:-1]])
def test_a_malformed_file_changes_nothing(bad, db, tmp_path, capsys):
    db("a.db", ROWS)
    log = tmp_path / "log"
    run(capsys, "export", log)
    p = log / "2026/12/01.csv"
    p.write_bytes(bad(p.read_bytes()))
    kept = db("b.db", ROWS[:1])
    code, out = run(capsys, "import", log)
    assert code == 4 and out.startswith("import: malformed day file") and "12" in out and "line" in out
    assert db.read() == kept
    db("c.db")
    assert run(capsys, "import", log)[0] == 4 and db.read() is None


def test_import_with_nothing_to_read(db, tmp_path, capsys):
    db("a.db")
    assert run(capsys, "import", tmp_path / "none") == (0, "import: nothing to read")
    (tmp_path / "empty").mkdir()
    assert run(capsys, "import", tmp_path / "empty") == (0, "import: nothing to read")
    assert db.read() is None


@pytest.mark.parametrize("now, most, wait", [
    (900 * 10, 420, 3), (900 * 10, 0, 3),                   # at a quarter hour: 3 s after it
    (900 * 10 + 2, 0, 1), (900 * 10 + 3, 420, 0),           # its first 3 s still count, then run at once
    (900 * 10 - 1, 420, 4), (900 * 10 - 1, 0, 0),           # just before
    (900 * 10 - 420, 420, 423), (900 * 10 - 421, 420, 0),   # at the edge of the maximum
    (900 * 10 + 5, 420, 0), (900 * 10 + 450, 420, 0), (900 * 10 + 450, 600, 453)])
def test_waiting_rule(now, most, wait):
    assert update.pause(now + .0, most) == pytest.approx(wait)


def test_once_runs_the_cycle_3_s_after_the_quarter_hour(monkeypatch):
    for start, most, at in ((900 * 10 - 420, 420, 900 * 10 + 3), (900 * 10 - 1, 420, 900 * 10 + 3),
                            (900 * 10 + 1, 420, 900 * 10 + 3), (900 * 10 - 421, 420, 900 * 10 - 421)):
        clock, ran = [float(start)], []

        def sleep(s):
            clock[0] += s
        monkeypatch.setattr(update, "time", types.SimpleNamespace(time=lambda: clock[0], sleep=sleep,
                                                                    strftime=time.strftime, gmtime=time.gmtime))
        monkeypatch.setattr(update, "cycle", lambda: ran.append(clock[0]))
        assert update.once(most) == 0 and ran == [at]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_once_exits_2_while_the_lock_is_held(monkeypatch, capsys):
    port = free_port()
    assert port != 51815
    monkeypatch.setenv("CANDLE_LOCK_PORT", str(port))
    ran = []
    monkeypatch.setattr(update, "cycle", lambda: ran.append(1))
    assert update.main(["--once"]) == 0 and ran == [1]      # the port is free: it runs, on that port only
    with socket.socket() as held:
        held.bind(("127.0.0.1", port))
        assert update.main(["--once"]) == 2 and ran == [1]
        assert capsys.readouterr().err.strip() == update.RUNNING
        env = dict(os.environ, CANDLE_LOCK_PORT=str(port), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "update.py", "--once", "--wait-max", "0"], cwd=HERE, env=env,
                           capture_output=True, text=True, timeout=120)
        assert (r.returncode, r.stderr.strip(), r.stdout) == (2, update.RUNNING, "")


def test_once_exits_1_when_the_cycle_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("CANDLE_LOCK_PORT", str(free_port()))
    monkeypatch.setattr(update, "LOG", tmp_path / "update.log")

    def boom():
        raise ConnectionError("no network")
    monkeypatch.setattr(update, "cycle", boom)
    assert update.main(["--once"]) == 1
    assert "cycle failed: ConnectionError: no network" in (tmp_path / "update.log").read_text(encoding="utf-8")


def test_stats_carry_cloud_only_in_the_cloud(monkeypatch):
    monkeypatch.delenv("CANDLE_CLOUD", raising=False)
    assert analyze.stamp(5) == dict(built=5)
    monkeypatch.setenv("CANDLE_CLOUD", "1")
    assert analyze.stamp(5) == dict(built=5, cloud=True)
    monkeypatch.setenv("CANDLE_CLOUD", "0")
    assert "cloud" not in analyze.stamp(5)


def test_the_cloud_mark_reaches_stats_js(tmp_path, monkeypatch):
    from test_fixes import fake_run
    fake_run(monkeypatch, tmp_path, checked=int(time.time() * 1000))
    monkeypatch.setenv("CANDLE_CLOUD", "1")
    analyze.run()
    assert '"cloud":true' in (tmp_path / "web" / "stats.js").read_text(encoding="utf-8")
