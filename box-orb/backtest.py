"""Same rules as box_orb.pine on local price files, 5-minute candles. Run: python box-orb/backtest.py"""
import glob
import lzma
import os

import numpy as np
import pandas as pd

BS = r"C:\Users\user\Desktop\black scholes\analysis\data\intraday"
WT = r"C:\Users\user\Desktop\trading stuff\.claude\worktrees\coinglass-signals\my-pullback\data"
REC = np.dtype([("s", ">i4"), ("o", ">i4"), ("c", ">i4"), ("l", ">i4"), ("h", ">i4"), ("v", ">f4")])


def to5(df):
    g = df.resample("5min")
    out = pd.DataFrame({"o": g["o"].first(), "h": g["h"].max(), "l": g["l"].min(), "c": g["c"].last()})
    return out.dropna()


def nasdaq_cfd():
    parts = []
    for f in sorted(glob.glob(os.path.join(BS, "raw", "dukascopy", "USATECHIDXUSD", "*", "*_BID.bi5"))):
        raw = open(f, "rb").read()
        if not raw:
            continue
        a = np.frombuffer(lzma.decompress(raw), dtype=REC)
        day = pd.Timestamp(f"{os.path.basename(os.path.dirname(f))}-{os.path.basename(f)[:5]}", tz="UTC")
        d = pd.DataFrame({k: a[k].astype(float) / 1000 for k in "ohlc"}, index=day + pd.to_timedelta(a["s"].astype(int), unit="s"))
        parts.append(d[a["v"].astype(float) > 0])
    return to5(pd.concat(parts).sort_index())


def sp500_cfd():
    parts = []
    for f in sorted(glob.glob(os.path.join(BS, "bars", "USA500", "*.npz"))):
        z = np.load(f)
        keep = z["v"] > 0
        parts.append(pd.DataFrame({k: z[k][keep] for k in "ohlc"}, index=pd.to_datetime(z["t"][keep], unit="s", utc=True)))
    return to5(pd.concat(parts).sort_index())


def qqq_perp():
    d = pd.read_csv(os.path.join(WT, "QQQ_5m.csv"))
    d.index = pd.to_datetime(d["ts"], unit="ms", utc=True)
    return d.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c"})[list("ohlc")].sort_index()


def run(df, use_ma=True, ema=False, flat=True, retry=False, rr=3.0, c15=None, step=5):
    """c15 = longer 15-minute closes for the averages; step = candle length in minutes."""
    if c15 is None:
        c15 = df["c"].resample("15min").last().dropna()
    ma = (lambda n: c15.ewm(span=n, adjust=False).mean().where(np.arange(len(c15)) >= n)) if ema else (lambda n: c15.rolling(n).mean())
    # Value of the last closed 15-minute candle, as in the Pine script.
    trend = (ma(50) - ma(200)).shift(1).reindex(df.index.floor("15min")).to_numpy()
    ny = df.index.tz_convert("America/New_York")
    hm = np.asarray(ny.hour * 60 + ny.minute)
    day = np.asarray(ny.year * 10000 + ny.month * 100 + ny.day)
    wk = np.asarray(ny.dayofweek) < 5
    o, h, l, c = (df[k].to_numpy() for k in "ohlc")
    pos, done, hi, lo, out = 0, False, np.nan, np.nan, []
    for i in range(1, len(df)):
        new = day[i] != day[i - 1]
        if pos:
            px, kind = None, ""
            if flat and (new or hm[i] >= 960):
                px, kind = c[i - 1], "time"
            elif (l[i] <= sl) if pos == 1 else (h[i] >= sl):
                px, kind = (min(o[i], sl) if pos == 1 else max(o[i], sl)), "stop"
            elif (h[i] >= tp) if pos == 1 else (l[i] <= tp):
                px, kind = tp, "target"
            elif flat and hm[i] + step >= 960:
                px, kind = c[i], "time"
            if px is not None:
                risk = abs(en - sl)
                out.append((t0, pos, en, sl, tp, px, kind, pos * (px - en) / risk, risk))
                pos = 0
        if new:
            hi, lo, done = np.nan, np.nan, False
        if wk[i] and 540 <= hm[i] < 570:
            hi, lo = np.fmax(hi, h[i]), np.fmin(lo, l[i])
        if wk[i] and 570 <= hm[i] < 630 and hi == hi and not done and pos == 0:
            s = 1 if c[i] > hi else -1 if c[i] < lo else 0
            if s:
                ok = not use_ma or s * trend[i] > 0
                done = ok or not retry
                if ok:
                    pos, en, sl, t0 = s, c[i], (lo if s == 1 else hi), ny[i]
                    tp = en + s * rr * abs(en - sl)
    return pd.DataFrame(out, columns=["t", "pos", "entry", "stop", "target", "exit", "kind", "r", "risk"])


def line(name, t, cost):
    r = t["r"] - cost(t) / t["risk"]
    eq = r.cumsum()
    dd = (eq.cummax().clip(lower=0) - eq).max()
    k = t["kind"].value_counts()
    print(f"{name:34s} n={len(t):4d} win={100 * (r > 0).mean():4.1f}% target={k.get('target', 0):3d} stop={k.get('stop', 0):3d} time={k.get('time', 0):3d} "
          f"total={r.sum():+7.1f}R avg={r.mean():+.3f}R se={r.std() / len(r) ** 0.5:.3f} before cost={t['r'].mean():+.3f}R maxDD={dd:.1f}R")


if __name__ == "__main__":
    SETS = {
        "Nasdaq-100 CFD (cost 1.5 pt)": (nasdaq_cfd, lambda t: 1.5),
        "QQQ OKX perpetual (cost 0.1%)": (qqq_perp, lambda t: 0.001 * t["entry"]),
        "S&P 500 CFD (cost 0.6 pt)": (sp500_cfd, lambda t: 0.6),
    }
    VARS = {
        "video rules + flat 16:00": {},
        "no MA filter": {"use_ma": False},
        "EMA instead of SMA": {"ema": True},
        "no 16:00 exit": {"flat": False},
        "retry after filtered breakout": {"retry": True},
    }
    here = os.path.dirname(os.path.abspath(__file__))
    for name, (load, cost) in SETS.items():
        df = load()
        days = df.index.tz_convert("America/New_York").normalize().nunique()
        print(f"\n{name}: {df.index[0]:%Y-%m-%d} to {df.index[-1]:%Y-%m-%d}, {days} days with candles")
        for v, kw in VARS.items():
            line(v, run(df, **kw), cost)
        t = run(df)
        r = t["r"] - cost(t) / t["risk"]
        print("  by year:", {int(y): f"{x.sum():+.1f}R/{len(x)}" for y, x in r.groupby(t["t"].dt.year)})
        print("  buy / sell:", {k: f"{x.mean():+.3f}R/{len(x)}" for k, x in r.groupby(t["pos"])})
        if name.startswith("Nasdaq"):
            t.tail(12).to_csv(os.path.join(here, "last_trades.tmp.csv"), index=False)
            print(t.tail(6).to_string())
