"""Cross-check of the BTC midday rule on StrategyTune's bid/ask quotes (plan: CROSSCHECK.md, script run there: strategytune/check.ts).
Run: python scalp/crosscheck.py      reads strategytune/runs.json (one entry per broker and year) and the study's Binance candles"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import pandas as pd
import scalp as S
from makers import run

BOOKS = [("m002", "M mid, 0.002% through"), ("m01", "M mid, 0.01% through"), ("m03", "M mid, 0.03% through"), ("m05", "M mid, 0.05% through"),
         ("q0", "Q bid/ask, touch"), ("q01", "Q bid/ask, 0.01% through"), ("q03", "Q bid/ask, 0.03% through"), ("q05", "Q bid/ask, 0.05% through")]
SPANS = [("2020-22", 2020, 2022), ("2023-24", 2023, 2024), ("2025-26", 2025, 2026), ("all", 2020, 2026)]
R = json.load(open(os.path.join(HERE, "strategytune", "runs.json")))


def trades(x, book):
    s, out = "", []
    for j in range(100):
        s += x.get(f"{book}_{j}", "")
    for i in range(0, len(s), 9):
        m, k = int(s[i:i + 4], 36), int(s[i + 4])
        out.append((x["start"] // 1000 + m * 60, 1 if k < 2 else -1, k % 2 == 0, (int(s[i + 5:i + 9], 36) - 800000) / 1e4))
    return pd.DataFrame(out, columns=["t", "side", "target", "net"])


def pooled(xs, book):
    """Sums made on the server; the t value counts all trades of one day as one observation."""
    a = np.array([[float(v) for v in x[book].split(",")] for x in xs])
    n, tot, wins, _, worst, hit, ss, sn, nn = a.sum(0)
    if not n:
        return "no trades"
    m = tot / n
    se = np.sqrt(max(ss - 2 * m * sn + m * m * nn, 0)) / n
    return f"n {n:4.0f} {m:+.3f}% t {m / se if se else 0:+.1f} win {100 * wins / n:.0f}% worst {a[:, 4].min():+.1f}"


def binance():
    x = S.load("BTC", S.P["BTC"][3])
    y = pd.read_csv(os.path.join(HERE, "out", "btc_1m_nov_dec.csv"))
    x = pd.concat([x[x.t < y.t.min()], y]).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    keep, S.load = S.load, lambda *a: x
    K = S.Market("BTC", "")
    S.load = keep
    e, src, net, kind = run(K.o, K.h, K.l, K.c, K.t, K.s, K.sess == 3, 4., .5, 30, False, S.COST["BTC"] / 2)
    side = np.where(K.l[e] < K.c[src] * (1 - 4 * K.s[src] * 5 ** .5), 1, -1)
    return pd.DataFrame(dict(t=K.t[e], side=side, net=net))


B = binance()
B["day"] = B.t // 86400
print(f"Binance candles, study rule, to {pd.Timestamp(B.t.max(), unit='s')}: n {len(B)} mean {B.net.mean():+.3f}%")
for br in ("icmarkets", "pepperstone"):
    xs = {int(y): x for y, x in R[br].items()}
    print(f"\n== {br}: years {sorted(xs)}")
    for book, tag in BOOKS:
        print(f"{tag:26s}", " | ".join(f"{s} {pooled([x for y, x in xs.items() if a <= y <= b], book)}" for s, a, b in SPANS if any(a <= y <= b for y in xs)))
    ok = set()
    for y, x in sorted(xs.items()):
        d0 = x["start"] // 86400000
        days = [d0 + i for i in range(372) if int(x["days"][i // 4], 16) & (8 >> i % 4)]
        ok |= set(days)
        print(y, "days with quotes all midday", len(days), "| missed order times", x["stale"], "of", x["slots"] + x["stale"], "| spread % median/90/99:", x["spread"],
              "| Q touch", pooled([x], "q0"))
    b = B[B.day.isin(ok)]
    se = S.tstat(b.net.values, b.day.values)
    print(f"Binance on the same days: n {len(b)} {se['mean']:+.3f}% t {se['t']:+.1f}")
    if all("engine" in x for x in xs.values()):                     # the platform's own orders, $10,000 a trade; may fill better than the order when quotes jump
        for s_, a, z in SPANS:
            w = [x for y, x in xs.items() if a <= y <= z]
            n, pnl = sum(x["engine"][0] for x in w), sum(x["engine"][1] for x in w)
            fee = .01 * (1 - sum(float(x["q0"].split(",")[5]) for x in w) / sum(float(x["q0"].split(",")[0]) for x in w))
            print(f"platform engine {s_}: n {n} {pnl / n / 100:+.3f}% a trade, {pnl / n / 100 - fee:+.3f}% after the 0.01% fee on market exits")
    for book in ("m002", "q0"):
        q = pd.concat([trades(x, book) for x in xs.values()])
        q = q[(q.t // 86400).isin(ok)].sort_values("t").reset_index(drop=True)
        assert abs(sum(float(x[book].split(",")[1]) for x in xs.values()) - pd.concat([trades(x, book) for x in xs.values()]).net.sum()) < .1
        j = pd.merge_asof(b.sort_values("t"), q.assign(t2=q.t), on="t", by="side", tolerance=120, direction="nearest", suffixes=("", "_q"))
        hit = j.t2.notna()
        both = j[hit]
        extra = q[~q.t.isin(both.t2)]
        print(f"  {book}: same trade (side, within 2 minutes) {hit.sum()} of {len(b)}; on those Binance {both.net.mean():+.3f}%, broker {both.net_q.mean():+.3f}%; "
              f"Binance trades the broker never filled {(~hit).sum()}: {j[~hit].net.mean():+.3f}%; broker only {len(extra)}: {extra.net.mean():+.3f}%")
        for a, z in ((2020, 2022), (2023, 2024), (2025, 2026)):
            w = j[pd.to_datetime(j.t, unit="s").dt.year.between(a, z)]
            h = w.t2.notna()
            print(f"      {a}-{z}: Binance {len(w)} trades {w.net.mean():+.3f}% | filled at both {h.sum()} {w[h].net.mean():+.3f}% | only Binance {(~h).sum()} {w[~h].net.mean():+.3f}%")
