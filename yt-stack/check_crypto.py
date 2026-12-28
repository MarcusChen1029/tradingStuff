"""Two checks before the exam: (1) the same rules on shuffled bars must earn nothing; (2) trades recomputed from raw 5-minute files."""
import numpy as np, pandas as pd
import crypto as C, engine as E
rng = np.random.default_rng(7)
res = {}
for coin in C.OLD:
    for h in (4, 8, 1):
        b, _ = C.bars(coin, h)
        for rep in range(4):
            p = rng.permutation(len(b))
            r = (b.close / b.close.shift()).fillna(1).to_numpy()[p]
            r = np.exp(np.log(r) - np.log(r).mean())
            x = pd.DataFrame(index=b.index)
            x["close"] = 100 * np.cumprod(r)
            x["open"] = x.close.shift().fillna(100)
            for k in ("high", "low"):
                x[k] = x.close * (b[k] / b.close).to_numpy()[p]
            x["high"], x["low"] = x.max(axis=1), x[["open", "low", "close"]].min(axis=1)
            for k in ("oi", "lsr", "fund", "buy", "sell", "vol"):
                x[k] = b[k].to_numpy()
            size = (0.3 / (x.close.pct_change().rolling(720 // h).std() * (8760 / h) ** 0.5)).clip(upper=1)
            for n in (k for k, v in C.HOURS.items() if v == h):
                g = C.rules(x, n); no = pd.Series(False, x.index)
                le, se = g.get("le", no), g.get("se", no)
                rest = {k: g[k] for k in ("stop", "trail", "pct", "bars", "atr") if k in g}
                q, _, _ = E.sim(x, le, se, g.get("lx", no) | se, g.get("sx", no) | le, 0, size=size, first=720 // h * 4, **rest)
                res.setdefault(n, []).append(E.stats(pd.Series(q, x.index).groupby(x.index.normalize()).sum())["t"])
print("shuffled bars, no cost: mean t per strategy", {k: round(float(np.mean(v)), 2) for k, v in res.items()}, "| all", round(float(np.mean(sum(res.values(), []))), 2))

# independent recount of S4 (4h averages, 8% stop) and S10 (crowd extreme, 3 days) from the 5-minute file
def raw(coin):
    k = pd.read_parquet(C.OLD_DIR / "data" / f"{coin}_k5.parquet").set_index("t")
    f = pd.read_parquet(C.OLD_DIR / "data" / f"{coin}_funding.parquet").set_index("t").last_funding_rate
    m = pd.read_parquet(C.OLD_DIR / "data" / f"{coin}_metrics.parquet").set_index("t")
    return k, f, m[m.sum_open_interest > 0]
for coin in ("ETHUSDT", "SOLUSDT", "DOGEUSDT"):
    k, f, m = raw(coin)
    c4 = k.close.resample("4h").last().ffill()
    a, s = c4.rolling(50).mean(), c4.rolling(200).mean()
    mine, t = [], pd.Timestamp("2022-03-01")
    ups = c4.index[(a > s) & (a.shift() <= s.shift())]
    for u in ups:
        e = u + pd.Timedelta(hours=4)
        if e < t or e > k.index[-1]: continue
        dn = c4.index[(c4.index >= u) & (a < s).to_numpy()]
        out = dn[0] + pd.Timedelta(hours=4) if len(dn) else k.index[-1]
        px, seg = k.open[e], k[(k.index >= e) & (k.index < out)]
        hit = seg.index[seg.low <= px * 0.92]
        if len(hit): out, x = hit[0], min(px * 0.92, seg.open[hit[0]])
        else: x = k.open[out] if out in k.index else k.close.iloc[-1]
        mine.append((e, x / px - 1 - 0.0014 - f[(f.index > e) & (f.index <= out)].sum()))
        t = out
    _, _, tr, _ = C.one(coin)
    for nm in ("S4",):
        th = [(z[0], z[2]) for z in tr[nm]]
        both = {x: y for x, y in th}
        same = [abs(both[e] - p) for e, p in mine if e in both]
        print(coin, nm, "trades", len(th), "recount", len(mine), "same entry", len(same), "| avg %.4f vs %.4f | largest gap %.4f" % (np.mean([p for _, p in th]), np.mean([p for _, p in mine]), max(same)))
    d = m.count_long_short_ratio.groupby(m.index.normalize()).apply(lambda q: q[q.index <= q.index[0].normalize() + pd.Timedelta(hours=23, minutes=55)].iloc[-1])
    lo, hi = d.rolling(30).min().shift(), d.rolling(30).max().shift()
    mine, t = [], pd.Timestamp("2022-03-01")
    for day in d.index:
        sd = 1 if d[day] < lo[day] else -1 if d[day] > hi[day] else 0
        e = day + pd.Timedelta(days=1)
        if sd: mine.append((e, sd))
    th = [(z[0], z[1]) for z in tr["S10"]]
    print(coin, "S10 trades", len(th), "whose entry day and side are also a raw signal:", len(set(th) & set(mine)))
# the recount above holds a fixed number of coins; the engine keeps a fixed share of the account. Same convention -> same number?
for coin in ("ETHUSDT", "SOLUSDT", "DOGEUSDT"):
    k, f, _ = raw(coin)
    c4, h4 = k.close.resample("4h").last().ffill(), pd.Timedelta(hours=4)
    a, s = c4.rolling(50).mean(), c4.rolling(200).mean()
    _, _, tr, _ = C.one(coin)
    gaps = []
    for e, _, p in tr["S4"]:
        dn = c4.index[(c4.index >= e) & (a < s).to_numpy()]
        out = dn[0] + h4 if len(dn) else k.index[-1]
        px, seg = k.open[e], k[(k.index >= e) & (k.index < out)]
        hit = seg.index[seg.low <= px * 0.92]
        if len(hit):
            out = hit[0].floor("4h"); x = min(px * 0.92, k.open[out])
        else:
            x = k.open[out] if out in k.index else k.close.iloc[-1]
        path = np.r_[px, c4[(c4.index >= e) & (c4.index < out)].to_numpy(), x]
        gaps.append(abs((path[1:] / path[:-1] - 1).sum() - 0.0014 - f[(f.index > e) & (f.index <= (out + h4 if len(hit) else out))].sum() - p))
    print(coin, "S4 same convention: trades", len(gaps), "largest gap %.5f" % max(gaps))
