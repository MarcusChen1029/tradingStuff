"""web/core.js must describe candles exactly like stats.py does (needs node and data/)."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

import stats as S
from analyze import MARKETS, load

HERE = Path(__file__).parent
JS = """
const K=require('./web/core.js'),j=JSON.parse(require('fs').readFileSync(0));
const fr={};for(const tf of K.TFS)fr[tf]=j.tfs.includes(tf)?K.candles(j.bars,j.kind,tf):[];
const out=j.rows.map(([tf,i,T])=>{const st={};for(const u of j.tfs){const a=fr[u];let k=a.length-1;while(k>=0&&a[k].end>T)k--;st[u]=k<0?null:K.describe(a,k)}
 const f=K.features(st,tf);return f&&[...f.idx,...f.pat.map(Number)]});
console.log(JSON.stringify(out));
"""


REGION = """
const K=require('./web/core.js'),j=JSON.parse(require('fs').readFileSync(0));
console.log(JSON.stringify(j.t.map(t=>[K.candleRegion(t,j.kind,'15m'),K.candleRegion(t,j.kind,'1h')])));
"""


@pytest.mark.parametrize("kind", ["utc", "cme", "us"])
def test_same_regions(kind):
    a, b = (int(np.datetime64(s, "ms").astype(np.int64)) for s in ("2024-01-01", "2027-12-31"))
    t = np.arange(a, b, S.M15)
    t = t[S.sessions(t, kind)[2]]
    if kind != "utc":                         # core.js also knows the coming holidays
        t = t[t < int(np.datetime64("2026-11-20", "ms").astype(np.int64))]
    r = subprocess.run(["node", "-e", REGION], input=json.dumps(dict(t=t.tolist(), kind=kind)),
                       capture_output=True, text=True, cwd=HERE, check=True)
    want = np.column_stack([S.candle_region(t, tf, kind) for tf in ("15m", "1h")])
    assert (np.array(json.loads(r.stdout)) == want).all()


@pytest.mark.parametrize("mid", ["BTC", "XAU", "NVDA"])
def test_same_features(mid):
    m = next(x for x in MARKETS if x["id"] == mid)
    if not (HERE / "data" / f"{mid}_15m.csv").exists():
        pytest.skip("no data")
    end = int(np.datetime64("2026-12-15T10:15", "ms").astype(np.int64))
    for _, (ts, o, h, l, c), days, tfs, _, stop in load(m, end):
        keep = ts > end - 100 * S.DAY
        day, _, ok = S.sessions(ts, m["session"])
        keep &= ok & np.isin(day, days)
        b = [x[keep] for x in (ts, o, h, l, c)]
        frames = S.build(*b, m["session"], tfs, days, stop)
        rows, want = [], []
        for tf in tfs:
            cols, pat, good = S.features(frames, tf)
            f = frames[tf]
            for i in np.flatnonzero(good[:-1])[-400:]:
                if any(frames[u]["of"][f["first"][i + 1]] - 1 < S.LOOK for u in tfs):
                    continue
                rows.append([tf, int(i), int(f["t"][i + 1])])
                want.append([int(v[i]) for v, _ in cols] + [int(v) for v in pat[i]])
        assert len(rows) > 150
        data = json.dumps(dict(bars=np.column_stack(b).tolist(), kind=m["session"], tfs=tfs, rows=rows))
        r = subprocess.run(["node", "-e", JS], input=data, capture_output=True, text=True, cwd=HERE, check=True)
        got = json.loads(r.stdout)
        bad = [(a, g, w) for a, g, w in zip(rows, got, want) if g != w]
        assert not bad, f"{len(bad)} of {len(rows)} differ, first {bad[0]}"


CHANCE = """
const K=require('./web/core.js'),j=JSON.parse(require('fs').readFileSync(0));
const fr={};for(const tf of K.TFS)fr[tf]=K.candles(j.bars,j.kind,tf);
console.log(JSON.stringify(j.rows.map(([tf,T])=>{const md=j.md[tf],f=K.features(K.state(fr,T),tf);
 return f&&K.predict(md,f,K.numeric(fr,tf,T,T,j.kind,md.blocks))})));
"""


@pytest.mark.parametrize("mid", ["BTC", "XAU", "NVDA"])
def test_same_chance(mid):
    """The page's chance of green, numeric inputs included, equals the trained model's sum at random moments."""
    import record
    m = next(x for x in MARKETS if x["id"] == mid)
    if not (HERE / "data" / f"{mid}_15m.csv").exists():
        pytest.skip("no data")
    end = int(np.datetime64("2026-12-15T10:15", "ms").astype(np.int64))
    _, (ts, o, h, l, c), days, tfs, _, stop = load(m, end)[0]       # the 15m source, as the live log uses
    keep = ts > end - 100 * S.DAY
    day, _, ok = S.sessions(ts, m["session"])
    keep &= ok & np.isin(day, days)
    b = [x[keep] for x in (ts, o, h, l, c)]
    frames = S.build(*b, m["session"], tfs, days, stop)
    rng = np.random.default_rng(11)
    rows, want, md = [], [], {}
    for tf in ("15m", "1h"):
        cols, pat, good = S.features(frames, tf)
        num = S.numeric(frames, tf, m["session"], S.BLOCKS[tf])
        md[tf] = dict(b0=.1, coef=[rng.normal(0, .2, n).tolist() for _, n in cols], pat=rng.normal(0, .2, pat.shape[1]).tolist(),
                      num=rng.normal(0, .2, num.shape[1]).tolist(), blocks=list(S.BLOCKS[tf]))
        f = frames[tf]
        can = [i for i in np.flatnonzero(good[:-1] & np.isfinite(num).all(1)[:-1])
               if all(frames[u]["of"][f["first"][i + 1]] - 1 >= S.LOOK for u in tfs)]
        assert len(can) >= 250
        for i in sorted(rng.choice(can, 250, replace=False)):
            rows.append([tf, int(f["t"][i + 1])])
            want.append(record.predict(md[tf], cols, pat, num[i], i))
    data = json.dumps(dict(bars=np.column_stack(b).tolist(), kind=m["session"], md=md, rows=rows))
    r = subprocess.run(["node", "-e", CHANCE], input=data, capture_output=True, text=True, cwd=HERE, check=True)
    got = np.array(json.loads(r.stdout), float)
    assert np.abs(got - np.array(want)).max() < 1e-9


WINDOW = """
const K=require('./web/core.js'),j=JSON.parse(require('fs').readFileSync(0));
const [h,q0]=j.bars,q=[...q0].sort((a,b)=>a[0]-b[0]);while(q.length&&q[0][0]%K.TF['1h'])q.shift();   // as evaluate() in app.js
const all=h.filter(b=>b[0]<q[0][0]).concat(q),fr=Object.fromEntries(K.TFS.map(t=>[t,K.candles(t=='15m'?q:all,j.kind,t)]));
console.log(JSON.stringify(['15m','1h'].map(tf=>{const a=fr[tf],md=j.md[tf];let i=a.length-1;while(a[i].end>j.T)i--;
 const open=K.nextOpen(a[i].end,j.kind),f=K.features(K.state(fr,a[i].end),tf),x=K.numeric(fr,tf,a[i].end,open,j.kind,md.blocks);
 return [open,x.every(Number.isFinite)?K.predict(md,f,x):null]})));
"""


@pytest.mark.parametrize("stop", ["2026-11-27T15:00", "2026-11-30T15:00"])
def test_the_page_window_after_a_holiday(stop):
    """On the first session days after Thanksgiving the bars shipped to the page (bars.js) still hold
    enough 15m candles for every numeric input, so the page shows the chance the log writes down."""
    import analyze as A
    import record
    from test_record import result
    m = next(x for x in MARKETS if x["id"] == "NVDA")
    if not (HERE / "data" / "NVDA_15m.csv").exists():
        pytest.skip("no data")
    T = int(np.datetime64(stop, "ms").astype(np.int64))
    x = dict(m=m, srcs=load(m, T))
    res = result()
    md, closed = res["model"]["rest"], record.holidays()["us"]
    fr = record.frames(x["srcs"][0][1], "us", closed, x["srcs"][0][5])
    mine = [r for r in record.predictions(m, fr, md, res["win"]["NVDA"]["all"], closed) if r[0] in ("15m", "1h")]
    shipped = A.recent([x], T)["NVDA"]
    q = np.array(shipped[1])[:, 0].astype(np.int64)
    day, _, ok = S.sessions(q, "us")
    assert (ok & ~np.isin(day, closed)).sum() >= S.history(S.BLOCKS["15m"])
    data = json.dumps(dict(bars=shipped, kind="us", md=md, T=T))
    r = subprocess.run(["node", "-e", WINDOW], input=data, capture_output=True, text=True, cwd=HERE, check=True)
    for (tf, o, *_, p, _), (open_, q) in zip(mine, json.loads(r.stdout)):
        assert o == open_ and p is not None, (tf, o, open_, p)
        assert q is not None and q == pytest.approx(p, abs=1e-9), (tf, p, q)
