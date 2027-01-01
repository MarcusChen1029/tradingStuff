"""What the combination consists of, and what chance gives. Run: python flow-edges/combo.py"""
import numpy as np
import pandas as pd

import edges
from edges import COST, combine, scalp, tstat
from why import MK, alpha

def late(P):
    return P["2024":].resample("W").sum()


def show(name, P):
    y = late(P)
    m = MK["2024":].resample("W").sum().reindex(y.index).fillna(0)
    b, t = alpha(y.values, m.values)
    print(f"{name:48s} t {tstat(y):5.2f} | after removing SPY, BTC, ETH exposure t {t[0]:5.2f}, keeps {b[0] / y.mean() * 100:4.0f}% of the gain")


def main():
    rows, S = edges.build()
    pick, P, early = combine(S)
    show("all rules in the combination", P)
    for name, keep in {"without BTC and ETH": lambda k: k[0] != "A9", "only BTC and ETH": lambda k: k[0] == "A9", "without the foreign indices": lambda k: k[1] not in edges.ABROAD,
                       "only Nasdaq overnight": lambda k: k[0] == "A7", "only QQQ turn of month and IWM before holidays": lambda k: k in (("B1", "QQQ"), ("B2", "IWM"))}.items():
        sub = {k: S[k] for k in pick if keep(k)}
        show(name, combine(sub)[1])

    y = P["2024":]
    k = .10 / (late(P).std() * 52 ** .5)
    e = (y * k * 100).cumsum()
    print(f"scaled to 10% swings a year: {e.iloc[-1] / 3:.1f}% a year, deepest fall {(e - e.cummax()).min():.1f}%, by year {(y * k * 100).groupby(y.index.year).sum().round(1).to_dict()}, weeks up {(late(P) > 0).mean() * 100:.0f}%")
    M = pd.DataFrame({" ".join(x): S[x]["2024":].groupby(S[x]["2024":].index.year).agg(["size", "mean"]).apply(lambda r: f"{r['mean'] * 100:.1f} bp x {r['size']:.0f}", axis=1) for x in pick})
    print(M.T.to_string())

    # chance: the same pre-2024 filter on randomly timed windows of the same length, crypto part only (that is where most of the result comes from)
    ho = {}
    for m in ("BTC", "ETH"):
        d = scalp.load(m, scalp.P[m][3])
        o = pd.Series(d.o.values, pd.to_datetime(d.t.values, unit="s"))
        o = o[o.index.minute == 0]
        r = (o.shift(-2) / o - 1) * 100 - COST[m]
        r = r[(o.index.to_series().shift(-2) - o.index.to_series()) == pd.Timedelta(hours=2)]
        for h in range(24):
            x = r[r.index.hour == h]
            ho[m, h] = x.set_axis(x.index.normalize())
    both = {h: (ho["BTC", h] + ho["ETH", h]).dropna() / 2 for h in range(24)}
    t = pd.DataFrame({"up to 2023": {h: tstat(x[:"2023"]) for h, x in both.items()}, "2024 on": {h: tstat(x["2024":]) for h, x in both.items()}, "all": {h: tstat(x) for h, x in both.items()}})
    print("\nHalf BTC, half ETH, 2 hours from each full hour (UTC), after costs, t:")
    print(t.round(2).T.to_string())
    print("windows with t >= 1.65 from 2024 on:", list(t.index[t["2024 on"] >= 1.65]), "| rule 21: rank up to 2023", int((t["up to 2023"] >= t["up to 2023"][21]).sum()), "of 24, from 2024", int((t["2024 on"] >= t["2024 on"][21]).sum()), "of 24")
    x = both[21]
    print(f"rule 21, both coins: n {len(x)}, {x.mean() * 100:.2f} bp a day after costs, t {tstat(x):.2f}; before costs {(x.mean() + (COST['BTC'] + COST['ETH']) / 2) * 100:.2f} bp; break-even cost {(x.mean() + (COST['BTC'] + COST['ETH']) / 2):.3f}% round trip")


if __name__ == "__main__":
    main()
