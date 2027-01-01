"""Round 4 (SPEC.md): scores the StrategyTune runs in runs.json. python score.py <folder of news-hedge with data/>"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DELAYS = (0, 250, 500, 1000, 2000)
COLS = ["day", "price", "s", "ticks", "gap", "sp20", "sp0", "wide", "side", "slip", "when", *(f"d{d}" for d in DELAYS), "engine"]


def load():
    rows = []
    for r in json.loads((HERE / "runs.json").read_text(encoding="utf-8")):
        for x in r["news"]:
            f = x.split("|")
            if len(f) < len(COLS):
                print("skipped:", r["pair"], r["broker"], x)
                continue
            z = dict(zip(COLS, f), pair=r["pair"], broker=r["broker"])
            z["exit"] = z["d250"][-1]
            for c in COLS[1:]:
                z[c] = float(z[c].rstrip("nstc"))
            rows.append(z)
    return pd.DataFrame(rows).sort_values(["pair", "broker", "day"])


def line(r):
    r, h = np.asarray(r, float), len(r) // 2
    m, e = r.mean(), r.std(ddof=1) / len(r) ** .5
    a, b = r[:h].mean(), r[h:].mean()
    return f"n {len(r):3d} mean {m:+.3f} error {e:.3f} t {m / e:+.1f} halves {a:+.3f} {b:+.3f} {'PASS' if m > 1.96 * e and a > 0 and b > 0 else 'fail'}"


def main():
    d = load()
    groups = d.groupby(["pair", "broker"])
    print("\n== main: 250 ms and fee, R per news")
    for k, g in groups:
        t = g[g.side != 0]
        print(*k, line(g.d250), f"| trades {len(t)}, won {(t.d250 > 0).mean():.0%}, per trade {t.d250.mean():+.2f}, worst {t.d250.min():.1f}, exits", t.exit.value_counts().to_dict())
    print("\n== other delays (0 = no fee) and the platform's own engine")
    for k, g in groups:
        print(*k, " ".join(f"{d_}ms {g[f'd{d_}'].mean():+.3f}({g[f'd{d_}'].std(ddof=1) / len(g) ** .5:.2f})" for d_ in DELAYS), f"engine {g.engine.mean():+.3f}")
        x = g[(g.side != 0) & (g.d0 != 0)]
        q = x[x.engine == 0]
        print("     engine has no trade where the quotes give one:", len(q), f"mean {q.d0.mean():+.2f}" if len(q) else "", "| same within 0.15 R on", int((x[x.engine != 0].eval("abs(engine - d0) < .15")).sum()), "of", int((x.engine != 0).sum()))
    print("\n== by year, 250 ms\n", d.assign(y=d.day.str[:4]).pivot_table(index=["pair", "broker"], columns="y", values="d250").round(2).to_string())
    print("\n== by year, trades\n", d[d.side != 0].assign(y=d.day.str[:4]).pivot_table(index=["pair", "broker"], columns="y", values="d250", aggfunc="count").to_string())
    print("\n== spread, share of the stop: median 20 s before, at the news, widest of the minute; share of news where the widest is over 1 stop")
    print(groups.agg(before=("sp20", "median"), at=("sp0", "median"), widest=("wide", "median"), over=("wide", lambda x: (x > 1).mean()), slip=("slip", lambda x: x[x != 0].median()), stop=("s", "median")).round(3).to_string())
    w = d.pivot_table(index="day", columns=["pair", "broker"], values="d250")
    print("\n== correlation of the results\n", w.corr().round(2).to_string())

    sys.path.insert(0, sys.argv[1])
    import ticks
    x = pd.read_csv(ticks.DATA / "candle_exit.csv", usecols=["pair", "day", "kinds", "lead", "hold", "mode", "k", "n", "b", "b_exit"])
    x = x[(x.pair == "EURUSD") & (x.lead == 20) & (x.hold == 1) & (x["mode"] == "real") & (x.k == 2) & (x.n == 3) & x.kinds.str.contains("CPI|NFP")].set_index("day")
    print("\n== EURUSD on the same news: Dukascopy against the brokers; then the news that Dukascopy did not have")
    print("Dukascopy", line(x.sort_index().b))
    for k, g in groups:
        g = g.set_index("day")
        both = g.index.intersection(x.index)
        if k[0] == "EURUSD":
            print(k[1], line(g.loc[both].d250), "| Dukascopy there", f"{x.loc[both].b.mean():+.3f}", "correlation", round(np.corrcoef(g.loc[both].d250, x.loc[both].b)[0, 1], 2))
        new = g.drop(both)
        new = new[new.index > "2026-05-08"]
        print("   new:", *k, len(new), "news, mean", f"{new.d250.mean():+.2f}", new.d250.round(2).to_dict())
    flat = d[(d.broker == "icmarkets") & (d.sp20 == d.wide) & (d.wide > 0)]
    print("\n== IC Markets news where the spread never moved", flat.groupby("pair").day.agg(["count", "min", "max"]).to_string())
    for k, g in groups:
        if k[1] == "icmarkets":
            print("without 2022-07 to 2022-12:", k[0], line(g[(g.day < "2022-07") | (g.day > "2022-12-31")].d250))
    ev = json.loads((ticks.DATA / "events.json").read_text(encoding="utf-8"))
    nfp = {pd.Timestamp(e["ts"], unit="ms").strftime("%Y-%m-%d") for e in ev if "NFP" in e["kinds"]}
    print("\n== by kind, 250 ms")
    for k, g in groups:
        n = g.day.isin(nfp)
        print(*k, "| jobs", line(g[n].d250), "| CPI", line(g[~n].d250))


if __name__ == "__main__":
    main()
