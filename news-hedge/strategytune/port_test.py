"""Does news.ts do the same as ticks.py and candle_exit.py? Both get Dukascopy's EURUSD quotes at every CPI and jobs report on disk.

python port_test.py <folder of news-hedge with data/>     also writes news.ts from news.template.ts and events.json
"""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, sys.argv[1])
import candle_exit
import sim
import ticks

DELAYS = (0, 250, 500, 1000, 2000)
RUN = """
import Script from './news.ts';
import fs from 'fs';
const jobs = JSON.parse(fs.readFileSync(0, 'utf8')), out = {};
for (const j of jobs) {
  const s = new Script(), got = {}, ctx = { inputs: { trade: false }, account: {}, orders: {}, stats: { custom: { set: (k, v) => { got[k] = v; } } },
    bars: { count: j.bars.length, time: (i) => j.bars[i][0], high: (i) => j.bars[i][1], low: (i) => j.bars[i][2], close: (i) => j.bars[i][3] } };
  s.onInit(ctx);
  for (const [t, b, a] of [...j.q, [j.T + 70000, 1, 1]]) { ctx.time = t; ctx.bid = b; ctx.ask = a; s.onUpdate(ctx); }
  s.onFinish(ctx);
  out[j.T] = got;
}
console.log(JSON.stringify(out));
"""


def main():
    ev = [e for e in json.loads((ticks.DATA / "events.json").read_text(encoding="utf-8")) if {"CPI", "NFP"} & set(e["kinds"])]
    day = lambda t: datetime.fromtimestamp(t / 1000, timezone.utc)
    (HERE / "news.ts").write_text((HERE / "news.template.ts").read_text(encoding="utf-8").replace("@NEWS@", " ".join(day(e["ts"]).strftime("%Y%m%d") for e in ev)),
                                  encoding="utf-8", newline="\n")
    jobs, want = [], {}
    for e in ev:
        t = e["ts"]
        got = ticks.load("EURUSD", t)
        if isinstance(got, str):
            continue
        q, atr = got
        (_, side) = ticks.original("EURUSD", t) or ticks.copied("EURUSD", t)
        m = ticks.grid(*side["BID"], t - 255 * ticks.MIN, t).reshape(-1, 15, 4)      # 15-minute candles, newest first
        bars = [[t - 255 * ticks.MIN + i * 15 * ticks.MIN, x[:, 1].max(), x[:, 2].min(), x[-1, 3]] for i, x in enumerate(m)][::-1]
        use = q.t <= t + 65_000
        jobs.append({"T": t, "bars": bars, "q": np.c_[q.t, q.bid, q.ask][use].tolist()})
        s, r = 2 * atr, []
        for d in DELAYS:
            c = candle_exit.cut(q, t - 20_000, t + ticks.MIN + d)
            x, how = ticks.breakout(c, s, 3, d)
            r.append(x - (0.00005 * (c.bid[0] + c.ask[0]) / 2 / s if d and how != "none" else 0))
        want[str(t)] = r
    out = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", RUN], input=json.dumps(jobs), capture_output=True, text=True, cwd=HERE)
    if out.returncode:
        sys.exit(out.stderr)
    got = json.loads(out.stdout)
    a = np.array([want[t] for t in want])
    b = np.array([[float(x.rstrip("nstc")) for x in got[t]["e0"].split("|")[11:16]] for t in want])
    print(len(ev), "news times,", len(a), "with quotes; values compared", a.size, "| largest difference", np.abs(a - b).max().round(6))
    print("trades at 250 ms:", int((a[:, 1] != 0).sum()))
    for i, d in enumerate(DELAYS):
        print(f"{d} ms: mean R {b[:, i].mean():+.3f}, error {b[:, i].std(ddof=1) / len(b) ** .5:.3f}")


if __name__ == "__main__":
    main()
