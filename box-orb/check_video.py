"""Check the video's claim (Nasdaq 2016-2026: 1,371 trades, 37% wins, +232R after cost, drawdown 26R; 41R without the
MA filter) on NQ futures 2016 to July 2025 and QQQ 2016 to January 2024. Main version = box_orb.pine defaults.
Data (git-ignored): data/nq from huggingface.co/datasets/mdelcristo/NQ-F_1min_OHLCV_Parquet (UTC),
data/qqq from huggingface.co/datasets/Maxim37/timeseries-1m-QQQ-10y (New York time).
Run: python -I box-orb/check_video.py"""
import glob
import os
import site
import sys

sys.path.append(site.getusersitepackages())
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)

import numpy as np
import pandas as pd

from backtest import run, to5

START = "2016-01-01"


def nq1():
    d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(os.path.join(HERE, "data", "nq", "*.parquet")))])
    d.index = pd.DatetimeIndex(d["timestamp"]).tz_localize("UTC")
    return d[["open", "high", "low", "close", "volume"]].set_axis(list("ohlcv"), axis=1).sort_index()


def qqq1():
    d = pd.read_parquet(os.path.join(HERE, "data", "qqq", "qqq.parquet"))
    d.index = pd.DatetimeIndex(pd.to_datetime(d["Timestamp"])).tz_localize("America/New_York")
    return d[["Open", "High", "Low", "Close", "Volume"]].set_axis(list("ohlcv"), axis=1).sort_index().tz_convert("UTC")


def quality(name, m):
    ny = m.index.tz_convert("America/New_York")
    hm = ny.hour * 60 + ny.minute
    print(f"\n== {name}: {ny[0]:%Y-%m-%d} to {ny[-1]:%Y-%m-%d}, {len(m)} minutes, duplicates {m.index.duplicated().sum()}, "
          f"bad candles {((m.h < m[['o', 'c']].max(axis=1)) | (m.l > m[['o', 'c']].min(axis=1))).sum()}")
    for lab, mon in (("winter", (1, 2)), ("summer", (6, 7))):
        s = m.v[ny.month.isin(mon)].groupby(hm[ny.month.isin(mon)]).sum()
        print(f"  busiest minutes {lab}:", [f"{x // 60:02d}:{x % 60:02d}" for x in s.nlargest(3).index])
    box = (hm >= 540) & (hm < 630)
    n = pd.Series(1, index=ny.date)[box].groupby(level=0).sum()
    n = n[[pd.Timestamp(x) >= pd.Timestamp(START) for x in n.index]]
    wk = pd.bdate_range(START, ny[-1].date())
    miss = [str(x.date()) for x in wk if x.date() not in n.index]
    print(f"  weekdays without any 9:00-10:30 candle: {len(miss)} of {len(wk)} per year", pd.Series([x[:4] for x in miss]).value_counts().sort_index().to_dict())
    print(f"  days with fewer than 80 of 90 minutes there: {(n < 80).sum()}")
    j = np.log(m.c).diff().abs()
    print("  biggest one-minute jumps:", [f"{i:%Y-%m-%d %H:%M} {100 * v:.1f}%" for i, v in j.nlargest(4).items()])


def stats(name, t, cost):
    r = t.r - cost(t) / t.risk
    eq = r.cumsum()
    dd = (eq.cummax().clip(lower=0) - eq).max()
    k = t.kind.value_counts()
    print(f"{name:32s} n={len(t):4d} win={100 * (r > 0).mean():4.1f}% target={k.get('target', 0):3d} stop={k.get('stop', 0):4d} time={k.get('time', 0):3d} "
          f"total={r.sum():+7.1f}R avg={r.mean():+.3f} (error {r.std() / len(r) ** 0.5:.3f}) maxDD={dd:5.1f}R | before cost {t.r.sum():+7.1f}R {t.r.mean():+.3f}")
    return r


def minute_exit(m, t, flip=False):
    """Replay every trade on 1-minute candles. flip = same moment and distances, other direction."""
    o, h, l, c = (m[k].to_numpy() for k in "ohlc")
    out = []
    for x in t.itertuples():
        a = m.index.searchsorted(x.t + pd.Timedelta(minutes=5))
        b = m.index.searchsorted(x.t.normalize() + pd.Timedelta(hours=16))
        p = -x.pos if flip else x.pos
        sl, tp = x.entry - p * x.risk, x.entry + 3 * p * x.risk
        if b <= a:
            out.append(0.0)
            continue
        hs = (l[a:b] <= sl) if p == 1 else (h[a:b] >= sl)
        ht = (h[a:b] >= tp) if p == 1 else (l[a:b] <= tp)
        i = hs.argmax() if hs.any() else 10 ** 9
        j = ht.argmax() if ht.any() else 10 ** 9
        if i <= j and i < 10 ** 9:
            px = min(o[a + i], sl) if p == 1 else max(o[a + i], sl)
        elif j < 10 ** 9:
            px = tp
        else:
            px = c[b - 1]
        out.append(p * (px - x.entry) / x.risk)
    return np.array(out)


if __name__ == "__main__":
    for name, load, cost in (("NQ futures (cost 1 point)", nq1, lambda t: 1.0), ("QQQ shares (cost 0.02%)", qqq1, lambda t: 0.0002 * t.entry)):
        m = load()
        m = m[~m.index.duplicated()]
        quality(name, m)
        df = to5(m)
        cut = lambda t: t[t.t >= pd.Timestamp(START, tz="America/New_York")].reset_index(drop=True)
        t = cut(run(df))
        r = stats("MAIN: filter, flat 16:00", t, cost)
        stats("no MA filter", cut(run(df, use_ma=False)), cost)
        stats("EMA", cut(run(df, ema=True)), cost)
        stats("no 16:00 exit", cut(run(df, flat=False)), cost)
        stats("no filter, no 16:00 exit", cut(run(df, use_ma=False, flat=False)), cost)
        stats("retry after filtered", cut(run(df, retry=True)), cost)
        yr = r.groupby(t.t.dt.year)
        print("  by year:", {int(y): f"{x.sum():+.1f}R/{len(x)}" for y, x in yr})
        half = t.t < pd.Timestamp("2021-01-01", tz="America/New_York")
        print(f"  2016-2020 {r[half].mean():+.3f} (error {r[half].std() / half.sum() ** 0.5:.3f}), from 2021 {r[~half].mean():+.3f} (error {r[~half].std() / (~half).sum() ** 0.5:.3f})")
        print("  buy / sell:", {k: f"{x.mean():+.3f}/{len(x)}" for k, x in r.groupby(t.pos)})
        e1, e2 = minute_exit(m, t), minute_exit(m, t, True)
        print(f"  before cost: 5m candles {t.r.mean():+.3f}, replayed on 1m {e1.mean():+.3f}, opposite direction {e2.mean():+.3f}, coin flip {(e1.mean() + e2.mean()) / 2:+.3f}")
        d = e1 - e2
        print(f"  signal direction minus opposite: {d.mean():+.3f} (error {d.std() / len(d) ** 0.5:.3f}); median stop {t.risk.median():.2f} points, {100 * (t.risk / t.entry).median():.2f}%")
        for k in (0, 0.5, 1, 1.5, 2, 3):
            f = k if "NQ" in name else k / 100 / 100 * t.entry
            rr = t.r - f / t.risk
            print(f"  cost {k} {'points' if 'NQ' in name else 'bp'}: {rr.sum():+.1f}R {rr.mean():+.3f}")
        t.assign(net=r).to_csv(os.path.join(HERE, "data", f"trades_{name[:3].strip()}.csv"), index=False)
