"""Second, slow and separate version of the BTC midday rule, to catch faults in makers.py; also runs it on Vest's own 1-minute candles.
Rule: every 5 minutes from 11:00 to 14:25 New York, flat: buy limit 4 x s x sqrt(5) under the last close, sell limit as far over it, valid 5 minutes.
Target limit half way back to that close; otherwise out by market 30 minutes after the fill.
Run: python scalp/recount.py"""
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")


def trades(rows, start, thru=2e-5, half=.0144):
    """rows: (t, o, h, l, c), one per minute. Returns list of (fill time, side, net %, how)."""
    alpha, var, out = 1 - .5 ** (1 / 60), None, []
    order = pos = None
    prev = None
    for t, o, h, l, c in rows:
        if pos:
            t0, side, px, tgt = pos
            hit = h > tgt * (1 + thru) if side > 0 else l < tgt * (1 - thru)
            if hit:
                out.append((t0, side, side * (tgt / px - 1) * 100, "target")); pos = None; busy = t
            elif t + 60 - t0 > 30 * 60:
                out.append((t0, side, side * (c / px - 1) * 100 - half, "time")); pos = None; busy = t
        elif order and t <= order[3]:
            b, a, mid, _ = order
            dn, up = l < b * (1 - thru), h > a * (1 + thru)
            if dn and up:
                out.append((t, 0, -200 * (1 - b / mid), "both")); order = None
            elif dn or up:
                side, px = (1, b) if dn else (-1, a)
                pos = (t, side, px, px + (mid - px) / 2); order = None
        if prev:
            r = math.log(c / prev)
            var = r * r if var is None else var + alpha * (r * r - var)
        prev = c
        done = t + 60
        if not pos and done % 300 == 0 and (order is None or t >= order[3]) and t >= start:
            n = datetime.fromtimestamp(done, NY)
            m = n.hour * 60 + n.minute
            order = None
            if 660 < m <= 870:
                w = 4 * math.sqrt(var) * math.sqrt(5)
                order = (c * (1 - w), c * (1 + w), c, t + 300)
    return [x for x in out if x[0] >= start]


def say(tag, x):
    r = np.array([v[2] for v in x])
    print(f"{tag}: n {len(r)} mean {r.mean():+.4f}% t (each trade alone) {r.mean() / (r.std(ddof=1) / len(r) ** .5):+.2f} win {100 * (r > 0).mean():.0f}% sum {r.sum():+.2f}%")


if __name__ == "__main__":
    import scalp as S
    from makers import run
    d = S.load("BTC", S.P["BTC"][3])
    a = pd.Timestamp("2024-06-01", tz="UTC").timestamp()
    K = S.Market("BTC", S.P["BTC"][3])
    e, _, net, _ = run(K.o, K.h, K.l, K.c, K.t, K.s, K.sess == 3, 4., .5, 30, False, .0144)
    w = K.t[e] >= a
    d = d[d.t >= a - 5 * 86400]
    mine = trades(list(zip(d.t, d.o, d.h, d.l, d.c)), a)
    say("recount 2024-06 to 2026-10", mine)
    print("main program              ", w.sum(), round(net[w].mean(), 4), "| same fill minutes", len(set(K.t[e][w]) & {x[0] for x in mine}),
          "| largest difference %", max(abs(dict(zip(K.t[e][w], net[w]))[x[0]] - x[2]) for x in mine if x[0] in set(K.t[e][w])))
    b = pd.read_csv(os.path.join(HERE, "out", "btc_1m_nov_dec.csv"))
    n0 = pd.Timestamp("2026-11-01", tz="UTC").timestamp()
    bn = trades(list(zip(b.t, b.o, b.h, b.l, b.c)), n0)
    say("Binance 2026-11 and 12", bn)
    f = os.path.join(HERE, "out", "vest_btc_1m.csv")
    if not os.path.exists(f):
        end, got = int(time.time() * 1000), {}
        while True:
            u = f"https://api-gateway.hz.vestmarkets.com/v2/klines/history?symbol=BTC-PERP&interval=1m&limit=1000&endTime={end}"
            r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30))
            r = r["data"] if isinstance(r, dict) else r
            new = [x for x in r if int(x[0]) not in got]
            if not new:
                break
            got.update({int(x[0]): [float(v) for v in x[1:5]] for x in new})
            end = min(got) + 60000                                   # overlap: the API leaves out a candle not finished at endTime
            time.sleep(.25)
        pd.DataFrame([[k // 1000] + v for k, v in sorted(got.items())], columns="t o h l c".split()).to_csv(f, index=False)
    v = pd.read_csv(f).iloc[:-1]
    print("Vest candles", len(v), datetime.fromtimestamp(v.t.iloc[0], timezone.utc), "to", datetime.fromtimestamp(v.t.iloc[-1], timezone.utc), "missing", int((v.t.iloc[-1] - v.t.iloc[0]) / 60 + 1 - len(v)))
    s = v.t.iloc[0] + 86400
    ve = trades(list(zip(v.t, v.o, v.h, v.l, v.c)), s)
    say("Vest candles, midday", ve)
    say("Vest, fill only 0.01% through", trades(list(zip(v.t, v.o, v.h, v.l, v.c)), s, 1e-4))
    say("Binance, same days", [x for x in bn if x[0] >= s])
    for x in ve:
        print("  ", datetime.fromtimestamp(x[0], NY).strftime("%m-%d %H:%M"), "buy " if x[1] > 0 else "sell", f"{x[2]:+.3f}% {x[3]}")
