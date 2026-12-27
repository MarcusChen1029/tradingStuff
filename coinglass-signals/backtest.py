"""Backtest of the entries and exits fixed in SPEC.md. Usage: python backtest.py [--sealed CELL ...]"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

HERE = pathlib.Path(__file__).parent
DATA = HERE / "data"
COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
PERIODS = {"discovery": ("2022-01-01", "2024-07-01"), "validation": ("2024-07-01", "2026-01-01"),
           "sealed": ("2026-01-01", "2026-12-26")}
SIDE_COST = 0.0007
M5 = 300_000
EXITS = {"X1": dict(stop=1.5, target=3.0, trail=None, bars=24),
         "X2": dict(stop=2.0, target=None, trail=3.0, bars=120),
         "X3": dict(stop=3.0, target=None, trail=None, bars=12)}
LEVERAGES, MMR, BIN = (10, 25, 50, 100), 0.004, 0.001


def ms(s):
    return s.astype("datetime64[ms]").astype("int64").to_numpy()


def load(coin, hours):
    """Bars of `hours` with the CoinGlass-type columns, plus the 5-minute path inside each bar."""
    step = hours * 12
    k = pd.read_parquet(DATA / f"{coin}_k5.parquet")
    t5 = ms(k.t)
    grid = np.arange(t5[0] - t5[0] % (hours * 3_600_000), t5[-1] + M5, M5)
    k = k.drop(columns="t").set_index(t5).reindex(grid)
    k["close"] = k.close.ffill()
    for c in ("open", "high", "low"):
        k[c] = k[c].fillna(k.close)
    k = k.fillna(0)
    k = k.iloc[: len(k) // step * step]
    a = {c: k[c].to_numpy().reshape(-1, step) for c in k}
    b = pd.DataFrame({"t": grid[: len(k)].reshape(-1, step)[:, 0], "open": a["open"][:, 0], "high": a["high"].max(1),
                      "low": a["low"].min(1), "close": a["close"][:, -1], "vol": a["volume"].sum(1),
                      "buy": a["taker_buy_volume"].sum(1)})
    b["sell"] = b.vol - b.buy
    close_ms = b.t.to_numpy() + hours * 3_600_000
    m = pd.read_parquet(DATA / f"{coin}_metrics.parquet")
    m = m[m.sum_open_interest > 0]
    tm = ms(m.t)
    j = np.searchsorted(tm, close_ms - M5, side="right") - 1
    ok = (j >= 0) & (close_ms - tm[np.maximum(j, 0)] <= 3_600_000 + M5)
    for new, old in (("oi", "sum_open_interest"), ("lsr", "count_long_short_ratio"), ("top", "sum_toptrader_long_short_ratio")):
        v = m[old].to_numpy(float)[np.maximum(j, 0)]
        b[new] = pd.Series(np.where(ok & (v > 0), v, np.nan)).ffill(limit=max(1, 24 // hours))
    f = pd.read_parquet(DATA / f"{coin}_funding.parquet")
    tf = ms(f.t)
    j = np.searchsorted(tf, close_ms - 1, side="right") - 1
    b["fund"] = np.where(j >= 0, f.last_funding_rate.to_numpy()[np.maximum(j, 0)], np.nan)
    path = {c: a[c] for c in ("open", "high", "low", "close")}
    return b, path, (tf, f.last_funding_rate.to_numpy())


def z(x, n=200):
    r = x.rolling(n, min_periods=n)
    return (x - r.mean()) / r.std(ddof=0).replace(0, np.nan)


def pools(b):
    """Estimated liquidation pools: OI added in a bar is spread over leverages; returns the size swept per bar."""
    c, h, l = (b[x].to_numpy() for x in ("close", "high", "low"))
    add = b.oi.diff().clip(lower=0).fillna(0).to_numpy()
    base = np.log(l.min() * 0.8)
    size = int((np.log(h.max() * 1.3) - base) / BIN) + 2
    lo, sh = np.zeros(size), np.zeros(size)
    swept_long, swept_short = np.zeros(len(b)), np.zeros(len(b))
    for i in range(len(b)):
        a, z_ = int((np.log(l[i]) - base) / BIN), int((np.log(h[i]) - base) / BIN)
        # a long pool is hit from above, a short pool from below; everything the bar passed is gone
        swept_long[i], swept_short[i] = lo[a:].sum(), sh[: z_ + 1].sum()
        lo[a:] = 0
        sh[: z_ + 1] = 0
        if add[i] > 0:
            for lev in LEVERAGES:
                w = add[i] / len(LEVERAGES) / 2
                lo[int((np.log(c[i] * (1 - 1 / lev + MMR)) - base) / BIN)] += w
                sh[int((np.log(c[i] * (1 + 1 / lev - MMR)) - base) / BIN)] += w
        lo *= 0.999
        sh *= 0.999
    return swept_long, swept_short


def signals(b):
    c, h, l = b.close, b.high, b.low
    pc = c.shift()
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    b["atr"] = atr
    move, oi3, oi12 = (c - c.shift(3)) / atr, z(b.oi.pct_change(3, fill_method=None)), z(b.oi.pct_change(12, fill_method=None))
    delta = b.buy - b.sell
    d12 = delta.rolling(12).sum()
    d48 = z(delta.rolling(48).sum() / b.vol.rolling(48).sum())
    hi, lo = h.rolling(48).max().shift(), l.rolling(48).min().shift()
    lsr, top, fz = z(b.lsr), z(b.top), z(b.fund)
    e20, e50 = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    gap = top - lsr
    sl, ss = pools(b)
    ql, qs = (pd.Series(x).rolling(500, min_periods=300).quantile(0.95).shift() for x in (sl, ss))
    pos = (c - l) / (h - l).replace(0, np.nan)
    fresh = lambda s: s & ~s.shift(fill_value=False)
    s = {
        "A": ((move <= -2) & (oi3 <= -2), (move >= 2) & (oi3 <= -2)),
        "A0": (move <= -2, move >= 2),
        "B": ((c > hi) & (oi12 >= 1) & (d12 > 0), (c < lo) & (oi12 >= 1) & (d12 < 0)),
        "B0": (c > hi, c < lo),
        "C": ((lsr <= -2) & (fz <= -1) & (c > e20), (lsr >= 2) & (fz >= 1) & (c < e20)),
        "D": (fresh((gap >= 2.5) & (c > e50)), fresh((gap <= -2.5) & (c < e50))),
        "E": ((sl > 0) & (sl >= ql) & (pos >= 0.5), (ss > 0) & (ss >= qs) & (pos <= 0.5)),
        "F": ((l < lo) & (d48 >= 1), (h > hi) & (d48 <= -1)),
    }
    return {k: (x.fillna(False).to_numpy(), y.fillna(False).to_numpy()) for k, (x, y) in s.items()}


def trades(b, path, funding, sig, side, ex, hours):
    """One position at a time. Returns entry time, net R, net %, bars held, exit reason."""
    o5, h5, l5, c5 = (path[x] for x in ("open", "high", "low", "close"))
    t, atr, hi, lo = (b[x].to_numpy() for x in ("t", "atr", "high", "low"))
    tf, fr = funding
    out, free, n, step_ms = [], 0, len(b), hours * 3_600_000
    for i in np.flatnonzero(sig):
        if i < free or i + 1 >= n or not atr[i] > 0:
            continue
        e = i + 1
        entry, risk = o5[e, 0], ex["stop"] * atr[i]
        stop = entry - side * risk
        target = entry + side * ex["target"] * atr[i] if ex["target"] else None
        best, price, why, j, k = entry, None, "time", e, 0
        while j < n and j - e < ex["bars"]:
            adverse = l5[j] <= stop if side > 0 else h5[j] >= stop
            ks = int(adverse.argmax()) if adverse.any() else 10_000
            kt = 10_000
            if target is not None:
                good = h5[j] >= target if side > 0 else l5[j] <= target
                kt = int(good.argmax()) if good.any() else 10_000
            if ks <= kt and ks < 10_000:
                price, why, k = (min if side > 0 else max)(stop, o5[j, ks]), "stop", ks
                break
            if kt < 10_000:
                price, why, k = target, "target", kt
                break
            if ex["trail"]:
                best = max(best, hi[j]) if side > 0 else min(best, lo[j])
                new = best - side * ex["trail"] * atr[j]
                stop = max(stop, new) if side > 0 else min(stop, new)
            j += 1
        if price is None:
            if j >= n:
                break  # still open when the data ends
            j -= 1
            price, k = c5[j, -1], hours * 12 - 1
        t0, t1 = t[e], t[j] + (k + 1) * M5
        a, z_ = np.searchsorted(tf, [t0, t1], side="right")
        net = side * (price / entry - 1) - 2 * SIDE_COST - side * fr[a:z_].sum()
        out.append((t0, net * entry / risk, net, j - e + 1, why))
        free = j
    return pd.DataFrame(out, columns=["t", "R", "pct", "bars", "why"])


def score(d):
    """Mean net R with a t value clustered by calendar week."""
    if len(d) < 5:
        return dict(n=len(d))
    x = d.R - d.R.mean()
    g = x.groupby(d.t // (7 * 86_400_000)).sum()
    se = np.sqrt((g ** 2).sum() * len(g) / max(1, len(g) - 1)) / len(d)
    by = d.groupby("coin").R.agg(["mean", "count"])
    return dict(n=len(d), R=float(d.R.mean()), t=float(d.R.mean() / se), pct=float(d.pct.mean() * 100),
                win=float((d.pct > 0).mean() * 100), pos=int((by["mean"] > 0).sum()),
                coins={c[:-4]: [round(float(r["mean"]), 3), int(r["count"])] for c, r in by.iterrows()})


def cut(d, period):
    a, z_ = (pd.Timestamp(x).value // 10**6 for x in PERIODS[period])
    return d[(d.t >= a) & (d.t < z_)]


def run():
    cells = {}
    for hours in (1, 4):
        for coin in COINS:
            b, path, funding = load(coin, hours)
            sig = signals(b)
            for name, pair in sig.items():
                for side, s in zip((1, -1), pair):
                    for x, ex in EXITS.items():
                        d = trades(b, path, funding, s, side, ex, hours)
                        d["coin"] = coin
                        cells.setdefault(f"{name} {'long' if side > 0 else 'short'} {hours}h {x}", []).append(d)
            print("done", coin, f"{hours}h", len(b), "OI missing %.2f%%" % (b.oi.isna().mean() * 100), flush=True)
    return {k: pd.concat(v, ignore_index=True) for k, v in cells.items()}


def main():
    import pickle
    cache = DATA / "cells.pkl"
    if "--sealed" in sys.argv:
        cells = pickle.loads(cache.read_bytes())
        for name in sys.argv[sys.argv.index("--sealed") + 1:]:
            print("SEALED", name, json.dumps(score(cut(cells[name], "sealed"))))
        return
    cells = run()
    cache.write_bytes(pickle.dumps(cells))
    rows = []
    for name, d in cells.items():
        a, v = score(cut(d, "discovery")), score(cut(d, "validation"))
        p1 = a["n"] >= 100 and a["R"] > 0 and a["t"] >= 2 and a["pos"] >= 4
        p2 = v["n"] >= 5 and v["R"] > 0 and v["t"] >= 1.5 and v["pos"] >= 4
        both = score(pd.concat([cut(d, "discovery"), cut(d, "validation")]))
        rows.append(dict(cell=name, p1=bool(p1), p2=bool(p2), discovery=a, validation=v, both=both))
    rows.sort(key=lambda r: -r["both"].get("t", -99))
    (HERE / "results.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    f = lambda s: f"{s['n']:5d} {s.get('R', 0):+.3f} t{s.get('t', 0):+5.2f} win{s.get('win', 0):3.0f} {s.get('pos', 0)}/6"
    print(f"{'cell':18} {'discovery':33} | {'validation':33} | both")
    for r in rows:
        print(f"{r['cell']:18} {f(r['discovery'])} | {f(r['validation'])} | {f(r['both'])} {'P1' if r['p1'] else ''} {'P2' if r['p2'] else ''}")


if __name__ == "__main__":
    main()
