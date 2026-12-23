"""Gold again with 24 hours instead of 4 to reach the target (only gold has every minute stored). Stop = 1 ATR."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import fetch_prices
import sim

DATA = Path(__file__).parent / "data"
z = np.load(DATA / "XAU.npz")
ts, x = z["ts"], z["x"]
kinds = {e["ts"]: set(e["kinds"]) for e in json.loads((DATA / "events.json").read_text(encoding="utf-8"))}
news = [t for t in fetch_prices.news("XAU") if kinds[t] - {"Claims", "Speech"}]
fast, slow = json.loads((DATA / "slip.json").read_text())["XAU"]
for name, times in (("news", news), ("no news", fetch_prices.controls(fetch_prices.news("XAU"), fetch_prices.INST["XAU"][1]))):
    got = [(t, sim.window(ts, x, t, 1440), sim.atr15(ts, x, t - sim.MIN)) for t in times]
    got = [g for g in got if g[1] is not None and g[2]]
    day = np.array([datetime.fromtimestamp(t / 1000, ZoneInfo("America/New_York")).date().isoformat() for t, _, _ in got])
    unit = np.array([w[0, 0] / a for _, w, a in got])
    print(name, len(got), "times; median stop $%.1f = %.3f%% of the price; one leg's round trip of 0.04%% = %.2f R" % (
        np.median([a for _, _, a in got]), 100 / np.median(unit), .0004 * np.median(unit)))
    for n in sim.NS:
        a = [sim.hedge(w, s, n) for _, w, s in got]
        b = [sim.breakout(w, s, n) for _, w, s in got]
        f = np.array([sim.stop_fills(w, s, n) for _, w, s in got])
        ra, rb = np.array([r for r, _ in a]), np.array([r for r, _ in b])
        lb = np.array([h != ("none",) for _, h in b])
        ca, cb = unit * (.0003 + (fast * f[:, 0] + slow * f[:, 1]) / 100), unit * (.00015 * lb + (fast * f[:, 2] + slow * f[:, 3]) / 100)
        out = f"  {n:2}RR target hit {100 * np.mean(['target' in h for _, h in a]):.0f}% (break-even {200 / (n + 1):.0f}%)"
        for tag, r, c, legs in (("A", ra, ca, 2), ("B", rb, cb, lb)):
            out += f" | {tag} gross %+.2f±%.2f, 0.04%% %+.2f, measured %+.2f±%.2f" % (*sim.clustered(r, day), (r - .0004 * unit * legs).mean(), *sim.clustered(r - c, day))
        print(out)
