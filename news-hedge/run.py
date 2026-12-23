"""Run both versions on every news time and every comparison time; one row per market x time x stop size x N.

python run.py            all markets that are downloaded -> data/results.csv, data/skipped.json
"""
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import fetch_prices
import sim

DATA = Path(__file__).parent / "data"
NY = ZoneInfo("America/New_York")
SIZES = (0.5, 1, 2)
FIELDS = ["market", "ts", "day", "control", "kinds", "k", "n", "price", "s", "a", "a_good", "a_exit", "b", "b_good", "b_exit", "first5", "a_news", "a_other", "b_news", "b_other"]


def market(mid):
    z = np.load(DATA / f"{mid}.npz")
    ts, x = z["ts"], z["x"]
    kinds = {e["ts"]: "+".join(e["kinds"]) for e in json.loads((DATA / "events.json").read_text(encoding="utf-8"))}
    ev = fetch_prices.news(mid)
    con = json.loads((DATA / f"{mid}_controls.json").read_text()) if (DATA / f"{mid}_controls.json").exists() \
        else fetch_prices.controls(ev, fetch_prices.INST[mid][1])
    rows, skipped = [], []
    for t, control in [(t, 0) for t in ev] + [(t, 1) for t in con]:
        w, a = sim.window(ts, x, t), sim.atr15(ts, x, t - sim.MIN)
        if w is None or not a:
            skipped.append((mid, t, control))
            continue
        p = w[0, 0]
        first5 = (w[1:6, 1].max() - w[1:6, 2].min()) / a          # range of the first five minutes, in ATRs
        for k in SIZES:
            for n in sim.NS:
                s = k * a
                r = [f(w, s, n, g) for f in (sim.hedge, sim.breakout) for g in (False, True)]
                rows.append([mid, t, datetime.fromtimestamp(t / 1000, NY).date().isoformat(), control, kinds.get(t, ""), k, n, p, round(s, 6),
                             round(r[0][0], 5), round(r[1][0], 5), "/".join(r[0][1]), round(r[2][0], 5), round(r[3][0], 5), r[2][1][0], round(first5, 3), *sim.stop_fills(w, s, n)])
    return rows, skipped


if __name__ == "__main__":
    mids = sys.argv[1:] or [m for m in ("XAU", "BTC", "QQQ") if (DATA / f"{m}.npz").exists()]
    with ProcessPoolExecutor(3) as pool:
        got = list(pool.map(market, mids))
    with open(DATA / "results.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for rows, _ in got:
            w.writerows(rows)
    skipped = [s for _, sk in got for s in sk]
    (DATA / "skipped.json").write_text(json.dumps(skipped))
    print({m: len(r) // (len(SIZES) * len(sim.NS)) for m, (r, _) in zip(mids, got)}, "times used;", len(skipped), "skipped")
