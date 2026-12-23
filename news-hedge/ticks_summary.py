"""Tables from data/ticks.csv: pair x way x stop size x kind of news x N x way of filling. Writes data/ticks_summary.json, prints the main table."""
import csv
import json
from pathlib import Path

import numpy as np

import sim
import ticks

DATA = Path(__file__).resolve().parent / "data"
GROUPS = ["ALL", "NFP", "CPI", "FOMC", "PPI", "GDP/PCE", "Retail", "ISM", "JOLTS", "ADP", "Minutes", "Other data"]
TEXT = {"pair", "day", "kinds", "mode", "a_exit", "b_exit"}


def load():
    with open(DATA / "ticks.csv", newline="") as f:
        rows = list(csv.reader(f))
    return {name: np.array(col, dtype=str if name in TEXT else float) for name, col in zip(rows[0], zip(*rows[1:]))}


def cell(d, i, way):
    out = {"n": len(i)}
    if len(i) < 5:
        return out
    r, how = d[way][i], d[f"{way}_exit"][i]
    m, se = sim.clustered(r, d["day"][i])
    traded, half = how != "none", len(i) // 2
    run = np.r_[0, r.cumsum()]
    out |= {"mean": round(float(m), 3), "se": round(float(se), 3), "halves": [round(float(r[:half].mean()), 3), round(float(r[half:].mean()), 3)],
            "win": round(100 * float(np.mean(["target" in h for h in how[traded]])), 1) if traded.any() else None,
            "worst_drop": round(float((np.maximum.accumulate(run) - run).max()), 1)}
    return out


def passes(c):
    return c["n"] >= 5 and c["mean"] > 1.96 * c["se"] and min(c["halves"]) > 0


def main():
    d = load()
    names, back = np.unique(d["kinds"], return_inverse=True)
    masks = {g: np.array([g == "ALL" or g in k.split("+") for k in names])[back] for g in GROUPS}
    res = {}
    for pair in ticks.POINT:
        for k in ticks.SIZES:
            for n in sim.NS:
                for mode in ticks.MODES:
                    base = (d["pair"] == pair) & (d["k"] == k) & (d["n"] == n) & (d["mode"] == mode)
                    for g in GROUPS:
                        i = np.flatnonzero(base & masks[g])
                        i = i[np.argsort(d["ts"][i])]
                        for way in "ab":
                            res[f"{pair}|{way}|{k:g}|{g}|{n}|{mode}"] = cell(d, i, way)
    (DATA / "ticks_summary.json").write_text(json.dumps(res))
    for way, name in (("a", "A hedge"), ("b", "B stop orders")):
        for pair in ticks.POINT:
            print(f"\n{name}, {pair}, stop = 1 ATR")
            for n in sim.NS:
                c = {m: res[f"{pair}|{way}|1|ALL|{n}|{m}"] for m in ticks.MODES}
                x = c["real"]
                print(f"  {n:2}RR n={x['n']} win {x['win']}% (needs {100 * (2 if way == 'a' else 1) / (n + 1):.0f}%) | "
                      + " | ".join(f"{m} {v['mean']:+.3f}±{v['se']:.3f}" for m, v in c.items()) + f" | halves {x['halves']} worst drop {x['worst_drop']}R" + ("  PASS" if passes(x) else ""))
    one = (d["k"] == 1) & (d["n"] == 3) & (d["mode"] == "real")
    for pair in ticks.POINT:
        i = one & (d["pair"] == pair)
        s, a, w = d["s"][i], d["spread_in"][i], d["spread_max"][i]
        print(f"\n{pair}: median stop {np.median(s):.5f} ({100 * np.median(s / d['price'][i]):.3f}% of the price); spread a minute before {100 * np.median(a / s):.0f}% of the stop, "
              f"widest in the news minute {100 * np.nanmedian(w / s):.0f}% (one in ten above {100 * np.nanpercentile(w / s, 90):.0f}%)")
    real = {key: c for key, c in res.items() if key.endswith("|real") and c["n"] >= 5}
    good = [(key, c) for key, c in real.items() if passes(c)]
    print(f"\n{len(good)} of {len(real)} cells pass with real fills")
    for key, c in sorted(good, key=lambda z: -z[1]["mean"] / z[1]["se"])[:25]:
        print("  ", key, c)


if __name__ == "__main__":
    main()
