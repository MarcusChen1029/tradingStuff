"""The order logic of index_dips.pine, written out bar by bar, against the trades of daily.py since 2016."""
import pandas as pd
import daily as D
ref = D.run()
for name, s in (("D3", "QQQ"), ("D3+F", "SPY"), ("D4", "SPY"), ("T1", "SPY")):
    b = D.load(s); g = D.rules(b)[name]
    en, lv = g["le"].fillna(False).to_numpy(), g["lx"].fillna(False).to_numpy()
    pos, start, mine, order = 0, None, [], None
    for i in range(len(b)):
        if order == "buy": pos, first = 1, i
        elif order == "sell": pos = 0; mine.append((b.index[first], b.index[i]))
        order = None
        expired = name == "D4" and start is not None and i - start >= 4
        was = pos
        if b.index[i] >= pd.Timestamp("2016-01-01") and was == 0 and en[i]: order, start = "buy", i + 1
        if was and (lv[i] or expired):
            if en[i] and not lv[i]: start = i + 1
            else: order = "sell"
    th = [(a, z) for a, z, _, _ in ref[f"{name} {s}"][2] if a >= pd.Timestamp("2016-01-05")]
    merged = []
    for a, z in th:                      # the backtest books an expiry with a new signal as two trades
        if merged and merged[-1][1] == a: merged[-1] = (merged[-1][0], z)
        else: merged.append((a, z))
    print(name, s, "backtest", len(th), "after joining", len(merged), "Pine logic", len(mine), "different", len(set(merged) ^ set(mine)), sorted(set(merged) ^ set(mine))[:3])
