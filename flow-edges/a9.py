"""Follow-up checks of rule A9 (buy 21:00 UTC, sell 23:00 UTC), listed at the end of SPEC.md. Run: python flow-edges/a9.py"""
import numpy as np
import pandas as pd

from edges import scalp, tstat

COST = dict(BTC=.0304, ETH=.0341, SOL=.0723)
C = {}
for m in COST:
    d = scalp.load(m, scalp.P[m][3])
    C[m] = pd.Series(d.o.values, pd.to_datetime(d.t.values, unit="s"))


def hold(m, a, b):
    """Gross % from minute a to minute b of the UTC day (b may run into the next day), per day."""
    o = C[m]
    days = pd.date_range(o.index[0].normalize(), o.index[-1].normalize())
    x, y = o.reindex(days + pd.Timedelta(minutes=a)), o.reindex(days + pd.Timedelta(minutes=b))
    return pd.Series((y.values / x.values - 1) * 100, days).dropna()


def line(name, x, cost):
    n = x - cost
    print(f"{name:34s} n {len(x):5d} | before costs {x.mean() * 100:6.2f} bp t {tstat(x):5.2f} | after {n.mean() * 100:6.2f} bp t {tstat(n):5.2f} | after, to 2023 {n[:'2023'].mean() * 100:6.2f}, from 2024 {n['2024':].mean() * 100:6.2f} bp (t {tstat(n['2024':]):.2f})")


def main():
    print("1. The rule on three coins")
    for m in COST:
        line(m, hold(m, 1260, 1380), COST[m])
    s = hold("SOL", 1260, 1380)
    print("SOL supports:", bool(s.mean() > 0 and tstat(s) >= 1.65 and s["2024":].mean() > 0))
    z = np.polyfit(hold("BTC", 1260, 1380).reindex(s.index).fillna(0), s, 1)
    print(f"SOL moves {z[0]:.2f} x BTC in this window; what is left without BTC {z[1] * 100:.2f} bp")
    print("SOL by year, before costs (bp):", (s.groupby(s.index.year).mean() * 100).round(1).to_dict())
    print("\n2. Other minutes")
    for m in ("BTC", "ETH"):
        for name, a, b in (("in 1 minute late", 1261, 1380), ("in 5 minutes late", 1265, 1380), ("in 15 minutes late", 1275, 1380), ("out 15 minutes early", 1260, 1365), ("out 15 minutes late", 1260, 1395)):
            line(f"{m} {name}", hold(m, a, b), COST[m])
    print("\n3. Summer and winter time in New York, before costs (bp), 30-minute steps")
    for m in ("BTC", "ETH", "SOL"):
        rows = {}
        for a in range(1140, 1440, 30):
            x = hold(m, a, a + 30)
            ny = pd.DatetimeIndex(x.index + pd.Timedelta(hours=18)).tz_localize("UTC").tz_convert("America/New_York")
            summer = np.array([t.dst() != pd.Timedelta(0) for t in ny])
            rows[f"{a // 60}:{a % 60:02d}"] = {"summer": x[summer].mean() * 100, "t summer": tstat(x[summer]), "winter": x[~summer].mean() * 100, "t winter": tstat(x[~summer])}
        print(m)
        print(pd.DataFrame(rows).round(1).to_string())
    print("\nAverage of the worst and best days, per year, BTC and ETH half each, after costs")
    h = ((hold("BTC", 1260, 1380) - COST["BTC"]) + (hold("ETH", 1260, 1380) - COST["ETH"])).dropna() / 2
    g = h.groupby(h.index.year)
    e = h.cumsum()
    print(pd.DataFrame(dict(sum_pct=g.sum(), worst_day=g.min(), best_day=g.max(), win=g.apply(lambda x: (x > 0).mean() * 100))).round(2).to_string())
    print(f"deepest fall of the running sum {(e - e.cummax()).min():.1f}%, longest time under water {max((e.index[i] - e.index[:i + 1][e.values[:i + 1].argmax()]).days for i in range(0, len(e), 7))} days, Sharpe {h.mean() / h.std() * 365 ** .5:.2f}")


if __name__ == "__main__":
    main()
