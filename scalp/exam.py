"""Opens the exam years once for scalp/finalists.json. Run: python scalp/exam.py"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import pandas as pd
import scalp as S
from makers import run
from models import features
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

F = json.load(open(os.path.join(HERE, "finalists.json")))
FULL, trades = {}, []


def market(m):
    if m not in FULL:
        FULL[m] = S.Market(m, P3(m))
    return FULL[m]


def P3(m):
    return S.P[m][3]


def show(tag, K, t, day, net, net15, late):
    e = S.splits(K.m, t)[2]
    x, y, z = (S.tstat(v, d) for v, d in ((net[e], day[e]), (net15[e], day[e]), late))
    by = pd.Series(net[e]).groupby(day[e]).sum().sort_values()
    yr = pd.Series(net).groupby(pd.to_datetime(t, unit="s").year).agg(["count", "mean"])
    ok = x["mean"] > 0 and x["t"] >= 2 and z["mean"] > 0
    print(f"\n{'PASS' if ok else 'FAIL'}  {tag}\n  exam n {x['n']} net {x['mean']:+.4f}% t {x['t']:+.2f} win {100 * x['win']:.0f}% | cost x1.5 {y['mean']:+.4f}% | one minute late n {z['n']} {z['mean']:+.4f}% t {z['t']:+.2f}"
          f" | sum {net[e].sum():+.1f}%, without 5 best days {by.iloc[:-5].sum():+.1f}% | worst trade {net[e].min():+.2f}%\n  by year " + ", ".join(f"{i}: {r['mean']:+.3f} ({int(r['count'])})" for i, r in yr.iterrows()), flush=True)
    trades.append(pd.DataFrame(dict(rule=tag, t=t, net=net)))


if __name__ == "__main__":
    for m, cell in F["L"]:
        K = market(m)
        k, back, wait, st, sn = re.match(r"L k(\d) back([\d.]+) (\d+)m (\w+) \| (.+)", cell).groups()
        ok = K.sess >= 0 if sn == "All day" else K.sess == S.SESS.index(sn)
        go = lambda mult, late: run(K.o, K.h, K.l, K.c, K.t, K.s, ok, float(k), float(back), int(wait), st == "stop", mult * S.COST[m] / 2, late)
        (e, _, net, _), (e2, _, n2, _), (e3, _, n3, _) = go(1., 0), go(1.5, 0), go(1., 1)
        w = S.splits(m, K.t[e3])[2]
        show(f"{m} {cell}", K, K.t[e], K.day[e], net, n2, (n3[w], K.day[e3][w]))
    fit = {}
    for m, name, h, mult, sn in F["M"]:
        K = market(m)
        a = S.splits(m, K.t)[0]
        ok = (K.ex[h] > 0) & (K.sess >= 0)
        unit = 100 * K.s * h ** .5
        if (m, name, h) not in fit:
            X = features(K)
            idx = np.flatnonzero(ok & a)
            # the same training rows as models.py: exits that need candles after the check years are far from the search years
            tr = idx[::3]
            y = np.clip(K.ret(tr, h, 1.) / unit[tr], -5, 5)
            sc = StandardScaler().fit(X[tr])
            mod = Ridge(1000.) if name == "ridge" else HistGradientBoostingRegressor(max_iter=150, learning_rate=.05, max_leaf_nodes=16, min_samples_leaf=2000, l2_regularization=100., random_state=0)
            Z = sc.transform(X) if name == "ridge" else X
            fit[m, name, h] = mod.fit(Z[tr], y).predict(Z) * unit
        p = fit[m, name, h]
        sig = np.where(np.abs(p) > mult * S.COST[m], np.sign(p), 0.)
        j = S.pick(sig, K.ex[h], ok if sn == "All day" else K.sess == S.SESS.index(sn))
        g, late = K.ret(j, h, sig[j]), K.ret(j, h, sig[j], 1)
        w = S.splits(m, K.t[j])[2]
        b = S.splits(m, K.t[j])[1]
        chk = S.tstat(g[b] - S.COST[m], K.day[j][b])
        show(f"{m} {name} {h}m x{mult} {sn} (check again n {chk['n']} {chk['mean']:+.4f})", K, K.t[j], K.day[j], g - S.COST[m], g - 1.5 * S.COST[m], (late[w] - S.COST[m], K.day[j][w]))
    pd.concat(trades).to_csv(os.path.join(HERE, "out", "exam_trades.csv"), index=False)
