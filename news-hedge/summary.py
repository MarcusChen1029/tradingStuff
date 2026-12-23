"""Tables from data/results.csv: every market x way x stop size x kind of news x N. Writes data/summary.json, prints the main table."""
import csv
import json
from pathlib import Path

import numpy as np

import sim

DATA = Path(__file__).parent / "data"
COSTS = {"gross": 0.0, "0.015%": 0.00015, "0.04%": 0.0004, "0.10%": 0.001}     # one round trip, share of the price
GROUPS = ["ALL", "NFP", "CPI", "FOMC", "PPI", "GDP/PCE", "Retail", "ISM", "JOLTS", "ADP", "Minutes", "Other data", "Claims only", "control"]
TEXT = {"market", "day", "kinds", "a_exit", "b_exit"}


def load():
    with open(DATA / "results.csv", newline="") as f:
        rows = list(csv.reader(f))
    return {name: np.array(col, dtype=str if name in TEXT else float) for name, col in zip(rows[0], zip(*rows[1:]))}


def member(d, group):
    """Which rows belong to a kind of news. ALL = everything but claims-only and speech-only times."""
    if group == "control":
        return d["control"] == 1
    test = {"ALL": lambda k: bool(k - {"Claims", "Speech"}), "Claims only": lambda k: k == {"Claims"}}.get(group, lambda k: group in k)
    names, back = np.unique(d["kinds"], return_inverse=True)
    return (d["control"] == 0) & np.array([test(set(k.split("+"))) for k in names])[back]


def cell(d, i, way, slip):
    """One cell; i = its rows in time order."""
    out = {"n": len(i)}
    if len(i) < 5:
        return out
    r, exits, day = d[way][i], d[f"{way}_exit"][i], d["day"][i]
    legs = np.full(len(i), 2.0) if way == "a" else (exits != "none").astype(float)
    unit = d["price"][i] / d["s"][i]                                          # what a cost of 100% of the price is in R
    traded = exits != "none"
    out["win"] = round(100 * float(np.char.find(exits[traded], "target").clip(-1, 0).astype(int).__add__(1).mean()), 1) if traded.any() else None
    out["lost"] = round(100 * float((exits[traded] == ("stop/stop" if way == "a" else "stop")).mean()), 1) if traded.any() else None
    for name, c in COSTS.items():
        for tag, v in (("", r), (" best case", d[f"{way}_good"][i])):
            out[name + tag] = [round(float(z), 3) for z in sim.clustered(v - c * unit * legs, day)]
    fast, slow = slip                                                         # 0.015% a round trip plus the measured slip of every stop order
    m = r - unit * (.00015 * legs + fast / 100 * d[f"{way}_news"][i] + slow / 100 * d[f"{way}_other"][i])
    out["measured"] = [round(float(z), 3) for z in sim.clustered(m, day)]
    out["break_even_cost_pct"] = round(float(100 * r.mean() / (unit * legs).mean()), 4) if legs.any() else None
    net, half = r - .0004 * unit * legs, len(i) // 2
    out["halves"] = [round(float(net[:half].mean()), 3), round(float(net[half:].mean()), 3)]
    run = np.r_[0, net.cumsum()]
    out["worst_drop"] = round(float((np.maximum.accumulate(run) - run).max()), 1)
    return out


def main():
    d = load()
    slips = json.loads((DATA / "slip.json").read_text())
    masks = {g: member(d, g) for g in GROUPS}
    res = {}
    for m in slips:
        for k in (0.5, 1, 2):
            for n in sim.NS:
                base = (d["market"] == m) & (d["k"] == k) & (d["n"] == n)
                for g in GROUPS:
                    i = np.flatnonzero(base & masks[g])
                    i = i[np.argsort(d["ts"][i])]
                    for way in "ab":
                        res[f"{m}|{way}|{k:g}|{g}|{n}"] = cell(d, i, way, slips[m])
    (DATA / "summary.json").write_text(json.dumps(res))
    for way, name in (("a", "A hedge"), ("b", "B stop orders")):
        for m in slips:
            print(f"\n{name}, {m}, stop = 1 ATR")
            for n in sim.NS:
                c, k = (res[f"{m}|{way}|1|{g}|{n}"] for g in ("ALL", "control"))
                print(f"  {n:2}RR n={c['n']} win {c['win']}% all lost {c['lost']}% | gross {c['gross'][0]:+.3f}±{c['gross'][1]:.3f} (best case {c['gross best case'][0]:+.3f}) "
                      f"| .015% {c['0.015%'][0]:+.3f} | .04% {c['0.04%'][0]:+.3f}±{c['0.04%'][1]:.3f} halves {c['halves']} | .10% {c['0.10%'][0]:+.3f} "
                      f"| measured {c['measured'][0]:+.3f}±{c['measured'][1]:.3f} | no news: gross {k['gross'][0]:+.3f} .04% {k['0.04%'][0]:+.3f}")
    ok = [(key, c["n"], c["0.04%"], c["halves"], c["measured"]) for key, c in res.items()
          if c["n"] >= 5 and "control" not in key and c["0.04%"][0] > 1.96 * c["0.04%"][1] and min(c["halves"]) > 0]
    print(f"\ncells that pass the rule (0.04%, error bar above 0, both halves above 0): {len(ok)} of {sum(c['n'] >= 5 for key, c in res.items() if 'control' not in key)}")
    for o in ok:
        print("  ", o)


if __name__ == "__main__":
    main()
