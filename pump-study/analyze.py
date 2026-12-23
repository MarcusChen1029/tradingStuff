"""Tables for the report.  python analyze.py disc | sealed | all     (needs build.py's files)"""
import json, sys
import numpy as np, pandas as pd
from lib import *
rng = np.random.default_rng(7)
PER = {"disc": lambda t: t < SPLIT, "sealed": lambda t: t >= SPLIT, "all": lambda t: t >= 0}
LIQ = [(1e6, 5e6, "1-5M"), (5e6, 2e7, "5-20M"), (2e7, 1e8, "20-100M"), (1e8, 1e13, ">100M")]


FLASH = 292                                          # 2025-10-11: the whole market fell and bounced within minutes; one day out of 730 would carry every average


def read(name, columns=None, flash=False):
    f = pd.read_parquet(DATA / f"{name}.parquet", columns=columns)
    return f if flash else f[f.t // DAY != FLASH]


def boot(x, day, fn=np.nanmean, B=400):
    """95% error bar of a mean, resampling whole UTC+8 days"""
    x = np.asarray(x, "f8"); ok = ~np.isnan(x); x, day = x[ok], np.asarray(day)[ok]
    if len(x) < 10: return (np.nan, np.nan)
    u, inv = np.unique(day, return_inverse=True); s, n = np.bincount(inv, x), np.bincount(inv)
    k = rng.integers(0, len(u), (B, len(u))); m = s[k].sum(1) / n[k].sum(1)
    return tuple(np.percentile(m, [2.5, 97.5]).round(5))


def auc(a, b):
    a, b = np.asarray(a, "f8"), np.asarray(b, "f8"); a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    if len(a) < 20 or len(b) < 20: return np.nan
    r = pd.Series(np.concatenate([a, b])).rank().to_numpy()[:len(a)].sum()
    return (r - len(a) * (len(a) + 1) / 2) / (len(a) * len(b))


def after(f):
    """what follows, for one group of events with a full 24 h after them"""
    f = f[f.full & (f.entry > 0)]; d = f.t // DAY; out = {"n": int(len(f)), "coins": int(f.sym.nunique()), "days": int(d.nunique())}
    if len(f) < 30: return out
    for H in HOR:
        r = f[f"ret{H}"]; out[f"up{H}"] = [round(float(np.nanmean(up(r))), 4), *map(float, boot(up(r), d))]
        out[f"ret{H}"] = {"mean": round(float(r.mean()), 5), "ci": list(map(float, boot(r, d))), "q": [round(float(z), 4) for z in r.quantile([.1, .25, .5, .75, .9])]}
    for a, b in TOUCH:
        x = f[f"touch{a}_{b}"]; z = x[x != 0]
        out[f"touch{a}_{b}"] = {"win": round(float((x == 1).mean()), 4), "lose": round(float((x == -1).mean()), 4), "none": round(float((x == 0).mean()), 4),
                                "p": round(float((z == 1).mean()), 4), "ci": list(map(float, boot((z == 1).astype(float), d[z.index]))), "fair": round(b / (a + b), 4),
                                "both": round(float(f[f"both{a}_{b}"].mean()), 4), "med_min": float(f.loc[x != 0, f"tt{a}_{b}"].median())}
    for H in (15, 60, 1440):
        if f"mk{H}" in f and f[f"mk{H}"].notna().any(): out[f"mk{H}"] = [round(float(f[f"mk{H}"].mean()), 4), *map(float, boot(f[f"mk{H}"], d))]; out[f"gap{H}"] = [round(float(np.nanmean(up(f[f"ret{H}"]) - f[f"mk{H}"])), 4), *map(float, boot(up(f[f"ret{H}"]) - f[f"mk{H}"], d))]
    out["mfe"] = [round(float(z), 4) for z in f.mfe.quantile([.1, .25, .5, .75, .9])]; out["mae"] = [round(float(z), 4) for z in f.mae.quantile([.1, .25, .5, .75, .9])]
    for g in (3, 5, 10, 20, 30, 50): out[f"more{g}"] = round(float((f.mfe >= g / 100).mean()), 4)
    for g in (3, 5, 10, 20): out[f"less{g}"] = round(float((f.mae <= -g / 100).mean()), 4)
    out["t_peak"] = [float(z) for z in f.t_peak.quantile([.1, .25, .5, .75, .9])]; out["peak_first15"] = round(float((f.t_peak <= 15).mean()), 4)
    out["dip_before_peak"] = round(float(f.mae_before_peak.median()), 4)
    return out


def board(f):
    f = f[(f.best_rank < 9999)]; d = f.t // DAY; new = f[f.rank0 > 10]; e = f[f.end_rank < 9999]; y = f[f.day_rank < 9999]
    out = {"n": int(len(f)), "already10": round(float((f.rank0 <= 10).mean()), 4), "n_new": int(len(new))}
    for k in (3, 5, 10, 20):
        out[f"new_reach{k}"] = [round(float((new.best_rank <= k).mean()), 4), *map(float, boot((new.best_rank <= k).astype(float), new.t // DAY))]
        out[f"all_reach{k}"] = round(float((f.best_rank <= k).mean()), 4); out[f"day_end{k}"] = round(float((y.day_rank <= k).mean()), 4); out[f"after24_{k}"] = round(float((e.end_rank <= k).mean()), 4)
        n2 = new[new.day_rank < 9999]; out[f"new_day_end{k}"] = [round(float((n2.day_rank <= k).mean()), 4), *map(float, boot((n2.day_rank <= k).astype(float), n2.t // DAY))]
    return out


def liq(f): return pd.cut(f.tv24, [a for a, _, _ in LIQ] + [1e13], labels=[n for _, _, n in LIQ], right=False)


STATES = BEFORE + ["btc1h", "btc24h", "breadth1h", "others1h", "fund8h", "tv24", "age_d"]
def separates(m):
    """only starts and ordinary minutes with no 3% move of either sign in the 4 h before: a start right after a crash is not a state 'before'"""
    m = m[m.fresh.astype(bool)]
    p, q, k = m[m.kind == 1], m[m.kind == -1], m[m.kind == 2]; out = {}
    for s in STATES:
        o = {"pump": p[s], "crash": q[s], "usual": k[s]}
        out[s] = {"med": {n: float(np.nanmedian(x)) for n, x in o.items()}, "q25": {n: float(np.nanpercentile(x, 25)) for n, x in o.items()}, "q75": {n: float(np.nanpercentile(x, 75)) for n, x in o.items()},
                  "auc_pump": round(auc(p[s], k[s]), 3), "auc_crash": round(auc(q[s], k[s]), 3), "auc_dir": round(auc(p[s], q[s]), 3)}
    return out


if __name__ == "__main__":
    who = sys.argv[1]; G_, M_ = read("grid"), read("main")
    G_, M_ = G_[PER[who](G_.t)], M_[PER[who](M_.t)]; days = G_.t.max() // DAY - G_.t.min() // DAY + 1
    R = {"period": who, "days": int(days), "grid": {}, "liq": {}, "board": {}}
    for (W, X, s), f in G_.groupby(["W", "X", "kind"]): R["grid"][f"{W}m_{X}_{'up' if s > 0 else 'dn'}"] = {**after(f), "per_day": round(len(f) / days, 2)}; R["board"][f"{W}m_{X}_{'up' if s > 0 else 'dn'}"] = board(f)
    P = M_[M_.kind == 1]
    for (n, f), k in [((n, f), k) for k, z in ((1, P), (-1, M_[M_.kind == -1]), (2, M_[M_.kind == 2])) for n, f in z.groupby(liq(z), observed=True)]: R["liq"][f"{k}_{n}"] = {"after": after(f), "board": board(f)}
    R["usual"] = after(M_[M_.kind == 2]); R["usual_board"] = board(M_[M_.kind == 2]); R["before"] = separates(M_); R["n_fresh"] = {str(k): int(v) for k, v in M_[M_.fresh.astype(bool)].kind.value_counts().items()}
    R["same_time"] = {n: after(M_[M_.kind == k]) for n, k in (("pump", 1), ("crash", -1))}; R["same_time_fresh"] = {n: after(M_[(M_.kind == k) & M_.fresh.astype(bool)]) for n, k in (("pump", 1), ("crash", -1), ("usual", 2))}
    R["by_size"] = [{"kind": k, "from": a, "to": b, **{x: v for x, v in after(M_[(M_.kind == k) & (M_.move.abs() >= a / 100) & (M_.move.abs() < b / 100)]).items() if x in ("n", "up15", "up60", "up1440", "gap15", "gap60", "gap1440")}} for k in (1, -1) for a, b in ((3, 5), (5, 8), (8, 1000))]
    for r in R["by_size"]: print("size", r)
    for a in ("same_time", "same_time_fresh"): print(a, {n: {k: x[k] for k in ("n", "up15", "mk15", "gap15", "up60", "mk60", "gap60", "up1440", "mk1440", "gap1440") if k in x} for n, x in R[a].items()})
    R["hour"] = {int(h): int(n) for h, n in P.hour.value_counts().sort_index().items()}; R["hour_usual"] = {int(h): int(n) for h, n in M_[M_.kind == 2].hour.value_counts().sort_index().items()}
    R["done"] = [round(float(z), 3) for z in P[P.full].done.quantile([.1, .25, .5, .75, .9])]
    json.dump(R, open(DATA / f"tables_{who}.json", "w"), indent=1)
    g = R["grid"]; print(f"{who}: {days} days"); print("def        n/day      n  up15  up60 up240 up1440 | mean60 mean1440 med1440 | 3/3  5/5 10/10 10/5(.333) 5/3(.375) | mfe50 mae50 peak50min | new>10→top10 dayend10")
    for k, r in g.items():
        if "up60" not in r: continue
        b = R["board"][k]
        print(f"{k:<10}{r['per_day']:>6}{r['n']:>7} " + " ".join(f"{r[f'up{H}'][0]:.3f}" for H in (15, 60, 240, 1440)), "|", " ".join(f"{100*r[f'ret{H}']['mean']:+.2f}" for H in (60, 1440)), f"{100*r['ret1440']['q'][2]:+.2f} |",
              " ".join(f"{r[f'touch{a}_{c}']['p']:.3f}" for a, c in TOUCH), f"| {r['mfe'][2]:.3f} {r['mae'][2]:.3f} {r['t_peak'][2]:.0f} | {b['new_reach10'][0]:.3f} {b['new_day_end10'][0]:.3f}")
    q = R["usual"]; print("usual     ", q["n"], "mean60/1440", q["ret60"]["mean"], q["ret1440"]["mean"], q["ret1440"]["ci"], "med", q["ret1440"]["q"][2], " ".join(f"{q[f'up{H}'][0]:.3f}" for H in (15, 60, 240, 1440)), " ".join(f"{q[f'touch{a}_{c}']['p']:.3f}" for a, c in TOUCH), q["mfe"][2], q["mae"][2], "board", R["usual_board"]["new_reach10"])
    print("\nstate           pump    crash    usual |  AUC pump  crash  pump-vs-crash")
    for s, r in sorted(R["before"].items(), key=lambda z: -abs(z[1]["auc_pump"] - .5)): print(f"{s:<13}" + " ".join(f"{r['med'][n]:>9.4g}" for n in ("pump", "crash", "usual")), f"| {r['auc_pump']:.3f} {r['auc_crash']:.3f} {r['auc_dir']:.3f}")
