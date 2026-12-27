"""Open the sealed year for the three chosen cells and compare with entering on every bar of the same coin and month."""
import json
import pathlib
import pickle

import numpy as np
import pandas as pd

import backtest as bt

CHOSEN = ["C long 4h X1", "B long 4h X2", "B short 4h X2"]


def every_bar(side, ex):
    out = []
    for coin in bt.COINS:
        b, path, funding = bt.load(coin, 4)
        bt.signals(b)
        for k in range(130):  # staggered starts, so that every bar is entered once
            s = np.zeros(len(b), bool)
            s[k::130] = True
            d = bt.trades(b, path, funding, s, side, ex, 4)
            d["coin"] = coin
            out.append(d)
    d = pd.concat(out)
    d["m"] = pd.to_datetime(d.t, unit="ms").dt.to_period("M")
    return d.groupby(["coin", "m"]).R.mean()


if __name__ == "__main__":
    cells, res = pickle.loads((bt.DATA / "cells.pkl").read_bytes()), {}
    for name in CHOSEN:
        _, side, _, x = name.split()
        base = every_bar(1 if side == "long" else -1, bt.EXITS[x])
        d = cells[name].copy()
        d["m"] = pd.to_datetime(d.t, unit="ms").dt.to_period("M")
        d["base"] = [base.get((c, m), np.nan) for c, m in zip(d.coin, d.m)]
        res[name] = {}
        for p in bt.PERIODS:
            c = bt.cut(d, p)
            s = bt.score(c)
            e = bt.score(c.assign(R=c.R - c.base).dropna(subset=["R"]))
            s["every_bar_R"], s["excess_R"], s["excess_t"] = float(c.base.mean()), e.get("R"), e.get("t")
            s["exits"] = c.why.value_counts().to_dict()
            res[name][p] = s
            print(name, p, json.dumps(s))
    (pathlib.Path(__file__).parent / "sealed.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
