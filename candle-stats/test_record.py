import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

import record
import stats as S

HERE = Path(__file__).parent
Q = S.M15
START = int(np.datetime64("2026-06-01", "ms").astype(np.int64))
KINDS = {"BTC": "utc", "XAU": "cme", "NVDA": "us"}


def market(mid, days=140, seed=5):
    rng = np.random.default_rng(seed)
    ts = START + np.arange(days * 96) * Q
    c = np.round(100 * np.exp(np.cumsum(rng.normal(0, .002, len(ts)))), 4)
    o = np.r_[100, c[:-1]]
    return dict(id=mid, session=KINDS[mid]), (ts, o, np.maximum(o, c) * 1.0005, np.minimum(o, c) * .9995, c)


def result(seed=9):
    rng = np.random.default_rng(seed)
    md = {}
    for tf in S.TFS:
        sizes = [17, 42, 10] + [9] * (3 - S.TFS.index(tf))
        md[tf] = dict(b0=.1, pat=rng.normal(0, .2, 10).tolist(), coef=[rng.normal(0, .2, n).tolist() for n in sizes],
                      useful=tf != "1d", regions=[[0, 0, 0, 0, r in (4, 5, 6)] for r in range(7)] if tf in ("15m", "1h") else [],
                      blocks=list(S.BLOCKS[tf]), num=rng.normal(0, .2, {"15m": 55, "1h": 46}.get(tf, 0)).tolist())
    win = {f"streak|{tf}": [10, 6, 0] * 17 * (7 if tf in ("15m", "1h") else 1) for tf in S.TFS}
    return dict(model=dict(BTC=md, rest=md), win={m: dict(all=win) for m in KINDS})


def at(m, bars, stop):
    keep = bars[0] + Q <= stop
    bars = tuple(x[keep] for x in bars)
    return [dict(m=m, srcs=[("", bars, None, None, None, int(bars[0][-1]) + Q)])]


@pytest.fixture
def rows(tmp_path, monkeypatch):
    monkeypatch.setattr(record, "DB", tmp_path / "p.db")

    def read(where="1"):
        with closing(sqlite3.connect(tmp_path / "p.db")) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(f"SELECT * FROM prediction WHERE {where} ORDER BY open, tf")]
    return read


def replay(m, bars, res, stops, late=60_000):
    for stop in stops:
        out = record.step(at(m, bars, stop), res, stop + late)
    return out


STOP = START + 120 * S.DAY


def test_written_before_the_close_and_never_changed(rows):
    m, bars = market("BTC")
    res = result()
    replay(m, bars, res, [STOP])
    first = rows()
    assert {r["tf"] for r in first} == set(S.TFS)
    assert all(r["open"] == STOP - STOP % S.TF[r["tf"]] and r["made"] < r["close"] and r["c"] is None for r in first)
    other = result(seed=1)                     # tomorrow's model must not touch what was written
    out = replay(m, bars, other, [STOP + i * Q for i in range(1, 97)])
    now = {(r["tf"], r["open"]): r for r in rows()}
    for r in first:
        new = now[r["tf"], r["open"]]
        assert all(new[k] == r[k] for k in ("made", "region", "signal", "model", "usual", "close"))
        a, b = np.searchsorted(bars[0], [r["open"], r["close"]])
        assert (new["o"], new["c"]) == (bars[1][a], bars[4][b - 1])
    assert out["kept"] == 1


def test_the_future_cannot_change_a_prediction(rows):
    m, bars = market("BTC")
    replay(m, bars, result(), [STOP])
    a = rows()
    record.DB.unlink()
    k = bars[0] >= STOP
    changed = (bars[0], *(np.where(k, x * 1.5, x) for x in bars[1:]))
    replay(m, changed, result(), [STOP])
    assert rows() == a


def test_time_with_the_updater_off_stays_empty(rows):
    m, bars = market("BTC")
    out = replay(m, bars, result(), [STOP, STOP + Q, STOP + 10 * Q])
    got = [(r["open"] - STOP) // Q for r in rows("tf='15m'")]
    assert got == [0, 1, 10] and out["kept"] == pytest.approx(3 / 11)
    assert rows("tf='15m' AND open=%d" % (STOP + Q))[0]["c"] is not None     # scored although the updater was off


def test_a_candle_that_has_closed_is_not_predicted(rows):
    m, bars = market("BTC")
    replay(m, bars, result(), [STOP], late=Q)
    assert {r["tf"] for r in rows()} == {"1h", "4h", "1d"}


def test_flat_candles_are_neither_right_nor_wrong(rows):
    m, bars = market("BTC")
    i = np.searchsorted(bars[0], STOP)
    for x in bars[1:]:
        x[i] = bars[4][i - 1]
    out = replay(m, bars, result(), [STOP, STOP + Q])
    g, = [g for g in out["groups"] if g[1] == "15m"]
    assert g[5:] == (0, 0, 0, 0, 1)


def test_summary_counts_by_session(rows):
    m, bars = market("BTC")
    out = replay(m, bars, result(), [STOP + i * Q for i in range(97)])
    done = rows("c IS NOT NULL")
    for mk, tf, reg, sig, mark, n, hit, exp, ret, flat in out["groups"]:
        want = []
        for r in done:
            p = r["model"] if r["signal"] else r["usual"]
            if (r["tf"], r["region"], r["signal"]) == (tf, reg, sig) and (sig and abs(p - .5) >= .05) == bool(mark):
                want.append((p, r["o"], r["c"]))
        good = [(p > .5) == (c > o) for p, o, c in want]
        assert (n, hit) == (len(want), sum(good))
        assert exp == pytest.approx(sum(max(p, 1 - p) for p, _, _ in want), abs=.01)
        assert ret == pytest.approx(sum((1 if p > .5 else -1) * (c / o - 1) * 1e4 for p, o, c in want), abs=.1)
    assert sum(g[5] for g in out["groups"]) == len(done)
    assert all((g[2] >= 0) == (g[1] in ("15m", "1h")) for g in out["groups"])


PAGE = """
const K=require('./web/core.js'),j=JSON.parse(require('fs').readFileSync(0));
console.log(JSON.stringify(j.stops.map(([T,n])=>K.TFS.map(tf=>{
 const bars=j.bars.slice(0,n),fr=Object.fromEntries(K.TFS.map(t=>[t,K.candles(bars,j.kind,t)])),a=fr[tf];
 let i=a.length-1;while(a[i].end>T)i--;const cur=a[i],md=j.model[tf];
 const open=K.nextOpen(cur.end,j.kind),f=K.features(K.state(fr,cur.end),tf),one=K.candles([[open,1,1,1,1]],j.kind,tf)[0];
 const x=K.numeric(fr,tf,cur.end,open,j.kind,md.blocks);
 return [tf,open,one.end,tf=='15m'||tf=='1h'?K.candleRegion(open,j.kind,tf):-1,x.every(Number.isFinite)?K.predict(md,f,x):null]}))));
"""


@pytest.mark.parametrize("mid", KINDS)
def test_same_prediction_as_the_page(mid, rows):
    m, bars = market(mid, days=230)            # runs into the holidays at the end of the year
    res = result()
    ok = S.sessions(bars[0], m["session"])[2]
    ok &= ~np.isin(S.sessions(bars[0], m["session"])[0], record.holidays()[m["session"]])
    stops = [int(t) + Q for t in bars[0][ok][-96 * 35::37]]
    data = dict(bars=np.column_stack([x[ok] for x in bars]).tolist(), kind=m["session"], model=res["model"]["BTC"],
                stops=[(t, int((bars[0][ok] < t).sum())) for t in stops])
    r = subprocess.run(["node", "-e", PAGE], input=json.dumps(data), capture_output=True, text=True, cwd=HERE, check=True)
    known = 0
    for stop, page in zip(stops, json.loads(r.stdout)):
        x = at(m, bars, stop)[0]
        closed = record.holidays()[m["session"]]
        fr = record.frames(x["srcs"][0][1], m["session"], closed, stop)
        mine = list(record.predictions(m, fr, res["model"]["BTC"], res["win"][mid]["all"], closed))
        assert len(mine) == 4
        for a, b in zip(mine, page):
            assert list(a[:4]) == b[:4], (stop, a, b)
            assert (a[5] is None) == (b[4] is None), (stop, a, b)
            if a[5] is not None:
                known += a[0] in ("15m", "1h")
                assert a[5] == pytest.approx(b[4], abs=1e-9)
    assert known == 2 * len(stops)             # numeric inputs are all known on this data
