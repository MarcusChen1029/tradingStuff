"""Hard checks on the lead found after the exam: BTC limit fade 4 x volatility, half way back, 30 minutes, 11:00-14:30 New York.
Run: python scalp/lead.py [luck]"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd
import scalp as S
from makers import run

m, C = "BTC", S.COST["BTC"]


def go(K, ok, k=4., back=.5, wait=30, stop=False, cost=C, late=0, thru=2e-5):
    e, src, net, kind = run(K.o, K.h, K.l, K.c, K.t, K.s, ok, k, back, wait, stop, cost / 2, late, thru)
    return e, net, kind


def line(tag, K, e, net):
    x = [S.tstat(net[w], K.day[e][w]) for w in S.splits(m, K.t[e])] + [S.tstat(net, K.day[e])]
    print(f"{tag:34s} " + " | ".join(f"n {q['n']:4d} {q['mean']:+.3f}% t {q['t']:+.1f}" for q in x), flush=True)


if len(sys.argv) > 1:                                               # how good is the best of the same grid when there is no direction at all
    best, base = [], S.load(m, S.P[m][3])
    real_load = S.load
    for seed in range(20):
        S.load = lambda *a: S.scramble(base, seed + 10)
        K = S.Market(m, S.P[m][3])
        top = (-9, "")
        allpos = 0
        for k in (3., 4., 5., 6.):
            for back in (.5, 1.):
                for wait in (15, 30, 60):
                    for q in range(5):
                        e, net, _ = go(K, K.sess == q, k, back, wait)
                        x = [S.tstat(net[w], K.day[e][w]) for w in S.splits(m, K.t[e])]
                        lo = min(v["t"] for v in x)
                        allpos += lo >= 2
                        top = max(top, (S.tstat(net, K.day[e])["t"], f"k{k:.0f} {back} {wait} {S.SESS[q]} worst period t {lo:+.1f}"))
        best.append(top[0])
        print(seed, f"best t over 7 years {top[0]:+.2f} ({top[1]}), cells with t >= 2 in all three periods: {allpos}", flush=True)
    print("best of 120 cells by luck: median %.2f, max %.2f" % (np.median(best), max(best)))
    sys.exit()

K = S.Market(m, S.P[m][3])
mid = K.sess == 3
print(" " * 34, "search 2020-22 | check 2023-24 | exam 2025-26 | all")
e, net, kind = go(K, mid)
line("as is", K, e, net)
print(f"   win {100 * (net > 0).mean():.0f}%, mean win {net[net > 0].mean():+.3f}, mean loss {net[net < 0].mean():+.3f}, worst {np.sort(net)[:5].round(2)}, target hit {100 * (kind == 0).mean():.0f}%, trades a year {len(net) / 6.83:.0f}")
eq = np.cumsum(net); print(f"   sum {eq[-1]:+.1f}%, deepest fall {(np.maximum.accumulate(eq) - eq).max():.1f}%, without best 10 trades {net.sum() - np.sort(net)[-10:].sum():+.1f}%")
print("   by year", {int(y): (round(g.mean(), 3), len(g)) for y, g in pd.Series(net).groupby(pd.to_datetime(K.t[e], unit="s").year)})
for tag, kw in (("order 1 minute late", dict(late=1)), ("order 2 minutes late", dict(late=2)), ("fill needs 0.01% through", dict(thru=1e-4)), ("fill needs 0.03% through", dict(thru=3e-4)), ("fill needs 0.05% through", dict(thru=5e-4)),
                ("market exit costs x2", dict(cost=2 * C)), ("market exit costs x4", dict(cost=4 * C)), ("with a stop", dict(stop=True)), ("k 3", dict(k=3.)), ("k 5", dict(k=5.)), ("wait 15", dict(wait=15)), ("wait 60", dict(wait=60)), ("full way back", dict(back=1.))):
    e, net, _ = go(K, mid, **kw)
    line(tag, K, e, net)
print("each New York hour")
for hh in range(24):
    e, net, _ = go(K, (K.hm % 1440) // 60 == hh)
    line(f"{hh:02d}:00", K, e, net)
print("midday, weekdays / weekend")
for tag, w in (("Mon-Fri", K.wd < 5), ("Sat-Sun", K.wd >= 5)):
    e, net, _ = go(K, mid & w)
    line(tag, K, e, net)

print("unseen: Binance BTCUSDT perpetual, 2026-11 and 12")
f = os.path.join(S.HERE, "out", "btc_1m_nov_dec.csv")
if not os.path.exists(f):
    a, rows = int(pd.Timestamp("2026-10-28", tz="UTC").timestamp() * 1000), []
    while True:
        r = json.load(urllib.request.urlopen(f"https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1m&limit=1500&startTime={a}", timeout=30))
        r = [x for x in r if x[6] < time.time() * 1000]
        if not r:
            break
        rows += [[x[0] // 1000] + [float(v) for v in x[1:6]] + [float(x[9])] for x in r]
        a = r[-1][0] + 60000
        time.sleep(.3)
    pd.DataFrame(rows, columns="t o h l c v tbv".split()).to_csv(f, index=False)
d = pd.read_csv(f)
old = S.load(m, S.P[m][3]).set_index("t")
q = d[d.t.isin(old.index)].set_index("t")
print("   overlap with the store", len(q), "minutes, largest close difference %", (100 * (q.c / old.c.loc[q.index] - 1).abs().max()).round(5), "| last", pd.to_datetime(d.t.iloc[-1], unit="s"), "missing minutes", int((d.t.iloc[-1] - d.t.iloc[0]) / 60 + 1 - len(d)))
keep = S.load
S.load = lambda *a: d
N = S.Market(m, S.P[m][3])
S.load = keep
new = N.t >= pd.Timestamp("2026-11-01", tz="UTC").timestamp()
for tag, ok in (("midday", N.sess == 3), ("all day", N.sess >= 0)):
    for k in (4., 5., 6.):
        e, net, _ = go(N, ok & new, k)
        x = S.tstat(net, N.day[e])
        print(f"   {tag} k{k:.0f}: n {x['n']} mean {x['mean']:+.3f}% t {x['t']:+.1f} win {100 * (net > 0).mean():.0f}% sum {net.sum():+.2f}% worst {net.min():+.2f}%")
