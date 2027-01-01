"""After the result: is the combination more than being long in a rising market, and is 21:00-23:00 UTC special for BTC and ETH? Run: python flow-edges/why.py"""

import numpy as np
import pandas as pd

import edges
from edges import A, COST, DAILY, legs, scalp, tstat

spy = pd.read_parquet(DAILY / "SPY.parquet").close.pct_change() * 100
bars = {m: scalp.load(m, scalp.P[m][3]) for m in ("NQ", "BTC", "ETH")}
mk = {"SPY": spy}
for m in ("BTC", "ETH"):
    b = bars[m]
    mk[m] = pd.Series(b.c.values, pd.to_datetime(b.t.values, unit="s")).resample("D").last().pct_change() * 100
MK = pd.DataFrame(mk).fillna(0)


def alpha(y, x):
    """Weekly regression: yearly excess over what the market exposure gives, and its t."""
    X = np.c_[np.ones(len(y)), x]
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * (e @ e) / (len(y) - X.shape[1]))
    return b, b / se


def main():
    print("Each rule alone against its own market, by week (excess = part not explained by holding)")
    S = {("A7", "NQ"): legs(bars["NQ"], "A7") - COST["NQ"], ("A9", "BTC"): legs(bars["BTC"], "A9") - COST["BTC"], ("A9", "ETH"): legs(bars["ETH"], "A9") - COST["ETH"]}
    for (k, m), x in S.items():
        for a, z in (("2015", "2023"), ("2024", "2026")):
            s = x[a:z]
            w = pd.DataFrame({"y": s, "m": MK["SPY" if m == "NQ" else m].reindex(pd.date_range(s.index[0], s.index[-1]))}).resample("W").sum()
            b, t = alpha(w.y.values, w[["m"]].values)
            print(f"{k} {m} {a}-{z}: net {s.mean() * 100:5.1f} bp t {tstat(s):5.2f} | market share {b[1]:.3f}, excess a week {b[0]:.3f}% t {t[0]:.2f}")

    print("\nBTC and ETH, every 2-hour window of the UTC day, before costs (bp); the rule is 21")
    rows = []
    for m in ("BTC", "ETH"):
        b = bars[m]
        o = pd.Series(b.o.values, pd.to_datetime(b.t.values, unit="s"))
        h = o[o.index.minute == 0]
        r = (h.shift(-2, freq=None) / h - 1) * 1e4
        r = r[(h.index.to_series().shift(-2) - h.index.to_series()) == pd.Timedelta(hours=2)]
        for p, (a, z) in {"2020-21": ("2020", "2021"), "2022-23": ("2022", "2023"), "2024-26": ("2024", "2026")}.items():
            g = r[a:z].groupby(r[a:z].index.hour)
            rows.append(pd.Series(g.mean(), name=f"{m} {p}"))
            if p != "2022-23":
                rows.append(pd.Series(g.mean() / g.std() * g.size() ** .5, name=f"{m} {p} t"))
    print(pd.DataFrame(rows).round(1).to_string())
    print("\nBy year, after costs (bp)")
    print(pd.DataFrame({f"{k} {m}": x.groupby(x.index.year).mean() * 100 for (k, m), x in S.items()}).round(1).T.to_string())
    print("\nBy weekday, after costs (bp), Monday = 0")
    print(pd.DataFrame({f"{k} {m}": x.groupby(x.index.weekday).mean() * 100 for (k, m), x in S.items()}).round(1).T.to_string())
    for (k, m), x in S.items():
        y = x.sort_values()
        print(f"{k} {m}: average without the best 10 days {y[:-10].mean() * 100:.1f} bp, median {x.median() * 100:.1f} bp, worst day {y.iloc[0]:.1f}%, trimmed 1% both ends {y[len(y) // 100:-len(y) // 100].mean() * 100:.1f} bp")


if __name__ == "__main__":
    main()
