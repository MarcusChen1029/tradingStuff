"""Group C of SPEC.md: sweeps, breaks and fair value gaps at the Asian range, previous day and previous week.
Run: python flow-edges/smc.py dev [null|plant]   then   python flow-edges/smc.py exam   (finalists only, once)"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
import pandas as pd
from numba import njit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scalp"))
import scalp
from scalp import P

COST = dict(NQ=.0096, SPX=.0135, XAU=.0173, EURUSD=.0118, BTC=.0304)                       # % round trip, Vest 2026-12-30
LEVELS = {"AS": (15, 180, 660, 720), "PD": (15, 180, 900, 1005), "PW": (60, -360, 1005, 1005)}   # candle, entry from, entry until, flat at; minutes after New York midnight of the trading day
WAYS = ("sweep", "break", "sweep+FVG")


@njit(cache=True)
def run(o, h, l, c, i, last, side, stop, target, cost):
    """Enters at the open of minute i. Stop first when both are touched. Returns net % and the R multiple."""
    e = o[i]
    if (e - stop) * side <= 0:
        return np.nan, np.nan
    tp = e + side * target * abs(e - stop) if target > 0 else np.nan
    x = np.nan
    for j in range(i, last + 1):
        if (side > 0 and l[j] <= stop) or (side < 0 and h[j] >= stop):
            x = stop if (o[j] - stop) * side > 0 else o[j]
            break
        if target > 0 and ((side > 0 and h[j] >= tp) or (side < 0 and l[j] <= tp)):
            x = tp
            break
    if np.isnan(x):
        x = c[last]
    net = side * (x / e - 1) * 100 - cost
    return net, net / (abs(e - stop) / e * 100)


@njit(cache=True)
def limit(o, h, l, c, i, until, last, side, price, stop, target, cost):
    """Waits for the price to trade 0.002% through the limit. In the minute of the fill only the stop counts."""
    for j in range(i, min(until, last) + 1):
        if (side < 0 and h[j] > price * 1.00002) or (side > 0 and l[j] < price * .99998):
            r = abs(price - stop)
            tp, x = price + side * target * r, np.nan
            for k in range(j, last + 1):
                if (side > 0 and l[k] <= stop) or (side < 0 and h[k] >= stop):
                    x = stop if k == j or (o[k] - stop) * side > 0 else o[k]
                    break
                if k > j and ((side > 0 and h[k] >= tp) or (side < 0 and l[k] <= tp)):
                    x = tp
                    break
            if np.isnan(x):
                x = c[last]
            net = side * (x / price - 1) * 100 - cost
            return net, net / (r / price * 100)
    return np.nan, np.nan


def frame(d, minutes):
    """Candles of `minutes` with the index of the first 1-minute row after each candle, and the 14-candle average true range."""
    k = d.t.values // (60 * minutes)
    s = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    b = pd.DataFrame(dict(t=k[s] * 60 * minutes, o=d.o.values[s], h=np.maximum.reduceat(d.h.values, s), l=np.minimum.reduceat(d.l.values, s), c=np.r_[d.c.values[s[1:] - 1], d.c.values[-1]], nxt=np.r_[s[1:], len(d)]))
    pc = b.c.shift().fillna(b.o)
    b["atr"] = (np.maximum(b.h, pc) - np.minimum(b.l, pc)).rolling(14).mean()
    return b


def trades(d, m):
    """All trades of all rules: level, way, side, trading day, net %, R, with the daily trend or not."""
    ny = pd.DatetimeIndex(pd.to_datetime(d.t.values, unit="s", utc=True)).tz_convert("America/New_York").tz_localize(None)
    d = d.assign(day=(ny + pd.Timedelta(hours=6)).normalize(), mn=ny.hour * 60 + ny.minute)
    d["mn"] = np.where(d.mn >= 1080, d.mn - 1440, d.mn)                                    # minutes from midnight of the trading day, 18:00 = -360
    d = d[d.mn < 1020].reset_index(drop=True)                                              # 17:00-18:00 is the break
    O, H, L, C, T = (d[k].values for k in ("o", "h", "l", "c", "t"))
    g = d.groupby("day")
    D = g.agg(h=("h", "max"), l=("l", "min"), c=("c", "last"), n=("c", "size"))
    D = D[D.n >= 300]                                                                      # leaves out holiday stubs
    up = np.sign(D.c - D.c.rolling(20).mean()).shift()
    asia = d[d.mn < 180].groupby("day").agg(h=("h", "max"), l=("l", "min"), n=("c", "size"))
    asia = asia[asia.n >= 120]
    week = D.index.to_period("W-SUN")
    W = D.groupby(week).agg(h=("h", "max"), l=("l", "min"))
    first, mn, days = {k: int(v[0]) for k, v in g.indices.items()}, d.mn.values, d.day.values
    F = {k: frame(d, k) for k in (15, 60)}
    out = []
    for name, (size, a, z, flat) in LEVELS.items():
        b = F[size]
        bo = np.searchsorted(T, b.t.values)                                                # first minute row of each candle
        bday, bmn = days[bo], mn[bo]
        bh, bl, bc, atr, nxt = b.h.values, b.l.values, b.c.values, b.atr.values, b.nxt.values
        if name == "PW":
            spans = [(w, D.index[week == w]) for w in W.index[1:]]
        else:
            spans = [(x, D.index[[i]]) for i, x in enumerate(D.index)]
        for key, span in spans:
            if name == "AS":
                if span[0] not in asia.index:
                    continue
                lv = asia.loc[span[0]]
            elif name == "PD":
                i = D.index.get_loc(span[0])
                if i == 0:
                    continue
                lv = D.iloc[i - 1]
            else:
                if key - 1 not in W.index:
                    continue
                lv, span = W.loc[key - 1], span[span.dayofweek <= 4]
                if not len(span):
                    continue
            s0 = np.searchsorted(bday, span[0].to_datetime64())
            s1 = np.searchsorted(bday, span[-1].to_datetime64(), side="right")
            win = [i for i in range(s0, s1) if (bmn[i] >= a or bday[i] != span[0]) and (bmn[i] + size <= z or bday[i] != span[-1])]
            r0, r1 = np.searchsorted(days, span[-1].to_datetime64()), np.searchsorted(days, span[-1].to_datetime64(), side="right")
            last = r0 + np.searchsorted(mn[r0:r1], flat) - 1                               # the last minute before the time to be flat
            if len(win) < 2 or last <= nxt[win[0]]:
                continue
            for up_side, level in ((1, lv.h), (-1, lv.l)):
                ext, swept = level, None
                for n, i in enumerate(win):
                    edge = bh[i] if up_side > 0 else bl[i]
                    ext = max(ext, edge) if up_side > 0 else min(ext, edge)
                    if np.isnan(atr[i]) or nxt[i] >= last:
                        continue
                    if (bc[i] - level) * up_side > 0:                                       # the first close outside: break, and no sweep afterwards
                        out.append((name, "break", up_side, days[nxt[i]], *run(O, H, L, C, nxt[i], last, up_side, bc[i] - up_side * 2 * atr[i], 0., COST[m])))
                        break
                    if (edge - level) * up_side > 0 and swept is None:
                        swept, stop = i, ext + up_side * .1 * atr[i]
                        out.append((name, "sweep", -up_side, days[nxt[i]], *run(O, H, L, C, nxt[i], last, -up_side, stop, 2., COST[m])))
                if swept is not None:
                    for k in range(swept + 1, min(swept + 9, win[-1] + 1)):
                        gap = bl[k - 2] - bh[k] if up_side > 0 else bl[k] - bh[k - 2]
                        if gap > 0 and nxt[k] < last:
                            mid = (bl[k - 2] + bh[k]) / 2 if up_side > 0 else (bl[k] + bh[k - 2]) / 2
                            if (stop - mid) * up_side > 0:
                                until = nxt[min(k + 8, len(nxt) - 1)] - 1
                                out.append((name, "sweep+FVG", -up_side, days[nxt[k]], *limit(O, H, L, C, nxt[k], until, last, -up_side, mid, stop, 2., COST[m])))
                            break
    t = pd.DataFrame(out, columns=["level", "way", "side", "day", "net", "R"]).dropna()
    t["with"] = t.side.values == up.reindex(t.day).values
    return t


def cells(t, split=None):
    rows = []
    for f in (False, True):
        for (a, b), x in t[t["with"] | (not f)].groupby(["level", "way"]):
            y = x.groupby("day").net.mean()
            r = dict(level=a, way=b, trend=f, n=len(x), net=x.net.mean(), R=x.R.mean(), win=(x.net > 0).mean() * 100, t=y.mean() / y.std() * len(y) ** .5)
            if split is not None:
                r["first"], r["second"] = x[x.day < split].net.mean(), x[x.day >= split].net.mean()
            rows.append(r)
    return rows


def main():
    mode, extra = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    if mode == "dev":
        rows = []
        for m in COST:
            d = scalp.load(m, P[m][2])
            if extra:
                d = scalp.scramble(d)
            if extra == "plant":                                                           # lifts the prices for 3 hours after every 15-minute candle that dips under the Asian low and closes back
                d = plant(d)
            rows += [dict(market=m, **r) for r in cells(trades(d, m), pd.Timestamp(P[m][1]))]
        t = pd.DataFrame(rows)
        t["pass"] = (t.n >= 100) & (t.t >= 2) & (t["first"] > 0) & (t["second"] > 0)
        print(t.sort_values("t", ascending=False).round(3).to_string(index=False))
        print(f"{len(t)} cells, above zero {(t.net > 0).sum()}, t >= 2: {(t.t >= 2).sum()}, t <= -2: {(t.t <= -2).sum()}, pass {t['pass'].sum()}, average R {t.R.mean():.3f}")
        if not extra:
            t.round(4).to_csv(HERE / "smc_dev.csv", index=False)
            (HERE / "smc_final.json").write_text(t[t["pass"]].sort_values("t", ascending=False).head(10)[["market", "level", "way", "trend"]].to_json(orient="records", indent=0))
    else:
        if (HERE / "smc_exam.csv").exists():
            sys.exit("the exam has been opened already")
        fin, rows = json.loads((HERE / "smc_final.json").read_text()), []
        for m in {f["market"] for f in fin}:
            t = trades(scalp.load(m, P[m][3]), m)
            for r in cells(t[t.day >= P[m][2]]):
                if any((f["market"], f["level"], f["way"], f["trend"]) == (m, r["level"], r["way"], r["trend"]) for f in fin):
                    rows.append(dict(market=m, **r))
        t = pd.DataFrame(rows)
        t.round(4).to_csv(HERE / "smc_exam.csv", index=False)
        print(t.round(3).to_string(index=False))


def plant(d):
    ny = pd.DatetimeIndex(pd.to_datetime(d.t.values, unit="s", utc=True)).tz_convert("America/New_York").tz_localize(None)
    day, mn = (ny + pd.Timedelta(hours=6)).normalize(), ny.hour * 60 + ny.minute
    b = frame(d, 15)
    low = pd.Series(np.where((mn >= 1080) | (mn < 180), d.l.values, np.nan)).groupby(day).min()
    first = np.r_[0, b.nxt.values[:-1]]
    lv, bm = low.reindex(day[first]).values, mn[first]
    add = np.zeros(len(d))
    for i in np.flatnonzero((b.l.values < lv) & (b.c.values > lv) & (bm >= 180) & (bm < 645)):
        add[b.nxt.values[i] + 1:b.nxt.values[i] + 181] += .15 / 180 / 100
    f = np.exp(np.cumsum(add))
    return d.assign(**{k: d[k] * f for k in "ohlc"})


if __name__ == "__main__":
    main()
