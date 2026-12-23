"""What is left after costs: buy a sudden fall, or sell a sudden rise short.   python costs.py -1 | 1   (needs fills.py's files)"""
import json, pickle, sys
import numpy as np, pandas as pd
from lib import *
from analyze import read, boot, FLASH
FEE = .0005; HOLD = (5, 15, 30, 60); SIZES = (1000, 10000); BANDS = ((3, 5), (5, 8), (8, 1000))
FUND = pickle.load(open(DATA / "pass1.pkl", "rb"))["FUND"]              # our own file, written by build.py


def funding(sym, a, b):
    """sum of the funding rates that fall due after minute a, up to and including minute b (a long pays it, a short gets it)"""
    ft, fr, _ = FUND.get(SYM[sym], (np.array([]),) * 3)
    return float(fr[np.searchsorted(ft, a, "right"):np.searchsorted(ft, b, "right")].sum()) if len(ft) else 0.0


def trades(kind):
    """one row per event and holding time; side 1 = bought, -1 = sold short; all numbers are shares of the amount put in"""
    m = read("main", ["t", "sym", "kind", "move", "entry", "full", "tv24", *(f"ret{H}" for H in HOLD)], flash=True)
    q = np.sort(m.t[m.kind == kind].to_numpy()); m["with"] = np.searchsorted(q, m.t, "right") - np.searchsorted(q, m.t - 15, "right") - 1      # other coins that started the same way in the last 15 minutes
    f = pd.read_parquet(DATA / f"fills_{'dn' if kind < 0 else 'up'}.parquet"); side = -kind; e = f[f.H == 0].set_index("ev"); out = []
    for H in HOLD:
        x = f[f.H == H].set_index("ev"); j = m.loc[e.index].join(e.add_prefix("in_")).join(x.add_prefix("out_"), how="inner"); r = pd.DataFrame({"ev": j.index, "H": H, "t": j.t, "sym": j.sym, "size": j.move.abs(), "with": j["with"], "tv24": j.tv24}).set_index("ev")
        r["paper"] = side * j[f"ret{H}"]; r["fund"] = [-side * funding(s, t + 1, t + 1 + H) for s, t in zip(j.sym, j.t)]
        for s in SIZES:
            g = side * (j[f"out_px{s}"] / j[f"in_px{s}"] - 1); r[f"gross{s}"] = g; r[f"slip{s}"] = r.paper - g
            r[f"net{s}"] = g - FEE * (1 + j[f"out_px{s}"] / j[f"in_px{s}"]) + r.fund; r[f"wait{s}"] = j[f"in_sec{s}"]
        r["read"] = True; q = m[(m.kind == kind) & m.full & (m.entry > 0) & (m.move.abs() < .05) & ~m.index.isin(r.index)]            # 3-5% starts whose trades were not read: average slippage of the ones that were, same period
        y = pd.DataFrame({"H": H, "t": q.t, "sym": q.sym, "size": q.move.abs(), "with": q["with"], "tv24": q.tv24, "paper": side * q[f"ret{H}"], "read": False}); y["fund"] = [-side * funding(s, t + 1, t + 1 + H) for s, t in zip(q.sym, q.t)]
        for s in SIZES:
            ok = (r["size"] < .05) & (r.t // DAY != FLASH); a, b = (float(r[f"slip{s}"][ok & z].mean()) for z in (r.t < SPLIT, r.t >= SPLIT)); y[f"slip{s}"] = np.where(y.t < SPLIT, a, b); y[f"gross{s}"] = y.paper - y[f"slip{s}"]
            y[f"net{s}"] = y[f"gross{s}"] - FEE * (2 + side * y[f"gross{s}"]) + y.fund; y[f"wait{s}"] = np.nan
        y.index.name = "ev"; out += [r.reset_index(), y.reset_index()]
    return pd.concat(out, ignore_index=True)


def cell(x, s):
    x = x.dropna(subset=[f"net{s}"]); n = x[f"net{s}"]; d = x.t // DAY; o = {"n": int(len(x)), "n_read": int(x["read"].sum()), "days": int(d.nunique())}
    if len(x) < 20: return o
    by = n.groupby(d).sum().sort_values(ascending=False); rest = n[~d.isin(by.index[:3])]
    return {**o, "paper": float(x.paper.mean()), "slip": float(x[f"slip{s}"].mean()), "slip_med": float(x[f"slip{s}"].median()), "fund": float(x.fund.mean()), "net": float(n.mean()), "ci": list(map(float, boot(n, d, B=2000))), "med": float(n.median()), "win": float((n > 0).mean()), "avg_win": float(n[n > 0].mean()), "avg_loss": float(n[n <= 0].mean()),
            "p10": float(n.quantile(.1)), "p90": float(n.quantile(.9)), "worst": float(n.min()), "no3": float(rest.mean()), "day_mean": float(n.groupby(d).mean().mean()), "wait": float(x[f"wait{s}"].median()), "wait90": float(x[f"wait{s}"].quantile(.9))}


if __name__ == "__main__":
    R = {"fee": FEE, "cells": [], "flash": [], "crowd": [], "quarter": []}
    for kind in (int(sys.argv[1]),):
        a = trades(kind); fl = a[a.t // DAY == FLASH]; a = a[a.t // DAY != FLASH]; a.to_parquet(DATA / f"net_{'dn' if kind < 0 else 'up'}.parquet")
        for lo, hi in BANDS:
            b = a[(a["size"] >= lo / 100) & (a["size"] < hi / 100)]
            for p, z in (("disc", b[b.t < SPLIT]), ("sealed", b[b.t >= SPLIT])):
                for H in HOLD:
                    for s in SIZES: R["cells"].append({"kind": kind, "from": lo, "to": hi, "period": p, "H": H, "usd": s, **cell(z[z.H == H], s)})
                h = z[z.H == 60]
                for w, y in (("alone", h[h["with"] == 0]), ("1-19", h[(h["with"] > 0) & (h["with"] < 20)]), ("20+", h[h["with"] >= 20])): R["crowd"].append({"kind": kind, "from": lo, "to": hi, "period": p, "with": w, **cell(y, 1000)})
            h = b[b.H == 60]; k = pd.PeriodIndex(pd.to_datetime(T0 + 8 * 3600000 + h.t * 60000, unit="ms"), freq="Q").astype(str)
            for n, y in h.groupby(np.asarray(k)): R["quarter"].append({"kind": kind, "from": lo, "to": hi, "q": n, **cell(y, 1000)})
            q = fl[(fl["size"] >= lo / 100) & (fl["size"] < hi / 100) & (fl.H == 60)].dropna(subset=["net1000"]); R["flash"].append({"kind": kind, "from": lo, "to": hi, "n": int(len(q)), "net": float(q.net1000.mean()) if len(q) else None, "paper": float(q.paper.mean()) if len(q) else None})
    json.dump(R, open(DATA / f"costs_{'dn' if kind < 0 else 'up'}.json", "w"), indent=1); pc = lambda x: f"{100*x:+.2f}"
    print("kind size    period   H  usd     n days | paper  slip(med)      fund   net [95%]            med    win   p10    p90    worst  no3   daymean wait/90")
    for c in R["cells"] + R["crowd"]:
        if "net" in c: print(f"{c['kind']:>3} {c['from']}-{c['to']:<5}{c['period']:<7}{c.get('H', c.get('with')):>5}{c.get('usd', 1000):>6}{c['n']:>6}{c['days']:>5} | {pc(c['paper'])} {pc(c['slip'])} ({pc(c['slip_med'])}) {pc(c['fund'])} {pc(c['net'])} [{pc(c['ci'][0])},{pc(c['ci'][1])}] {pc(c['med'])} {c['win']:.3f} {pc(c['p10'])} {pc(c['p90'])} {pc(c['worst'])} {pc(c['no3'])} {pc(c['day_mean'])} {c['wait']:.0f}/{c['wait90']:.0f}")
        else: print({k: v for k, v in c.items()})
    for c in R["quarter"]: print("quarter", c["kind"], c["from"], c["q"], c["n"], *( (pc(c["paper"]), pc(c["net"]), pc(c["ci"][0]), pc(c["ci"][1]), round(c["win"], 3)) if "net" in c else ()))
    print(R["flash"])
