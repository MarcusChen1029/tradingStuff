"""How big a position in the index: yearly return and deepest fall by size. No strategy. Added 2026-12-30.
Price index (what a Vest index perpetual follows, no dividends), daily closes, falls measured at the day's low.
A: size set back to x% of the account at the first close of every month. B: opened once, held 252 days, never changed.
Costs: Vest taker fee plus half the measured spread on what is traded; funding 0% (Vest's base rate for indices) or 5% a year.
The account is lost when it is worth less than 1% of the position (Vest: half of the margin at 50x NAS100; at 75x SP500 it is 0.67%).
Cash earns nothing.
Run: python size_table.py"""
import json
import os
import urllib.request

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0]
IDX = {"NAS100": ("^NDX", "NASDAQ"), "SP500": ("^GSPC", "SP500")}
KEEP = 0.01


def bars(s):
    p = f"{HERE}/data/yahoo/{s}_ohlc.csv"
    if not os.path.exists(p):
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?period1=-1420000000&period2=1798675200&interval=1d"
        r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60))["chart"]["result"][0]
        t = (pd.Timestamp("1970-01-01") + pd.to_timedelta(np.array(r["timestamp"], float) + r["meta"]["gmtoffset"], unit="s")).normalize()
        q = r["indicators"]["quote"][0]
        pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close")}, t).dropna().to_csv(p)
    d = pd.read_csv(p, index_col=0, parse_dates=True)
    d = d[~d.index.duplicated()].sort_index()
    d["low"] = d[["low", "close"]].min(axis=1)
    return d


def monthly(d, x, cost, fund):
    """Account value at each close and at each day's low, starting at 1."""
    c, lo, m = d.close.to_numpy(), d.low.to_numpy(), d.index.month.to_numpy()
    days = np.r_[0, np.diff(d.index.to_numpy()).astype("timedelta64[D]").astype(float)]
    w, wl = np.zeros(len(c)), np.zeros(len(c))
    cash = 1 - x * cost
    n = x / c[0]                                               # units; value = cash + n * (close - entry), kept as cash + n * close
    cash -= x
    w[0] = wl[0] = cash + x
    for i in range(1, len(c)):
        cash -= n * c[i - 1] * fund * days[i] / 365
        wl[i], w[i] = cash + n * lo[i], cash + n * c[i]
        if wl[i] <= KEEP * n * lo[i]:
            wl[i:] = w[i:] = 0
            break
        if m[i] != m[i - 1]:
            k = x * w[i] / c[i]
            cash -= (k - n) * c[i] + abs(k - n) * c[i] * cost
            n = k
            w[i] = cash + n * c[i]
    return pd.Series(w, d.index), pd.Series(np.minimum(wl, w), d.index)


def look(w, wl):
    top = w.cummax()
    lost = w.iloc[-1] <= 0
    y = w.groupby(w.index.year).last()
    y = y / y.shift().fillna(1) - 1
    at = np.flatnonzero((w == top).to_numpy() & (w > 0).to_numpy())
    return dict(year=-1.0 if lost else w.iloc[-1] ** (365.25 / (w.index[-1] - w.index[0]).days) - 1, fall=(wl / top.shift().fillna(1) - 1).min(),
                fall_day=(wl / top.shift().fillna(1) - 1).idxmin().date(), worst_year=y.replace(-np.inf, np.nan).min(),
                under=np.diff(np.r_[w.index[at].to_numpy(), w.index[-1].to_numpy()]).max() / np.timedelta64(1, "D") / 365.25)


def once(d, x, cost, fund, n=252):
    """Opened at every close with a year of data after it: end result and deepest loss against the start, share of accounts lost."""
    c, lo = d.close.to_numpy(), d.low.to_numpy()
    s = np.arange(len(c) - n)
    path = np.lib.stride_tricks.sliding_window_view(lo, n + 1)[s][:, 1:] / c[s, None]
    f = x * fund * np.arange(1, n + 1) / n
    v = 1 - x * cost + x * (path - 1) - f
    dead = (v <= KEEP * x * path).any(axis=1)
    end = np.where(dead, 0, 1 - 2 * x * cost + x * (c[s + n] / c[s] - 1) - x * fund) - 1
    low = np.where(dead, -1, np.minimum(v.min(axis=1) - 1, 0))
    return dict(starts=len(s), median_end=np.median(end), loses=(end < 0).mean(), low_median=np.median(low), low_worst10=np.quantile(low, 0.10),
                low_worst=low.min(), lost=dead.mean())


def fits(d, limit, cost, fund):
    """Largest size, in steps of 1%, whose deepest fall stayed within the limit."""
    ok = 0
    for k in range(1, 301):
        if look(*monthly(d, k / 100, cost, fund))["fall"] < -limit:
            break
        ok = k
    return ok


if __name__ == "__main__":
    v = pd.read_csv(f"{HERE}/vest_cost.csv", index_col=0)
    a, b, f = [], [], []
    for name, (s, key) in IDX.items():
        d, cost = bars(s), (v.loc[key].fee + v.loc[key].half_mean) / 100
        print(name, d.index[0].date(), d.index[-1].date(), len(d), "largest gap days", d.index.to_series().diff().dt.days.max(), "low==close %", round(100 * (d.low == d.close).mean(), 1))
        for start in ("1985-10-01", "2010-01-01", "2020-01-01") + (("1928-01-01",) if name == "SP500" else ()):
            e = d[d.index >= start]
            for fund in (0.0, 0.05):
                for x in SIZES:
                    a.append(dict(index=name, start=e.index[0].date(), fund=fund, size=x) | look(*monthly(e, x, cost, fund)))
                    b.append(dict(index=name, start=e.index[0].date(), fund=fund, size=x) | once(e, x, cost, fund))
                f += [dict(index=name, start=e.index[0].date(), fund=fund, limit=q, size=fits(e, q, cost, fund) / 100) for q in (0.10, 0.20, 0.30, 0.50)]
    a, b, f = pd.DataFrame(a), pd.DataFrame(b), pd.DataFrame(f)
    for t, n in ((a, "monthly"), (b, "once"), (f, "limit")):
        t.round(6).to_csv(f"{HERE}/size_{n}.csv", index=False)
        print(f"\n{n}\n" + t.round(3).to_string(index=False))
