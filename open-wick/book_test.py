"""Backtest at the costs measured in a recorded open, and a replay of that open on the real book. python book_test.py <file.jsonl.gz>"""
import datetime as dt, gzip, json, sys, time, numpy as np, pandas as pd, fetch as F, vest_fetch as V
from book_read import walk
f = sys.argv[1]; USD = (1000, 25000); B = {}
for line in gzip.open(f, "rt"):
    t, s, b, a, _ = json.loads(line); B.setdefault(s, []).append((t, b, a))
day = dt.datetime.fromtimestamp(next(iter(B.values()))[0][0], F.NY).date(); at = lambda h, m, s=0: F.ms(day, h, m) / 1e3 + s

def mid(b, a): return (float(b[0][0]) + float(a[0][0])) / 2
def cost(s, t0, t1, usd):        # mean one-way cost in %, one book per second
    k = B[s]; ts = np.array([x[0] for x in k]); out = []
    for t in np.arange(t0, t1):
        _, b, a = k[max(np.searchsorted(ts, t, "right") - 1, 0)]; m = mid(b, a); out.append((walk(a, usd) - walk(b, usd)) / 2 / m * 100)
    return np.mean(out)
T = pd.read_csv(F.DATA / "vest_trades.csv"); R, P = [], []
for s in sorted(B):
    g = T[(T.sym == s) & (T.q == 50)]; fee = g.fee.iloc[0]
    for u in USD:
        e, st, x = cost(s, at(9, 29), at(9, 30), u), cost(s, at(9, 30), at(9, 35), u), cost(s, at(9, 44), at(9, 45), u)
        c = 4 * fee + 2 * e + g.hits * st + (2 - g.hits) * x; n = g.gross - c; k = 3
        R.append(dict(sym=s, usd=u, gross=g.gross.mean(), entry=e, stop=st, exit=x, cost=c.mean(), net=n.mean(), t=n.mean() / n.std() * len(n) ** .5, h1=n[~g.h2].mean(), h2=n[g.h2].mean(), no_best3=n.drop(g.gross.nlargest(k).index).mean(), dd=(n.cumsum() - n.cumsum().cummax().clip(lower=0)).min()))
    # replay: the 10 first candles before today give the distance
    c15, end = {}, F.ms(day, 9, 15)
    while end > F.ms(day - dt.timedelta(25), 9, 0):          # pages of 500, backwards
        r = V.get("/v2/klines/history", symbol=f"{s}-USD-PERP", interval="15m", endTime=end); r = r if isinstance(r, list) else r["data"]
        if not r: break
        c15 |= {x[0]: [float(v) for v in x[1:5]] for x in r}; end = min(x[0] for x in r) - 1
    old = [d for d in F.days(day - dt.timedelta(25), day - dt.timedelta(1)) if F.ms(d, 9, 30) in c15][-10:]; assert len(old) == 10, (s, len(old))
    base = np.mean([c15[F.ms(d, 9, 30)][1] - c15[F.ms(d, 9, 30)][2] for d in old]); k = B[s]; ts = np.array([x[0] for x in k])
    i, j = np.searchsorted(ts, at(9, 29, 30), "right") - 1, np.searchsorted(ts, at(9, 45), "right") - 1; p = mid(*k[i][1:]); D = .16 * base
    for u in USD:
        tot, note = 0., []
        for side in (1, -1):
            ent = walk(k[i][2] if side > 0 else k[i][1], u); out = j
            for q in range(i, j + 1):
                m = mid(*k[q][1:])
                if (m <= p - D if side > 0 else m >= p + D): out = q; break
            ex = walk(k[out][1] if side > 0 else k[out][2], u); tot += side * (ex - ent) / p * 100 - 2 * fee
            stopped = out < j; note.append(("long" if side > 0 else "short") + (" stop " + dt.datetime.fromtimestamp(ts[out], F.NY).strftime("%H:%M:%S") + f" slip {side * (p - side * D - mid(*k[out][1:])) / p * 100:.3f}%" if stopped else " held"))
        P.append(dict(sym=s, usd=u, centre=round(p, 2), line_pct=D / p * 100, end_move=(mid(*k[j][1:]) / p - 1) * 100, result=tot, legs="; ".join(note), last_base_day=old[-1]))
print(day, "50% line, % of the size of one side, per morning"); print(pd.DataFrame(R).round(3).to_string(index=False)); print("\nreplay of this open"); print(pd.DataFrame(P).round(3).to_string(index=False))
