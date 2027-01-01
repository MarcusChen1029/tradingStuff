"""Stress of the combination: costs, funding, each rule left out, weights and position sizes, and the calendar logic by hand. Run: python flow-edges/stress.py"""
import contextlib
import io

import numpy as np
import pandas as pd

import edges
from edges import COST, combine, tstat
from combo import late

with contextlib.redirect_stdout(io.StringIO()):
    _, S = edges.build()
pick, P, early = combine(S)
RT = {"A7": COST["NQ"], "A9": None, "B1": .04, "B2": .04}
cost = {k: RT[k[0]] or COST[k[1]] for k in pick}
FUND = {"A7": 2.3 / 365, "A9": 10.95 / 365 / 12, "B1": 2.3 / 365 * 6, "B2": 2.3 / 365}     # % per trade: 2.3% a year on the index, 10.95% on coins, for the time held


def fixed(change):
    """Same rules and weights as the real combination, other results per trade."""
    sd = {k: S[k][S[k].index < "2024"].pipe(lambda x: (x ** 2).sum() / ((x.index[-1] - x.index[0]).days / 365)) ** .5 for k in pick}
    days = pd.date_range("2006-01-01", "2026-12-31")
    return sum(change(k, S[k]).reindex(days).fillna(0) / sd[k] for k in pick) / len(pick), sd


base, sd = fixed(lambda k, x: x)
assert np.allclose(base, P)
k10 = .10 / (late(P).std() * 52 ** .5)


def show(name, q):
    y = late(q)
    e = (q["2024":] * k10 * 100).cumsum()
    print(f"{name:42s} t {tstat(y):5.2f}  {e.iloc[-1] / 3:5.1f}% a year  deepest fall {(e - e.cummax()).min():6.1f}%")


print("2024-2026, all at the size that gave 10% swings a year in this period (size known only afterwards)")
show("as tested", base)
show("with funding", fixed(lambda k, x: x - FUND[k[0]])[0])
show("costs x 1.5 and funding", fixed(lambda k, x: x - .5 * cost[k] - FUND[k[0]])[0])
show("costs x 2 and funding", fixed(lambda k, x: x - cost[k] - FUND[k[0]])[0])
show("costs x 3 and funding", fixed(lambda k, x: x - 2 * cost[k] - FUND[k[0]])[0])
for k in pick:
    if k[1] not in edges.ABROAD:
        show("without " + " ".join(k), fixed(lambda q, x: x * (q != k))[0])
five = [k for k in pick if k[1] not in edges.ABROAD]
f5 = lambda g: sum(g(k, S[k]).reindex(P.index).fillna(0) / sd[k] for k in five) / len(five)
q = f5(lambda k, x: x - FUND[k[0]])
k5 = .10 / (late(q).std() * 52 ** .5)
print("\nThe five rules with data to the end (no foreign indices), with funding:")
for a, z in (("2016", "2019"), ("2020", "2023"), ("2024", "2026")):
    y = q[a:z].resample("W").sum()
    e = (q[a:z] * k5 * 100).cumsum()
    print(f"{a}-{z}: t {tstat(y):5.2f}, {y.mean() * 52 * k5 * 100:5.1f}% a year, deepest fall {(e - e.cummax()).min():6.1f}%" + ("   (used for choosing the rules)" if z < "2024" else ""))
print("by year:", (q["2016":] * k5 * 100).groupby(q["2016":].index.year).sum().round(1).to_dict())
print("position per trade at that size, % of the account:", {" ".join(k): round(k5 / sd[k] / len(five) * 100 * 100) for k in five})
print("correlation by week:\n", pd.DataFrame({" ".join(k): S[k].reindex(P.index).fillna(0)["2020":].resample("W").sum() for k in five}).corr().round(2).to_string())

c = pd.read_parquet(edges.DAILY / "QQQ.parquet").close
i = c["2026-08"].index[-2]
j = c["2026-09"].index[2]
print(f"\nby hand, turn of the month into September 2026: buy {i.date()} {c[i]:.2f}, sell {j.date()} {c[j]:.2f} = {(c[j] / c[i] - 1) * 100 - .04:.3f}%, code {S['B1', 'QQQ']['2026-09-01']:.3f}%")
w = S["B2", "IWM"]["2026"]
print("2026 days before a holiday in the code:", [str(d.date()) for d in w.index])
